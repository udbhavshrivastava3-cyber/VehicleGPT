
"""Central software-only simulation engine for VehicleGPT."""

import math
import threading
from datetime import datetime, timezone

from backend.can_adapter import decode_frame, encode_signal_frames
from backend.ingestion_service import ingest_batch


class SimulationEngine:
    """Generate synchronized simulated vehicle telemetry."""

    MAX_VEHICLES = 20
    MIN_INTERVAL = 0.5
    MAX_INTERVAL = 60.0

    SCENARIO_ID = "central_simulation_v1"
    SOURCE = "central_simulator"

    def __init__(self, vehicle_count=5, interval_seconds=1.0):
        self._validate_config(vehicle_count, interval_seconds)

        self.vehicle_count = vehicle_count
        self.interval_seconds = float(interval_seconds)

        self._state = "stopped"
        self._tick = 0
        self._thread = None
        self._stop_event = threading.Event()
        self._lock = threading.RLock()
        self._tick_lock = threading.Lock()
        self._last_result = None
        self._last_error = None

    @classmethod
    def _validate_config(cls, vehicle_count, interval_seconds):
        if (
            isinstance(vehicle_count, bool)
            or not isinstance(vehicle_count, int)
            or not 1 <= vehicle_count <= cls.MAX_VEHICLES
        ):
            raise ValueError(
                f"vehicle_count must be between 1 and {cls.MAX_VEHICLES}"
            )

        if (
            isinstance(interval_seconds, bool)
            or not isinstance(interval_seconds, (int, float))
            or not math.isfinite(interval_seconds)
            or not cls.MIN_INTERVAL <= interval_seconds <= cls.MAX_INTERVAL
        ):
            raise ValueError(
                f"interval_seconds must be between "
                f"{cls.MIN_INTERVAL} and {cls.MAX_INTERVAL}"
            )

    def configure(self, vehicle_count, interval_seconds):
        """Update configuration only while the engine is stopped."""
        self._validate_config(vehicle_count, interval_seconds)

        with self._lock:
            if self._state != "stopped":
                raise RuntimeError(
                    "Simulation can only be configured while stopped"
                )

            self.vehicle_count = vehicle_count
            self.interval_seconds = float(interval_seconds)

            return self.status()


    def status(self):
        with self._lock:
            return {
                "state": self._state,
                "vehicle_count": self.vehicle_count,
                "interval_seconds": self.interval_seconds,
                "simulation_tick": self._tick,
                "last_result": self._last_result,
                "last_error": self._last_error,
                "simulated_only": True,
            }

    def start(self):
        with self._lock:
            if self._state != "stopped":
                raise RuntimeError(
                    f"Cannot start simulation while state is {self._state}"
                )

            self._stop_event.clear()
            self._last_error = None
            self._state = "running"

            self._thread = threading.Thread(
                target=self._run_loop,
                name="VehicleGPT-Simulation",
                daemon=True,
            )
            self._thread.start()

            return self.status()

    def pause(self):
        with self._lock:
            if self._state != "running":
                raise RuntimeError("Only a running simulation can be paused")

            self._state = "paused"
            return self.status()

    def resume(self):
        with self._lock:
            if self._state != "paused":
                raise RuntimeError("Only a paused simulation can be resumed")

            self._state = "running"
            return self.status()

    def stop(self):
        with self._lock:
            if self._state == "stopped":
                return self.status()

            self._state = "stopping"
            self._stop_event.set()
            thread = self._thread

        if thread and thread is not threading.current_thread():
            thread.join(timeout=max(5.0, self.interval_seconds + 2.0))

        with self._lock:
            if thread and thread.is_alive():
                self._state = "error"
                self._last_error = "Simulation worker did not stop in time"
                raise RuntimeError(self._last_error)

            self._state = "stopped"
            self._thread = None
            return self.status()

    def _run_loop(self):
        while not self._stop_event.is_set():
            with self._lock:
                current_state = self._state

            if current_state == "paused":
                self._stop_event.wait(0.1)
                continue

            if current_state != "running":
                break

            try:
                self.tick_once()
            except Exception as exc:
                with self._lock:
                    self._last_error = str(exc)
                    self._state = "error"
                self._stop_event.set()
                break

            self._stop_event.wait(self.interval_seconds)

    def tick_once(self):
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
