import json
import sqlite3
from pathlib import Path
import sys

from fastapi.testclient import TestClient

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

import app as app_module  # noqa: E402

client = TestClient(app_module.app)


def test_can_frames_endpoint_returns_decoded_metadata(monkeypatch):
    connection = sqlite3.connect(
    ":memory:",
    check_same_thread=False
)
    connection.row_factory = sqlite3.Row
    connection.execute(
        """
        CREATE TABLE vehicle_signals (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            timestamp TEXT NOT NULL,
            vehicle_id TEXT NOT NULL,
            signal TEXT NOT NULL,
            value REAL NOT NULL,
            unit TEXT NOT NULL,
            source TEXT NOT NULL,
            quality TEXT NOT NULL,
            scenario_id TEXT,
            metadata_json TEXT NOT NULL
        )
        """
    )
    metadata = {
        "protocol": "CAN-FD",
        "arbitration_id": "0x100",
        "dlc": 8,
        "data_hex": "01 C2 00 00 00 00 00 00",
        "bit_rate_switch": True,
        "simulation_tick": 7,
        "simulated": True,
    }
    connection.execute(
        """
        INSERT INTO vehicle_signals (
            timestamp, vehicle_id, signal, value, unit, source,
            quality, scenario_id, metadata_json
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            "2026-12-15T10:00:00.000Z",
            "sim_vehicle_001",
            "vehicle_speed",
            45.0,
            "km/h",
            "can_simulator",
            "valid",
            "central_simulation_v1",
            json.dumps(metadata),
        ),
    )
    connection.commit()
    monkeypatch.setattr(app_module, "get_connection", lambda: connection)

    try:
        response = client.get("/api/simulation/can-frames?limit=10")
        assert response.status_code == 200
        body = response.json()
        assert body["total_frames"] == 1
        assert body["returned_count"] == 1
        assert body["simulated_only"] is True
        frame = body["frames"][0]
        assert frame["vehicle_id"] == "sim_vehicle_001"
        assert frame["arbitration_id"] == "0x100"
        assert frame["protocol"] == "CAN-FD"
        assert frame["data_hex"] == "01 C2 00 00 00 00 00 00"
        assert frame["simulation_tick"] == 7
    finally:
        connection.close()


def test_can_frames_endpoint_validates_limit():
    response = client.get("/api/simulation/can-frames?limit=0")
    assert response.status_code == 422
