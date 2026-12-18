
"""Validated, transactional ingestion for VehicleGPT."""

import json
import math
import sqlite3
from datetime import datetime, timezone

from backend.event_store import DB_PATH, initialize_schema


def normalize_timestamp(value):
    """Require an ISO-8601 timestamp with an explicit timezone."""
    if not isinstance(value, str) or not value.strip():
        raise ValueError("timestamp must be a non-empty ISO-8601 string")

    try:
        parsed = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
    except ValueError as exc:
        raise ValueError("timestamp must be valid ISO-8601") from exc

    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise ValueError("timestamp must include a timezone")

    return (
        parsed.astimezone(timezone.utc)
        .isoformat(timespec="milliseconds")
        .replace("+00:00", "Z")
    )


def validate_record(record):
    """Validate and normalize one signal or event."""
    if not isinstance(record, dict):
        raise ValueError("each record must be a dictionary")

    kind = record.get("kind")
    if kind not in {"signal", "event"}:
        raise ValueError("kind must be 'signal' or 'event'")

    timestamp = normalize_timestamp(record.get("timestamp"))

    vehicle_id = record.get("vehicle_id")
    source = record.get("source")

    if (
        not isinstance(vehicle_id, (str, int))
        or isinstance(vehicle_id, bool)
        or not str(vehicle_id).strip()
    ):
        raise ValueError("vehicle_id must be a non-empty string or integer")

    if not isinstance(source, str) or not source.strip():
        raise ValueError("source must be a non-empty string")

    vehicle_id = str(vehicle_id).strip()
    source = source.strip()

    scenario_id = record.get("scenario_id")
    if scenario_id is not None and not isinstance(scenario_id, str):
        raise ValueError("scenario_id must be a string or None")

    if kind == "signal":
        signal = record.get("signal")
        unit = record.get("unit")
        quality = record.get("quality", "valid")
        value = record.get("value")
        metadata = record.get("metadata", {})

        if not isinstance(signal, str) or not signal.strip():
            raise ValueError("signal must be a non-empty string")

        if not isinstance(unit, str) or not unit.strip():
            raise ValueError("unit must be a non-empty string")

        if not isinstance(quality, str) or not quality.strip():
            raise ValueError("quality must be a non-empty string")

        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise ValueError("signal value must be numeric")

        value = float(value)
        if not math.isfinite(value):
            raise ValueError("signal value must be finite")

        if not isinstance(metadata, dict):
            raise ValueError("metadata must be a dictionary")

        try:
            json.dumps(metadata, allow_nan=False)
        except (TypeError, ValueError) as exc:
            raise ValueError(
                "metadata must contain valid JSON values"
            ) from exc

        return {
            "kind": "signal",
            "timestamp": timestamp,
            "vehicle_id": vehicle_id,
            "signal": signal.strip(),
            "value": value,
            "unit": unit.strip(),
            "source": source,
            "quality": quality.strip(),
            "scenario_id": scenario_id,
            "metadata": metadata,
        }

    event_type = record.get("event_type")
    severity = record.get("severity", "info")
    details = record.get("details", {})

    if not isinstance(event_type, str) or not event_type.strip():
        raise ValueError("event_type must be a non-empty string")

    if not isinstance(severity, str) or not severity.strip():
        raise ValueError("severity must be a non-empty string")

    if not isinstance(details, dict):
        raise ValueError("details must be a dictionary")

    try:
        json.dumps(details, allow_nan=False)
    except (TypeError, ValueError) as exc:
        raise ValueError("details must contain valid JSON values") from exc

    return {
        "kind": "event",
        "timestamp": timestamp,
        "vehicle_id": vehicle_id,
        "event_type": event_type.strip(),
        "severity": severity.strip(),
        "source": source,
        "details": details,
        "scenario_id": scenario_id,
    }


def ingest_batch(records):
    """Validate a batch, then insert it atomically."""
    if not isinstance(records, list) or not records:
        raise ValueError("records must be a non-empty list")

    normalized = [validate_record(record) for record in records]

    initialize_schema()
    connection = sqlite3.connect(str(DB_PATH), timeout=10)

    try:
        cursor = connection.execute("BEGIN IMMEDIATE")

        signal_count = 0
        event_count = 0
        duplicate_count = 0

        for record in normalized:
            if record["kind"] == "signal":
                connection.execute(
                    """
                    INSERT OR IGNORE INTO vehicle_signals (
                        timestamp, vehicle_id, signal, value, unit,
                        source, quality, scenario_id, metadata_json
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        record["timestamp"],
                        record["vehicle_id"],
                        record["signal"],
                        record["value"],
                        record["unit"],
                        record["source"],
                        record["quality"],
                        record["scenario_id"],
                        json.dumps(record["metadata"], allow_nan=False),
                    ),
                )
                if connection.execute("SELECT changes()").fetchone()[0] == 1:
                        signal_count += 1
                else:
                        duplicate_count += 1

            else:
                connection.execute(
                    """
                    INSERT INTO vehicle_events (
                        timestamp, vehicle_id, event_type, severity,
                        source, details_json, scenario_id
                    ) VALUES (?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        record["timestamp"],
                        record["vehicle_id"],
                        record["event_type"],
                        record["severity"],
                        record["source"],
                        json.dumps(record["details"], allow_nan=False),
                        record["scenario_id"],
                    ),
                )
                event_count += 1

        connection.commit()

        return {
            "status": "success",
            "inserted_signals": signal_count,
            "inserted_events": event_count,
            "skipped_duplicates": duplicate_count,
            "total_inserted": signal_count + event_count,
        }

    except Exception:
        connection.rollback()
        raise

    finally:
        connection.close()
