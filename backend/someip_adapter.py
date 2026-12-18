
import argparse
import json
import math
import struct
import sys
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone

SOURCE = "someip_simulator"
DEFAULT_SCENARIO = "someip_demo_v1"
DEFAULT_VEHICLE = "someip_sim_vehicle_01"

SERVICE_ID = 0x1234
CLIENT_ID = 0x0001

PROTOCOL_VERSION = 1
INTERFACE_VERSION = 1
NOTIFICATION = 0x02
RETURN_OK = 0x00

# Event ID: (signal name, unit)
EVENTS = {
    0x8001: ("vehicle_speed", "km/h"),
    0x8002: ("engine_torque", "Nm"),
    0x8003: ("coolant_temperature", "degC"),
}

def make_frame(event_id, value, session_id):
    """Create a simulated SOME/IP notification frame."""

    if event_id not in EVENTS:
        raise ValueError(f"Unknown event ID: {event_id:#06x}")

    if not math.isfinite(value):
        raise ValueError("Signal value must be finite")

    payload = struct.pack("!f", float(value))

    # SOME/IP length counts bytes after the first 8 header bytes.
    length = 8 + len(payload)

    header = struct.pack(
        "!HHIHHBBBB",
        SERVICE_ID,
        event_id,
        length,
        CLIENT_ID,
        session_id,
        PROTOCOL_VERSION,
        INTERFACE_VERSION,
        NOTIFICATION,
        RETURN_OK,
    )

    return header + payload

def parse_frame(frame):
    """Validate and decode a SOME/IP notification frame."""

    if len(frame) < 16:
        raise ValueError("SOME/IP frame is shorter than 16 bytes")

    (
        service_id,
        event_id,
        length,
        client_id,
        session_id,
        protocol_version,
        interface_version,
        message_type,
        return_code,
    ) = struct.unpack("!HHIHHBBBB", frame[:16])

    if length != len(frame) - 8:
        raise ValueError("Invalid SOME/IP length field")

    if protocol_version != PROTOCOL_VERSION:
        raise ValueError("Unsupported SOME/IP protocol version")

    if message_type != NOTIFICATION:
        raise ValueError("Frame is not a SOME/IP notification")

    if return_code != RETURN_OK:
        raise ValueError("SOME/IP notification returned an error")

    if service_id != SERVICE_ID or event_id not in EVENTS:
        raise ValueError("Unknown SOME/IP service or event")

    if len(frame[16:]) != 4:
        raise ValueError("Expected a 4-byte float payload")

    value = struct.unpack("!f", frame[16:])[0]

    if not math.isfinite(value):
        raise ValueError("Decoded signal value is not finite")

    signal, unit = EVENTS[event_id]

    metadata = {
        "protocol": "SOME/IP",
        "transport": "simulated_service_event",
        "service_id": f"0x{service_id:04X}",
        "event_id": f"0x{event_id:04X}",
        "client_id": f"0x{client_id:04X}",
        "session_id": session_id,
        "protocol_version": protocol_version,
        "interface_version": interface_version,
        "message_type": "NOTIFICATION",
        "message_type_code": message_type,
        "return_code": return_code,
        "payload_hex": frame[16:].hex().upper(),
        "decoder": "vehiclegpt_someip_demo_v1",
        "simulated": True,
    }

    return signal, value, unit, metadata

def generate_frames(count, interval_ms):
    """Generate deterministic simulated SOME/IP event notifications."""

    now = datetime.now(timezone.utc)
    frames = []

    for i in range(count):
        timestamp = (
            now - timedelta(milliseconds=(count - 1 - i) * interval_ms)
        ).isoformat(timespec="milliseconds").replace("+00:00", "Z")

        values = {
            0x8001: 40.0 + 5.0 * math.sin(i / 2),
            0x8002: 180.0 + 10.0 * math.sin(i / 3),
            0x8003: 88.0 + 0.4 * i,
        }

        for event_index, (event_id, value) in enumerate(values.items()):
            session_id = i * len(EVENTS) + event_index + 1

            frame = make_frame(event_id, value, session_id)

            frames.append({
                "timestamp": timestamp,
                "frame": frame,
            })

    return frames

def build_records(frames, vehicle_id, scenario_id):
    """Decode frames and convert them into VehicleGPT ingestion records."""

    records = []

    for item in frames:
        signal, value, unit, metadata = parse_frame(item["frame"])

        records.append({
            "kind": "signal",
            "timestamp": item["timestamp"],
            "vehicle_id": vehicle_id,
            "signal": signal,
            "value": value,
            "unit": unit,
            "source": SOURCE,
            "quality": "valid",
            "scenario_id": scenario_id,
            "metadata": metadata,
        })

    return records

def send_records(records, api_url):
    """Send normalized records to the existing VehicleGPT ingestion API."""

    payload = json.dumps({"records": records}).encode("utf-8")

    request = urllib.request.Request(
        api_url,
        data=payload,
        headers={"Content-Type": "application/json"},
        method="POST",
    )

    try:
        with urllib.request.urlopen(request, timeout=15) as response:
            result = json.loads(response.read().decode("utf-8"))
            print("\nAPI RESPONSE:")
            print(json.dumps(result, indent=2))
            return result

    except urllib.error.HTTPError as error:
        print(f"API HTTP error: {error.code}")
        print(error.read().decode("utf-8", errors="replace"))
        raise

    except urllib.error.URLError as error:
        print(f"Could not connect to VehicleGPT API: {error.reason}")
        raise

def main():
    parser = argparse.ArgumentParser(
        description="VehicleGPT simulated SOME/IP adapter"
    )

    parser.add_argument("--count", type=int, default=10)
    parser.add_argument("--interval-ms", type=int, default=100)
    parser.add_argument("--vehicle-id", default=DEFAULT_VEHICLE)
    parser.add_argument("--scenario-id", default=DEFAULT_SCENARIO)
    parser.add_argument(
        "--api-url",
        default="http://127.0.0.1:8000/api/ingest",
    )
    parser.add_argument(
        "--send",
        action="store_true",
        help="Send decoded records to VehicleGPT",
    )

    args = parser.parse_args()

    if not 1 <= args.count <= 166:
        parser.error("--count must be between 1 and 166")

    if args.interval_ms < 0:
        parser.error("--interval-ms cannot be negative")

    frames = generate_frames(args.count, args.interval_ms)
    records = build_records(
        frames,
        args.vehicle_id,
        args.scenario_id,
    )

    print("VehicleGPT SOME/IP Adapter")
    print("--------------------------")
    print("Protocol: SOME/IP")
    print("Transport: Simulated service-event notifications")
    print(f"Service ID: 0x{SERVICE_ID:04X}")
    print(f"Frames generated: {len(frames)}")
    print(f"Decoded signals: {len(records)}")
    print(f"Unique signals: {len(EVENTS)}")
    print(f"Vehicle ID: {args.vehicle_id}")
    print(f"Scenario ID: {args.scenario_id}")

    print("\nSIGNAL SUMMARY:")

    for signal_name, unit in EVENTS.values():
        matching = [
            record for record in records
            if record["signal"] == signal_name
        ]

        values = [record["value"] for record in matching]

        print(
            f"{signal_name}: "
            f"{len(values)} records, "
            f"min={min(values):.2f}, "
            f"max={max(values):.2f} {unit}"
        )

    print("\nFIRST DECODED RECORD:")
    print(json.dumps(records[0], indent=2))

    if args.send:
        send_records(records, args.api_url)
    else:
        print("\nDry run only; no records sent.")
        print("Use --send to ingest these records into VehicleGPT.")

if __name__ == "__main__":
    main()