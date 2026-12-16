"""Exact bounded day-ahead planning; never sends hardware commands.

All slots are one hour; deadlines are exclusive. Costs use integer paise/kWh
and watts internally to make candidate comparisons exact.
"""
from math import prod
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, model_validator

MAX_CANDIDATES = 250_000
Watt = Annotated[int, Field(strict=True, ge=0, le=100_000)]
Tariff = Annotated[int, Field(strict=True, ge=0, le=10_000)]


class FlexibleLoad(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: str = Field(min_length=1, max_length=40, pattern=r"^[a-zA-Z0-9_-]+$")
    name: str = Field(min_length=1, max_length=60)
    power_w: int = Field(strict=True, ge=1, le=100_000)
    duration_hours: int = Field(strict=True, ge=1, le=24)
    earliest_start: int = Field(strict=True, ge=0, le=23)
    deadline: int = Field(strict=True, ge=1, le=24)

    @model_validator(mode="after")
    def check_window(self):
        if self.earliest_start + self.duration_hours > self.deadline:
            raise ValueError("Run duration does not fit the permitted window.")
        return self


class Scenario(BaseModel):
    model_config = ConfigDict(extra="forbid")
    base_load_w: list[Watt] = Field(min_length=24, max_length=24)
    tariff_paise: list[Tariff] = Field(min_length=24, max_length=24)
    capacity_w: int = Field(strict=True, ge=1, le=100_000)
    peak_weight_paise_per_kw: int = Field(strict=True, ge=0, le=100_000)
    loads: list[FlexibleLoad] = Field(min_length=1, max_length=6)

    @model_validator(mode="after")
    def check_search(self):
        if len({load.id for load in self.loads}) != len(self.loads):
            raise ValueError("Load IDs must be unique.")
        count = prod(load.deadline - load.duration_hours - load.earliest_start + 1
                     for load in self.loads)
        if count > MAX_CANDIDATES:
            raise ValueError(f"Search exceeds {MAX_CANDIDATES:,} candidate combinations; narrow the windows.")
        return self


def default_scenario() -> Scenario:
    # Designed, synthetic day profile; not a utility tariff or measured site data.
    return Scenario(
        base_load_w=[350, 320, 300, 280, 320, 420, 720, 1100, 1250, 900,
                     750, 700, 650, 630, 700, 820, 1000, 1350, 1700,
                     1850, 1600, 1150, 700, 450],
        tariff_paise=[400]*6 + [850]*4 + [600]*7 + [1100]*5 + [400]*2,
        capacity_w=2400,
        peak_weight_paise_per_kw=350,
        loads=[
            FlexibleLoad(id="pump", name="Water pump", power_w=850, duration_hours=2, earliest_start=6, deadline=16),
            FlexibleLoad(id="charge", name="Battery charger", power_w=1100, duration_hours=3, earliest_start=6, deadline=18),
            FlexibleLoad(id="vent", name="Ventilation", power_w=500, duration_hours=2, earliest_start=12, deadline=22),
            FlexibleLoad(id="wash", name="Wash cycle", power_w=750, duration_hours=2, earliest_start=16, deadline=24),
        ],
    )


def _metrics(s: Scenario, profile: list[int], starts: tuple[int, ...]) -> dict:
    cost_units = sum(w * p for w, p in zip(profile, s.tariff_paise))
    peak = max(profile)
    objective_units = cost_units + s.peak_weight_paise_per_kw * peak
    return {
        "profile_w": profile.copy(),
        "energy_kwh": sum(profile) / 1000,
        "energy_cost_inr": cost_units / 100_000,
        "peak_w": peak,
        "objective_inr": objective_units / 100_000,
        "capacity_violation_hours": sum(w > s.capacity_w for w in profile),
        "max_overload_w": max(0, peak - s.capacity_w),
        "schedule": [
            {"id": load.id, "name": load.name, "start": start,
             "end": start + load.duration_hours, "power_w": load.power_w}
            for load, start in zip(s.loads, starts)
        ],
    }


def solve(s: Scenario) -> dict:
    """Exact branch-and-bound with capacity pruning and a lower bound.

    Nonnegative tariff and peak weights imply that a partial assignment's
    objective is a lower bound on all completions. Equal bounds are retained
    for deterministic tie-breaking (objective, peak, start times).
    """
    profile = s.base_load_w.copy()
    baseline_starts = tuple(load.earliest_start for load in s.loads)
    baseline_profile = profile.copy()
    for load, start in zip(s.loads, baseline_starts):
        for h in range(start, start + load.duration_hours):
            baseline_profile[h] += load.power_w
    baseline = _metrics(s, baseline_profile, baseline_starts)
    windows = [range(load.earliest_start, load.deadline - load.duration_hours + 1)
               for load in s.loads]
    combinations = prod(map(len, windows))
    best_key = None
    best_starts = None
    best_profile = None
    nodes = 0
    evaluated = 0
    pruned_capacity = 0
    pruned_bound = 0
    base_cost = sum(w * p for w, p in zip(profile, s.tariff_paise))

    def search(index: int, partial_cost: int, starts: tuple[int, ...]):
        nonlocal best_key, best_starts, best_profile, nodes, evaluated, pruned_capacity, pruned_bound
        nodes += 1
        peak = max(profile)
        if best_key is not None and partial_cost + s.peak_weight_paise_per_kw * peak > best_key[0]:
            pruned_bound += 1
            return
        if index == len(s.loads):
            evaluated += 1
            key = (partial_cost + s.peak_weight_paise_per_kw * peak, peak, starts)
            if best_key is None or key < best_key:
                best_key, best_starts, best_profile = key, starts, profile.copy()
            return
        load = s.loads[index]
        for start in windows[index]:
            span = range(start, start + load.duration_hours)
            if any(profile[h] + load.power_w > s.capacity_w for h in span):
                pruned_capacity += 1
                continue
            for h in span:
                profile[h] += load.power_w
            search(index + 1, partial_cost + load.power_w * sum(s.tariff_paise[h] for h in span), starts + (start,))
            for h in span:
                profile[h] -= load.power_w

    # No placement can repair an overload already present in the base profile.
    if max(profile) <= s.capacity_w:
        search(0, base_cost, ())
    optimized = _metrics(s, best_profile, best_starts) if best_profile is not None else None
    result = {
        "status": "optimal" if optimized is not None else "infeasible",
        "source": "simulation",
        "algorithm": "Exact bounded branch-and-bound",
        "baseline_policy": "Earliest start, ignoring capacity",
        "baseline": baseline,
        "optimized": optimized,
        "search": {"candidate_combinations": combinations, "nodes_visited": nodes,
                   "complete_candidates_evaluated": evaluated, "capacity_prunes": pruned_capacity,
                   "bound_prunes": pruned_bound},
        "reason": None if optimized else ("Base load alone exceeds capacity." if max(profile) > s.capacity_w else "No schedule satisfies all run windows and capacity."),
        "comparison": None,
    }
    if optimized:
        c = baseline["energy_cost_inr"] - optimized["energy_cost_inr"]
        p = baseline["peak_w"] - optimized["peak_w"]
        result["comparison"] = {
            "energy_cost_saved_inr": round(c, 6),
            "energy_cost_saved_pct": round(100*c/baseline["energy_cost_inr"], 3) if baseline["energy_cost_inr"] else None,
            "peak_reduced_w": p,
            "peak_reduced_pct": round(100*p/baseline["peak_w"], 3),
            "energy_difference_kwh": round(baseline["energy_kwh"] - optimized["energy_kwh"], 6),
        }
    return result
