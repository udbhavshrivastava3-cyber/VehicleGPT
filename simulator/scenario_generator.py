
import argparse
import json
import sqlite3
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DB_PATH = ROOT / "data" / "vehiclegpt.db"
SOURCE = "synthetic_scenario"


def utc_timestamp(value):
    return value.astimezone(timezone.utc).isoformat(
        timespec="seconds"
    ).replace("+00:00", "Z")


def insert_signal(conn, timestamp, vehicle_id, signal, value, unit,
                  scenario_id, quality="valid"):
    conn.execute(
        """
        INSERT INTO vehicle_signals
        (timestamp, vehicle_id, signal, value, unit,
         source, quality, scenario_id)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            timestamp, vehicle_id, signal, float(value), unit,
            SOURCE, quality, scenario_id
        ),
    )


def insert_event(conn, timestamp, vehicle_id, event_type,
                 severity, scenario_id, details):
    conn.execute(
        """
        INSERT INTO vehicle_events
        (timestamp, vehicle_id, event_type, severity,
         source, details_json, scenario_id)
        VALUES (?, ?, ?, ?, ?, ?, ?)
        """,
        (
            timestamp, vehicle_id, event_type, severity,
            SOURCE, json.dumps(details), scenario_id
        ),
    )


def generate_battery_overheat(conn, vehicle_id, start, scenario_id):
    # Temperature rises from 35 C to 62.5 C.
    for i in range(12):
        timestamp = utc_timestamp(start + timedelta(minutes=5 * i))
        temperature = 35.0 + 2.5 * i
        soc = 78.0 - 0.2 * i

        insert_signal(
            conn, timestamp, vehicle_id, "battery_temperature",
            temperature, "degC", scenario_id
        )
        insert_signal(
            conn, timestamp, vehicle_id, "state_of_charge",
            soc, "%", scenario_id
        )

        if temperature >= 60.0 and i == 10:
            insert_event(
                conn, timestamp, vehicle_id,
                "battery_temperature_warning", "warning",
                scenario_id,
                {
                    "temperature_c": temperature,
                    "threshold_c": 60.0,
                    "synthetic": True
                }
            )

    print(f"Created battery-overheat scenario: {scenario_id}")


def generate_fuel_drop(conn, vehicle_id, start, scenario_id):
    # First 6 hours: 6.5 km/L. Then efficiency declines.
    for hour in range(12):
        timestamp = utc_timestamp(start + timedelta(hours=hour))
        efficiency = 6.5 if hour < 6 else 6.5 - (hour - 5) * 0.4

        insert_signal(
            conn, timestamp, vehicle_id, "fuel_efficiency",
            efficiency, "km/L", scenario_id
        )

    event_time = utc_timestamp(start + timedelta(hours=11))
    insert_event(
        conn, event_time, vehicle_id, "fuel_efficiency_drop",
        "warning", scenario_id,
        {
            "initial_efficiency_km_l": 6.5,
            "final_efficiency_km_l": 4.1,
            "synthetic": True
        }
    )
    print(f"Created fuel-efficiency scenario: {scenario_id}")


def generate_adas_disengagement(conn, vehicle_id, start, scenario_id):
    # Record vehicle context before and after disengagement.
    for minute in range(0, 31, 5):
        timestamp = utc_timestamp(start + timedelta(minutes=minute))
        speed = 60.0 if minute < 20 else 35.0

        insert_signal(
            conn, timestamp, vehicle_id, "vehicle_speed",
            speed, "km/h", scenario_id
        )
        insert_signal(
            conn, timestamp, vehicle_id, "battery_temperature",
            38.0, "degC", scenario_id
        )

    event_time = utc_timestamp(start + timedelta(minutes=20))
    insert_event(
        conn, event_time, vehicle_id, "adas_disengagement",
        "warning", scenario_id,
        {
            "reason": "simulated driver takeover",
            "speed_kmh": 35.0,
            "synthetic": True
        }
    )
    print(f"Created ADAS scenario: {scenario_id}")


GENERATORS = {
    "battery_overheat": generate_battery_overheat,
    "fuel_efficiency_drop": generate_fuel_drop,
    "adas_disengagement": generate_adas_disengagement,
}


def main():
    parser = argparse.ArgumentParser(
        description="Generate labelled VehicleGPT driving test scenarios."
    )
    parser.add_argument(
        "--scenario",
        choices=["all", *GENERATORS.keys()],
        default="all",
        help="Scenario to generate; defaults to all three."
    )
    parser.add_argument(
        "--vehicle-id",
        help="Existing vehicle ID. Defaults to the first telemetry vehicle."
    )
    args = parser.parse_args()

    if not DB_PATH.exists():
        raise SystemExit(f"Database not found: {DB_PATH}")

    with sqlite3.connect(str(DB_PATH), timeout=20) as conn:
        conn.execute("PRAGMA busy_timeout = 20000")

        tables = {
            row[0] for row in conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table'"
            )
        }
        required = {"telemetry", "vehicle_events", "vehicle_signals"}
        if not required.issubset(tables):
            raise SystemExit(
                f"Missing required tables: {sorted(required - tables)}"
            )

        if args.vehicle_id is None:
            row = conn.execute(
                "SELECT vehicle_id FROM telemetry LIMIT 1"
            ).fetchone()
            if row is None:
                raise SystemExit("No vehicles found in telemetry.")
            vehicle_id = str(row[0])
        else:
            vehicle_id = args.vehicle_id
            row = conn.execute(
                "SELECT 1 FROM telemetry WHERE vehicle_id = ? LIMIT 1",
                (vehicle_id,)
            ).fetchone()
            if row is None:
                raise SystemExit(
                    f"Vehicle {vehicle_id!r} was not found in telemetry."
                )

        now = datetime.now(timezone.utc).replace(microsecond=0)
        selected = list(GENERATORS) if args.scenario == "all" else [
            args.scenario
        ]

        # Stop if any selected scenario type already exists.
        existing = []
        for name in selected:
            prefix = f"test_{name}_%"
            row = conn.execute(
                """
                SELECT scenario_id
                FROM vehicle_events
                WHERE scenario_id LIKE ?
                UNION
                SELECT scenario_id
                FROM vehicle_signals
                WHERE scenario_id LIKE ?
                LIMIT 1
                """,
                (prefix, prefix),
            ).fetchone()

            if row:
                existing.append(f"{name}: {row[0]}")

        if existing:
            raise SystemExit(
                "Generation stopped to avoid duplicate records. "
                "Existing scenario(s): " + "; ".join(existing)
            )

        # The longest scenario lasts 11 hours; start 12 hours ago.
        scenario_start = now - timedelta(hours=12)

        with conn:
            for offset, name in enumerate(selected):
                start = scenario_start + timedelta(seconds=offset)
                scenario_id = (
                    f"test_{name}_{now.strftime('%Y%m%dT%H%M%SZ')}"
                )
                GENERATORS[name](
                    conn, vehicle_id, start, scenario_id
                )
    print(f"Vehicle ID: {vehicle_id}")
    print("Source: synthetic_scenario (not real vehicle data).")
    print(f"Database: {DB_PATH}")


if __name__ == "__main__":
    main()
