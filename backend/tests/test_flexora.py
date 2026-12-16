from contextlib import closing
import itertools
import os
import random
import tempfile
import unittest
from datetime import datetime, timedelta

from fastapi.testclient import TestClient
from pydantic import ValidationError

# Import with a disposable database; no actual hardware connected.
_TEMP = tempfile.TemporaryDirectory()
os.environ["FLEXORA_DB_PATH"] = os.path.join(_TEMP.name, "test.db")
os.environ["FLEXORA_ENABLE_CONTROL"] = "0"

import main
from planner import Scenario, default_scenario, solve


def oracle(s):
    """Independent exhaustive reference implementation (no pruning)."""
    choices = [range(x.earliest_start, x.deadline - x.duration_hours + 1) for x in s.loads]
    best = None
    for starts in itertools.product(*choices):
        watts = [
            s.base_load_w[h] + sum(x.power_w for x, i in zip(s.loads, starts)
                                   if i <= h < i + x.duration_hours)
            for h in range(24)
        ]
        if max(watts) > s.capacity_w:
            continue
        key = (sum(w*p for w, p in zip(watts, s.tariff_paise)) +
               s.peak_weight_paise_per_kw * max(watts), max(watts), starts)
        if best is None or key < best:
            best = key
    return best


class SolverTests(unittest.TestCase):
    def test_exact_default_oracle(self):
        scenario = default_scenario()
        original = scenario.model_dump()
        result = solve(scenario)
        best = oracle(scenario)
        self.assertEqual(result["status"], "optimal")
        opt = result["optimized"]
        self.assertEqual((round(opt["objective_inr"] * 100_000), opt["peak_w"],
                          tuple(x["start"] for x in opt["schedule"])), best)
        self.assertEqual(scenario.model_dump(), original)

    def test_default_constraints_and_energy(self):
        scenario = default_scenario()
        result = solve(scenario)
        opt, base = result["optimized"], result["baseline"]
        self.assertEqual(opt["energy_kwh"], base["energy_kwh"])
        self.assertLess(opt["energy_cost_inr"], base["energy_cost_inr"])
        self.assertLess(opt["peak_w"], base["peak_w"])
        self.assertEqual(opt["capacity_violation_hours"], 0)
        for load, job in zip(scenario.loads, opt["schedule"]):
            self.assertGreaterEqual(job["start"], load.earliest_start)
            self.assertLessEqual(job["end"], load.deadline)
            self.assertEqual(job["end"] - job["start"], load.duration_hours)

    def test_infeasible_base(self):
        scenario = default_scenario()
        scenario.capacity_w = max(scenario.base_load_w) - 1
        result = solve(scenario)
        self.assertEqual(result["status"], "infeasible")
        self.assertIsNone(result["optimized"])

    def test_infeasible_load(self):
        scenario = default_scenario()
        scenario.capacity_w = 1900
        scenario.loads[0].power_w = 1900
        self.assertEqual(solve(scenario)["status"], "infeasible")

    def test_zero_prices_deterministic(self):
        scenario = default_scenario()
        scenario.tariff_paise = [0] * 24
        scenario.peak_weight_paise_per_kw = 0
        result = solve(scenario)
        opt = result["optimized"]
        self.assertEqual(opt["energy_cost_inr"], 0)
        self.assertIsNone(result["comparison"]["energy_cost_saved_pct"])
        self.assertEqual(tuple(x["start"] for x in opt["schedule"]), oracle(scenario)[2])

    def test_random_small_exact_oracle(self):
        rng = random.Random(381)
        for seed in range(20):
            with self.subTest(case=seed):
                scenario = Scenario.model_validate({
                    "base_load_w": [rng.randrange(100, 700) for _ in range(24)],
                    "tariff_paise": [rng.randrange(0, 1001) for _ in range(24)],
                    "capacity_w": rng.randrange(500, 2000),
                    "peak_weight_paise_per_kw": rng.randrange(0, 501),
                    "loads": [{"id": f"l{i}", "name": f"Load {i}", "power_w": rng.randrange(100, 1000),
                               "duration_hours": rng.randrange(1, 3), "earliest_start": i,
                               "deadline": i+5} for i in range(3)],
                })
                result = solve(scenario)
                best = oracle(scenario)
                if best is None:
                    self.assertIsNone(result["optimized"])
                else:
                    opt = result["optimized"]
                    actual = (round(opt["objective_inr"]*100_000), opt["peak_w"], tuple(x["start"] for x in opt["schedule"]))
                    self.assertEqual(actual, best)

    def test_reject_duplicates(self):
        raw = default_scenario().model_dump()
        raw["loads"][1]["id"] = raw["loads"][0]["id"]
        with self.assertRaises(ValidationError):
            Scenario.model_validate(raw)

    def test_reject_window(self):
        raw = default_scenario().model_dump()
        raw["loads"][0]["deadline"] = raw["loads"][0]["earliest_start"]
        with self.assertRaises(ValidationError):
            Scenario.model_validate(raw)

    def test_reject_negative_tariff(self):
        raw = default_scenario().model_dump()
        raw["tariff_paise"][0] = -1
        with self.assertRaises(ValidationError):
            Scenario.model_validate(raw)

    def test_reject_huge_search(self):
        raw = default_scenario().model_dump()
        raw["loads"] = [dict(id=f"l{i}", name=f"Load {i}", power_w=100,
                             duration_hours=1, earliest_start=0, deadline=24) for i in range(6)]
        with self.assertRaises(ValidationError):
            Scenario.model_validate(raw)


class ApiTests(unittest.TestCase):
    def setUp(self):
        self.client = TestClient(main.app)
        main.CONTROL_ENABLED = False
        main.latest_telemetry = dict(voltage=0, current=0, power=0, demand=0, demandStatus="WAITING", decision="WAITING", relayState=False, last_updated=None)
        main.system_control.update(mode="AI", relay=False, updated_at=None)
        with closing(main.get_db()) as connection, connection:
            connection.execute("DELETE FROM telemetry_history")
            connection.execute("DELETE FROM autonomous_decisions")

    def sample(self, demand=20):
        return {"voltage": 5, "current": 200, "power": 1.0, "demand": demand,
                "demandStatus": "LOW", "relayState": False}

    def send(self, demand=20):
        return self.client.post("/api/telemetry", json=self.sample(demand))

    def test_no_phantom_hardware_or_relay(self):
        self.assertEqual(self.client.get("/api/status").json()["hardware"], "DISCONNECTED")
        self.assertFalse(self.client.get("/api/telemetry").json()["fresh"])
        self.assertFalse(self.client.post("/api/autonomous/apply").json()["relay"])
        self.assertFalse(self.client.get("/api/command").json()["relay"])

    def test_disabled_even_with_fresh_data(self):
        self.assertFalse(self.send().json()["relay_command"])
        self.assertEqual(self.client.get("/api/status").json()["hardware"], "CONNECTED")
        self.client.post("/api/mode", json={"mode": "MANUAL"})
        self.assertEqual(self.client.post("/api/command", json={"relay": True}).status_code, 409)

    def test_enabled_requires_telemetry(self):
        main.CONTROL_ENABLED = True
        self.assertFalse(self.client.post("/api/autonomous/apply").json()["relay"])
        self.assertEqual(self.client.get("/api/autonomous/decision").json()["safety"], "BLOCKED")
        self.client.post("/api/mode", json={"mode": "MANUAL"})
        self.assertEqual(self.client.post("/api/command", json={"relay": True}).status_code, 409)

    def test_mode_and_request_roundtrip(self):
        main.CONTROL_ENABLED = True
        self.assertEqual(self.send().status_code, 200)
        self.assertEqual(self.client.post("/api/command", json={"relay": True}).status_code, 409)
        self.assertTrue(self.client.get("/api/command").json()["relay"])
        self.client.post("/api/mode", json={"mode": "MANUAL"})
        self.assertFalse(self.client.get("/api/control").json()["relay"])
        self.assertTrue(self.client.post("/api/command", json={"relay": True}).json()["relay"])
        self.assertFalse(self.client.post("/api/command", json={"relay": False}).json()["relay"])

    def test_stale_blocks_and_clears_manual_on(self):
        main.CONTROL_ENABLED = True
        self.send()
        self.client.post("/api/mode", json={"mode": "MANUAL"})
        self.client.post("/api/command", json={"relay": True})
        main.latest_telemetry["last_updated"] = (datetime.now() - timedelta(seconds=60)).isoformat()
        self.assertEqual(self.client.get("/api/status").json()["hardware"], "DISCONNECTED")
        self.assertFalse(self.client.get("/api/command").json()["relay"])
        self.assertFalse(self.send().json()["relay_command"])

    def test_high_demand_blocks_manual(self):
        main.CONTROL_ENABLED = True
        self.send()
        self.client.post("/api/mode", json={"mode": "MANUAL"})
        self.client.post("/api/command", json={"relay": True})
        self.assertFalse(self.send(95).json()["relay_command"])
        self.assertEqual(self.client.post("/api/command", json={"relay": True}).status_code, 409)

    def test_input_validation(self):
        for field, value in [("power", -1), ("current", -5), ("voltage", -1), ("demand", 150), ("demand", -1), ("power", "NaN")]:
            with self.subTest(field=field, value=value):
                body = self.sample()
                body[field] = value
                self.assertEqual(self.client.post("/api/telemetry", json=body).status_code, 422)
        body = self.sample()
        del body["demand"]
        self.assertEqual(self.client.post("/api/telemetry", json=body).status_code, 422)
        self.assertEqual(self.client.post("/api/command", json={"relay": "true"}).status_code, 422)

    def test_persisted_history(self):
        self.send()
        self.send()
        self.assertEqual(self.client.get("/api/telemetry/history").json()["count"], 2)
        self.assertEqual(self.client.get("/api/autonomous/history").json()["count"], 2)
        self.assertEqual(self.client.get("/api/database/info").json()["telemetry_records"], 2)

    def test_energy_integration_skips_gaps(self):
        timestamp = datetime.now() - timedelta(seconds=120)
        for offset in [0, 10, 100, 110]:
            data = main.Telemetry(**{**self.sample(), "power": 3600})
            main.save_telemetry(data, (timestamp + timedelta(seconds=offset)).isoformat())
        response = self.client.get("/api/analytics/energy").json()
        self.assertEqual(response["observed_seconds"], 20)
        self.assertAlmostEqual(response["estimated_energy_kwh"], 0.02)
        summary = self.client.get("/api/analytics/summary").json()
        self.assertEqual(summary["observed_seconds"], 20)

    def test_all_read_routes(self):
        for path in ["/", "/api/status", "/api/telemetry", "/api/telemetry/history",
                     "/api/control", "/api/mode", "/api/command", "/api/autonomous/decision",
                     "/api/autonomous/history", "/api/analytics/summary", "/api/analytics/energy",
                     "/api/analytics/peaks", "/api/database/info", "/api/planner/scenario"]:
            with self.subTest(path=path):
                self.assertEqual(self.client.get(path).status_code, 200)

    def test_planner_has_no_hardware_side_effect(self):
        before = main.system_control.copy()
        response = self.client.post("/api/planner/optimize", json=self.client.get("/api/planner/scenario").json())
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["status"], "optimal")
        self.assertEqual(main.system_control, before)
        self.assertEqual(self.client.get("/api/database/info").json()["telemetry_records"], 0)

    def test_planner_bad_scenario_422(self):
        raw = default_scenario().model_dump()
        raw["capacity_w"] = 0
        self.assertEqual(self.client.post("/api/planner/optimize", json=raw).status_code, 422)


if __name__ == "__main__":
    unittest.main()
