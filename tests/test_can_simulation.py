"""Tests for the virtual CAN integration in the central simulator."""

from backend import simulation_engine as simulation_engine_module
from backend.can_adapter import (
    FRAME_ACCELERATOR,
    FRAME_BATTERY_TEMP,
    FRAME_BRAKE_PRESSURE,
    FRAME_RPM,
    FRAME_SPEED,
    decode_frame,
    encode_signal_frames,
)
from backend.simulation_engine import SimulationEngine


TEST_TIMESTAMP = "2026-12-15T12:00:00.000Z"


def test_encode_and_decode_five_can_fd_signals():
    frames = encode_signal_frames(
        timestamp=TEST_TIMESTAMP,
        speed_kmh=45.0,
        engine_rpm=1500,
        battery_temp_c=42.0,
        accelerator_percent=35,
        brake_pressure_bar=2.5,
        is_fd=True,
    )

    assert len(frames) == 5
    assert [frame["arbitration_id"] for frame in frames] == [
        FRAME_SPEED,
        FRAME_RPM,
        FRAME_BATTERY_TEMP,
        FRAME_ACCELERATOR,
        FRAME_BRAKE_PRESSURE,
    ]
    assert all(frame["is_fd"] is True for frame in frames)
    assert all(frame["dlc"] == 8 for frame in frames)
    assert all(frame["timestamp"] == TEST_TIMESTAMP for frame in frames)

    decoded = [
        decode_frame(frame, "unit_vehicle_01", "unit_can_test_v1")
        for frame in frames
    ]
    by_name = {record["signal"]: record for record in decoded}

    assert by_name["vehicle_speed"]["value"] == 45.0
    assert by_name["engine_rpm"]["value"] == 1500
    assert by_name["battery_temperature"]["value"] == 42.0
    assert by_name["accelerator_pedal"]["value"] == 35
    assert by_name["brake_pressure"]["value"] == 2.5
    assert by_name["brake_pressure"]["unit"] == "bar"
    assert by_name["vehicle_speed"]["metadata"]["data_hex"]


def test_encoder_supports_classic_can_eight_byte_payloads():
    frames = encode_signal_frames(
        timestamp=TEST_TIMESTAMP,
        speed_kmh=20,
        engine_rpm=1200,
        battery_temp_c=30,
        accelerator_percent=20,
        brake_pressure_bar=1,
        is_fd=False,
    )

    assert len(frames) == 5
    assert all(frame["is_fd"] is False for frame in frames)
    assert all(frame["dlc"] <= 8 for frame in frames)


def test_central_tick_ingests_encoded_can_and_other_signals(monkeypatch):
    captured = {}

    def fake_ingest_batch(records):
        captured["records"] = records
        return {
            "status": "success",
            "inserted_signals": sum(r["kind"] == "signal" for r in records),
            "inserted_events": sum(r["kind"] == "event" for r in records),
            "skipped_duplicates": 0,
            "total_inserted": len(records),
        }

    monkeypatch.setattr(
        simulation_engine_module, "ingest_batch", fake_ingest_batch
    )
    engine = SimulationEngine(vehicle_count=2, interval_seconds=1.0)

    result = engine.tick_once()
    records = captured["records"]
    signals = [record for record in records if record["kind"] == "signal"]
    can_signals = [record for record in signals if record["source"] == "can_simulator"]
    other_signals = [record for record in signals if record["source"] == "central_simulator"]

    assert result["status"] == "success"
    assert len(signals) == 24
    assert len(can_signals) == 10  # 5 encoded/decoded CAN signals per vehicle
    assert len(other_signals) == 14  # 7 non-CAN signals per vehicle
    assert len(records) == 24  # tick 1 has no scheduled events

    for record in can_signals:
        metadata = record["metadata"]
        assert metadata["simulated"] is True
        assert metadata["protocol"] == "CAN-FD"
        assert metadata["simulation_tick"] == 1
        assert metadata["simulation_engine"] == "central_simulation_v1"
        assert metadata["arbitration_id"].startswith("0x")
        assert metadata["dlc"] == 8
        assert metadata["data_hex"]

    assert {record["vehicle_id"] for record in can_signals} == {
        "sim_vehicle_001",
        "sim_vehicle_002",
    }
