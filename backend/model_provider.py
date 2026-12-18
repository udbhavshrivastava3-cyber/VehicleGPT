"""Optional model provider adapter for VehicleGPT.

Honest status: **no inference endpoint is configured in this environment.**
GLM is available to the coding assistant (Freebuff) at development time, but
the running application has no callable model endpoint, so by default it runs
fully deterministically (``mode="rule_based"``) and no network request is
made. This module is the configuration point: set the three environment
variables below (or a server .env file loaded by the OS) to a compatible
OpenAI-style inference runtime and the adapter activates.

    VHGPT_LLM_BASE_URL   e.g. http://127.0.0.1:8080/v1  (local)  or an OpenAI-compatible remote
    VHGPT_LLM_API_KEY    bearer token (empty string allowed for local runtimes)
    VHGPT_LLM_MODEL      model name, e.g. "glm-4.6" or a local GGUF id
    VHGPT_LLM_TIMEOUT_S  request timeout in seconds (default 30)

When active the model is used ONLY to:
  1. map the question to one of the application's allowlisted query-plan
     intents (the plan is re-validated by planner.plan_is_valid before any
     SQL runs — the model cannot produce SQL, only pick parameters), and
  2. optionally rephrase an already-grounded answer.

Hard guardrail: a model-rephrased answer is accepted only if every numeric
literal it contains also appears in the grounded answer produced from the
database. If the check fails, the grounded answer is used unchanged. The
model therefore cannot invent vehicle statistics.

Connectivity: requires internet access only when the configured endpoint is
remote. Local runtimes (e.g. llama.cpp on 127.0.0.1) work fully offline.
"""

import json
import os
import re
import urllib.error
import urllib.request

BASE_URL = os.environ.get("VHGPT_LLM_BASE_URL", "").strip().rstrip("/")
API_KEY = os.environ.get("VHGPT_LLM_API_KEY", "").strip()
MODEL = os.environ.get("VHGPT_LLM_MODEL", "").strip()
TIMEOUT_S = float(os.environ.get("VHGPT_LLM_TIMEOUT_S", "30") or 30)

_NUMBER = re.compile(r"-?\d+(?:\.\d+)?")


def is_configured() -> bool:
    return bool(BASE_URL and MODEL)


def _chat(messages: list[dict]):
    """Minimal OpenAI-compatible chat completion call. Returns text or None."""
    payload = json.dumps({
        "model": MODEL,
        "messages": messages,
        "temperature": 0.0,
    }).encode("utf-8")
    request = urllib.request.Request(
        f"{BASE_URL}/chat/completions",
        data=payload,
        headers={
            "Content-Type": "application/json",
            **({"Authorization": f"Bearer {API_KEY}"} if API_KEY else {}),
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=TIMEOUT_S) as response:
            body = json.loads(response.read().decode("utf-8"))
            return body["choices"][0]["message"]["content"]
    except (urllib.error.URLError, KeyError, IndexError, ValueError, TimeoutError, OSError):
        # Any provider failure degrades to the deterministic pipeline.
        return None


def _plan_ok(plan: object) -> bool:
    """Allowlist validation via planner — an untrusted plan is discarded."""
    try:
        import planner
    except ImportError:
        return False
    return planner.plan_is_valid(plan)



def interpret(question: str, context_brief: str) -> dict | None:
    """Return a validated query plan or None."""
    if not is_configured():
        return None

    
    system_prompt = (
        "You are a strict planner for a vehicle telemetry database. "
        "Return exactly one JSON object and no other text. "
        "Use only these intents: count_vehicles, avg_speed_all, "
        "max_speed_all, min_speed_all, speed_difference, count_records, "
        "fastest_vehicle, slowest_vehicle, vehicle_summary, vehicle_speed, "
        "vehicle_speed_at_time, vehicle_record_count, compare_vehicle_speeds, "
        "vehicles_speed_threshold, acceleration_overview, data_summary, "
        "congestion_overview, stop_start_analysis. "

        "For broad questions about the dataset, available telemetry, "
        "or vehicle behavior overall, choose data_summary unless a more "
        "specific intent clearly matches. "
        "Choose vehicle_summary only when at least one specific vehicle "
        "ID is supplied or unambiguously identified in the conversation. "
        "Never choose vehicle_summary with an empty vehicle_ids array. "
        "When asked which individual vehicles show the strongest evidence "
        "of stop-start driving, choose stop_start_analysis. "
        "For general traffic congestion questions, choose congestion_overview. "
        "For braking statistics, choose acceleration_overview. "

        "Never invent vehicle IDs. Use an empty array when no vehicle IDs "
        "are provided. Use limit 5 for stop_start_analysis. "
        "The metric field must be null or a valid supported metric. "
        "The threshold_kmh, direction, time_seconds, and aggregate_scope "
        "fields must use valid values or null. "
        "All unspecified optional fields must be null, except vehicle_ids "
        "must be an array, limit must be an integer, and return_count "
        "and resolved_from_context must be booleans. "

        'Use this JSON schema: {"intent":"data_summary",'
        '"vehicle_ids":[],"metric":null,"threshold_kmh":null,'
        '"direction":null,"time_seconds":null,"limit":5,'
        '"aggregate_scope":null,"return_count":false,'
        '"resolved_from_context":false}. '
        "Replace values as appropriate and use only valid intents."
    )



    raw = _chat([
        {"role": "system", "content": system_prompt},
        {
            "role": "user",
            "content": (
                f"Vehicles: {context_brief}\n"
                f"Question: {question}\n"
                "Return one valid query-plan JSON object."
            ),
        },
    ])

    if not isinstance(raw, str):
        return None

    try:
        plan = json.loads(raw.strip())
    except (ValueError, TypeError):
        return None

    if not isinstance(plan, dict):
        return None

    if not _plan_ok(plan):
        return None

    return plan


def rephrase(grounded_answer: str, question: str) -> str | None:
    """Optional natural phrasing of an already-grounded answer.

    Returns text only when every number it contains also appears in the
    grounded answer; otherwise None (caller keeps the grounded answer).
    """
    if not is_configured():
        return None
    raw = _chat([
        {"role": "system", "content": (
            "Rephrase the answer naturally in one short paragraph. You must "
            "not add, change or omit any numbers or units. Reply with the "
            "rephrasing only."
        )},
        {"role": "user", "content": f"Question: {question}\nAnswer: {grounded_answer}"},
    ])
    if raw is None:
        return None
    grounded_numbers = set(_NUMBER.findall(grounded_answer))
    if not set(_NUMBER.findall(raw)).issubset(grounded_numbers):
        return None
    return raw.strip()


def status() -> dict:
    """Truthful description of provider state, for /health and docs."""
    return {
        "configured": is_configured(),
        "params_seen": {
            "VHGPT_LLM_BASE_URL": bool(BASE_URL),
            "VHGPT_LLM_API_KEY": bool(API_KEY),
            "VHGPT_LLM_MODEL": bool(MODEL),
        },
    }
