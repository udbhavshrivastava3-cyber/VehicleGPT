import re
import sqlite3
from pathlib import Path

DB_FILE = (
    Path(__file__).resolve().parent.parent
    / "data"
    / "vehiclegpt.db"
)

# Structured-answer metadata (used by the assistant service layer).
SOURCE = "sqlite_telemetry"
ANSWER_MODE = "rule_based"
UNSUPPORTED_ANSWER_PREFIX = "I cannot answer that question yet"


def answer_question(question):
    r"""Deterministic rule-based query engine over the telemetry SQLite data.

    Answers only questions supported by recorded telemetry statistics.
    Unsupported questions get a helpful fallback instead of invented data.
    """
    question = " ".join(question.lower().strip().split())

    with sqlite3.connect(DB_FILE) as con:

        if "how many vehicles" in question or "number of vehicles" in question:
            result = con.execute("""
                SELECT COUNT(DISTINCT vehicle_id)
                FROM telemetry
            """).fetchone()[0]

            return f"Vehicles observed: {result}"

        # "Which vehicle recorded the highest speed?" must be matched before
        # the plain maximum-speed branch below.
        if (
            ("which vehicle" in question or "fastest vehicle" in question)
            and ("highest" in question or "fastest" in question or "max" in question)
        ):
            row = con.execute("""
                SELECT vehicle_id, ROUND(MAX(speed_kmh), 2)
                FROM telemetry
                GROUP BY vehicle_id
                ORDER BY MAX(speed_kmh) DESC
                LIMIT 1
            """).fetchone()

            if row is None or row[0] is None:
                return "No telemetry records are available yet."

            return (
                f"Fastest observed vehicle: {row[0]}, "
                f"recorded speed: {row[1]} km/h."
            )

        vehicle_match = re.search(r"vehicle\s+(\w+)", question)

        # Per-vehicle speed questions must be resolved before the generic
        # fleet-level "average speed" / "maximum speed" branches.
        if vehicle_match and "speed" in question:
            vehicle_id = vehicle_match.group(1)

            result = con.execute("""
                SELECT
                    COUNT(*),
                    ROUND(AVG(speed_kmh), 2),
                    ROUND(MAX(speed_kmh), 2)
                FROM telemetry
                WHERE vehicle_id = ?
            """, (vehicle_id,)).fetchone()

            count, avg_speed, max_speed = result

            if count == 0:
                return f"No telemetry found for vehicle {vehicle_id}."

            if "average" in question:
                return (
                    f"Vehicle {vehicle_id}: average recorded speed "
                    f"{avg_speed} km/h over {count} records."
                )

            if (
                "maximum" in question
                or "max" in question
                or "highest" in question
                or "top" in question
            ):
                return (
                    f"Vehicle {vehicle_id}: maximum recorded speed "
                    f"{max_speed} km/h over {count} records."
                )

            return (
                f"Vehicle {vehicle_id}: {count} records, "
                f"average recorded speed {avg_speed} km/h, "
                f"maximum recorded speed {max_speed} km/h."
            )

        if vehicle_match and "speed" not in question and (
            "tell" in question
            or "about" in question
            or "information" in question
        ):
            vehicle_id = vehicle_match.group(1)

            row = con.execute("""
                SELECT
                    COUNT(*),
                    ROUND(AVG(speed_kmh), 2),
                    ROUND(MAX(speed_kmh), 2),
                    MIN(time_seconds),
                    MAX(time_seconds),
                    COUNT(DISTINCT road_id),
                    COUNT(DISTINCT lane_id)
                FROM telemetry
                WHERE vehicle_id = ?
            """, (vehicle_id,)).fetchone()

            count, avg_speed, max_speed, first_time, last_time, roads, lanes = row

            if count == 0:
                return f"No telemetry found for vehicle {vehicle_id}."

            return (
                f"Vehicle {vehicle_id}: {count} telemetry records, "
                f"average recorded speed {avg_speed} km/h, "
                f"maximum recorded speed {max_speed} km/h, "
                f"observed between {first_time:.0f} s and {last_time:.0f} s "
                f"on {roads} road(s) across {lanes} lane(s). "
                "Note: these are simulated SUMO telemetry statistics, "
                "not real-world CAN bus or ECU diagnostics."
            )

        if "average speed" in question:
            result = con.execute("""
                SELECT ROUND(AVG(speed_kmh), 2)
                FROM telemetry
            """).fetchone()[0]

            if result is None:
                return "No telemetry records are available yet."

            return f"Average recorded speed: {result} km/h"

        if (
            "maximum speed" in question
            or "highest speed" in question
            or "top speed" in question
        ):
            result = con.execute("""
                SELECT ROUND(MAX(speed_kmh), 2)
                FROM telemetry
            """).fetchone()[0]

            if result is None:
                return "No telemetry records are available yet."

            return f"Maximum recorded speed: {result} km/h"

        if (
            "total records" in question
            or "number of records" in question
            or ("how many" in question and "record" in question)
        ):
            if vehicle_match:
                vehicle_id = vehicle_match.group(1)
                result = con.execute("""
                    SELECT COUNT(*)
                    FROM telemetry
                    WHERE vehicle_id = ?
                """, (vehicle_id,)).fetchone()[0]

                return f"Vehicle {vehicle_id}: {result} telemetry records."

            result = con.execute("""
                SELECT COUNT(*) FROM telemetry
            """).fetchone()[0]

            return f"Total telemetry records: {result}"

    return (
        f"{UNSUPPORTED_ANSWER_PREFIX} "
        "Try asking about vehicle count, average speed, "
        "maximum speed, total records, the fastest vehicle, "
        "or a specific vehicle's speed."
    )


if __name__ == "__main__":
    print("VehicleGPT — Telemetry Query Engine")
    print("Ask a question, or type 'exit' to quit.")

    while True:
        question = input("\nYou: ").strip()

        if question.lower() in {"exit", "quit"}:
            break

        try:
            print("VehicleGPT:", answer_question(question))
        except sqlite3.Error as error:
            print("Database error:", error)
