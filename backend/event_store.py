
import json
import sqlite3
from pathlib import Path

DB_PATH = Path(__file__).resolve().parent.parent / "data" / "vehiclegpt.db"


def get_connection():
    conn = sqlite3.connect(str(DB_PATH), timeout=10)
    conn.row_factory = sqlite3.Row
    return conn


def initialize_schema():
    """Create the vehicle event and signal tables without modifying telemetry."""
    with get_connection() as conn:
        conn.executescript("""
            CREATE TABLE IF NOT EXISTS vehicle_events (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                timestamp TEXT NOT NULL,
                vehicle_id TEXT NOT NULL,
                event_type TEXT NOT NULL,
                severity TEXT NOT NULL DEFAULT 'info',
                source TEXT NOT NULL,
                details_json TEXT NOT NULL DEFAULT '{}',
                scenario_id TEXT
            );

            CREATE INDEX IF NOT EXISTS idx_events_vehicle_time
            ON vehicle_events(vehicle_id, timestamp);

            CREATE INDEX IF NOT EXISTS idx_events_type_time
            ON vehicle_events(event_type, timestamp);

            CREATE TABLE IF NOT EXISTS vehicle_signals (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                timestamp TEXT NOT NULL,
                vehicle_id TEXT NOT NULL,
                signal TEXT NOT NULL,
                value REAL NOT NULL,
                unit TEXT NOT NULL,
                source TEXT NOT NULL,
                quality TEXT NOT NULL DEFAULT 'valid',
                scenario_id TEXT,
                metadata_json TEXT NOT NULL DEFAULT '{}'
            );

            CREATE INDEX IF NOT EXISTS idx_signals_vehicle_name_time
            ON vehicle_signals(vehicle_id, signal, timestamp);

            CREATE INDEX IF NOT EXISTS idx_signals_time
            ON vehicle_signals(timestamp);
        """)
        columns = {
            row["name"]
            for row in conn.execute(
                "PRAGMA table_info(vehicle_signals)"
            ).fetchall()
        }

        if "metadata_json" not in columns:
            conn.execute(
                """
                ALTER TABLE vehicle_signals
                ADD COLUMN metadata_json TEXT NOT NULL DEFAULT '{}'
                """
            )


def add_event(
    timestamp,
    vehicle_id,
    event_type,
    severity="info",
    source="unknown",
    details=None,
    scenario_id=None,
):
    with get_connection() as conn:
        cursor = conn.execute(
            """
            INSERT INTO vehicle_events (
                timestamp, vehicle_id, event_type, severity,
                source, details_json, scenario_id
            ) VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                timestamp,
                vehicle_id,
                event_type,
                severity,
                source,
                json.dumps(details or {}),
                scenario_id,
            ),
        )
        return cursor.lastrowid


def add_signal(
    timestamp,
    vehicle_id,
    signal,
    value,
    unit,
    source="unknown",
    quality="valid",
    scenario_id=None,
):
    with get_connection() as conn:
        cursor = conn.execute(
            """
            INSERT INTO vehicle_signals (
                timestamp, vehicle_id, signal, value, unit,
                source, quality, scenario_id
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                timestamp,
                vehicle_id,
                signal,
                value,
                unit,
                source,
                quality,
                scenario_id,
            ),
        )
        return cursor.lastrowid


def search_events(
    vehicle_id=None,
    event_type=None,
    start_time=None,
    end_time=None,
    limit=100,
):
    limit = max(1, min(int(limit), 1000))
    clauses = []
    params = []

    if vehicle_id is not None:
        clauses.append("vehicle_id = ?")
        params.append(vehicle_id)

    if event_type is not None:
        clauses.append("event_type = ?")
        params.append(event_type)

    if start_time is not None:
        clauses.append("timestamp >= ?")
        params.append(start_time)

    if end_time is not None:
        clauses.append("timestamp <= ?")
        params.append(end_time)

    where = " WHERE " + " AND ".join(clauses) if clauses else ""

    with get_connection() as conn:
        rows = conn.execute(
            f"""
            SELECT id, timestamp, vehicle_id, event_type, severity,
                   source, details_json, scenario_id
            FROM vehicle_events
            {where}
            ORDER BY timestamp DESC, id DESC
            LIMIT ?
            """,
            (*params, limit),
        ).fetchall()

    results = []
    for row in rows:
        item = dict(row)
        try:
            item["details"] = json.loads(item.pop("details_json"))
        except (TypeError, json.JSONDecodeError):
            item["details"] = {}
        results.append(item)

    return results


def search_signals(
    vehicle_id,
    signal,
    start_time=None,
    end_time=None,
    limit=1000,
):
    limit = max(1, min(int(limit), 10000))
    clauses = ["vehicle_id = ?", "signal = ?"]
    params = [vehicle_id, signal]

    if start_time is not None:
        clauses.append("timestamp >= ?")
        params.append(start_time)

    if end_time is not None:
        clauses.append("timestamp <= ?")
        params.append(end_time)

    with get_connection() as conn:
        rows = conn.execute(
            f"""
            SELECT timestamp, vehicle_id, signal, value, unit,
                   source, quality, scenario_id
            FROM vehicle_signals
            WHERE {" AND ".join(clauses)}
            ORDER BY timestamp ASC, id ASC
            LIMIT ?
            """,
            (*params, limit),
        ).fetchall()

    return [dict(row) for row in rows]
