import csv
import sqlite3
from pathlib import Path

PROJECT_DIR = Path(__file__).resolve().parent.parent
CSV_FILE = PROJECT_DIR / "data" / "vehicle_telemetry.csv"
DB_FILE = PROJECT_DIR / "data" / "vehiclegpt.db"

if not CSV_FILE.exists():
    raise FileNotFoundError(f"Telemetry CSV not found: {CSV_FILE}")

DB_FILE.parent.mkdir(parents=True, exist_ok=True)

connection = sqlite3.connect(DB_FILE)

try:
    connection.execute("""
        CREATE TABLE IF NOT EXISTS telemetry (
            id INTEGER PRIMARY KEY,
            time_seconds REAL NOT NULL,
            vehicle_id TEXT NOT NULL,
            x REAL,
            y REAL,
            speed_mps REAL,
            speed_kmh REAL,
            acceleration_mps2 REAL,
            road_id TEXT,
            lane_id TEXT
        )
    """)

    connection.execute("DELETE FROM telemetry")

    with CSV_FILE.open("r", newline="", encoding="utf-8") as csvfile:
        reader = csv.DictReader(csvfile)
        batch = []

        for row in reader:
            batch.append((
                float(row["time_seconds"]),
                row["vehicle_id"],
                float(row["x"]),
                float(row["y"]),
                float(row["speed_mps"]),
                float(row["speed_kmh"]),
                float(row["acceleration_mps2"]),
                row["road_id"],
                row["lane_id"],
            ))

            if len(batch) >= 5000:
                connection.executemany("""
                    INSERT INTO telemetry (
                        time_seconds, vehicle_id, x, y,
                        speed_mps, speed_kmh, acceleration_mps2,
                        road_id, lane_id
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """, batch)
                batch.clear()

        if batch:
            connection.executemany("""
                INSERT INTO telemetry (
                    time_seconds, vehicle_id, x, y,
                    speed_mps, speed_kmh, acceleration_mps2,
                    road_id, lane_id
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, batch)

    connection.execute("""
        CREATE INDEX IF NOT EXISTS idx_telemetry_vehicle_time
        ON telemetry(vehicle_id, time_seconds)
    """)
    connection.execute("""
        CREATE INDEX IF NOT EXISTS idx_telemetry_time
        ON telemetry(time_seconds)
    """)

    connection.commit()

    count = connection.execute(
        "SELECT COUNT(*) FROM telemetry"
    ).fetchone()[0]

    vehicles = connection.execute(
        "SELECT COUNT(DISTINCT vehicle_id) FROM telemetry"
    ).fetchone()[0]

    average_speed = connection.execute(
        "SELECT ROUND(AVG(speed_kmh), 2) FROM telemetry"
    ).fetchone()[0]

    print("Telemetry import successful")
    print(f"Database: {DB_FILE}")
    print(f"Records: {count}")
    print(f"Distinct vehicles observed: {vehicles}")
    print(f"Average recorded speed: {average_speed} km/h")

finally:
    connection.close()
