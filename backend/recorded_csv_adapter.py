import argparse
import csv
import json
import math
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_CSV = ROOT / "data" / "vehicle_telemetry.csv"
DEFAULT_URL = "http://127.0.0.1:8000/api/ingest"
MAX_BATCH_SIZE = 500

SIGNAL_COLUMNS = (
    ("speed_kmh", "vehicle_speed", "km/h"),
    ("speed_mps", "vehicle_speed_mps", "m/s"),
    ("acceleration_mps2", "acceleration", "m/s^2"),
)


def parse_start_time(value):
    """Parse an explicit timezone-aware simulation start time."""
    if not value:
        return None

    try:
        parsed = datetime.fromisoformat(
            value.strip().replace("Z", "+00:00")
        )
    except ValueError as exc:
        raise ValueError(
            "Invalid --start-time; use ISO-8601 format"
        ) from exc

    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise ValueError(
            "--start-time must include a timezone, such as Z"
        )

    return parsed.astimezone(timezone.utc)


def convert_row(
    row,
    start_time=None,
    source="recorded_csv",
    scenario_id="recorded_csv_vehicle_telemetry_v1",
):
    """Convert a CSV row to signals with preserved simulation metadata."""

    vehicle_id = (row.get("vehicle_id") or "").strip()

    if not vehicle_id:
        raise ValueError("CSV row has no vehicle_id")

    try:
        simulation_time = float(row["time_seconds"])
    except (KeyError, TypeError, ValueError) as exc:
        raise ValueError("Invalid time_seconds") from exc

    if not math.isfinite(simulation_time) or simulation_time < 0:
        raise ValueError(
            "time_seconds must be finite and non-negative"
        )

    metadata = {
        "simulation_time_seconds": simulation_time,
        "x": float(row["x"]) if row.get("x") else None,
        "y": float(row["y"]) if row.get("y") else None,
        "road_id": row.get("road_id"),
        "lane_id": row.get("lane_id"),
        "timestamp_semantics": (
            "simulation_epoch_plus_elapsed_seconds"
            if start_time
            else "simulation_elapsed_time_only"
        ),
        "simulation_epoch_anchor": (
            start_time.isoformat(timespec="milliseconds").replace(
                "+00:00", "Z"
            )
            if start_time
            else None
        ),
    }

    # Do not invent a real-world date if no start time was supplied.
    timestamp = None

    if start_time is not None:
        timestamp = (
            start_time + timedelta(seconds=simulation_time)
        ).isoformat(timespec="milliseconds").replace("+00:00", "Z")

    records = []

    for column, signal, unit in SIGNAL_COLUMNS:
        raw = row.get(column)

        if raw is None or raw == "":
            continue

        try:
            value = float(raw)
        except (TypeError, ValueError) as exc:
            raise ValueError(
                f"Invalid numeric value for {column}"
            ) from exc

        if not math.isfinite(value):
            raise ValueError(f"{column} must be finite")

        record = {
            "kind": "signal",
            "vehicle_id": vehicle_id,
            "signal": signal,
            "value": value,
            "unit": unit,
            "source": source,
            "quality": "valid",
            "scenario_id": scenario_id,
            "metadata": metadata,
        }

        if timestamp is not None:
            record["timestamp"] = timestamp

        records.append(record)

    return records, metadata, timestamp


def send_batch(url, records):
    payload = json.dumps({"records": records}).encode("utf-8")

    request = urllib.request.Request(
        url,
        data=payload,
        headers={"Content-Type": "application/json"},
        method="POST",
    )

    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            return json.loads(response.read().decode("utf-8"))

    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", errors="replace")
        raise RuntimeError(
            f"API returned HTTP {exc.code}: {body}"
        ) from exc


def main():
    parser = argparse.ArgumentParser(
        description="Preview or ingest recorded/simulated vehicle telemetry."
    )

    parser.add_argument("--csv", type=Path, default=DEFAULT_CSV)
    parser.add_argument("--url", default=DEFAULT_URL)
    parser.add_argument("--limit", type=int, default=5)

    parser.add_argument(
        "--start-time",
        help="Timezone-aware simulation epoch, e.g. 2000-01-01T00:00:00Z",
    )

    parser.add_argument(
        "--scenario-id",
        default="recorded_csv_vehicle_telemetry_v1",
        help="Scenario ID used to identify this import",
    )

    parser.add_argument(
        "--batch-size",
        type=int,
        default=500,
        help="Maximum signal records per API request (1-500)",
    )

    parser.add_argument("--ingest", action="store_true")

    args = parser.parse_args()

    if args.limit < 1:
        parser.error("--limit must be at least 1")

    if not 1 <= args.batch_size <= MAX_BATCH_SIZE:
        parser.error("--batch-size must be between 1 and 500")

    if not args.csv.is_file():
        parser.error(f"CSV file not found: {args.csv}")

    try:
        start_time = parse_start_time(args.start_time)
    except ValueError as exc:
        parser.error(str(exc))

    if args.ingest and start_time is None:
        parser.error(
            "--ingest requires --start-time to avoid "
            "inventing timestamps for elapsed simulation time"
        )

    row_count = 0
    signal_count = 0
    pending = []
    batch_count = 0

    with args.csv.open(
        "r", encoding="utf-8-sig", newline=""
    ) as file:

        reader = csv.DictReader(file)

        required = {
            "time_seconds",
            "vehicle_id",
            "speed_mps",
            "speed_kmh",
            "acceleration_mps2",
            "x",
            "y",
            "road_id",
            "lane_id",
        }

        missing = required - set(reader.fieldnames or [])

        if missing:
            parser.error(
                f"Missing CSV columns: {sorted(missing)}"
            )

        for row in reader:

            if row_count >= args.limit:
                break

            records, metadata, timestamp = convert_row(
                row,
                start_time=start_time,
                scenario_id=args.scenario_id,
            )

            row_count += 1
            signal_count += len(records)

            if row_count <= 3:
                print("Preview row:", row_count)
                print("Timestamp:", timestamp or "(not assigned)")
                print("Metadata:", json.dumps(metadata))
                print("Signals:", json.dumps(records, indent=2))

            if args.ingest:
                pending.extend(records)

                while len(pending) >= args.batch_size:
                    batch = pending[:args.batch_size]

                    result = send_batch(args.url, batch)
                    batch_count += 1

                    print(
                        f"Batch {batch_count}:",
                        result,
                    )

                    pending = pending[args.batch_size:]

    if args.ingest and pending:
        result = send_batch(args.url, pending)
        batch_count += 1

        print(f"Batch {batch_count}:", result)

    print("\n========== IMPORT SUMMARY ==========")
    print("CSV rows processed:", row_count)
    print("Signal records prepared:", signal_count)
    print("Scenario ID:", args.scenario_id)
    print("Batch size:", args.batch_size)
    print("API batches:", batch_count)
    print("Mode:", "INGEST" if args.ingest else "DRY RUN")

    if not args.ingest:
        print("Nothing was written to the database.")


if __name__ == "__main__":
    main()
