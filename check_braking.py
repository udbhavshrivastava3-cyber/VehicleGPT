
import sqlite3

db = sqlite3.connect(
    "file:D:/VehicleGPT/data/vehiclegpt.db?mode=ro",
    uri=True
)

total, hard = db.execute("""
    SELECT
        COUNT(*),
        SUM(CASE WHEN acceleration_mps2 < -1.0 THEN 1 ELSE 0 END)
    FROM telemetry
""").fetchone()

percentage = round(100 * hard / total, 2)

print("Total records:", total)
print("Hard-braking records:", hard)
print("Hard-braking percentage:", str(percentage) + "%")

db.close()
