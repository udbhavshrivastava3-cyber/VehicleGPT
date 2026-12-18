
"""Simulated CAN/CAN-FD frame generator and decoder for VehicleGPT.

This is a software simulator, not a physical CAN interface.
The frame identifiers and signal scaling below are demo mappings.
"""

import argparse
import json
import math
import struct
import urllib.request
from datetime import datetime, timedelta, timezone


SOURCE = "can_simulator"
DEFAULT_API_URL = "http://127.0.0.1:8000/api/ingest"

# Demo CAN arbitration IDs and signal definitions.
FRAME_SPEED = 0x100
FRAME_RPM = 0x101
FRAME_BATTERY_TEMP = 0x102
FRAME_ACCELERATOR = 0x103
FRAME_BRAKE_PRESSURE = 0x104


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


def make_frame(arbitration_id, payload, timestamp, is_fd=True):
    """Build a simulated CAN frame."""
    if not 0 <= arbitration_id <= 0x7FF:
        raise ValueError("Only 11-bit standard CAN IDs are supported")

    if len(payload) > 64:
        raise ValueError("CAN-FD payload cannot exceed 64 bytes")

    if not is_fd and len(payload) > 8:
        raise ValueError("Classic CAN payload cannot exceed 8 bytes")

    return {
        "timestamp": timestamp,
        "arbitration_id": arbitration_id,
        "data": bytes(payload),
        "dlc": len(payload),
        "is_fd": is_fd,
        "bit_rate_switch": is_fd,
    }


def generate_frames(vehicle_id, count, interval_ms, is_fd):
    """Generate deterministic simulated vehicle CAN frames."""
    start = datetime.now(timezone.utc)
    frames = []

    for i in range(count):
        timestamp = (
            start + timedelta(milliseconds=i * interval_ms)
        ).isoformat(timespec="milliseconds").replace("+00:00", "Z")

        speed = 45.0 + 10.0 * math.sin(i / 3.0)
        rpm = 1500 + i * 35
        battery_temp = 42.0 + i * 0.5
        accelerator = min(100, max(0, int(35 + 10 * math.sin(i / 2))))
        brake_pressure = 0.0 if i % 5 else 2.5

        frames.extend([
            make_frame(
                FRAME_SPEED,
                struct.pack(">H", round(speed * 10)) + bytes(6),
                timestamp, is_fd
            ),
            make_frame(
                FRAME_RPM,
                struct.pack(">H", rpm) + bytes(6),
                timestamp, is_fd
            ),
            make_frame(
                FRAME_BATTERY_TEMP,
                struct.pack(">h", round(battery_temp * 10)) + bytes(6),
                timestamp, is_fd
            ),
            make_frame(
                FRAME_ACCELERATOR,
                bytes([accelerator]) + bytes(7),
                timestamp, is_fd
            ),
            make_frame(
                FRAME_BRAKE_PRESSURE,
                struct.pack(">H", round(brake_pressure * 10)) + bytes(6),
                timestamp, is_fd
            ),
        ])

    return frames


def decode_frame(frame, vehicle_id, scenario_id, extra_metadata=None):
    """Decode a simulated frame into VehicleGPT ingestion records."""
    arbitration_id = frame["arbitration_id"]
    data = frame["data"]

    if len(data) < 2 and arbitration_id != FRAME_ACCELERATOR:
        raise ValueError("Frame payload is too short")

    metadata = {
        "protocol": "CAN-FD" if frame["is_fd"] else "CAN",
        "bus": "simulated_can_bus_0",
        "arbitration_id": f"0x{arbitration_id:03X}",
        "dlc": frame["dlc"],
        "data_hex": data.hex(" ").upper(),
        "bit_rate_switch": frame["bit_rate_switch"],
        "decoder": "vehiclegpt_demo_mapping_v1",
        "simulated": True,
    }
    if extra_metadata is not None:
        if not isinstance(extra_metadata, dict):
            raise ValueError("extra_metadata must be a dictionary")
        metadata.update(extra_metadata)

    definitions = {
        FRAME_SPEED: (
            "vehicle_speed", struct.unpack(">H", data[:2])[0] / 10.0,
            "km/h"
        ),
        FRAME_RPM: (
            "engine_rpm", struct.unpack(">H", data[:2])[0],
            "rpm"
        ),
        FRAME_BATTERY_TEMP: (
            "battery_temperature",
            struct.unpack(">h", data[:2])[0] / 10.0,
            "degC"
        ),
        FRAME_ACCELERATOR: (
            "accelerator_pedal", data[0], "%"
        ),
        FRAME_BRAKE_PRESSURE: (
            "brake_pressure",
            struct.unpack(">H", data[:2])[0] / 10.0,
            "bar"
        ),
    }

    if arbitration_id not in definitions:
        return None

    signal, value, unit = definitions[arbitration_id]

    return {
        "kind": "signal",
        "timestamp": frame["timestamp"],
        "vehicle_id": vehicle_id,
        "signal": signal,
        "value": value,
        "unit": unit,
        "source": SOURCE,
        "quality": "valid",
        "scenario_id": scenario_id,
        "metadata": metadata,
    }


def build_records(vehicle_id, count, interval_ms, is_fd, scenario_id):
    frames = generate_frames(vehicle_id, count, interval_ms, is_fd)
    records = []

    for frame in frames:
        record = decode_frame(frame, vehicle_id, scenario_id)
        if record is not None:
            records.append(record)

    return frames, records


def send_records(api_url, records):
    """POST records to the existing VehicleGPT ingestion endpoint."""
    payload = json.dumps({"records": records}).encode("utf-8")

    request = urllib.request.Request(
        api_url,
        data=payload,
        headers={"Content-Type": "application/json"},
        method="POST",
    )

    with urllib.request.urlopen(request, timeout=30) as response:
        return json.loads(response.read().decode("utf-8"))


def main():
    parser = argparse.ArgumentParser(
        description="Generate and decode simulated CAN/CAN-FD frames."
    )
    parser.add_argument("--vehicle-id", default="can_sim_vehicle_01")
    parser.add_argument("--count", type=int, default=10)
    parser.add_argument("--interval-ms", type=int, default=100)
    parser.add_argument("--scenario-id", default="can_fd_demo_v1")
    parser.add_argument("--api-url", default=DEFAULT_API_URL)
    parser.add_argument(
        "--classic-can",
        action="store_true",
        help="Generate classic CAN frames instead of CAN-FD frames."
    )
    parser.add_argument(
        "--send",
        action="store_true",
        help="Send decoded records to the running VehicleGPT API."
    )
    args = parser.parse_args()

    if not 1 <= args.count <= 100:
        parser.error("--count must be between 1 and 100")

    if args.interval_ms < 1:
        parser.error("--interval-ms must be at least 1")

    frames, records = build_records(
        args.vehicle_id,
        args.count,
        args.interval_ms,
        not args.classic_can,
        args.scenario_id,
    )

    print("VehicleGPT CAN adapter")
    print("Mode:", "CAN-FD" if not args.classic_can else "Classic CAN")
    print("Source:", SOURCE)
    print("Vehicle:", args.vehicle_id)
    print("Scenario:", args.scenario_id)
    print("Frames generated:", len(frames))
    print("Signals decoded:", len(records))
    print("Unique signals:", sorted({r["signal"] for r in records}))

    print("\nFirst decoded record:")
    print(json.dumps(records[0], indent=2))

    if args.send:
        result = send_records(args.api_url, records)
        print("\nAPI ingestion result:")
        print(json.dumps(result, indent=2))
    else:
        print("\nDry run only. Nothing was sent to the database.")
        print("Use --send to submit records to VehicleGPT.")


if __name__ == "__main__":
    main()
