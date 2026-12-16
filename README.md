# FLEXORA

**Constraint-based energy orchestration and demand-side planning**

FLEXORA combines a day-ahead scheduling simulator with a local ESP32 telemetry monitor and a guarded rule-based relay controller. The project demonstrates exact constrained optimization and IoT integration, not a trained machine-learning model.

## Workspaces

- **Scheduling lab** — editable hourly base load and time-of-use tariff, flexible load duration and time windows, capacity limit, peak penalty, before/after demand profile, dispatch timeline, solver diagnostics, and CSV export.
- **Live system** — ESP32-reported telemetry and relay state, backend-owned operating mode, illustrative digital twin, and deduplicated measurement charts. Pump and lighting states are explicitly local simulations, not connected devices.

## Dashboard

### Scheduling Lab
![Scheduling Lab](docs/screenshots/scheduling-lab.png)

### Dispatch Timeline
![Dispatch Timeline](docs/screenshots/dispatch-timeline.png)

### Scenario Configuration
![Scenario Configuration](docs/screenshots/scenario-configuration.png)

## Quick start (local, no hardware required)

Prerequisites: Python 3.12 (tested) and Node.js 24 (tested). Use a separate project folder; the archive contains no database or real credentials.

**Terminal 1 — backend**
```bash
cd backend
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements-dev.txt
python -m uvicorn main:app --host 127.0.0.1 --port 8000
```

**Terminal 2 — frontend** (start from the project root)
```bash
cd frontend
npm ci
npm run dev
```

Open http://127.0.0.1:5173. The default synthetic scenario is optimized automatically and requires no ESP32. API reference: http://127.0.0.1:8000/docs. SQLite creates its database locally on first start.

## Architecture

```text
Scheduling lab ── POST /api/planner/optimize ──► Exact planner (pure computation)
                                             └─► Synthetic schedule + metrics

ESP32 ── POST /api/telemetry ──► FastAPI ──► SQLite telemetry + decision history
                                │
                                ├─► rule-based forecast and policy
                                └─► guarded relay request, if explicitly enabled

React + Vite ── local /api proxy ──► FastAPI
```

The planner has no access to the controller or device-write operations.

## Optimization problem

24 one-hour slots. Every flexible load must run in one uninterrupted block, starting no earlier than its release hour and ending by its exclusive deadline. Its fixed wattage and run duration are identical for both policies.

For hourly demand `P[t]` in kW and tariff `r[t]` in INR/kWh, minimize:

```text
sum(P[t] * r[t] * 1 hour) + lambda * max(P[t])
```

Subject to every slot staying at or below the configured capacity, all load windows, and required run time. The peak weight `lambda` is a configurable penalty in INR/kW, not a claimed utility charge. The algorithm uses depth-first branch-and-bound, pruning capacity violations and partial assignments whose lower bound is already worse than the best complete solution. It uses integer watts and paise internally with deterministic tie-breaking by peak and start times. It reports infeasibility instead of silently dropping work.

The exact search is bounded to 6 loads and 250,000 placement combinations. It is designed for a small educational planning problem, not utility-scale dispatch.

## Reproducible simulated benchmark

The supplied four-load example has a synthetic base-demand profile and illustrative prices. The comparison policy starts every load at its earliest allowed hour, ignoring capacity; it is deliberately simple and can violate the capacity limit.

| Metric | Earliest-start baseline | Optimized | Difference |
|---|---:|---:|---:|
| Energy cost | ₹223.205 | ₹203.955 | ₹19.25 / 8.62% lower |
| Peak demand | 3.05 kW | 1.85 kW | 1.20 kW / 39.34% lower |
| Energy | 27.51 kWh | 27.51 kWh | Same workload |
| Capacity violation hours | 2 | 0 | 2 fewer |
| Combined objective | ₹233.880 | ₹210.430 | ₹23.45 lower |

The example evaluates a search space of 5,670 possible placement combinations. An independent exhaustive-search oracle verifies the optimal solution. Results apply only to the provided simulated inputs, not measured savings or an actual electricity tariff. Flexible scheduling shifts the timing of demand; it does not save energy in this fixed-energy model.

## APIs

The 17 existing route-method combinations are preserved; two simulation routes are added.

- GET `/api/planner/scenario` — example configuration
- POST `/api/planner/optimize` — validate and solve scenario
- GET/POST `/api/telemetry` — live data ingestion
- GET `/api/telemetry/history` — persisted measurements
- GET `/api/status`, GET/POST `/api/mode`, GET `/api/control`
- GET/POST `/api/command` — guarded request, distinct from observed relay state
- GET `/api/autonomous/decision`, POST `/api/autonomous/apply`, GET `/api/autonomous/history`
- GET `/api/analytics/summary`, GET `/api/analytics/energy`, GET `/api/analytics/peaks`
- GET `/api/database/info`, GET `/`

Telemetry retains the original units: volts, milliamps, watts and percent demand. Demand is now required and must be between 0 and 100. Invalid and nonfinite measurements are rejected. Energy analytics integrate timestamps using trapezoidal integration and exclude gaps longer than 30 seconds; `observed_seconds` describes the covered observation time. No full-day extrapolation is implied.

## Verification

From an activated backend virtual environment:
```bash
cd backend
python -m unittest discover -s tests -v
```

22 unit/API tests include a brute-force oracle across the example and 20 reproducible randomized scenarios; infeasible cases; validation; persistence; measurement-interval integration; mode handoff; and stale/absent telemetry. Tests use temporary SQLite files and simulated requests.

From the frontend directory:
```bash
npm run lint
npm run build
```

## Prototype hardware and limitations

- The original hardware protocol is retained where practical, but ESP32 firmware was **not** included in the supplied source, so no firmware change or physical actuation test is claimed.
- Physical relay commands are **disabled by default**. The original controller may be evaluated later via explicit `FLEXORA_ENABLE_CONTROL=1` in a trusted, isolated bench environment, only after verifying the firmware protocol, load hardware, independent fail-off watchdog and appropriate electrical protection. This project is not an electrical protection or safety-certified controller.
- The API blocks relay ON without fresh telemetry (15-second timeout), at 90% or higher reported demand, or when control is disabled. A stale API response requesting OFF does not itself guarantee the physical relay has switched off.
- The API is intended for one local Uvicorn process. Control state is in memory and the local demo does not implement authentication. Do **not** expose physical-control routes to public networks or use the old temporary tunnel.
- The live forecast is a short recent-sample trend extrapolation, not a trained ML forecast. Pump and lighting in the live UI are illustrative. Real multi-load scheduling, measured tariffs, interval-dependent operating models and hardware validation remain future work.
- Scheduling optimization is a sandbox and never actuates physical loads.

## Configuration

| Variable | Default |
|---|---|
| `FLEXORA_DB_PATH` | `backend/flexora.db` |
| `FLEXORA_ENABLE_CONTROL` | `0` (monitoring only) |
| `FLEXORA_ALLOWED_ORIGINS` | Local Vite origins |
| `VITE_API_BASE_URL` | Empty; same-origin local Vite proxy |

No database, credentials, installed dependencies or build artifacts are included in the source archive.
