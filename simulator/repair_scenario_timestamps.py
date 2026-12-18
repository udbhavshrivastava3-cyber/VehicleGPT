import sqlite3
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DB_PATH = ROOT / "data" / "vehiclegpt.db"

SCENARIO_IDS = [
    "test_adas_disengagement_20261027T065750Z",
    "test_battery_overheat_20261027T065750Z",
    "test_fuel_efficiency_drop_20261027T065750Z",
]

TARGET_SOURCE = "synthetic_scenario"


def parse_timestamp(value):
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def format_timestamp(value):
    return (
        value.astimezone(timezone.utc)
        .isoformat(timespec="seconds")
        .replace("+00:00", "Z")
    )


def main():
    if not DB_PATH.exists():
        raise SystemExit(f"Database not found: {DB_PATH}")

    conn = sqlite3.connect(str(DB_PATH), timeout=20)

    try:
        conn.execute("PRAGMA busy_timeout = 20000")

        # Verify the target records before changing anything.
        for scenario_id in SCENARIO_IDS:
            signals = conn.execute(
                """
                SELECT COUNT(*), MIN(timestamp), MAX(timestamp)
                FROM vehicle_signals
                WHERE scenario_id = ? AND source = ?
                """,
                (scenario_id, TARGET_SOURCE),
            ).fetchone()

            events = conn.execute(
                """
                SELECT COUNT(*)
                FROM vehicle_events
                WHERE scenario_id = ? AND source = ?
                """,
                (scenario_id, TARGET_SOURCE),
            ).fetchone()[0]

            if signals[0] == 0 or events == 0:
                raise SystemExit(
                    f"Pre-check failed for {scenario_id}: "
                    f"signals={signals[0]}, events={events}. "
                    "No changes made."
                )

            print(
                f"{scenario_id}: signals={signals[0]}, "
                f"events={events}, range={signals[1]} to {signals[2]}"
            )

        # Each scenario gets its own shift. Its internal timing remains intact.
        now = datetime.now(timezone.utc).replace(microsecond=0)
        shifts = {}

        for scenario_id in SCENARIO_IDS:
            first_timestamp = conn.execute(
                """
                SELECT MIN(timestamp)
                FROM vehicle_signals
                WHERE scenario_id = ? AND source = ?
                """,
                (scenario_id, TARGET_SOURCE),
            ).fetchone()[0]

            old_start = parse_timestamp(first_timestamp)
            new_start = now - timedelta(hours=12)
            shifts[scenario_id] = new_start - old_start

        # Update only the named scenarios, inside one transaction.
        with conn:
            for scenario_id, shift in shifts.items():
                signal_rows = conn.execute(
                    """
                    SELECT rowid, timestamp
                    FROM vehicle_signals
                    WHERE scenario_id = ? AND source = ?
                    """,
                    (scenario_id, TARGET_SOURCE),
                ).fetchall()

                event_rows = conn.execute(
                    """
                    SELECT rowid, timestamp
                    FROM vehicle_events
                    WHERE scenario_id = ? AND source = ?
                    """,
                    (scenario_id, TARGET_SOURCE),
                ).fetchall()

                for rowid, timestamp in signal_rows:
                    new_timestamp = format_timestamp(
                        parse_timestamp(timestamp) + shift
                    )
                    conn.execute(
                        "UPDATE vehicle_signals SET timestamp = ? WHERE rowid = ?",
                        (new_timestamp, rowid),
                    )

                for rowid, timestamp in event_rows:
                    new_timestamp = format_timestamp(
                        parse_timestamp(timestamp) + shift
                    )
                    conn.execute(
                        "UPDATE vehicle_events SET timestamp = ? WHERE rowid = ?",
                        (new_timestamp, rowid),
                    )

        print("\nTimestamp repair completed.")
        print("Updated only the three listed synthetic scenarios.")
        print("No records were inserted or deleted.")

        for scenario_id in SCENARIO_IDS:
            print("\n", scenario_id)
            print(
                "Signals:",
                conn.execute(
                    """
                    SELECT COUNT(*), MIN(timestamp), MAX(timestamp)
                    FROM vehicle_signals
                    WHERE scenario_id = ? AND source = ?
                    """,
                    (scenario_id, TARGET_SOURCE),
                ).fetchone(),
            )
            print(
                "Events:",
                conn.execute(
                    """
                    SELECT COUNT(*), MIN(timestamp), MAX(timestamp)
                    FROM vehicle_events
                    WHERE scenario_id = ? AND source = ?
                    """,
                    (scenario_id, TARGET_SOURCE),
                ).fetchone(),
            )

    finally:
        conn.close()


if __name__ == "__main__":
    main()