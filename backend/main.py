from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field, ConfigDict
from typing import Literal
from datetime import datetime, timedelta
import sqlite3
import os
from functools import wraps
from threading import RLock
from planner import Scenario, default_scenario, solve


# ============================================================
# FLEXORA ENERGY INTELLIGENCE BACKEND
# VERSION 6.0
# ============================================================

app = FastAPI(
    title="FLEXORA Energy API",
    version="6.0.0",
    description="FLEXORA intelligent energy orchestration backend",
)


# ============================================================
# CORS
# ============================================================

app.add_middleware(
    CORSMiddleware,
    allow_origins=os.environ.get("FLEXORA_ALLOWED_ORIGINS", "http://localhost:5173,http://127.0.0.1:5173").split(","),
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)


# ============================================================
# DATABASE
# ============================================================

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.environ.get("FLEXORA_DB_PATH", os.path.join(BASE_DIR, "flexora.db"))
CONTROL_ENABLED = os.environ.get("FLEXORA_ENABLE_CONTROL", "0") == "1"
STALE_SECONDS = 15
MAX_ENERGY_GAP_SECONDS = 30
control_lock = RLock()

def serialized(func):
    @wraps(func)
    def wrapper(*args, **kwargs):
        with control_lock:
            return func(*args, **kwargs)
    return wrapper


def get_db():
    connection = sqlite3.connect(DB_PATH)
    connection.row_factory = sqlite3.Row
    return connection


def init_database():

    connection = get_db()
    cursor = connection.cursor()

    # --------------------------------------------------------
    # TELEMETRY HISTORY
    # --------------------------------------------------------

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS telemetry_history (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            timestamp TEXT NOT NULL,
            voltage REAL NOT NULL,
            current REAL NOT NULL,
            power REAL NOT NULL,
            demand INTEGER NOT NULL,
            demand_status TEXT NOT NULL,
            decision TEXT NOT NULL,
            relay_state INTEGER NOT NULL
        )
    """)

    cursor.execute("""
        CREATE INDEX IF NOT EXISTS idx_telemetry_timestamp
        ON telemetry_history(timestamp)
    """)

    # --------------------------------------------------------
    # AUTONOMOUS DECISION HISTORY
    # --------------------------------------------------------

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS autonomous_decisions (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            timestamp TEXT NOT NULL,
            current_demand REAL NOT NULL,
            predicted_demand REAL NOT NULL,
            trend TEXT NOT NULL,
            risk TEXT NOT NULL,
            optimization TEXT NOT NULL,
            safety TEXT NOT NULL,
            action TEXT NOT NULL,
            relay INTEGER NOT NULL
        )
    """)

    cursor.execute("""
        CREATE INDEX IF NOT EXISTS idx_autonomous_timestamp
        ON autonomous_decisions(timestamp)
    """)

    connection.commit()
    connection.close()


init_database()


# ============================================================
# DATA MODELS
# ============================================================

class Telemetry(BaseModel):

    model_config = ConfigDict(allow_inf_nan=False)

    voltage: float = Field(ge=0)
    current: float = Field(ge=0)
    power: float = Field(ge=0)

    demand: int = Field(ge=0, le=100)

    demandStatus: str = Field(default="WAITING", max_length=100)

    decision: str = Field(default="WAITING", max_length=500)

    relayState: bool = False


class ModeRequest(BaseModel):

    mode: Literal["AI", "MANUAL"]


class Command(BaseModel):

    relay: bool = Field(strict=True)


# ============================================================
# LIVE SYSTEM STATE
# ============================================================

latest_telemetry = {

    "voltage": 0,

    "current": 0,

    "power": 0,

    "demand": 0,

    "demandStatus": "WAITING",

    "decision": "WAITING",

    "relayState": False,

    "last_updated": None,
}


system_control = {

    "mode": "AI",

    "relay": False,

    "updated_at": None,
}




def telemetry_age_seconds():
    stamp = latest_telemetry["last_updated"]
    if not stamp:
        return None
    return max(0.0, (datetime.now() - datetime.fromisoformat(stamp)).total_seconds())


def telemetry_fresh():
    age = telemetry_age_seconds()
    return age is not None and age <= STALE_SECONDS


def relay_output():
    # An API safeguard, not a physical interlock. The device must independently
    # turn its relay off if communication fails.
    if not CONTROL_ENABLED or not telemetry_fresh() or latest_telemetry["demand"] >= 90:
        system_control["relay"] = False
    return system_control["relay"] is True


def integrate_energy(rows):
    # Trapezoidal integration only across observed, short intervals. Never
    # extrapolate sparse telemetry across the entire requested window.
    watt_seconds = seconds = 0.0
    for left, right in zip(rows, rows[1:]):
        dt = (datetime.fromisoformat(right["timestamp"]) -
              datetime.fromisoformat(left["timestamp"])).total_seconds()
        if 0 < dt <= MAX_ENERGY_GAP_SECONDS:
            watt_seconds += (float(left["power"]) + float(right["power"])) * dt / 2
            seconds += dt
    return round(watt_seconds / 3_600_000, 8), round(seconds, 3)

# ============================================================
# TELEMETRY DATABASE FUNCTIONS
# ============================================================

def save_telemetry(
    data: Telemetry,
    timestamp: str,
):

    connection = get_db()

    connection.execute("""
        INSERT INTO telemetry_history (
            timestamp,
            voltage,
            current,
            power,
            demand,
            demand_status,
            decision,
            relay_state
        )
        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
    """, (

        timestamp,

        data.voltage,

        data.current,

        data.power,

        data.demand,

        data.demandStatus,

        data.decision,

        int(data.relayState),

    ))

    connection.commit()

    connection.close()


# ============================================================
# AUTONOMOUS DECISION DATABASE
# ============================================================

def save_autonomous_decision(
    decision: dict,
):

    connection = get_db()

    connection.execute("""
        INSERT INTO autonomous_decisions (
            timestamp,
            current_demand,
            predicted_demand,
            trend,
            risk,
            optimization,
            safety,
            action,
            relay
        )
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
    """, (

        decision["timestamp"],

        decision["current_demand"],

        decision["predicted_demand"],

        decision["trend"],

        decision["risk"],

        decision["optimization"],

        decision["safety"],

        decision["action"],

        int(bool(
            decision["recommended_relay"]
        )),

    ))

    connection.commit()

    connection.close()


# ============================================================
# ROOT
# ============================================================

@app.get("/")
def home():

    return {

        "system": "FLEXORA",

        "status": "BACKEND ONLINE",

        "version": "6.0.0",

        "message":
            "Energy intelligence backend is operational",

    }


# ============================================================
# SYSTEM STATUS
# ============================================================

@app.get("/api/status")
@serialized
def get_status():

    return {

        "system": "FLEXORA",

        "backend": "ONLINE",

        "hardware": "CONNECTED" if telemetry_fresh() else "DISCONNECTED",
        "telemetry_age_seconds": telemetry_age_seconds(),
        "control_enabled": CONTROL_ENABLED,
        "stale_after_seconds": STALE_SECONDS,

        "mode":
            system_control["mode"],

        "database": "ONLINE",

        "version": "6.0.0",

    }


# ============================================================
# TELEMETRY RECEIVE
#
# THIS IS NOW THE AUTONOMOUS TRIGGER.
#
# ESP32 → telemetry
#       ↓
# backend stores telemetry
#       ↓
# autonomous engine evaluates
#       ↓
# safety gate
#       ↓
# relay command updated
# ============================================================

@app.post("/api/telemetry")
@serialized
def receive_telemetry(
    data: Telemetry,
):

    global latest_telemetry

    # Clear a previous command before accepting telemetry after a long gap.
    relay_output()
    timestamp = datetime.now().isoformat()

    # --------------------------------------------------------
    # UPDATE LIVE TELEMETRY
    # --------------------------------------------------------

    try:
        save_telemetry(data, timestamp)
    except Exception:
        system_control["relay"] = False
        raise

    latest_telemetry = {

        "voltage":
            data.voltage,

        "current":
            data.current,

        "power":
            data.power,

        "demand":
            data.demand,

        "demandStatus":
            data.demandStatus,

        "decision":
            data.decision,

        "relayState":
            data.relayState,

        "last_updated":
            timestamp,

    }

    # --------------------------------------------------------
    # STORE TELEMETRY
    # --------------------------------------------------------



    print(
        f"[TELEMETRY] "
        f"V={data.voltage:.3f}V | "
        f"I={data.current:.3f}mA | "
        f"P={data.power:.3f}W | "
        f"Demand={data.demand}% | "
        f"Relay={data.relayState}"
    )

    # ========================================================
    # AUTONOMOUS CONTROL
    # ========================================================

    autonomous_result = None

    if system_control["mode"] == "AI":

        try:

            # ------------------------------------------------
            # RUN AI DECISION
            # ------------------------------------------------

            autonomous_result = autonomous_decision()

            # ------------------------------------------------
            # SAVE DECISION TO DATABASE
            # ------------------------------------------------

            save_autonomous_decision(
                autonomous_result
            )

            # ------------------------------------------------
            # SAFETY GATE
            # ------------------------------------------------

            if autonomous_result["safety"] == "BLOCKED":

                system_control["relay"] = False

                print(
                    f"[AUTONOMOUS] "
                    f"SAFETY BLOCK | "
                    f"Demand="
                    f"{autonomous_result['current_demand']}% | "
                    f"Forecast="
                    f"{autonomous_result['predicted_demand']}% | "
                    f"Risk="
                    f"{autonomous_result['risk']} | "
                    f"Action="
                    f"{autonomous_result['action']}"
                )

            elif autonomous_result["safety"] == "SAFE":

                system_control["relay"] = bool(
                    autonomous_result[
                        "recommended_relay"
                    ]
                )

                print(
                    f"[AUTONOMOUS] "
                    f"COMMAND APPROVED | "
                    f"Demand="
                    f"{autonomous_result['current_demand']}% | "
                    f"Forecast="
                    f"{autonomous_result['predicted_demand']}% | "
                    f"Relay="
                    f"{system_control['relay']}"
                )

            else:

                # CAUTION STATE
                # Always fail safe.

                system_control["relay"] = False

                print(
                    f"[AUTONOMOUS] "
                    f"CAUTION | "
                    f"Demand="
                    f"{autonomous_result['current_demand']}% | "
                    f"Forecast="
                    f"{autonomous_result['predicted_demand']}% | "
                    f"Relay=FALSE"
                )

            system_control[
                "updated_at"
            ] = datetime.now().isoformat()

        except Exception as error:

            print(
                f"[AUTONOMOUS] ERROR: {error}"
            )

            # ------------------------------------------------
            # FAIL SAFE
            # ------------------------------------------------

            system_control["relay"] = False

            system_control[
                "updated_at"
            ] = datetime.now().isoformat()

    # ========================================================
    # RESPONSE
    # ========================================================

    return {

        "status":
            "TELEMETRY RECEIVED",

        "system":
            "FLEXORA",

        "stored":
            True,

        "mode":
            system_control["mode"],

        "autonomous":
            autonomous_result,

        "relay_command":
            relay_output(),

    }


# ============================================================
# LIVE TELEMETRY
# ============================================================

@app.get("/api/telemetry")
@serialized
def get_telemetry():

    return {**latest_telemetry, "fresh": telemetry_fresh(), "age_seconds": telemetry_age_seconds()}


# ============================================================
# TELEMETRY HISTORY
# ============================================================

@app.get("/api/telemetry/history")
def get_telemetry_history(
    limit: int = 100,
):

    if limit < 1:
        limit = 1

    if limit > 5000:
        limit = 5000

    connection = get_db()

    rows = connection.execute("""
        SELECT
            id,
            timestamp,
            voltage,
            current,
            power,
            demand,
            demand_status,
            decision,
            relay_state
        FROM telemetry_history
        ORDER BY id DESC
        LIMIT ?
    """, (
        limit,
    )).fetchall()

    connection.close()

    data = []

    for row in reversed(rows):

        data.append({

            "id":
                row["id"],

            "timestamp":
                row["timestamp"],

            "voltage":
                row["voltage"],

            "current":
                row["current"],

            "power":
                row["power"],

            "demand":
                row["demand"],

            "demandStatus":
                row["demand_status"],

            "decision":
                row["decision"],

            "relayState":
                bool(
                    row["relay_state"]
                ),

        })

    return {

        "count":
            len(data),

        "data":
            data,

    }


# ============================================================
# CONTROL STATE
# ============================================================

@app.get("/api/control")
@serialized
def get_control_state():

    return {

        "mode":
            system_control["mode"],

        "relay":
            relay_output(),

        "updated_at":
            system_control["updated_at"],

    }


# ============================================================
# MODE CONTROL
# ============================================================

@app.post("/api/mode")
@serialized
def set_mode(
    request: ModeRequest,
):

    old_mode = system_control["mode"]

    system_control["mode"] = request.mode

    # Clear previous command whenever
    # control ownership changes.

    if old_mode != request.mode:

        system_control["relay"] = False

    system_control[
        "updated_at"
    ] = datetime.now().isoformat()

    print(
        f"[CONTROL] "
        f"MODE CHANGED: "
        f"{old_mode} -> {request.mode}"
    )

    return {

        "status":
            "MODE UPDATED",

        "mode":
            system_control["mode"],

        "relay":
            relay_output(),

        "updated_at":
            system_control["updated_at"],

    }


@app.get("/api/mode")
@serialized
def get_mode():

    return {

        "mode":
            system_control["mode"],

        "updated_at":
            system_control["updated_at"],

    }


# ============================================================
# MANUAL COMMAND
# ============================================================

@app.post("/api/command")
@serialized
def send_command(
    command: Command,
):

    # Manual commands are NEVER accepted
    # while AI owns the system.

    if system_control["mode"] != "MANUAL":

        raise HTTPException(

            status_code=409,

            detail=
                "Relay commands are only allowed "
                "in MANUAL mode",

        )

    if command.relay and not CONTROL_ENABLED:
        raise HTTPException(status_code=409, detail="Physical control disabled.")
    if command.relay and (not telemetry_fresh() or latest_telemetry["demand"] >= 90):
        raise HTTPException(status_code=409, detail="Fresh telemetry and demand below 90% required.")

    system_control["relay"] = command.relay

    system_control[
        "updated_at"
    ] = datetime.now().isoformat()

    print(
        f"[CONTROL] "
        f"MANUAL RELAY COMMAND: "
        f"{command.relay}"
    )

    return {

        "status":
            "COMMAND STORED",

        "relay":
            relay_output(),

        "updated_at":
            system_control["updated_at"],

    }


@app.get("/api/command")
@serialized
def get_command():

    return {

        "relay":
            relay_output(),

        "updated_at":
            system_control["updated_at"],

    }


# ============================================================
# ANALYTICS HELPER
# ============================================================

def get_rows_for_hours(
    hours: int,
):

    if hours < 1:
        hours = 1

    if hours > 720:
        hours = 720

    cutoff = (
        datetime.now()
        - timedelta(hours=hours)
    ).isoformat()

    connection = get_db()

    rows = connection.execute("""
        SELECT
            timestamp,
            voltage,
            current,
            power,
            demand,
            demand_status,
            decision,
            relay_state
        FROM telemetry_history
        WHERE timestamp >= ?
        ORDER BY timestamp ASC
    """, (
        cutoff,
    )).fetchall()

    connection.close()

    return rows


# ============================================================
# AUTONOMOUS DECISION ENGINE
# ============================================================

@app.get("/api/autonomous/decision")
@serialized
def autonomous_decision():

    current_demand = int(
        latest_telemetry.get(
            "demand",
            0,
        )
    )

    # --------------------------------------------------------
    # GET RECENT TELEMETRY
    # --------------------------------------------------------

    rows = get_rows_for_hours(1)
    recent_cutoff = datetime.now() - timedelta(seconds=STALE_SECONDS)
    rows = [row for row in rows if datetime.fromisoformat(row["timestamp"]) >= recent_cutoff]

    recent_demands = [

        int(row["demand"])

        for row in rows[-5:]

    ]

    # --------------------------------------------------------
    # SIMPLE SHORT-TERM FORECAST
    # --------------------------------------------------------

    if len(recent_demands) >= 2:

        oldest = recent_demands[0]

        latest = recent_demands[-1]

        change = latest - oldest

        predicted_demand = max(

            0,

            min(

                100,

                latest
                + (change * 0.5),

            ),

        )

    else:

        predicted_demand = current_demand

    # --------------------------------------------------------
    # TREND
    # --------------------------------------------------------

    if len(recent_demands) >= 2:

        if change >= 5:

            trend = "RISING"

        elif change <= -5:

            trend = "FALLING"

        else:

            trend = "STABLE"

    else:

        trend = "WAITING"

    # --------------------------------------------------------
    # RISK
    # --------------------------------------------------------

    if predicted_demand >= 75:

        risk = "HIGH"

    elif predicted_demand >= 50:

        risk = "MEDIUM"

    else:

        risk = "LOW"

    # --------------------------------------------------------
    # OPTIMIZATION
    # --------------------------------------------------------

    if risk == "HIGH":

        optimization = (
            "DELAY FLEXIBLE LOADS"
        )

    elif (
        trend == "RISING"
        and predicted_demand >= 60
    ):

        optimization = (
            "WAIT FOR A BETTER WINDOW"
        )

    elif predicted_demand < 50:

        optimization = (
            "RUN FLEXIBLE LOADS"
        )

    else:

        optimization = (
            "MONITOR AND WAIT"
        )

    # --------------------------------------------------------
    # SAFETY ENGINE
    # --------------------------------------------------------

    if not CONTROL_ENABLED:
        safety = "BLOCKED"
        action = "PHYSICAL CONTROL DISABLED"

    elif not telemetry_fresh():
        safety = "BLOCKED"
        action = "WAIT FOR FRESH TELEMETRY"

    elif current_demand >= 90:
        safety = "BLOCKED"
        action = "KEEP LOAD OFF"

    elif system_control["mode"] == "MANUAL":

        safety = "MANUAL OVERRIDE"

        action = "OPERATOR CONTROL"

    elif (
        current_demand >= 90
        or predicted_demand >= 90
    ):

        safety = "BLOCKED"

        action = "KEEP LOAD OFF"

    elif risk == "HIGH":

        safety = "BLOCKED"

        action = "DELAY LOAD"

    elif (
        trend == "RISING"
        and predicted_demand >= 60
    ):

        safety = "CAUTION"

        action = "WAIT"

    elif predicted_demand < 50:

        safety = "SAFE"

        action = "ALLOW LOAD"

    else:

        safety = "CAUTION"

        action = "WAIT"

    # --------------------------------------------------------
    # RELAY RECOMMENDATION
    # --------------------------------------------------------

    if safety == "BLOCKED":
        recommended_relay = False

    elif system_control["mode"] == "MANUAL":

        recommended_relay = (
            system_control["relay"]
        )

    else:

        recommended_relay = (

            True

            if action == "ALLOW LOAD"

            else False

        )

    # --------------------------------------------------------
    # RESULT
    # --------------------------------------------------------

    return {

        "system":
            "FLEXORA",

        "mode":
            system_control["mode"],

        "current_demand":
            current_demand,

        "predicted_demand":
            round(
                predicted_demand,
                1,
            ),

        "trend":
            trend,

        "risk":
            risk,

        "optimization":
            optimization,

        "safety":
            safety,

        "action":
            action,

        "recommended_relay":
            recommended_relay,

        "timestamp":
            datetime.now().isoformat(),

    }


# ============================================================
# MANUAL AUTONOMOUS APPLY
#
# Useful for testing.
#
# Normal AI operation now happens automatically
# after telemetry arrives.
# ============================================================

@app.post("/api/autonomous/apply")
@serialized
def apply_autonomous_decision():

    if system_control["mode"] != "AI":

        raise HTTPException(

            status_code=409,

            detail=
                "Autonomous control is only "
                "available in AI mode",

        )

    decision = autonomous_decision()

    # --------------------------------------------------------
    # BLOCKED
    # --------------------------------------------------------

    if decision["safety"] == "BLOCKED":

        approved_relay = False

        system_control["relay"] = (
            approved_relay
        )

        system_control[
            "updated_at"
        ] = datetime.now().isoformat()

        print(
            f"[AUTONOMOUS] "
            f"SAFETY BLOCK | "
            f"Demand="
            f"{decision['current_demand']}% | "
            f"Forecast="
            f"{decision['predicted_demand']}% | "
            f"Risk="
            f"{decision['risk']} | "
            f"Action="
            f"{decision['action']}"
        )

        return {

            "status":
                "AUTONOMOUS ACTION BLOCKED",

            "mode":
                "AI",

            "current_demand":
                decision["current_demand"],

            "predicted_demand":
                decision["predicted_demand"],

            "trend":
                decision["trend"],

            "risk":
                decision["risk"],

            "optimization":
                decision["optimization"],

            "safety":
                decision["safety"],

            "action":
                decision["action"],

            "relay":
                False,

            "updated_at":
                system_control["updated_at"],

        }

    # --------------------------------------------------------
    # SAFE
    # --------------------------------------------------------

    if decision["safety"] == "SAFE":

        approved_relay = bool(

            decision[
                "recommended_relay"
            ]

        )

    else:

        # CAUTION = OFF

        approved_relay = False

    system_control["relay"] = (
        approved_relay
    )

    system_control[
        "updated_at"
    ] = datetime.now().isoformat()

    print(
        f"[AUTONOMOUS] "
        f"COMMAND APPLIED | "
        f"Demand="
        f"{decision['current_demand']}% | "
        f"Forecast="
        f"{decision['predicted_demand']}% | "
        f"Risk="
        f"{decision['risk']} | "
        f"Safety="
        f"{decision['safety']} | "
        f"Relay="
        f"{approved_relay}"
    )

    return {

        "status":
            "AUTONOMOUS COMMAND APPLIED",

        "mode":
            "AI",

        "current_demand":
            decision["current_demand"],

        "predicted_demand":
            decision["predicted_demand"],

        "trend":
            decision["trend"],

        "risk":
            decision["risk"],

        "optimization":
            decision["optimization"],

        "safety":
            decision["safety"],

        "action":
            decision["action"],

        "relay":
            approved_relay,

        "updated_at":
            system_control["updated_at"],

    }


# ============================================================
# AUTONOMOUS DECISION HISTORY
# ============================================================

@app.get("/api/autonomous/history")
def get_autonomous_history(
    limit: int = 100,
):

    if limit < 1:
        limit = 1

    if limit > 5000:
        limit = 5000

    connection = get_db()

    rows = connection.execute("""
        SELECT
            id,
            timestamp,
            current_demand,
            predicted_demand,
            trend,
            risk,
            optimization,
            safety,
            action,
            relay
        FROM autonomous_decisions
        ORDER BY id DESC
        LIMIT ?
    """, (
        limit,
    )).fetchall()

    connection.close()

    data = []

    for row in reversed(rows):

        data.append({

            "id":
                row["id"],

            "timestamp":
                row["timestamp"],

            "currentDemand":
                row["current_demand"],

            "predictedDemand":
                row["predicted_demand"],

            "trend":
                row["trend"],

            "risk":
                row["risk"],

            "optimization":
                row["optimization"],

            "safety":
                row["safety"],

            "action":
                row["action"],

            "relay":
                bool(
                    row["relay"]
                ),

        })

    return {

        "count":
            len(data),

        "data":
            data,

    }


# ============================================================
# ANALYTICS — SUMMARY
# ============================================================

@app.get("/api/analytics/summary")
def analytics_summary(
    hours: int = 24,
):

    hours = min(720, max(1, hours))
    rows = get_rows_for_hours(hours)

    if not rows:

        return {

            "period_hours":
                hours,

            "samples":
                0,

            "average_power_w":
                0,

            "peak_power_w":
                0,

            "average_demand":
                0,

            "peak_demand":
                0,

            "estimated_energy_kwh":
                0,
            "observed_seconds": 0,

            "high_demand_samples":
                0,

            "medium_demand_samples":
                0,

            "low_demand_samples":
                0,

        }

    powers = [

        float(row["power"])

        for row in rows

    ]

    demands = [

        float(row["demand"])

        for row in rows

    ]

    average_power = (
        sum(powers)
        / len(powers)
    )

    peak_power = max(powers)

    average_demand = (
        sum(demands)
        / len(demands)
    )

    peak_demand = max(demands)

    # Integrate actual observed intervals; skip long data gaps.

    estimated_energy_kwh, observed_seconds = integrate_energy(rows)

    high_count = sum(
        1
        for d in demands
        if d >= 75
    )

    medium_count = sum(
        1
        for d in demands
        if 50 <= d < 75
    )

    low_count = sum(
        1
        for d in demands
        if d < 50
    )

    return {

        "period_hours":
            hours,

        "samples":
            len(rows),

        "average_power_w":
            round(
                average_power,
                4,
            ),

        "peak_power_w":
            round(
                peak_power,
                4,
            ),

        "average_demand":
            round(
                average_demand,
                2,
            ),

        "peak_demand":
            round(
                peak_demand,
                2,
            ),

        "observed_seconds": observed_seconds,
        "estimated_energy_kwh":
            round(
                estimated_energy_kwh,
                8,
            ),

        "high_demand_samples":
            high_count,

        "medium_demand_samples":
            medium_count,

        "low_demand_samples":
            low_count,

    }


# ============================================================
# ANALYTICS — ENERGY
# ============================================================

@app.get("/api/analytics/energy")
def energy_analytics(
    hours: int = 24,
):

    hours = min(720, max(1, hours))
    rows = get_rows_for_hours(hours)

    if not rows:

        return {

            "period_hours":
                hours,

            "samples":
                0,

            "estimated_energy_kwh":
                0,
            "observed_seconds": 0,

            "average_power_w":
                0,

            "peak_power_w":
                0,

            "average_demand":
                0,

            "peak_demand":
                0,

        }

    powers = [

        float(row["power"])

        for row in rows

    ]

    demands = [

        float(row["demand"])

        for row in rows

    ]

    average_power = (
        sum(powers)
        / len(powers)
    )

    peak_power = max(powers)

    average_demand = (
        sum(demands)
        / len(demands)
    )

    peak_demand = max(demands)

    estimated_energy_kwh, observed_seconds = integrate_energy(rows)

    return {

        "period_hours":
            hours,

        "samples":
            len(rows),

        "observed_seconds": observed_seconds,
        "estimated_energy_kwh":
            round(
                estimated_energy_kwh,
                8,
            ),

        "average_power_w":
            round(
                average_power,
                4,
            ),

        "peak_power_w":
            round(
                peak_power,
                4,
            ),

        "average_demand":
            round(
                average_demand,
                2,
            ),

        "peak_demand":
            round(
                peak_demand,
                2,
            ),

    }


# ============================================================
# ANALYTICS — PEAKS
# ============================================================

@app.get("/api/analytics/peaks")
def peak_analytics(
    hours: int = 24,
):

    hours = min(720, max(1, hours))
    rows = get_rows_for_hours(hours)

    if not rows:

        return {

            "period_hours":
                hours,

            "samples":
                0,

            "peak_power":
                None,

            "peak_demand":
                None,

        }

    peak_power_row = max(

        rows,

        key=lambda row:
            float(row["power"])

    )

    peak_demand_row = max(

        rows,

        key=lambda row:
            float(row["demand"])

    )

    return {

        "period_hours":
            hours,

        "samples":
            len(rows),

        "peak_power": {

            "value_w":
                float(
                    peak_power_row["power"]
                ),

            "timestamp":
                peak_power_row["timestamp"],

            "demand":
                int(
                    peak_power_row["demand"]
                ),

            "relayState":
                bool(
                    peak_power_row[
                        "relay_state"
                    ]
                ),

        },

        "peak_demand": {

            "value":
                int(
                    peak_demand_row["demand"]
                ),

            "timestamp":
                peak_demand_row["timestamp"],

            "power_w":
                float(
                    peak_demand_row["power"]
                ),

            "status":
                peak_demand_row[
                    "demand_status"
                ],

        },

    }


# ============================================================
# DATABASE INFORMATION
# ============================================================

@app.get("/api/database/info")
def database_info():

    connection = get_db()

    telemetry_count = connection.execute(
        "SELECT COUNT(*) AS count FROM telemetry_history"
    ).fetchone()["count"]

    autonomous_count = connection.execute(
        "SELECT COUNT(*) AS count FROM autonomous_decisions"
    ).fetchone()["count"]

    connection.close()

    return {

        "database":
            "SQLite",

        "status":
            "ONLINE",

        "telemetry_records":
            telemetry_count,

        "autonomous_decisions":
            autonomous_count,

        "file":
            "flexora.db",

    }

# ============================================================
# PLANNING SANDBOX (pure simulation; no physical write routes)
# ============================================================

@app.get("/api/planner/scenario")
def planner_scenario():
    return default_scenario().model_dump()

@app.post("/api/planner/optimize")
def optimize_scenario(scenario: Scenario):
    return solve(scenario)
