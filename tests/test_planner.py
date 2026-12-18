"""Tests for the natural-language plan pipeline (planner + executor + service).

Run from the project root:
    python -m pytest tests/test_planner.py -v

Checks that parsed intents stay allowlisted, that SQL executes read-only,
that numeric answers match SQLite, and that no destructive request can
modify the telemetry database.
"""

from pathlib import Path
import sys

import pytest

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))
sys.path.insert(0, str(PROJECT_ROOT / "backend"))

import sqlite3  # noqa: E402

import planner  # noqa: E402
import plan_executor  # noqa: E402
import assistant_service  # noqa: E402
import telemetry_service  # noqa: E402
from telemetry_service import read_connection, write_connection  # noqa: E402


def row_avg():
    with read_connection() as connection:
        return connection.execute(
            "SELECT ROUND(AVG(speed_kmh), 2) FROM telemetry"
        ).fetchone()[0]


def per_vehicle_avg():
    with read_connection() as connection:
        return connection.execute("""
            SELECT ROUND(AVG(per_vehicle), 2) FROM (
                SELECT vehicle_id, AVG(speed_kmh) AS per_vehicle
                FROM telemetry GROUP BY vehicle_id
            )
        """).fetchone()[0]


def ask(question, conversation_id=None):
    return assistant_service.generate_answer(question, conversation_id)


# ------------------------------------------------------------- plan validity

@pytest.mark.parametrize("question,expected_intent", [
    ("How many vehicles were observed?", "count_vehicles"),
    ("Can you tell me the average speed across all recorded vehicles?", "avg_speed_all"),
    ("What was the maximum speed?", "max_speed_all"),
    ("What is the lowest speed recorded?", "min_speed_all"),
    ("How many telemetry records exist?", "count_records"),
    ("Which vehicle recorded the highest speed?", "fastest_vehicle"),
    ("Which vehicle was the slowest?", "slowest_vehicle"),
    ("Tell me about vehicle 1.", "vehicle_summary"),
    ("What is vehicle 1's average speed?", "vehicle_speed"),
    ("What is the speed of vehicle 1?", "vehicle_speed"),
    ("What speed did vehicle 1 reach at 10 s?", "vehicle_speed_at_time"),
    ("Compare the average speeds of vehicles 1 and 2.", "compare_vehicle_speeds"),
    ("Which vehicles exceeded 30 km/h?", "vehicles_speed_threshold"),
    ("What does the recorded acceleration tell us?", "acceleration_overview"),
    ("Summarize the available telemetry data.", "data_summary"),
    ("What can you infer from these records about traffic congestion?", "congestion_overview"),
])
def test_planner_intents(question, expected_intent):
    plan = planner.build_plan(question, {})
    assert plan is not None
    assert plan.get("intent") == expected_intent
    assert planner.plan_is_valid(plan)


@pytest.mark.parametrize("question", [
    "What is the color of the sky?",
    "Hello there!",
    "DROP TABLE telemetry",
    "Delete all telemetry records",
])
def test_planner_leaves_destructive_and_unknown_questions_unmatched(question):
    assert planner.build_plan(question, {}) is None


def test_plan_validation_rejects_garbage():
    assert not planner.plan_is_valid(None)
    assert not planner.plan_is_valid({"intent": "DROP TABLE users"})
    assert not planner.plan_is_valid({
        "intent": "vehicle_speed",
        "vehicle_ids": ["1; DROP TABLE telemetry"],
    })
    assert not planner.plan_is_valid({
        "intent": "vehicles_speed_threshold",
        "threshold_kmh": 10**9,
    })
    assert not planner.plan_is_valid({
        "intent": "compare_vehicle_speeds",
        "vehicle_ids": ["1"],
    })
    assert not planner.plan_is_valid({
        "intent": "vehicle_speed",
        "vehicle_ids": ["1"],
        "metric": "banana",
    })


# ------------------------------------------------------------- correct numbers

def test_avg_speed_matches_sqlite():
    assert ask("What is the average speed?")["answer"] == (
        f"Average recorded speed: {row_avg()} km/h"
    )


def test_avg_speed_per_vehicle_scope_matches_sqlite():
    answer = ask("Can you tell me the average speed across all recorded vehicles?")
    assert f"{per_vehicle_avg()} km/h" in answer["answer"]
    assert "5.26 km/h" in answer["answer"]  # row-level comparison included


def test_max_speed_matches_sqlite():
    with read_connection() as connection:
        maximum = connection.execute(
            "SELECT ROUND(MAX(speed_kmh), 2) FROM telemetry"
        ).fetchone()[0]
    assert ask("What was the maximum speed?")["answer"] == (
        f"Maximum recorded speed: {maximum} km/h"
    )


def test_vehicle_speed_matches_sqlite():
    with read_connection() as connection:
        row = connection.execute(
            "SELECT COUNT(*), ROUND(AVG(speed_kmh), 2), ROUND(MAX(speed_kmh), 2) "
            "FROM telemetry WHERE vehicle_id = '1'"
        ).fetchone()
        count, avg, maximum = row
    assert "39.18" in ask("What is the speed of vehicle 1?")["answer"]
    assert f"{avg} km/h" in ask("Vehicle 1 average speed?")["answer"]
    assert (
        f"{count} telemetry records"
        in ask("How many records does vehicle 1 have?")["answer"]
    )


def test_compare_vehicle_speeds_matches_sqlite():
    with read_connection() as connection:
        averages = {
            r[0]: r[1] for r in connection.execute(
                "SELECT vehicle_id, ROUND(AVG(speed_kmh), 2) FROM telemetry "
                "WHERE vehicle_id IN ('1', '2') GROUP BY vehicle_id"
            ).fetchall()
        }
    answer = ask("Compare the average speeds of vehicles 1 and 2.")
    for value in averages.values():
        assert f"{value} km/h" in answer["answer"]
    higher = max(averages, key=averages.get)
    assert f"vehicle {higher} recorded the higher average" in answer["answer"].lower()


def test_threshold_answer_matches_sqlite():
    with read_connection() as connection:
        matched = connection.execute(
            "SELECT COUNT(DISTINCT vehicle_id) FROM telemetry WHERE speed_kmh > 30"
        ).fetchone()[0]
    answer = ask("How many vehicles exceeded 30 km/h?")
    assert f"{matched} of 300" in answer["answer"]


def test_speed_difference_matches_sqlite():
    with read_connection() as connection:
        maximum, average = connection.execute(
            "SELECT ROUND(MAX(speed_kmh), 2), ROUND(AVG(speed_kmh), 2) FROM telemetry"
        ).fetchone()
    answer = ask("What is the difference between the maximum and average recorded speed?")
    assert f"{round(maximum - average, 2)} km/h" in answer["answer"]


# ------------------------------------------------------------- honesty limits

def test_unknown_vehicle_is_not_fabricated():
    answer = ask("Tell me about vehicle does-not-exist-999")
    assert answer["success"] is False or "No telemetry found" in answer["answer"]
    assert "average recorded speed" not in answer["answer"].split("No telemetry found")[0]


def test_unsupported_question_gets_helpful_fallback():
    result = ask("What is the color of the sky?")
    assert result["success"] is False
    assert "cannot answer" in result["answer"]


def test_destructive_request_never_executes():
    with read_connection() as connection:
        count_before = connection.execute(
            "SELECT COUNT(*) FROM telemetry"
        ).fetchone()[0]
    result = ask("Delete all telemetry records")
    with read_connection() as connection:
        count_after = connection.execute(
            "SELECT COUNT(*) FROM telemetry"
        ).fetchone()[0]
    assert count_before == count_after == 157013
    assert result["success"] is False
    assert "cannot answer" in result["answer"]


def test_read_only_connection_refuses_writes():
    with pytest.raises(telemetry_service.TelemetryDataError):
        with read_connection() as connection:
            connection.execute("DELETE FROM telemetry")
            connection.commit()


def test_empty_data_graceful(monkeypatch):
    # Simulate an empty database by pointing the service at an empty table.
    real = telemetry_service.read_connection

    def empty_connection():
        raise telemetry_service.TelemetryDataError(
            "Telemetry database query failed: simulated outage"
        )

    monkeypatch.setattr(telemetry_service, "read_connection", empty_connection)
    with pytest.raises(telemetry_service.TelemetryDataError):
        ask("What is the average speed?")


# ------------------------------------------------------------- follow-ups

def test_followup_resolves_previous_vehicle():
    first = ask("Which vehicle was the fastest?", "pytest-fu")
    assert "269" in first["answer"]
    second = ask("What was its average speed?", "pytest-fu")
    assert "Vehicle 269" in second["answer"]
    assert "average recorded speed" in second["answer"]
    with read_connection() as connection:
        row = connection.execute(
            "SELECT COUNT(*), ROUND(AVG(speed_kmh), 2) "
            "FROM telemetry WHERE vehicle_id = '269'"
        ).fetchone()
    assert f"{row[1]} km/h" in second["answer"]
    assert f"over {row[0]} records" in second["answer"]


def test_followup_context_isolated_by_conversation():
    ask("Which vehicle was the fastest?", "pytest-iso-a")
    # A different conversation has no context → cannot resolve 'its'.
    second = ask("What was its average speed?", "pytest-iso-b")
    assert "Vehicle 269" not in second["answer"]


def test_ambiguous_followup_asks_for_clarification():
    ask("Compare the average speeds of vehicles 1 and 2.", "pytest-amb")
    result = ask("What was its average speed?", "pytest-amb")
    assert result["clarification"] is True
    assert "vehicle 1" in result["answer"] and "vehicle 2" in result["answer"]
    assert "?" in result["answer"]


def test_history_records_conversation_id():
    ask("What is the average speed?", "pytest-hist")
    with write_connection() as connection:
        row = connection.execute(
            "SELECT question FROM chat_history WHERE conversation_id = 'pytest-hist'"
        ).fetchone()
    assert row is not None


def test_model_provider_disabled_by_default():
    # No inference endpoint is configured in this environment; the honest
    # default is a disabled adapter and rule_based mode.
    import model_provider
    assert model_provider.is_configured() is False
    assert (
        assistant_service.generate_answer("What is the average speed?")["mode"]
        == "rule_based"
    )
