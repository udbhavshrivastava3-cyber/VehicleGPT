"""Telemetry data access layer for VehicleGPT.

All queries are read-only, parameterized, and aggregate on the SQLite side
so the full telemetry table is never loaded into memory.
"""

import sqlite3
from contextlib import contextmanager
from pathlib import Path

DB_FILE = Path(__file__).resolve().parent.parent / "data" / "vehiclegpt.db"


class TelemetryDataError(Exception):
    """Raised when the telemetry database is missing or cannot be read."""


@contextmanager
def read_connection():
    """Open a short-lived read connection with row access by column name."""
    if not DB_FILE.exists():
        raise TelemetryDataError(
            "Telemetry database file not found. Run 'python backend/import_telemetry.py' once to create it."
        )
    try:
        connection = sqlite3.connect(str(DB_FILE), timeout=5)
    except sqlite3.Error as error:
        raise TelemetryDataError(f"Could not open telemetry database: {error}") from error
    try:
        # Hard read-only guarantee: every query executed through this helper
        # refuses writes, schema changes and pragmas that modify state.
        connection.execute("PRAGMA query_only = ON")
        connection.row_factory = sqlite3.Row
        yield connection
    except sqlite3.Error as error:
        raise TelemetryDataError(f"Telemetry database query failed: {error}") from error
    finally:
        connection.close()


@contextmanager
def write_connection():
    """Read-write connection, used ONLY for the optional chat_history table.
    The telemetry table is never written to by the application.
    """
    if not DB_FILE.exists():
        raise TelemetryDataError(
            "Telemetry database file not found. Run 'python backend/import_telemetry.py' once to create it."
        )
    try:
        connection = sqlite3.connect(str(DB_FILE), timeout=5)
    except sqlite3.Error as error:
        raise TelemetryDataError(f"Could not open telemetry database: {error}") from error
    try:
        connection.row_factory = sqlite3.Row
        yield connection
    except sqlite3.Error as error:
        raise TelemetryDataError(f"Database write failed: {error}") from error
    finally:
        connection.close()


def check_database() -> dict:
    """Lightweight health probe: confirms the table exists and is readable."""
    with read_connection() as connection:
        records = connection.execute(
            "SELECT COUNT(*) FROM telemetry"
        ).fetchone()[0]
        vehicles = connection.execute(
            "SELECT COUNT(DISTINCT vehicle_id) FROM telemetry"
        ).fetchone()[0]
    return {"connected": True, "records": records, "vehicles": vehicles}


def get_stats() -> dict:
    """Global telemetry statistics, computed inside SQLite."""
    with read_connection() as connection:
        row = connection.execute(
            """
            SELECT COUNT(*) AS total_records,
                   COUNT(DISTINCT vehicle_id) AS total_vehicles,
                   ROUND(AVG(speed_kmh), 2) AS average_speed_kmh,
                   ROUND(MIN(speed_kmh), 2) AS minimum_speed_kmh,
                   ROUND(MAX(speed_kmh), 2) AS maximum_speed_kmh,
                   MIN(time_seconds) AS first_time_seconds,
                   MAX(time_seconds) AS last_time_seconds
            FROM telemetry
            """
        ).fetchone()

    total_records = row["total_records"] or 0
    return {
        "total_records": total_records,
        "total_vehicles": row["total_vehicles"] or 0,
        "average_speed_kmh": row["average_speed_kmh"] if total_records else None,
        "minimum_speed_kmh": row["minimum_speed_kmh"] if total_records else None,
        "maximum_speed_kmh": row["maximum_speed_kmh"] if total_records else None,
        "first_time_seconds": row["first_time_seconds"] if total_records else None,
        "last_time_seconds": row["last_time_seconds"] if total_records else None,
    }


def list_vehicles(page: int = 1, page_size: int = 20) -> dict:
    """Paginated vehicle list with per-vehicle basic statistics."""
    offset = (page - 1) * page_size
    with read_connection() as connection:
        total_vehicles = connection.execute(
            "SELECT COUNT(DISTINCT vehicle_id) FROM telemetry"
        ).fetchone()[0]

        rows = connection.execute(
            """
            SELECT vehicle_id,
                   COUNT(*) AS records,
                   ROUND(AVG(speed_kmh), 2) AS average_speed_kmh,
                   ROUND(MAX(speed_kmh), 2) AS maximum_speed_kmh,
                   MAX(time_seconds) AS last_time_seconds
            FROM telemetry
            GROUP BY vehicle_id
            ORDER BY CAST(vehicle_id AS INTEGER), vehicle_id
            LIMIT ? OFFSET ?
            """,
            (page_size, offset),
        ).fetchall()

    items = [
        {
            "vehicle_id": row["vehicle_id"],
            "records": row["records"],
            "average_speed_kmh": row["average_speed_kmh"],
            "maximum_speed_kmh": row["maximum_speed_kmh"],
            "last_time_seconds": row["last_time_seconds"],
        }
        for row in rows
    ]
    total_pages = max(1, (total_vehicles + page_size - 1) // page_size)
    return {
        "page": page,
        "page_size": page_size,
        "total_vehicles": total_vehicles,
        "total_pages": total_pages,
        "items": items,
    }


def get_vehicle(vehicle_id: str) -> dict | None:
    """Statistics for one vehicle, or None when the vehicle has no records."""
    with read_connection() as connection:
        row = connection.execute(
            """
            SELECT COUNT(*) AS records,
                   ROUND(AVG(speed_kmh), 2) AS average_speed_kmh,
                   ROUND(MIN(speed_kmh), 2) AS minimum_speed_kmh,
                   ROUND(MAX(speed_kmh), 2) AS maximum_speed_kmh,
                   ROUND(AVG(acceleration_mps2), 4) AS average_acceleration_mps2,
                   MIN(time_seconds) AS first_time_seconds,
                   MAX(time_seconds) AS last_time_seconds,
                   COUNT(DISTINCT road_id) AS roads_count,
                   COUNT(DISTINCT lane_id) AS lanes_count
            FROM telemetry
            WHERE vehicle_id = ?
            """,
            (vehicle_id,),
        ).fetchone()

    if not row or row["records"] == 0:
        return None

    return {
        "vehicle_id": vehicle_id,
        "records": row["records"],
        "average_speed_kmh": row["average_speed_kmh"],
        "minimum_speed_kmh": row["minimum_speed_kmh"],
        "maximum_speed_kmh": row["maximum_speed_kmh"],
        "average_acceleration_mps2": row["average_acceleration_mps2"],
        "first_time_seconds": row["first_time_seconds"],
        "last_time_seconds": row["last_time_seconds"],
        "roads_count": row["roads_count"],
        "lanes_count": row["lanes_count"],
    }

def get_vehicle_timeseries(vehicle_id: str, limit: int = 2000) -> dict | None:
    """Return chronological recorded SUMO samples for one vehicle.

    Read-only query. The response is capped to keep chart payloads manageable.
    """
    with read_connection() as connection:
        rows = connection.execute(
            """
            SELECT time_seconds,
                   speed_kmh,
                   acceleration_mps2
            FROM telemetry
            WHERE vehicle_id = ?
            ORDER BY time_seconds ASC, id ASC
            LIMIT ?
            """,
            (vehicle_id, limit),
        ).fetchall()

    if not rows:
        return None

    points = [
        {
            "time_seconds": row["time_seconds"],
            "speed_kmh": row["speed_kmh"],
            "acceleration_mps2": row["acceleration_mps2"],
        }
        for row in rows
    ]

    return {
        "vehicle_id": vehicle_id,
        "source": "recorded_sumo_simulation",
        "time_unit": "simulation_seconds",
        "point_count": len(points),
        "points": points,
    }


