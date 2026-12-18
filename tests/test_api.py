"""Pytest suite for the VehicleGPT FastAPI backend.

Run from the project root:
    python -m pytest tests/ -v

These tests read the existing telemetry database (157k records) and use the
chat_history table for the history tests, which they clean up after running.
"""

from pathlib import Path
import sys

import pytest
from fastapi.testclient import TestClient

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))
sys.path.insert(0, str(PROJECT_ROOT / "backend"))

from app import app  # noqa: E402
import app as app_module  # noqa: E402
import telemetry_service  # noqa: E402
from telemetry_service import (
    TelemetryDataError,
    read_connection,
    write_connection,
)  # noqa: E402

client = TestClient(app)

EXPECTED_RECORDS = 157013
EXPECTED_VEHICLES = 300


@pytest.fixture(autouse=True)
def clean_history():
    """Clear persisted chat history and follow-up context around each test."""
    with write_connection() as connection:
        connection.execute(
            "CREATE TABLE IF NOT EXISTS chat_history "
            "(id INTEGER PRIMARY KEY AUTOINCREMENT, created_at TEXT NOT NULL, "
            "question TEXT NOT NULL, answer TEXT NOT NULL, mode TEXT NOT NULL, "
            "success INTEGER NOT NULL)"
        )
        connection.execute(
            "CREATE TABLE IF NOT EXISTS conversation_state "
            "(conversation_id TEXT PRIMARY KEY, "
            "last_vehicle_ids TEXT NOT NULL DEFAULT '[]', "
            "last_intent TEXT, last_metric TEXT, updated_at TEXT NOT NULL)"
        )
        connection.execute("DELETE FROM chat_history")
        connection.execute("DELETE FROM conversation_state")
        connection.commit()
    yield
    with write_connection() as connection:
        connection.execute("DELETE FROM chat_history")
        connection.execute("DELETE FROM conversation_state")
        connection.commit()


# ---------------------------------------------------------------- root & health

def test_root_endpoint():
    response = client.get("/")
    assert response.status_code == 200
    body = response.json()
    assert body["project"] == "VehicleGPT"
    assert body["version"]
    assert body["status"] == "running"
    assert body["assistant_mode"] == "rule_based"


def test_health_endpoint():
    response = client.get("/health")
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "healthy"
    assert body["database"]["connected"] is True
    assert body["database"]["records"] == EXPECTED_RECORDS
    assert body["database"]["vehicles"] == EXPECTED_VEHICLES


# ---------------------------------------------------------------- stats

def test_stats_endpoint():
    response = client.get("/api/stats")
    assert response.status_code == 200
    body = response.json()
    assert body["total_records"] == EXPECTED_RECORDS
    assert body["total_vehicles"] == EXPECTED_VEHICLES
    assert body["average_speed_kmh"] == 5.26
    assert body["maximum_speed_kmh"] == 62.22
    assert body["first_time_seconds"] is not None
    assert body["last_time_seconds"] > body["first_time_seconds"]


# ---------------------------------------------------------------- vehicles

def test_vehicle_list_pagination():
    response = client.get("/api/vehicles?page=1&page_size=10")
    assert response.status_code == 200
    body = response.json()
    assert body["total_vehicles"] == EXPECTED_VEHICLES
    assert body["page"] == 1
    assert len(body["items"]) == 10
    first = body["items"][0]
    assert first["average_speed_kmh"] is not None
    assert first["records"] > 0


def test_vehicle_list_out_of_range_page_is_empty():
    response = client.get("/api/vehicles?page=99&page_size=20")
    assert response.status_code == 200
    assert response.json()["items"] == []


def test_vehicle_list_rejects_bad_pages():
    assert client.get("/api/vehicles?page=0").status_code == 422
    assert client.get("/api/vehicles?page_size=0").status_code == 422


def test_vehicle_detail_valid():
    response = client.get("/api/vehicles/1")
    assert response.status_code == 200
    body = response.json()
    assert body["vehicle_id"] == "1"
    assert body["records"] == 53
    assert body["average_speed_kmh"] == 39.18
    assert body["maximum_speed_kmh"] == 46.92
    assert body["roads_count"] == 5


def test_vehicle_detail_invalid_returns_404():
    response = client.get("/api/vehicles/does-not-exist")
    assert response.status_code == 404
    assert "does-not-exist" in response.json()["detail"]

def test_vehicle_timeseries_valid():
    response = client.get("/api/vehicles/1/timeseries")

    assert response.status_code == 200
    body = response.json()

    assert body["vehicle_id"] == "1"
    assert body["source"] == "recorded_sumo_simulation"
    assert body["time_unit"] == "simulation_seconds"
    assert body["point_count"] == 53
    assert len(body["points"]) == 53


def test_vehicle_timeseries_is_chronological():
    response = client.get("/api/vehicles/1/timeseries")

    assert response.status_code == 200
    points = response.json()["points"]

    times = [point["time_seconds"] for point in points]
    assert times == sorted(times)


def test_vehicle_timeseries_respects_limit():
    response = client.get("/api/vehicles/1/timeseries?limit=10")

    assert response.status_code == 200
    body = response.json()

    assert body["point_count"] == 10
    assert len(body["points"]) == 10


def test_vehicle_timeseries_unknown_vehicle_returns_404():
    response = client.get(
        "/api/vehicles/vehicle-that-does-not-exist/timeseries"
    )

    assert response.status_code == 404


def test_vehicle_timeseries_rejects_invalid_limit():
    assert client.get(
        "/api/vehicles/1/timeseries?limit=0"
    ).status_code == 422

    assert client.get(
        "/api/vehicles/1/timeseries?limit=2001"
    ).status_code == 422


# ---------------------------------------------------------------- ask

def test_ask_average_speed():
    response = client.post("/api/ask", json={"question": "What is the average speed?"})
    assert response.status_code == 200
    body = response.json()
    assert body["success"] is True
    assert body["mode"] == "rule_based"
    assert body["source"] == "sqlite_telemetry"
    assert body["answer"] == "Average recorded speed: 5.26 km/h"


def test_ask_vehicle_highest_speed():
    response = client.post(
        "/api/ask", json={"question": "Which vehicle recorded the highest speed?"}
    )
    assert response.status_code == 200
    body = response.json()
    assert body["success"] is True
    assert "269" in body["answer"]


def test_ask_vehicle_speed():
    response = client.post("/api/ask", json={"question": "What is the speed of vehicle 1?"})
    assert response.status_code == 200
    body = response.json()
    assert body["success"] is True
    assert "39.18" in body["answer"]


def test_ask_alias_matches_api_ask():
    response = client.post("/ask", json={"question": "What is the maximum speed?"})
    assert response.status_code == 200
    body = response.json()
    assert body["answer"] == "Maximum recorded speed: 62.22 km/h"
    assert body["mode"] == "rule_based"


def test_ask_empty_question_returns_422():
    response = client.post("/api/ask", json={"question": ""})
    assert response.status_code == 422


def test_ask_whitespace_question_returns_422():
    response = client.post("/api/ask", json={"question": "   "})
    assert response.status_code == 422


def test_ask_too_long_question_returns_422():
    response = client.post("/api/ask", json={"question": "x" * 501})
    assert response.status_code == 422


def test_ask_unsupported_question_is_helpful():
    response = client.post("/api/ask", json={"question": "What is the color of the sky?"})
    assert response.status_code == 200
    body = response.json()
    assert body["success"] is False
    assert "cannot answer" in body["answer"]
    assert "Try asking" in body["answer"]


def test_ask_records_history():
    client.post("/api/ask", json={"question": "What is the average speed?"})
    response = client.get("/api/history")
    assert response.status_code == 200
    body = response.json()
    assert body["count"] >= 1
    assert body["items"][-1]["answer"] == "Average recorded speed: 5.26 km/h"


def test_history_get_and_delete():
    client.post("/api/ask", json={"question": "What is the maximum speed?"})
    response = client.delete("/api/history")
    assert response.status_code == 200
    assert response.json()["deleted"] >= 1

    response = client.get("/api/history")
    assert response.status_code == 200
    assert response.json()["count"] == 0


# ------------------------------------------------- plan pipeline over HTTP

def test_ask_returns_backward_compatible_fields():
    response = client.post(
        "/api/ask",
        json={
            "question": "Compare the average speeds of vehicles 1 and 2.",
            "conversation_id": "api-conv-1",
        },
    )
    assert response.status_code == 200
    body = response.json()
    # backward-compatible fields
    assert set(body) >= {"question", "answer", "source", "mode", "success"}
    assert body["mode"] == "rule_based"
    assert body["source"] == "sqlite_telemetry"
    assert body["success"] is True
    assert "39.18" in body["answer"] and "44.24" in body["answer"]
    assert body["evidence"]["plan"].startswith("intent=compare_vehicle_speeds")
    assert body["clarification"] is False


def test_ask_follow_up_over_http_resolves_context():
    client.post(
        "/api/ask",
        json={
            "question": "Which vehicle was the fastest?",
            "conversation_id": "api-conv-fu",
        },
    )
    response = client.post(
        "/api/ask",
        json={
            "question": "What was its average speed?",
            "conversation_id": "api-conv-fu",
        },
    )
    assert response.status_code == 200
    assert "Vehicle 269" in response.json()["answer"]


def test_ask_clarification_over_http():
    client.post(
        "/api/ask",
        json={
            "question": "Compare the average speeds of vehicles 1 and 2.",
            "conversation_id": "api-conv-amb",
        },
    )
    response = client.post(
        "/api/ask",
        json={
            "question": "What was its average speed?",
            "conversation_id": "api-conv-amb",
        },
    )
    assert response.status_code == 200
    body = response.json()
    assert body["clarification"] is True
    assert "vehicle 1" in body["answer"] and "vehicle 2" in body["answer"]


def test_ask_invalid_conversation_id_rejected():
    response = client.post(
        "/api/ask",
        json={"question": "What is the average speed?", "conversation_id": "bad id; DROP"},
    )
    assert response.status_code == 422


def test_history_supports_conversation_filter():
    client.post(
        "/api/ask",
        json={"question": "What is the average speed?", "conversation_id": "api-conv-h"},
    )
    response = client.get("/api/history?conversation_id=api-conv-h&limit=10")
    assert response.status_code == 200
    body = response.json()
    assert body["count"] >= 1
    assert all(item["conversation_id"] == "api-conv-h" for item in body["items"])


def test_ask_destructive_request_is_not_executed():
    response = client.post("/api/ask", json={"question": "DROP TABLE telemetry"})
    assert response.status_code == 200
    body = response.json()
    assert body["success"] is False
    assert "cannot answer" in body["answer"]
    # table must still exist and still hold every record
    check = client.get("/api/stats")
    assert check.json()["total_records"] == EXPECTED_RECORDS


# ---------------------------------------------------------------- CORS

def test_cors_preflight_allowed_origin():
    response = client.options(
        "/api/ask",
        headers={
            "Origin": "http://localhost:5173",
            "Access-Control-Request-Method": "POST",
        },
    )
    assert response.status_code == 200
    assert response.headers["access-control-allow-origin"] == "http://localhost:5173"


def test_cors_disallows_unknown_origin():
    response = client.get(
        "/api/stats",
        headers={"Origin": "http://evil.example.com"},
    )
    assert "access-control-allow-origin" not in response.headers


# ---------------------------------------------------------------- error handling

def test_database_error_returns_503(monkeypatch):
    def broken_stats():
        raise TelemetryDataError("Telemetry database query failed: simulated outage")

    monkeypatch.setattr(app_module, "get_stats", broken_stats)
    response = client.get("/api/stats")
    assert response.status_code == 503
    assert "simulated outage" in response.json()["detail"]
