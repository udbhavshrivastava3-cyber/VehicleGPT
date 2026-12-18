"""Deterministic natural-language question interpreter for VehicleGPT.

Turns a free-form question into a *structured, validated query plan*:

    {
        "intent": "compare_vehicle_speeds",
        "vehicle_ids": ["1", "2"],
        "metric": "average_speed",
        "threshold_kmh": null,
        "direction": null,
        "limit": 10,
        "aggregate_scope": "rows"
    }

The plan is the only thing SQL execution sees, and every field is validated
against an allowlist (``plan_is_valid``). No model-generated SQL is ever
executed — the SQL statements live in ``plan_executor.py``, written and
controlled by the application.

When a configured model provider is available (see ``model_provider.py``) it
may produce this plan instead; the plan is then validated the same way here,
so an untrusted model still cannot reach SQLite except through these
allowlisted fields. With no provider configured, this module does the
interpretation deterministically — offline and without any LLM.
"""

import re
import threading
from functools import lru_cache

VEHICLE_ID_PATTERN = re.compile(r"^[A-Za-z0-9._-]{1,32}$")
MAX_PLAN_VEHICLES = 10
MAX_THRESHOLD_KMH = 300.0

INTENTS = {
    "vehicle_behavior_overview",
    "count_vehicles",
    "avg_speed_all",
    "max_speed_all",
    "min_speed_all",
    "speed_difference",
    "count_records",
    "fastest_vehicle",
    "slowest_vehicle",
    "vehicle_summary",
    "vehicle_speed",
    "vehicle_speed_at_time",
    "vehicle_record_count",
    "compare_vehicle_speeds",
    "vehicles_speed_threshold",
    "acceleration_overview",
    "data_summary",
    "congestion_overview",
    "stop_start_analysis",
    "road_traffic_analysis",
}

METRICS = {None, "average_speed", "maximum_speed", "minimum_speed", "acceleration"}


# --------------------------------------------------------------------------
# known vehicle ids (small; cached so plans only reference real vehicles)
# --------------------------------------------------------------------------

_vehicle_ids_cache: set | None = None
_vehicle_ids_lock = threading.Lock()


def known_vehicle_ids() -> set:
    """Return the set of vehicle ids present in the database (cached)."""
    global _vehicle_ids_cache
    with _vehicle_ids_lock:
        if _vehicle_ids_cache is None:
            import telemetry_service
            with telemetry_service.read_connection() as connection:
                rows = connection.execute(
                    "SELECT DISTINCT vehicle_id FROM telemetry"
                ).fetchall()
            _vehicle_ids_cache = {row[0] for row in rows}
        return set(_vehicle_ids_cache)


def invalidate_vehicle_cache() -> None:
    global _vehicle_ids_cache
    with _vehicle_ids_lock:
        _vehicle_ids_cache = None


# --------------------------------------------------------------------------
# helpers
# --------------------------------------------------------------------------

def normalize(question: str) -> str:
    return " ".join(question.lower().strip().replace("+", " plus ").split())


def _extract_number(text: str, pattern: str) -> float | None:
    match = re.search(pattern, text)
    if not match:
        return None
    try:
        return float(match.group(1))
    except (IndexError, ValueError):
        return None


def _extract_vehicle_tokens(text: str) -> list[str]:
    """Extract plausible vehicle ids, including lists like 'vehicles 1 and 2'.

    A token after the word 'vehicle(s)' qualifies only when it is either digits
    or an id that actually exists in the database — this avoids grabbing words
    like "vehicle was" or "vehicle recorded".
    """
    ids: list[str] = []
    known = known_vehicle_ids()
    group_pattern = re.compile(
        r"vehicles?\s+((?:[A-Za-z0-9._-]+)(?:\s*(?:,|and|or|vs\.?|&)?\s*"
        r"[A-Za-z0-9._-]+){0,5})"
    )
    for group_match in group_pattern.finditer(text):
        for token in re.split(r"[^A-Za-z0-9._-]+", group_match.group(1)):
            if not token:
                continue
            candidate = token.rstrip(",.?!;:")
            if candidate.isdigit() or candidate in known:
                if VEHICLE_ID_PATTERN.match(candidate) and candidate not in ids:
                    ids.append(candidate)
    return ids


def _extract_threshold(text: str) -> float | None:
    """Speed threshold in km/h, e.g. 'exceeded 30 km/h', 'above 30'."""
    candidates = [
        r"(?:exceeded|exceeds|above|over|beyond|surpass(?:ed|es)?)\s*(\d+(?:\.\d+)?)\s*(?:km/h|kmh|kph|km per hour)?",
        r"(?:below|under|above|fewer than|lesser than)\s*(\d+(?:\.\d+)?)\s*(?:km/h|kmh|kph)",
        r"(\d+(?:\.\d+)?)\s*km/h",
    ]
    for pattern in candidates:
        value = _extract_number(text, pattern)
        if value is not None:
            return value
    return None


def _extract_time(text: str) -> float | None:
    value = _extract_number(
        text, r"at\s+(?:time\s+)?(\d+(?:\.\d+)?)\s*(?:s\b|sec|seconds?)?"
    )
    if value is None:
        value = _extract_number(
            text, r"(?:time|second|t)\s*=?\s*(\d+(?:\.\d+)?)\s*(?:s\b|sec|seconds?)"
        )
    return value


FOLLOWUP_WORDS = (
    " its ", " it ", " that ", " the vehicle", " this one", " the same",
    " said vehicle", " mentioned vehicle", " him ", " her ",
)


def _references_vehicle_pronoun(text: str) -> bool:
    return any(word in f" {text} " for word in FOLLOWUP_WORDS)


# --------------------------------------------------------------------------
# intent detection (ordered by specificity)
# --------------------------------------------------------------------------

def _detect_intent(words: str, vehicle_ids: list[str]) -> tuple[str, dict] | None:
    has = words.__contains__
    extra: dict = {}
    # --- road-level traffic analysis ------------------------------------
    asks_about_roads = (
        "road" in words
        or "roads" in words
        or "road-level" in words
        or "road level" in words
    )

    asks_road_ranking = (
        "slowest" in words
        or "lowest average speed" in words
        or "low-speed" in words
        or "low speed" in words
        or "below 5 km/h" in words
        or "below 5 kmh" in words
        or "traffic patterns" in words
        or "rank roads" in words
        or "which roads" in words
    )

    if asks_about_roads and asks_road_ranking:
        return "road_traffic_analysis", {"limit": 5}
    # --- per-vehicle stop-start analysis -------------------------------
    stop_start_terms = (
        "stop-start",
        "stop start",
        "stop-and-go",
        "stop and go",
        "stopstart",
    )

    asks_vehicle_ranking = (
        "which vehicle" in words
        or "which vehicles" in words
        or "strongest evidence" in words
        or "rank vehicles" in words
        or "rank the vehicles" in words
        or "per vehicle" in words
        or "individual vehicles" in words
    )

    if (
        any(term in words for term in stop_start_terms)
        and asks_vehicle_ranking
    ):
        return "stop_start_analysis", {"limit": 5}

    # --- comparisons ------------------------------------------------------
    if len(vehicle_ids) >= 2 and (
        has("compare") or has("comparison") or has(" versus ") or has(" vs ")
        or has(" or ") or " and " in words
    ):
        metric = _detect_metric(words, default="average_speed")
        if has("difference") or has(" differ"):
            metric = "average_speed"
        return "compare_vehicle_speeds", {
            "vehicle_ids": vehicle_ids[:MAX_PLAN_VEHICLES],
            "metric": metric,
        }

    # --- speed threshold --------------------------------------------------
    if has("exceed") or has("above") or has("over ") or has("beyond") or (
        has("faster than") and not vehicle_ids
    ):
        threshold = _extract_threshold(words)
        if threshold is not None and re.search(r"vehicles?|car|fleet", words):
            extra = {"threshold_kmh": threshold, "direction": "above"}
            extra["return_count"] = has("how many")
            return "vehicles_speed_threshold", extra
    if has("below") or has("under") or has("slower than") and not vehicle_ids:
        threshold = _extract_threshold(words)
        if threshold is not None and re.search(r"vehicles?|car|fleet|records?", words):
            extra = {"threshold_kmh": threshold, "direction": "below"}
            extra["return_count"] = has("how many")
            return "vehicles_speed_threshold", extra

    # --- fastest / slowest vehicle ---------------------------------------
    if has("which vehicle") or has("fastest vehicle") or has("slowest vehicle") or has("which car"):
        if has("slowest") or has(" lowest "):
            return "slowest_vehicle", {}
        if has("fastest") or has("highest") or has("max"):
            return "fastest_vehicle", {}

    # --- per-vehicle questions -------------------------------------------
    if vehicle_ids:
        vehicle_ids = vehicle_ids[:MAX_PLAN_VEHICLES]
        if has("at ") and _extract_time(words) is not None and has("speed"):
            # Only the first vehicle token belongs to an at-time observation;
            # numbers like "at 10 s" must not leak into the vehicle list.
            extra = {"vehicle_ids": vehicle_ids[:1],
                     "time_seconds": _extract_time(words)}
            return "vehicle_speed_at_time", extra
        if has("how many") or has("number of records") or has("total records"):
            return "vehicle_record_count", {"vehicle_ids": vehicle_ids}
        if _references_vehicle_pronoun(words) or has("vehicle") or has(" tell") or has("about") or (
            has("information") or has("summary") or has("describe") or has("overview")
        ) and not has("speed"):
            if not has("speed") and not has("fastest") and not has("slowest"):
                return "vehicle_summary", {"vehicle_ids": vehicle_ids}
        metric = _detect_metric(words, default=None)
        if metric in {"average_speed", "maximum_speed", "minimum_speed"} or has("speed"):
            return "vehicle_speed", {"vehicle_ids": vehicle_ids, "metric": metric}

    # --- combined vehicle behavior overview ------------------------------
    behavior_terms = (
        "vehicle behavior",
        "vehicle behaviour",
        "driving behavior",
        "driving behaviour",
    )

    if any(term in words for term in behavior_terms):
        return "vehicle_behavior_overview", {}

 
    # --- dataset summary / broad overview -------------------------------
    if has("summarize") or has("summary of") or has("overview") or has(
        "describe the"
    ) or has("what data") or has("dataset") or has("data available") or has(
        "what does the data"
    ):
        return "data_summary", {}


    # --- exploratory questions beyond average speed -----------------------
    asks_beyond_average_speed = (
        "beyond average speed" in words
        or "beyond just average speed" in words
        or "beyond the average speed" in words
    )

    asks_about_telemetry_behavior = (
        "telemetry" in words
        and (
            "vehicle behavior" in words
            or "vehicle behaviour" in words
            or "tell me" in words
            or "what can" in words
        )
    )

    if asks_beyond_average_speed and asks_about_telemetry_behavior:
        # Let the configured LLM interpret this exploratory question.
        return None

    # --- global statistics -------------------------------------------------
    if has("difference") and (has("max") or has("maximum")) and has("average"):
        return "speed_difference", {}

    if has("average") or has("average speed") or has("mean speed") or has("on average"):
        if " speeds of vehicles" in f" {words} ":
            return None
        metric = "average_speed"
        if has("average speed") or has("mean speed"):
            metric = "average_speed"
        total = compute_aggregate_scope(words)
        return "avg_speed_all", {"aggregate_scope": total}

    if has("maximum") or has("highest") or ("max" in words.split()) or has("top speed") or has("peak speed"):
        return "max_speed_all", {}

    if has("minimum") or has("lowest") or ("min" in words.split()) or has("slowest speed"):
        return "min_speed_all", {}

   
        # --- traffic / congestion ----------------------------------------------
    # Check congestion-related questions before generic acceleration questions.
    congestion_terms = (
        "congestion",
        "congested",
        "traffic jam",
        "traffic jams",
        "stop-and-go",
        "stop and go",
        "traffic flow",
        "free flow",
        "traffic conditions",
        "traffic patterns",
        "traffic evidence",
    )

    if any(term in words for term in congestion_terms):
        return "congestion_overview", {}

    # --- acceleration -------------------------------------------------------
    if (
        has("acceleration")
        or has("accelerating")
        or has("deceleration")
        or has("braking")
    ):
        return "acceleration_overview", {}

    # --- record counting ----------------------------------------------------
    if has("how many") and (has("record") or has("rows") or has("entries") or has("data points") or has("telemetry")):
        if vehicle_ids:
            return "vehicle_record_count", {"vehicle_ids": vehicle_ids}
        return "count_records", {}

    if has("how many") and (has("vehicle") or has("car")):
        return "count_vehicles", {}

    return None


def compute_aggregate_scope(words: str) -> str:
    """`rows` = average over every telemetry row; `vehicles` = average the
    per-vehicle averages ('across all vehicles', 'per vehicle')."""
    if (
        "per vehicle" in words
        or "of each vehicle" in words
        or "per-vehicle" in words
        or "for each vehicle" in words
    ):
        return "vehicles"
    if "across all" in words or "all vehicles" in words or "every vehicle" in words:
        return "vehicles"
    return "rows"


def _detect_metric(words: str, default=None) -> object:
    if has_word(words, "maximum") or has_word(words, "max") or has_word(words, "highest") or has_word(words, "top speed"):
        return "maximum_speed"
    if has_word(words, "minimum") or has_word(words, "min") or has_word(words, "lowest"):
        return "minimum_speed"
    if has_word(words, "average") or has_word(words, "mean") or has_word(words, "avg") or has_word(words, "overall"):
        return "average_speed"
    return default


def has_word(text: str, word: str) -> bool:
    if " " in word:
        return word in text
    return re.search(rf"\b{re.escape(word)}\b", text) is not None


# --------------------------------------------------------------------------
# plan validation (allowlist — used for both local and model-produced plans)
# --------------------------------------------------------------------------

def plan_is_valid(plan: object) -> bool:
    if not isinstance(plan, dict):
        return False
    intent = plan.get("intent")
    if intent not in INTENTS:
        return False

    vehicle_ids = plan.get("vehicle_ids")
    if vehicle_ids is None:
        vehicle_ids = []
    if not isinstance(vehicle_ids, list) or len(vehicle_ids) > MAX_PLAN_VEHICLES:
        return False
    for vehicle_id in vehicle_ids:
        if not isinstance(vehicle_id, str) or not VEHICLE_ID_PATTERN.match(vehicle_id):
            return False

    metric = plan.get("metric")
    if metric not in METRICS:
        return False

    threshold = plan.get("threshold_kmh")
    if threshold is not None:
        if not isinstance(threshold, (int, float)) or isinstance(threshold, bool):
            return False
        if not (0.0 <= float(threshold) <= MAX_THRESHOLD_KMH):
            return False
    direction = plan.get("direction")
    if direction not in {None, "above", "below"}:
        return False

    time_value = plan.get("time_seconds")
    if time_value is not None:
        if not isinstance(time_value, (int, float)) or isinstance(time_value, bool):
            return False
        if not (0.0 <= float(time_value) <= 10_000_000.0):
            return False

    limit = plan.get("limit")
    if limit is None:
        limit = 10
    if not isinstance(limit, int) or isinstance(limit, bool) or not (1 <= limit <= 100):
        return False

    scope = plan.get("aggregate_scope")
    if scope not in {None, "rows", "vehicles"}:
        return False

    if intent == "vehicles_speed_threshold" and threshold is None:
        return False
    if intent in {
        "vehicle_speed", "vehicle_summary", "vehicle_record_count",
        "vehicle_speed_at_time",
    } and not vehicle_ids:
        return False
    if intent == "compare_vehicle_speeds" and len(vehicle_ids) < 2:
        return False
    return True


# --------------------------------------------------------------------------
# main entry point
# --------------------------------------------------------------------------

def build_plan(question: str, context: dict | None = None) -> dict | None:
    """Interpret a question into a validated plan.

    Returns:
      - a validated plan dict (``planner.plan_is_valid`` holds),
      - or ``{"intent": "clarification", "message": ...}`` when a follow-up
        reference is ambiguous,
      - or ``None`` when no intent matched.
    """
    context = context or {}
    words = normalize(question)
    norm_words = f" {words} "
    vehicle_ids = _extract_vehicle_tokens(words)

    # --- follow-up resolution ---------------------------------------------
    from_followup = False
    if not vehicle_ids and _references_vehicle_pronoun(words):
        context_vehicles = [str(v) for v in context.get("last_vehicle_ids", [])]
        if len(context_vehicles) == 1:
            vehicle_ids = [context_vehicles[0]]
            from_followup = True
        elif len(context_vehicles) > 1:
            names = ", ".join(f"vehicle {v}" for v in context_vehicles)
            return {
                "intent": "clarification",
                "message": f"Which vehicle do you mean — {names}?",
                "vehicle_ids": context_vehicles,
            }

    detection = _detect_intent(words, vehicle_ids)

    if detection is None:
        return None

    intent, extras = detection

    # Vehicle-referencing intents always need a concrete vehicle id.
    if intent in {"vehicle_speed", "vehicle_summary", "vehicle_record_count",
                  "vehicle_speed_at_time"} and not vehicle_ids:
        return None

    plan = {
        "intent": intent,
        "vehicle_ids": extras.get("vehicle_ids", vehicle_ids),
        "metric": extras.get("metric"),
        "threshold_kmh": extras.get("threshold_kmh"),
        "direction": extras.get("direction"),
        "time_seconds": extras.get("time_seconds"),
        "limit": extras.get("limit", 10),
        "aggregate_scope": extras.get("aggregate_scope"),
        "return_count": bool(extras.get("return_count")),
        "resolved_from_context": bool(from_followup),
    }

    if not plan_is_valid(plan):
        return None

    return plan


def explain_plan(plan: dict) -> str:
    """Short human-readable label of the plan (used in evidence metadata)."""
    parts = [f"intent={plan['intent']}"]
    if plan.get("vehicle_ids"):
        parts.append("vehicles=" + ",".join(plan["vehicle_ids"]))
    if plan.get("metric"):
        parts.append(f"metric={plan['metric']}")
    if plan.get("threshold_kmh") is not None:
        parts.append(
            f"threshold={plan['threshold_kmh']:g} km/h ({plan.get('direction')})"
        )
    if plan.get("time_seconds") is not None:
        parts.append(f"t={plan['time_seconds']:g} s")
    if plan.get("aggregate_scope") == "vehicles":
        parts.append("per-vehicle average")
    return "; ".join(parts)
