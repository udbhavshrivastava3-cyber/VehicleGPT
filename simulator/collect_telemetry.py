import os
import sys
import csv
import traci

SUMO_CONFIG = "vehicle.sumocfg"
OUTPUT_FILE = "../data/vehicle_telemetry.csv"

os.makedirs(os.path.dirname(OUTPUT_FILE), exist_ok=True)

sumo_binary = "sumo"

command = [
    sumo_binary,
    "-c", SUMO_CONFIG,
    "--no-step-log", "true",
    "--duration-log.disable", "true",
]

rows_written = 0

try:
    with open(OUTPUT_FILE, "w", newline="", encoding="utf-8") as file:
        writer = csv.writer(file)
        writer.writerow([
            "time_seconds",
            "vehicle_id",
            "x",
            "y",
            "speed_mps",
            "speed_kmh",
            "acceleration_mps2",
            "road_id",
            "lane_id",
        ])

        traci.start(command)

        while traci.simulation.getMinExpectedNumber() > 0:
            traci.simulationStep()
            simulation_time = traci.simulation.getTime()

            for vehicle_id in traci.vehicle.getIDList():
                x, y = traci.vehicle.getPosition(vehicle_id)
                speed = traci.vehicle.getSpeed(vehicle_id)

                writer.writerow([
                    simulation_time,
                    vehicle_id,
                    round(x, 3),
                    round(y, 3),
                    round(speed, 3),
                    round(speed * 3.6, 2),
                    round(traci.vehicle.getAcceleration(vehicle_id), 3),
                    traci.vehicle.getRoadID(vehicle_id),
                    traci.vehicle.getLaneID(vehicle_id),
                ])
                rows_written += 1

        traci.close()

    print(f"Simulation completed. Telemetry rows: {rows_written}")
    print(f"CSV saved to: {os.path.abspath(OUTPUT_FILE)}")

except Exception:
    if traci.isLoaded():
        traci.close()
    raise
