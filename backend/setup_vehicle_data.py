
import argparse
import sqlite3
from datetime import datetime, timedelta, timezone
from pathlib import Path

from event_store import DB_PATH, initialize_schema


DEMO_SCENARIO = "vehiclegpt_case_study_demo_v1"


def initialize():
    initialize_schema()
    print("Vehicle event and signal tables initialized.")


def seed_demo():
    initialize_schema()

    with sqlite3.connect(str(DB_PATH), timeout=10) as conn:
        row = conn.execute(
            "SELECT vehicle_id FROM telemetry LIMIT 1"
        ).fetchone()

        if row is None:
            raise RuntimeError(
                "The telemetry table is empty. Cannot select a demo vehicle."
            )

        vehicle_id = row[0]

        # Only replace data created by this demonstration script.
        conn.execute(
            "DELETE FROM vehicle_events WHERE scenario_id = ?",
            (DEMO_SCENARIO,),
        )
        conn.execute(
            "DELETE FROM vehicle_signals WHERE scenario_id = ?",
            (DEMO_SCENARIO,),
        )

        now = datetime.now(timezone.utc).replace(microsecond=0)
        start = now - timedelta(days=21)

        # Generate hourly measurements across 21 days.
        for hour in range(21 * 24 + 1):
            timestamp = (
                start + timedelta(hours=hour)
            ).isoformat().replace("+00:00", "Z")

            # Clearly labelled synthetic demonstration measurements.
            soc = max(15.0, 95.0 - hour * 0.10)
            temperature = 30.0 + (hour % 24) * 0.35
            efficiency = 6.0 - (0.5 if hour >= 360 else 0.0)

            conn.execute(
                """
                INSERT INTO vehicle_signals (
                    timestamp, vehicle_id, signal, value, unit,
                    source, quality, scenario_id
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    timestamp, vehicle_id, "state_of_charge",
                    soc, "%", "synthetic_demo", "valid", DEMO_SCENARIO,
                ),
            )

            conn.execute(
                """
                INSERT INTO vehicle_signals (
                    timestamp, vehicle_id, signal, value, unit,
                    source, quality, scenario_id
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    timestamp, vehicle_id, "battery_temperature",
                    temperature, "degC", "synthetic_demo",
                    "valid", DEMO_SCENARIO,
                ),
            )

            conn.execute(
                """
                INSERT INTO vehicle_signals (
                    timestamp, vehicle_id, signal, value, unit,
                    source, quality, scenario_id
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    timestamp, vehicle_id, "fuel_efficiency",
                    efficiency, "km/L", "synthetic_demo",
                    "valid", DEMO_SCENARIO,
                ),
            )

        warning_time = now - timedelta(hours=2)
        warning_timestamp = warning_time.isoformat().replace("+00:00", "Z")

        conn.execute(
            """
            INSERT INTO vehicle_events (
                timestamp, vehicle_id, event_type, severity,
                source, details_json, scenario_id
            ) VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                warning_timestamp,
                vehicle_id,
                "battery_temperature_warning",
                "warning",
                "synthetic_demo",
                '{"temperature_c": 65.0, "synthetic": true}',
                DEMO_SCENARIO,
            ),
        )

        conn.execute(
            """
            INSERT INTO vehicle_events (
                timestamp, vehicle_id, event_type, severity,
                source, details_json, scenario_id
            ) VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                (warning_time - timedelta(minutes=5))
                .isoformat().replace("+00:00", "Z"),
                vehicle_id,
                "adas_disengagement",
                "info",
                "synthetic_demo",
                '{"reason": "demonstration event", "synthetic": true}',
                DEMO_SCENARIO,
            ),
        )

    print(f"Demo data created for vehicle {vehicle_id!r}.")
    print("History: approximately 21 days.")
    print("Source: synthetic_demo (not real vehicle measurements).")


def check():
    with sqlite3.connect(str(DB_PATH), timeout=10) as conn:
        tables = {
            row[0]
            for row in conn.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table'"
            )
        }

        required = {"telemetry", "vehicle_events", "vehicle_signals"}
        missing = required - tables

        if missing:
            raise RuntimeError(
                f"Missing tables: {', '.join(sorted(missing))}. "
                "Run --init first."
            )

        telemetry_count = conn.execute(
            "SELECT COUNT(*) FROM telemetry"
        ).fetchone()[0]

        event_count = conn.execute(
            "SELECT COUNT(*) FROM vehicle_events"
        ).fetchone()[0]

        signal_count = conn.execute(
            "SELECT COUNT(*) FROM vehicle_signals"
        ).fetchone()[0]

        demo_range = conn.execute(
            """
            SELECT MIN(timestamp), MAX(timestamp), COUNT(*)
            FROM vehicle_signals
            WHERE scenario_id = ?
            """,
            (DEMO_SCENARIO,),
        ).fetchone()

        print(f"Database: {DB_PATH}")
        print(f"Telemetry records: {telemetry_count}")
        print(f"Vehicle events: {event_count}")
        print(f"Vehicle signals: {signal_count}")
        print(f"Demo signals: {demo_range[2]}")
        print(f"Demo start: {demo_range[0]}")
        print(f"Demo end: {demo_range[1]}")

        if demo_range[2] == 0:
            print("Demo data not found. Run --seed-demo to create it.")
        else:
            print("Demo measurements are synthetic, not real vehicle data.")


def main():
    parser = argparse.ArgumentParser()
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--init", action="store_true")
    group.add_argument("--seed-demo", action="store_true")
    group.add_argument("--check", action="store_true")
    args = parser.parse_args()

    if args.init:
        initialize()
    elif args.seed_demo:
        seed_demo()
    elif args.check:
        check()


if __name__ == "__main__":
    main()
