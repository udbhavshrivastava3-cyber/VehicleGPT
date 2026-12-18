"""Assistant service: question interpretation, plan execution, answer building.

Pipeline (all in-process, offline by default):
  1. Resolve conversation context (bounded, per conversation id).
  2. Interpret the question into a *validated structured query plan*
     — optionally via a configured model provider (model_provider.py);
     otherwise the deterministic planner (planner.py).
  3. Execute the plan with application-controlled parameterized SQL
     (plan_executor.py) on a read-only connection.
  4. Build the answer strictly from retrieved rows (numbers only from SQL).
  5. Optionally let the configured model rephrase — guarded so every number
     in the rephrased text must exist in the grounded answer.

``mode`` is reported truthfully: ``"rule_based"`` when the deterministic
pipeline produced the answer, ``"llm_grounded"`` only when a configured model
provider actually contributed AND the answer remains grounded in queried rows.
"""

import json
import sqlite3
import historical_query_service
from datetime import datetime, timezone

import telemetry_service
import planner
import plan_executor
from plan_executor import UnsupportedIntentError
from telemetry_service import read_connection
from query_telemetry import (
    ANSWER_MODE,
    SOURCE,
    UNSUPPORTED_ANSWER_PREFIX,
    answer_question as legacy_answer,
)

DB_FILE = telemetry_service.DB_FILE
HISTORY_DEFAULT_LIMIT = 50
HISTORY_MAX_LIMIT = 200
MAX_CONTEXT_VEHICLES = 10

LLM_MODE = "llm_grounded"


# --------------------------------------------------------------------------
# schema: chat_history gets an optional conversation_id; a separate bounded
# conversation_state table tracks the context needed for follow-up questions.
# --------------------------------------------------------------------------

def _ensure_history_table(connection) -> None:
    connection.execute(
        """
        CREATE TABLE IF NOT EXISTS chat_history (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            created_at TEXT NOT NULL,
            question TEXT NOT NULL,
            answer TEXT NOT NULL,
            mode TEXT NOT NULL,
            success INTEGER NOT NULL
        )
        """
    )
    columns = {
        row[1] for row in connection.execute("PRAGMA table_info(chat_history)")
    }
    if "conversation_id" not in columns:
        connection.execute(
            "ALTER TABLE chat_history "
            "ADD COLUMN conversation_id TEXT NOT NULL DEFAULT ''"
        )


def _ensure_conversation_state(connection) -> None:
    connection.execute(
        """
        CREATE TABLE IF NOT EXISTS conversation_state (
            conversation_id TEXT PRIMARY KEY,
            last_vehicle_ids TEXT NOT NULL DEFAULT '[]',
            last_intent TEXT,
            last_metric TEXT,
            updated_at TEXT NOT NULL
        )
        """
    )


def _get_context(conversation_id: str | None) -> dict:
    if not conversation_id:
        return {}
    try:
        with read_connection() as connection:
            _ensure_conversation_state(connection)
            row = connection.execute(
                "SELECT last_vehicle_ids, last_intent, last_metric "
                "FROM conversation_state WHERE conversation_id = ?",
                (conversation_id,),
            ).fetchone()
    except sqlite3.Error:
        return {}
    if row is None:
        return {}
    try:
        vehicles = json.loads(row["last_vehicle_ids"] or "[]")
    except ValueError:
        vehicles = []
    return {
        "last_vehicle_ids": vehicles,
        "last_intent": row["last_intent"],
        "last_metric": row["last_metric"],
    }


def _context_vehicles(plan: dict, evidence: dict) -> list[str]:
    """Vehicle ids worth remembering for follow-ups: the ids the plan asked
    about, or — for intents whose ids only appear in the results (fastest/
    slowest vehicle) — the ids actually found from the executed rows."""
    intent = plan.get("intent")
    if intent in {
        "vehicle_speed", "vehicle_summary", "vehicle_record_count",
        "vehicle_speed_at_time", "compare_vehicle_speeds",
    }:
        return [
            str(v) for v in (plan.get("vehicle_ids") or [])
        ][:MAX_CONTEXT_VEHICLES]
    if intent in {"fastest_vehicle", "slowest_vehicle"}:
        rows = evidence.get("rows") or []
        if rows and rows[0].get("vehicle_id") is not None:
            return [str(rows[0]["vehicle_id"])]
    return []


def _save_context(conversation_id: str | None, plan: dict | None,
                  evidence: dict | None = None) -> None:
    """Persist bounded context for follow-up questions. Best-effort."""
    if not conversation_id or not plan or plan.get("intent", "").startswith("error"):
        return
    vehicle_ids = _context_vehicles(plan, evidence or {})
    try:
        with telemetry_service.write_connection() as connection:
            _ensure_conversation_state(connection)
            connection.execute(
                """
                INSERT INTO conversation_state (
                    conversation_id, last_vehicle_ids, last_intent,
                    last_metric, updated_at
                ) VALUES (?, ?, ?, ?, ?)
                ON CONFLICT(conversation_id) DO UPDATE SET
                    last_vehicle_ids = excluded.last_vehicle_ids,
                    last_intent = excluded.last_intent,
                    last_metric = excluded.last_metric,
                    updated_at = excluded.updated_at
                """,
                (
                    conversation_id,
                    json.dumps(vehicle_ids),
                    plan.get("intent"),
                    plan.get("metric"),
                    datetime.now(timezone.utc).isoformat(timespec="seconds"),
                ),
            )
            connection.commit()
    except sqlite3.Error:
        pass  # context is optional; the answer is already produced


# --------------------------------------------------------------------------
# answer building — strictly grounded in evidence returned by plan_executor
# --------------------------------------------------------------------------

def _kmh(value) -> str:
    return f"{value:g} km/h"


def _answer_from_rows(question: str, plan: dict, evidence: dict) -> str:
    intent = plan["intent"]
    primary = evidence.get("primary", {})
    rows = evidence.get("rows", [])
    known = planner.known_vehicle_ids()

    # Per-vehicle intents: report missing vehicles honestly.
    missing = []
    if plan.get("vehicle_ids") and intent not in {
        "vehicles_speed_threshold",
    }:
        missing = [
            v for v in plan["vehicle_ids"]
            if v not in known
            and all(row.get("vehicle_id") != v for row in rows)
        ]

    if intent == "count_vehicles":
        return f"Vehicles observed: {primary['vehicle_count']}"

    if intent == "avg_speed_all":
        if primary.get("average_speed_kmh") is None:
            return "No telemetry records are available yet."
        if primary.get("scope") == "vehicles":
            text = (
                f"Per-vehicle average speed {primary['average_speed_kmh']} km/h "
                f"— the mean of each vehicle's own recorded average "
                f"({primary.get('vehicle_count', 0)} vehicles)."
            )
            if primary.get("row_average_speed_kmh") is not None:
                text += (
                    " For comparison, the average across every recorded "
                    f"telemetry row is {primary['row_average_speed_kmh']} km/h."
                )
            return text
        return f"Average recorded speed: {primary['average_speed_kmh']} km/h"

    if intent == "max_speed_all":
        if primary.get("maximum_speed_kmh") is None:
            return "No telemetry records are available yet."
        return f"Maximum recorded speed: {primary['maximum_speed_kmh']} km/h"

    if intent == "min_speed_all":
        if primary.get("minimum_speed_kmh") is None:
            return "No telemetry records are available yet."
        return f"Minimum recorded speed: {primary['minimum_speed_kmh']} km/h"

    if intent == "speed_difference":
        if primary.get("difference_kmh") is None:
            return "No telemetry records are available yet."
        return (
            f"Difference between maximum and average recorded speed: "
            f"{primary['difference_kmh']} km/h "
            f"(maximum {primary['maximum_speed_kmh']} km/h, "
            f"average {primary['average_speed_kmh']} km/h)."
        )

    if intent == "count_records":
        return f"Total telemetry records: {primary['record_count']}"

    if intent in {"fastest_vehicle", "slowest_vehicle"}:
        if not rows:
            return "No telemetry records are available yet."
        key = ("maximum" if intent == "fastest_vehicle" else "minimum") + "_speed_kmh"
        label = "Fastest" if intent == "fastest_vehicle" else "Slowest"
        row = rows[0]
        return (
            f"{label} observed vehicle: {row['vehicle_id']}, "
            f"recorded speed: {row[key]} km/h."
        )

    if intent == "vehicle_summary":
        if not rows:
            not_found = ", ".join(f"vehicle {v}" for v in plan["vehicle_ids"])
            return f"No telemetry found for {not_found}."
        lines = []
        for row in rows:
            lines.append(
                f"Vehicle {row['vehicle_id']}: {row['records']} telemetry records, "
                f"average recorded speed {row['average_speed_kmh']} km/h, "
                f"maximum recorded speed {row['maximum_speed_kmh']} km/h, "
                f"observed between {row['first_time_seconds']:.0f} s and "
                f"{row['last_time_seconds']:.0f} s "
                f"on {row['roads_count']} road(s) across {row['lanes_count']} lane(s)."
            )
        text = "\n".join(lines)
        if missing:
            text += "\nNo telemetry found for " + ", ".join(
                f"vehicle {v}" for v in missing
            ) + "."
        text += (
            " Note: simulated SUMO telemetry statistics — "
            "not real-world CAN bus or ECU diagnostics."
        )
        return text

    if intent == "vehicle_speed":
        if not rows:
            not_found = ", ".join(f"vehicle {v}" for v in plan["vehicle_ids"])
            return f"No telemetry found for {not_found}."
        metric = evidence.get("metric") or plan.get("metric") or "average_speed"
        lines = []
        for row in rows:
            label = {
                "average_speed": "average recorded speed",
                "maximum_speed": "maximum recorded speed",
                "minimum_speed": "minimum recorded speed",
            }[metric]
            metric_key = {
                "average_speed": "average_speed_kmh",
                "maximum_speed": "maximum_speed_kmh",
                "minimum_speed": "minimum_speed_kmh",
            }[metric]
            speed = _kmh(row[metric_key])
            lines.append(
                f"Vehicle {row['vehicle_id']}: {label} {speed} "
                f"over {row['records']} records."
            )
        text = "\n".join(lines)
        if missing:
            text += "\nNo telemetry found for " + ", ".join(
                f"vehicle {v}" for v in missing
            ) + "."
        return text

    
    
    if intent == "vehicle_speed_at_time":
        requested_time = evidence.get(
            "requested_time_seconds",
            evidence.get("time_seconds")
        )
        vehicle_id = evidence.get("vehicle_id")
        if vehicle_id is None:
            vehicle_ids = plan.get("vehicle_ids") or []
            vehicle_id = vehicle_ids[0] if vehicle_ids else None

        if requested_time is None:
            return "The requested observation time is unavailable."

        if not rows or not evidence.get("found", bool(rows)):
            if vehicle_id is not None:
                return (
                    f"No telemetry observation was found for vehicle "
                    f"{vehicle_id} at {requested_time:g} seconds."
                )
            return (
                f"No telemetry observation was found at "
                f"{requested_time:g} seconds."
            )

        row = rows[0]
        speed = row.get("speed_kmh")

        if speed is None:
            return (
                f"No speed value was recorded for vehicle "
                f"{vehicle_id} at {requested_time:g} seconds."
            )

        observed_time = row.get("time_seconds", requested_time)

        return (
            f"Vehicle {vehicle_id} recorded {speed:.2f} km/h "
            f"at {observed_time:g} s."
        )
 

    if intent == "vehicle_record_count":
        if not rows:
            not_found = ", ".join(f"vehicle {v}" for v in plan["vehicle_ids"])
            return f"No telemetry found for {not_found}."
        return "\n".join(
            f"Vehicle {row['vehicle_id']}: {row['records']} telemetry records."
            for row in rows
        )

    if intent == "compare_vehicle_speeds":
        if not rows:
            not_found = ", ".join(f"vehicle {v}" for v in plan["vehicle_ids"])
            return f"No telemetry found for {not_found}."
        lines = [
            (
                f"Vehicle {row['vehicle_id']}: average "
                f"{row['average_speed_kmh']} km/h, maximum "
                f"{row['maximum_speed_kmh']} km/h, {row['records']} records."
            )
            for row in rows
        ]
        text = "\n".join(lines)
        higher = evidence.get("higher_by_average")
        if higher is not None and len(rows) == 2:
            other = rows[1] if rows[0]["vehicle_id"] == higher["vehicle_id"] else rows[0]
            text += (
                f"\nVehicle {higher['vehicle_id']} recorded the higher average "
                f"speed: {higher['average_speed_kmh']} km/h vs "
                f"{other['average_speed_kmh']} km/h "
                f"(+{round(higher['average_speed_kmh'] - other['average_speed_kmh'], 2)} km/h)."
            )
        elif higher is None and len(rows) == 2:
            text += "\nBoth vehicles recorded the same average speed."
        if missing:
            text += "\nNo telemetry found for " + ", ".join(
                f"vehicle {v}" for v in missing
            ) + "."
        return text

    if intent == "vehicles_speed_threshold":
        threshold = primary["threshold_kmh"]
        direction = evidence.get("direction", "above")
        word = "above" if direction == "above" else "below"
        if primary["matched_vehicle_count"] == 0:
            return (
                f"No vehicles recorded speeds {word} {threshold:g} km/h "
                "in the telemetry data."
            )
        header = (
            f"{primary['matched_vehicle_count']} of "
            f"{evidence.get('total_vehicles')} vehicles recorded speeds "
            f"{word} {threshold:g} km/h."
        )
        if evidence.get("return_count"):
            return header
        names = "; ".join(
            f"vehicle {row['vehicle_id']} "
            f"({row['records']} matching record(s), peak {row['peak_speed_kmh']} km/h)"
            for row in rows
        )
        text = f"{header} Examples: {names}."
        if evidence.get("truncated"):
            text += " (list truncated)"
        return text

    
    if intent == "acceleration_overview":
        if primary.get("record_count") in (None, 0):
            return "No telemetry records are available yet."

        # Answer a specific hard-braking question with the exact threshold.
        question_words = question.lower()
        asks_hard_braking = (
            "hard braking" in question_words
            or "hard-braking" in question_words
            or "below -1" in question_words
            or "less than -1" in question_words
        )

        if asks_hard_braking:
            return (
                f"{primary['hard_braking_records']:,} of "
                f"{primary['record_count']:,} telemetry records "
                f"({primary['hard_braking_share_pct']}%) show hard braking, "
                "defined as acceleration below -1 m/s². "
                f"For comparison, {primary['braking_records']:,} records "
                f"({primary['braking_share_pct']}%) show any negative "
                "acceleration. This is simulated SUMO telemetry, not "
                "real ECU, OBD or CAN bus data."
            )

        return (
            f"Recorded acceleration across {primary['record_count']} records: "
            f"range {primary['minimum_acceleration_mps2']} to "
            f"{primary['maximum_acceleration_mps2']} m/s², "
            f"overall mean {primary['overall_acceleration_mps2']} m/s². "
            f"Speed-up events average "
            f"{primary['speeding_up_average_mps2']} m/s², "
            f"braking events average {primary['braking_average_mps2']} m/s², "
            f"and {primary['braking_share_pct']}% of records show braking "
            "(negative acceleration). This is simulated SUMO traffic "
            "telemetry, not real ECU, OBD or CAN bus data."
        )
    if intent == "vehicle_behavior_overview":
        summary = primary.get("summary", {})
        acceleration = primary.get("acceleration", {})
        congestion = primary.get("congestion", {})

        if not summary.get("record_count"):
            return "No telemetry records are available yet."

        lines = [
            "Vehicle behavior overview based on recorded telemetry:",
            (
                f"Dataset: {summary['record_count']:,} records across "
                f"{summary['vehicle_count']} simulated vehicles."
            ),
            (
                f"Speed: average {summary['average_speed_kmh']} km/h, "
                f"range {summary['minimum_speed_kmh']}–"
                f"{summary['maximum_speed_kmh']} km/h."
            ),
            (
                f"Acceleration: {acceleration['minimum_acceleration_mps2']} "
                f"to {acceleration['maximum_acceleration_mps2']} m/s²; "
                f"mean {acceleration['overall_acceleration_mps2']} m/s²."
            ),
            (
                f"Braking: {acceleration['braking_records']:,} records "
                f"({acceleration['braking_share_pct']}%) show negative "
                f"acceleration. {acceleration['hard_braking_records']:,} "
                f"({acceleration['hard_braking_share_pct']}%) meet the "
                f"hard-braking threshold of acceleration below -1 m/s²."
            ),
            (
                f"Low-speed observations: {congestion['slow_records_under_5kmh']:,} "
                f"records ({congestion['slow_share_pct']}%) are below "
                f"5 km/h. This may indicate stops or congestion, but does "
                f"not prove persistent congestion."
            ),
        ]

        if rows:
            lines.append(
                "Vehicles ranked by observed low-speed/moving-speed "
                "transitions:"
            )

            for index, row in enumerate(rows, start=1):
                lines.append(
                    f"{index}. Vehicle {row['vehicle_id']}: "
                    f"{row['transition_count']} transitions; "
                    f"{row['low_speed_share_pct']}% of its records at or "
                    f"below 5 km/h; average speed "
                    f"{row['average_speed_kmh']} km/h."
                )

        lines.append(
            "Interpretation: the combined indicators describe recorded "
            "speed variation, acceleration, braking and stop-start-like "
            "patterns. Low speeds and repeated transitions can be consistent "
            "with stop-start traffic, but do not establish its cause."
        )

        lines.append(
            "Limitations: this is simulated SUMO telemetry, not real CAN, "
            "ECU or OBD data. The results do not independently establish "
            "driver intent, mechanical faults, traffic density, queue lengths "
            "or persistent congestion."
        )

        return "\n".join(lines)

   
    if intent == "data_summary":
        p = primary
        return (
            f"The database holds {p['record_count']:,} telemetry records for "
            f"{p['vehicle_count']} simulated SUMO vehicles, recorded between "
            f"{p['first_time_seconds']:g} s and {p['last_time_seconds']:g} s "
            f"on {p['roads_count']} roads / {p['lanes_count']} lanes "
            f"({p['road_lane_pairs']} road+lane pairs). Recorded speeds range "
            f"{p['minimum_speed_kmh']}–{p['maximum_speed_kmh']} km/h "
            f"(average {p['average_speed_kmh']} km/h); recorded acceleration "
            f"ranges {p['acceleration_min_mps2']} to "
            f"{p['acceleration_max_mps2']} m/s². "
            "All values describe simulated SUMO traffic telemetry — not real "
            "CAN bus, ECU or diagnostic measurements."
        )

    if intent == "congestion_overview":
        p = primary

        facts = (
            f"Observed evidence: average recorded speed was "
            f"{p['average_speed_kmh']} km/h; "
            f"{p['slow_share_pct']}% of records were below 5 km/h; "
            f"{p['braking_share_pct']}% showed hard braking "
            f"(acceleration below -1 m/s²); and records above "
            f"30 km/h averaged {p['average_speed_above_30kmh']} km/h."
        )

        interpretation = (
            "Evidence supporting possible congestion includes the high "
            "share of very-low-speed observations and the presence of "
            "hard-braking events. However, these statistics alone do not "
            "establish persistent congestion. Low speeds may also reflect "
            "stops, junctions, vehicle behavior, or the design of the "
            "simulation. A near-zero overall mean acceleration does not "
            "prove either congestion or free-flow traffic because "
            "acceleration and braking can offset one another."
        )

        limitations = (
            "Limitations: this dataset contains simulated SUMO telemetry, "
            "not real-world traffic measurements. These aggregate figures "
            "do not establish queue lengths, travel-time delays, road "
            "capacity, or the duration and location of congestion. "
            "Stronger conclusions would require time- and location-specific "
            "speed patterns, traffic density or occupancy, and comparisons "
            "against a suitable free-flow baseline."
        )

        return f"{facts} {interpretation} {limitations}"

   
    if intent == "road_traffic_analysis":
        primary = evidence.get("primary", {})
        slowest = evidence.get("slowest_roads", [])
        low_speed = evidence.get("highest_low_speed_share", [])

        if not slowest and not low_speed:
            return (
                "No roads with at least 10 telemetry records were found "
                "for road-level traffic analysis."
            )

        lines = [
            "Road-level traffic analysis based on recorded telemetry.",
            (
                "Method: roads with fewer than "
                f"{primary.get('minimum_records_per_road', 10)} records "
                "are excluded. Low-speed observations are defined as "
                f"speed below {primary.get('low_speed_threshold_kmh', 5)} "
                "km/h."
            ),
        ]

        lines.append("")
        lines.append("Roads with the lowest average speed:")

        if slowest:
            for index, row in enumerate(slowest, start=1):
                lines.append(
                    f"{index}. Road {row['road_id']}: "
                    f"average speed {row['average_speed_kmh']} km/h; "
                    f"{row['low_speed_records']} of {row['records']} "
                    f"records ({row['low_speed_share_pct']}%) below "
                    "5 km/h."
                )
        else:
            lines.append("No qualifying roads found.")

        lines.append("")
        lines.append("Roads with the highest share of low-speed records:")

        if low_speed:
            for index, row in enumerate(low_speed, start=1):
                lines.append(
                    f"{index}. Road {row['road_id']}: "
                    f"{row['low_speed_share_pct']}% of records below "
                    f"5 km/h; average speed "
                    f"{row['average_speed_kmh']} km/h "
                    f"across {row['records']} records."
                )
        else:
            lines.append("No qualifying roads found.")

        lines.append(
            "Interpretation and limitations: low average speeds and a "
            "high share of low-speed observations can be consistent "
            "with slow or stop-start traffic, but they do not prove "
            "congestion or establish its cause. Results describe the "
            "available simulated SUMO telemetry, not real-world traffic "
            "measurements or CAN, ECU or OBD diagnostics."
        )

        return "\n".join(lines)

    
    if intent == "stop_start_analysis":
        ranked = rows[:5]

        if not ranked:
            return (
                "No qualifying vehicles with at least 10 telemetry records "
                "were found for stop-start analysis."
            )

        lines = [
            "Vehicles ranked by observed low-speed/high-speed transitions:"
        ]

        for index, row in enumerate(ranked, start=1):
            lines.append(
                f"{index}. Vehicle {row['vehicle_id']}: "
                f"{row['transition_count']} transitions; "
                f"{row['low_speed_records']} of {row['records']} records "
                f"({row['low_speed_share_pct']}%) at or below 5 km/h; "
                f"{row['hard_braking_records']} hard-braking records "
                f"({row['hard_braking_share_pct']}%); "
                f"average speed {row['average_speed_kmh']} km/h."
            )

        lines.append(
            "Method: a low-speed observation is at or below 5 km/h, "
            "and a moving-speed observation is at or above 10 km/h. "
            "Transitions are counted between consecutive qualifying "
            "observations for the same vehicle; intermediate-speed "
            "observations are excluded. Vehicles with fewer than 10 "
            "records are excluded."
        )

        lines.append(
            "Interpretation and limitations: frequent transitions and "
            "low-speed records can suggest stop-start driving, but do not "
            "prove congestion or establish its cause. This ranking uses "
            "transition count first, followed by the SQL query's tie-break "
            "criteria. The data is simulated SUMO telemetry, not real "
            "CAN, OBD or ECU diagnostic data."
        )

        return "\n".join(lines)

    # Defensive: validated intents always have a builder above.
    return (
        f"{UNSUPPORTED_ANSWER_PREFIX}. "
        "Try asking about vehicle counts, speeds, comparisons, thresholds, "
        "acceleration, traffic congestion or a dataset summary."
    )


# --------------------------------------------------------------------------
# main pipeline
# --------------------------------------------------------------------------

def generate_answer(question: str, conversation_id: str | None = None) -> dict:
    """Produce a structured, grounded answer for one question."""
    context = _get_context(conversation_id)
    # Handle supported historical events and signal-trend questions first.
    historical = historical_query_service.answer_historical_question(
    question,
    context=context,
)

    if historical is not None:
        result = {
            "question": question,
            "answer": historical["answer"],
            "source": SOURCE,
            "mode": ANSWER_MODE,
            "success": True,
            "evidence": {
                "plan": "historical_query",
                "row_count": historical["row_count"],
            },
            "clarification": False,
        }

        record_exchange(
            question=result["question"],
            answer=result["answer"],
            mode=result["mode"],
            success=result["success"],
            conversation_id=conversation_id,
        )
        historical_vehicle_id = historical.get("vehicle_id")
        if historical_vehicle_id is not None:
            _save_context(
                conversation_id,
                {
                    "intent": "vehicle_speed",
                    "vehicle_ids": [str(historical_vehicle_id)],
                    "metric": historical.get("signal"),
                },
                {},
            )

        return result
   
    model_used = False

    # Prefer deterministic interpretation for questions the planner recognizes.
    # This prevents the LLM from changing a clear request into another intent.
    plan = planner.build_plan(question, context)

    # Use the local model only if the deterministic planner cannot interpret
    # the question. Validate the model-generated plan before execution.
    if plan is None and model_provider_configured():
        context_brief = ", ".join(
            f"vehicle {v}" for v in (context.get("last_vehicle_ids") or [])
        ) or "none"
        plan = _safe_model_interpret(question, context_brief)
        model_used = plan is not None

    # Ambiguous follow-up → short clarification question (no invented data).
    if isinstance(plan, dict) and plan.get("intent") == "clarification":
        return _clarification_response(
            question, plan["message"], conversation_id
        )

    if plan is None:
        # Legacy rule engine fallback — preserves every previous behavior.
        try:
            fallback = legacy_answer(question)
        except sqlite3.Error as error:
            raise telemetry_service.TelemetryDataError(
                f"Telemetry database query failed: {error}"
            ) from error
        success = not fallback.startswith(UNSUPPORTED_ANSWER_PREFIX)
        result = {
            "question": question,
            "answer": fallback,
            "source": SOURCE,
            "mode": LLM_MODE if model_used else ANSWER_MODE,
            "success": success,
        }
        record_exchange(
            question=result["question"], answer=result["answer"],
            mode=result["mode"], success=result["success"],
            conversation_id=conversation_id,
        )
        return result

    # Execute the validated plan.
    try:
        evidence = plan_executor.execute(plan)
    except UnsupportedIntentError:
        fallback = legacy_answer(question)
        success = not fallback.startswith(UNSUPPORTED_ANSWER_PREFIX)
        result = {
            "question": question,
            "answer": fallback,
            "source": SOURCE,
            "mode": LLM_MODE if model_used else ANSWER_MODE,
            "success": success,
        }
        record_exchange(
            question=result["question"], answer=result["answer"],
            mode=result["mode"], success=result["success"],
            conversation_id=conversation_id,
        )
        return result

    answer = _answer_from_rows(question, plan, evidence)

    
    # Optional model rephrasing. Preserve deterministic rankings and metrics.
    deterministic_intents = {
        "stop_start_analysis",
        "vehicle_behavior_overview",
        "acceleration_overview",
        "congestion_overview",
    }

    if (
        model_provider_configured()
        and plan.get("intent") not in deterministic_intents
    ):
        rephrased = _safe_model_rephrase(answer, question)
        if rephrased:
            answer = rephrased


    mode = LLM_MODE if model_used else ANSWER_MODE
    result = {
        "question": question,
        "answer": answer,
        "source": SOURCE,
        "mode": mode,
        "success": True,
        "evidence": {
            "plan": planner.explain_plan(plan),
            "row_count": len(evidence.get("rows", [])) or None,
        },
        "clarification": False,
    }

    record_exchange(
        question=result["question"], answer=result["answer"],
        mode=result["mode"], success=result["success"],
        conversation_id=conversation_id,
    )
    _save_context(conversation_id, plan, evidence)
    return result


def _clarification_response(question: str, message: str,
                            conversation_id: str | None) -> dict:
    record_exchange(
        question=question, answer=message, mode=ANSWER_MODE, success=True,
        conversation_id=conversation_id,
    )
    return {
        "question": question,
        "answer": message,
        "source": SOURCE,
        "mode": ANSWER_MODE,
        "success": True,
        "evidence": {"plan": "clarification", "row_count": None},
        "clarification": True,
    }


def _safe_model_interpret(question: str, context_brief: str) -> dict | None:
    try:
        import model_provider
        plan = model_provider.interpret(question, context_brief)
    except Exception:
        return None
    return plan if plan and planner.plan_is_valid(plan) else None


def _safe_model_rephrase(grounded: str, question: str) -> str | None:
    try:
        import model_provider
        return model_provider.rephrase(grounded, question)
    except Exception:
        return None


def model_provider_configured() -> bool:
    try:
        import model_provider
        return model_provider.is_configured()
    except Exception:
        return False


# --------------------------------------------------------------------------
# persistence
# --------------------------------------------------------------------------

def record_exchange(question: str, answer: str, mode: str, success: bool,
                    conversation_id: str | None = None) -> int | None:
    """Persist one question/answer exchange. Best-effort; never fails the ask."""
    try:
        with telemetry_service.write_connection() as connection:
            _ensure_history_table(connection)
            cursor = connection.execute(
                """
                INSERT INTO chat_history (
                    created_at, question, answer, mode, success, conversation_id
                )
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (
                    datetime.now(timezone.utc).isoformat(timespec="seconds"),
                    question,
                    answer,
                    mode,
                    1 if success else 0,
                    conversation_id or "",
                ),
            )
            connection.commit()
            return cursor.lastrowid
    except sqlite3.Error:
        # History persistence is optional; the answer is already produced.
        return None


def get_history(limit: int = HISTORY_DEFAULT_LIMIT,
                conversation_id: str | None = None) -> list[dict]:
    """Return the most recent persisted exchanges, oldest first."""
    limit = max(1, min(limit, HISTORY_MAX_LIMIT))
    try:
        with read_connection() as connection:
            _ensure_history_table(connection)
            if conversation_id:
                rows = connection.execute(
                    """
                    SELECT id, created_at, question, answer, mode, success,
                           conversation_id
                    FROM chat_history
                    WHERE conversation_id = ?
                    ORDER BY id DESC
                    LIMIT ?
                    """,
                    (conversation_id, limit),
                ).fetchall()
            else:
                rows = connection.execute(
                    """
                    SELECT id, created_at, question, answer, mode, success,
                           conversation_id
                    FROM chat_history
                    ORDER BY id DESC
                    LIMIT ?
                    """,
                    (limit,),
                ).fetchall()
    except sqlite3.Error as error:
        raise telemetry_service.TelemetryDataError(
            f"Could not read conversation history: {error}"
        ) from error

    return [
        {
            "id": row["id"],
            "created_at": row["created_at"],
            "question": row["question"],
            "answer": row["answer"],
            "mode": row["mode"],
            "success": bool(row["success"]),
            "conversation_id": row["conversation_id"],
        }
        for row in reversed(rows)
    ]


def clear_history() -> int:
    """Delete persisted chat history rows and return how many were removed."""
    try:
        with telemetry_service.write_connection() as connection:
            _ensure_history_table(connection)
            deleted = connection.execute(
                "SELECT COUNT(*) FROM chat_history"
            ).fetchone()[0]
            connection.execute("DELETE FROM chat_history")
            connection.commit()
        return deleted
    except sqlite3.Error as error:
        raise telemetry_service.TelemetryDataError(
            f"Could not clear conversation history: {error}"
        ) from error
