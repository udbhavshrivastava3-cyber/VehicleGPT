"""Safely connect VehicleGPT's central simulator to the virtual CAN adapter.

Run this script from D:\\VehicleGPT (or place it in that project root):
    python apply_virtual_can_integration.py

It creates timestamped backups, patches only backend/can_adapter.py and
backend/simulation_engine.py, and creates tests/test_can_simulation.py.
It does not connect to hardware, modify the database, or change app.py.
"""
from __future__ import annotations

from datetime import datetime
from pathlib import Path
import sys


ROOT = Path(__file__).resolve().parent
CAN_PATH = ROOT / "backend" / "can_adapter.py"
ENGINE_PATH = ROOT / "backend" / "simulation_engine.py"
TEST_PATH = ROOT / "tests" / "test_can_simulation.py"


def fail(message: str) -> None:
    print(f"ERROR: {message}", file=sys.stderr)
    raise SystemExit(1)


def replace_once(source: str, old: str, new: str, description: str) -> str:
    count = source.count(old)
    if count != 1:
        fail(
            f"Expected exactly one occurrence of {description}; found {count}. "
            "No files have been changed."
        )
    return source.replace(old, new, 1)


def main() -> None:
    if not CAN_PATH.is_file() or not ENGINE_PATH.is_file():
        fail(
            "Place this script in the VehicleGPT project root, alongside "
            "the backend and tests folders."
        )
    if not (ROOT / "tests").is_dir():
        fail("The tests folder was not found. No files have been changed.")
    if TEST_PATH.exists():
        fail(
            "tests/test_can_simulation.py already exists. It was not overwritten; "
            "inspect it first or rename it before running this patch."
        )

    can_source = CAN_PATH.read_text(encoding="utf-8")
    engine_source = ENGINE_PATH.read_text(encoding="utf-8")

    # Add a timestamp-aware encoder while retaining the existing CLI generator.
    can_anchor = "FRAME_BRAKE_PRESSURE = 0x104\n\n\n"
    can_helper = '''FRAME_BRAKE_PRESSURE = 0x104


def encode_signal_frames(
    timestamp,
    speed_kmh,
    engine_rpm,
    battery_temp_c,
    accelerator_percent,
    brake_pressure_bar,
    is_fd=True,
):
    """Encode one synchronized set of five virtual CAN/CAN-FD frames.

    All frames share the supplied timestamp. The scaling is the demo mapping
    used by decode_frame: speed x10, temperature x10, accelerator x1 and
    brake pressure x10. Payloads are eight bytes in both modes.
    """
    def bounded(name, value, minimum, maximum):
        if isinstance(value, bool):
            raise ValueError(f"{name} must be numeric")
        try:
            numeric = float(value)
        except (TypeError, ValueError) as exc:
            raise ValueError(f"{name} must be numeric") from exc
        if not math.isfinite(numeric):
            raise ValueError(f"{name} must be finite")
        return min(maximum, max(minimum, numeric))

    speed_raw = int(round(bounded("speed_kmh", speed_kmh, 0.0, 6553.5) * 10))
    rpm_raw = int(round(bounded("engine_rpm", engine_rpm, 0.0, 65535.0)))
    temperature_raw = int(
        round(bounded("battery_temp_c", battery_temp_c, -3276.8, 3276.7) * 10)
    )
    accelerator_raw = int(
        round(bounded("accelerator_percent", accelerator_percent, 0.0, 100.0))
    )
    brake_raw = int(
        round(bounded("brake_pressure_bar", brake_pressure_bar, 0.0, 6553.5) * 10)
    )

    return [
        make_frame(
            FRAME_SPEED, struct.pack(">H", speed_raw) + bytes(6), timestamp, is_fd
        ),
        make_frame(
            FRAME_RPM, struct.pack(">H", rpm_raw) + bytes(6), timestamp, is_fd
        ),
        make_frame(
            FRAME_BATTERY_TEMP,
            struct.pack(">h", temperature_raw) + bytes(6),
            timestamp,
            is_fd,
        ),
        make_frame(
            FRAME_ACCELERATOR, bytes([accelerator_raw]) + bytes(7), timestamp, is_fd
        ),
        make_frame(
            FRAME_BRAKE_PRESSURE,
            struct.pack(">H", brake_raw) + bytes(6),
            timestamp,
            is_fd,
        ),
    ]


'''
    can_source = replace_once(
        can_source, can_anchor, can_helper, "CAN frame ID declarations"
    )
    can_source = replace_once(
        can_source,
        "def decode_frame(frame, vehicle_id, scenario_id):",
        "def decode_frame(frame, vehicle_id, scenario_id, extra_metadata=None):",
        "decode_frame function signature",
    )
    metadata_anchor = '''        "decoder": "vehiclegpt_demo_mapping_v1",
        "simulated": True,
    }

    definitions = {
'''
    metadata_replacement = '''        "decoder": "vehiclegpt_demo_mapping_v1",
        "simulated": True,
    }
    if extra_metadata is not None:
        if not isinstance(extra_metadata, dict):
            raise ValueError("extra_metadata must be a dictionary")
        metadata.update(extra_metadata)

    definitions = {
'''
    can_source = replace_once(
        can_source,
        metadata_anchor,
        metadata_replacement,
        "CAN decoder metadata block",
    )

    # Import the existing encoder/decoder into the central engine.
    engine_source = replace_once(
        engine_source,
        "from backend.ingestion_service import ingest_batch\n",
        "from backend.can_adapter import decode_frame, encode_signal_frames\n"
        "from backend.ingestion_service import ingest_batch\n",
        "simulation engine ingestion import",
    )

    method_anchor = "    def tick_once(self):\n"
    if engine_source.count(method_anchor) != 1:
        fail(
            "Expected exactly one tick_once method. No files have been changed."
        )
    method_start = engine_source.index(method_anchor)
    new_tick_method = '''    def tick_once(self):
        """Generate encoded virtual CAN frames and ingest decoded telemetry."""
        with self._tick_lock:
            with self._lock:
                self._tick += 1
                tick = self._tick
                vehicle_count = self.vehicle_count

            timestamp = datetime.now(timezone.utc).isoformat(
                timespec="milliseconds"
            ).replace("+00:00", "Z")

            records = []

            for index in range(1, vehicle_count + 1):
                vehicle_id = f"sim_vehicle_{index:03d}"
                phase = tick * 0.15 + index

                speed = max(0.0, min(120.0, 45.0 + 20.0 * math.sin(phase)))
                rpm = max(700.0, 850.0 + speed * 55.0)
                acceleration = 3.0 * math.cos(phase)
                pedal = max(0.0, min(100.0, 45.0 + 35.0 * math.sin(phase)))
                brake_percent = max(
                    0.0, min(100.0, 20.0 - 20.0 * math.sin(phase))
                )
                battery_temperature = 28.0 + 4.0 * math.sin(phase / 5)
                brake_pressure_bar = brake_percent * 0.05

                # Five real software-encoded frames replace the five former
                # CAN placeholder records. The decoder stores their payloads.
                frames = encode_signal_frames(
                    timestamp=timestamp,
                    speed_kmh=speed,
                    engine_rpm=rpm,
                    battery_temp_c=battery_temperature,
                    accelerator_percent=pedal,
                    brake_pressure_bar=brake_pressure_bar,
                    is_fd=True,
                )
                for frame in frames:
                    decoded = decode_frame(
                        frame,
                        vehicle_id,
                        self.SCENARIO_ID,
                        extra_metadata={
                            "simulation_tick": tick,
                            "simulation_engine": self.SCENARIO_ID,
                        },
                    )
                    if decoded is not None:
                        records.append(decoded)

                # Retain the seven non-CAN signals from the existing simulator.
                other_signals = [
                    ("acceleration", acceleration, "m/s2", "SENSOR", None),
                    ("engine_torque", 100.0 + speed * 2.0, "Nm", "SOMEIP", "0x8002"),
                    (
                        "coolant_temperature",
                        85.0 + 5.0 * math.sin(phase / 4),
                        "degC",
                        "SOMEIP",
                        "0x8003",
                    ),
                    (
                        "state_of_charge",
                        max(0.0, 90.0 - tick * 0.002),
                        "%",
                        "CAN_FD",
                        None,
                    ),
                    (
                        "steering_angle",
                        15.0 * math.sin(phase / 2),
                        "degrees",
                        "SENSOR",
                        None,
                    ),
                    (
                        "gear",
                        float(min(6, max(1, int(speed / 20) + 1))),
                        "gear",
                        "CAN",
                        None,
                    ),
                    (
                        "fuel_efficiency",
                        max(2.0, 15.0 - speed * 0.08),
                        "km/L",
                        "SENSOR",
                        None,
                    ),
                ]

                for signal, value, unit, protocol, frame_id in other_signals:
                    records.append({
                        "kind": "signal",
                        "timestamp": timestamp,
                        "vehicle_id": vehicle_id,
                        "signal": signal,
                        "value": value,
                        "unit": unit,
                        "source": self.SOURCE,
                        "quality": "valid",
                        "scenario_id": self.SCENARIO_ID,
                        "metadata": {
                            "simulated": True,
                            "simulation_tick": tick,
                            "protocol": protocol,
                            "frame_id": frame_id,
                            "description": "Software-generated telemetry",
                        },
                    })

                # Simulated ADAS/camera detection event; no real camera feed.
                if tick % 10 == 0:
                    records.append({
                        "kind": "event",
                        "timestamp": timestamp,
                        "vehicle_id": vehicle_id,
                        "event_type": "simulated_object_detection",
                        "severity": "info",
                        "source": self.SOURCE,
                        "scenario_id": self.SCENARIO_ID,
                        "details": {
                            "simulated": True,
                            "object": "pedestrian",
                            "confidence": 0.94,
                            "distance_m": 18.5,
                            "camera_source": "virtual_camera",
                        },
                    })

                # Simulated diagnostic event.
                if tick % 15 == 0:
                    records.append({
                        "kind": "event",
                        "timestamp": timestamp,
                        "vehicle_id": vehicle_id,
                        "event_type": "simulated_diagnostic_check",
                        "severity": "info",
                        "source": self.SOURCE,
                        "scenario_id": self.SCENARIO_ID,
                        "details": {
                            "simulated": True,
                            "diagnostic_code": "SIM-P0001",
                            "description": "Synthetic diagnostic check",
                        },
                    })

            # Maximum batch: 20 vehicles x (12 signals + 2 events) = 280.
            result = ingest_batch(records)

            with self._lock:
                self._last_result = result

            return result
'''
    engine_source = engine_source[:method_start] + new_tick_method

    # Unit tests monkeypatch ingest_batch; they do not write to SQLite.
    test_source = r'''"""Tests for the virtual CAN integration in the central simulator."""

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
'''

    # All checks passed; now create backups and write the three changed files.
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    can_backup = CAN_PATH.with_name(f"can_adapter.py.before_virtual_can_{stamp}.bak")
    engine_backup = ENGINE_PATH.with_name(
        f"simulation_engine.py.before_virtual_can_{stamp}.bak"
    )
    can_backup.write_text(CAN_PATH.read_text(encoding="utf-8"), encoding="utf-8")
    engine_backup.write_text(ENGINE_PATH.read_text(encoding="utf-8"), encoding="utf-8")

    CAN_PATH.write_text(can_source, encoding="utf-8", newline="\n")
    ENGINE_PATH.write_text(engine_source, encoding="utf-8", newline="\n")
    TEST_PATH.write_text(test_source, encoding="utf-8", newline="\n")

    print("Virtual CAN integration patch applied.")
    print(f"Backup: {can_backup.name}")
    print(f"Backup: {engine_backup.name}")
    print(f"Created: {TEST_PATH.relative_to(ROOT)}")
    print("Database and app.py were not modified.")
    print("Next: python -m pytest tests/test_can_simulation.py -q")


if __name__ == "__main__":
    main()
