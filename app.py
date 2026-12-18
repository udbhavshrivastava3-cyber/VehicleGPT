"""VehicleGPT — local vehicle telemetry question-answering API.

Run with:
    cd /d D:\\VehicleGPT
    python -m uvicorn app:app --host 127.0.0.1 --port 8000
"""

import sys
from pathlib import Path
import logging
import json

from fastapi import FastAPI, HTTPException, Query, Body
import sqlite3
from fastapi.middleware.cors import CORSMiddleware

# Allow Python to find modules inside the backend folder
BACKEND_DIR = Path(__file__).resolve().parent / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))
from telemetry_service import (
    TelemetryDataError,
    check_database,
    get_stats,
    get_vehicle,
    get_vehicle_timeseries,
    list_vehicles,
)
import assistant_service
from backend.ingestion_service import ingest_batch
from backend.event_store import get_connection
from backend.simulation_engine import SimulationEngine
from schemas import (
    AskResponse,
    ClearHistoryResponse,
    HealthResponse,
    HistoryResponse,
    QuestionRequest,
    RootResponse,
    VehicleDetail,
    VehicleListResponse,
    SimulationConfigRequest
)

APP_VERSION = "0.2.0"
ASSISTANT_MODE = "rule_based"
simulation_engine = SimulationEngine()
FRONTEND_ORIGINS = [
    "http://localhost:5173",
    "http://127.0.0.1:5173",
]

app = FastAPI(
    title="VehicleGPT API",
    description="Local vehicle telemetry question-answering API for simulated SUMO telemetry.",
    version=APP_VERSION,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=FRONTEND_ORIGINS,
    allow_credentials=False,
    allow_methods=["GET", "POST", "DELETE", "OPTIONS"],
    allow_headers=["*"],
)

ENDPOINTS = [
    "GET /",
    "GET /health",
    "GET /api/stats",
    "GET /api/vehicles",
    "GET /api/vehicles/{vehicle_id}",
    "POST /api/ask",
    "POST /ask (alias of /api/ask)",
    "GET /api/history",
    "DELETE /api/history",
    "POST /api/ingest",
    "GET /api/simulation/status",
    "GET /api/simulation/can-frames",
    "POST /api/simulation/configure",
    "POST /api/simulation/start",
    "POST /api/simulation/pause",
    "POST /api/simulation/resume",
    "POST /api/simulation/stop",
]


def _data_error(error: TelemetryDataError) -> HTTPException:
    """Map data-layer failures to 503 without leaking stack traces."""
    return HTTPException(status_code=503, detail=str(error))


@app.get("/", response_model=RootResponse)
def root():
    return RootResponse(
        project="VehicleGPT",
        version=APP_VERSION,
        status="running",
        assistant_mode=ASSISTANT_MODE,
        endpoints=ENDPOINTS,
    )


@app.get("/health", response_model=HealthResponse)
def health():
    try:
        database = check_database()
        status = "healthy"
    except TelemetryDataError:
        # Health must always respond, even when the database is missing.
        database = {"connected": False, "records": 0, "vehicles": 0}
        status = "degraded"
    return HealthResponse(status=status, version=APP_VERSION, database=database)


@app.get("/api/stats")
def stats():
    try:
        return get_stats()
    except TelemetryDataError as error:
        raise _data_error(error)


@app.get("/api/vehicles", response_model=VehicleListResponse)
def vehicles(
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
):
    try:
        return list_vehicles(page=page, page_size=page_size)
    except TelemetryDataError as error:
        raise _data_error(error)

@app.get("/api/vehicles/{vehicle_id}", response_model=VehicleDetail)
def vehicle_detail(vehicle_id: str):
    try:
        vehicle = get_vehicle(vehicle_id)
    except TelemetryDataError as error:
        raise _data_error(error)

    if vehicle is None:
        raise HTTPException(
            status_code=404,
            detail=f"No telemetry found for vehicle '{vehicle_id}'.",
        )
    return vehicle


@app.get("/api/vehicles/{vehicle_id}/timeseries")
def vehicle_timeseries(
    vehicle_id: str,
    limit: int = Query(2000, ge=1, le=2000),
):
    """Return recorded SUMO samples for vehicle charts."""
    try:
        result = get_vehicle_timeseries(vehicle_id, limit=limit)
    except TelemetryDataError as error:
        raise _data_error(error)

    if result is None:
        raise HTTPException(
            status_code=404,
            detail=f"No telemetry found for vehicle '{vehicle_id}'.",
        )

    return result



@app.post("/api/ask", response_model=AskResponse)
def ask(request: QuestionRequest):
    """Answer a natural-language question using the plan pipeline.

    Backward compatible: existing clients send only {"question": ...} and get
    the same fields as before; evidence/clarification are optional extras.
    """
    try:
        result = assistant_service.generate_answer(
            request.question, conversation_id=request.conversation_id
        )
    except TelemetryDataError as error:
        raise _data_error(error)

    return result


@app.post("/ask", response_model=AskResponse)
def ask_alias(request: QuestionRequest):
    """Backward-compatible alias for POST /api/ask."""
    return ask(request)


@app.get("/api/history", response_model=HistoryResponse)
def history(
    limit: int = Query(50, ge=1, le=200),
    conversation_id: str | None = Query(None, max_length=64),
):
    try:
        items = assistant_service.get_history(
            limit=limit, conversation_id=conversation_id
        )
    except TelemetryDataError as error:
        raise _data_error(error)
    return HistoryResponse(count=len(items), items=items)


@app.delete("/api/history", response_model=ClearHistoryResponse)
def clear_history():
    try:
        deleted = assistant_service.clear_history()
    except TelemetryDataError as error:
        raise _data_error(error)
    return ClearHistoryResponse(deleted=deleted)


@app.post("/api/ingest")
def ingest_vehicle_data(request: dict = Body(...)):
    """Ingest a validated batch of vehicle signals and events."""
    records = request.get("records")

    if not isinstance(records, list) or not records:
        raise HTTPException(
            status_code=422,
            detail="'records' must be a non-empty list.",
        )

    if len(records) > 500:
        raise HTTPException(
            status_code=413,
            detail="A batch cannot contain more than 500 records.",
        )

    try:
        return ingest_batch(records)
    except ValueError as error:
        raise HTTPException(
            status_code=422,
            detail=str(error),
        ) from error
    except sqlite3.Error as error:
        logging.exception("Vehicle data ingestion failed")
        raise HTTPException(
            status_code=503,
            detail="Vehicle data storage is temporarily unavailable.",
        ) from error

@app.get("/api/simulation/can-frames")
def simulation_can_frames(limit: int = Query(50, ge=1, le=200)):
    """Return recent decoded frames from the software-only CAN simulator."""
    try:
        with get_connection() as connection:
            total = connection.execute(
                """
                SELECT COUNT(*)
                FROM vehicle_signals
                WHERE source = ?
                  AND vehicle_id LIKE ?
                  AND metadata_json LIKE ?
                """,
                ("can_simulator", "sim_vehicle_%", '%"data_hex"%'),
            ).fetchone()[0]

            rows = connection.execute(
                """
                SELECT timestamp, vehicle_id, signal, value, unit,
                       source, scenario_id, metadata_json
                FROM vehicle_signals
                WHERE source = ?
                  AND vehicle_id LIKE ?
                  AND metadata_json LIKE ?
                ORDER BY id DESC
                LIMIT ?
                """,
                ("can_simulator", "sim_vehicle_%", '%"data_hex"%', limit),
            ).fetchall()
    except sqlite3.Error as error:
        logging.exception("Could not read simulated CAN frame records")
        raise HTTPException(
            status_code=503,
            detail="Simulated CAN frame data is temporarily unavailable.",
        ) from error

    frames = []
    for row in rows:
        try:
            metadata = json.loads(row["metadata_json"] or "{}")
        except (TypeError, json.JSONDecodeError):
            continue

        frames.append({
            "timestamp": row["timestamp"],
            "vehicle_id": row["vehicle_id"],
            "signal": row["signal"],
            "value": row["value"],
            "unit": row["unit"],
            "source": row["source"],
            "scenario_id": row["scenario_id"],
            "protocol": metadata.get("protocol"),
            "arbitration_id": metadata.get("arbitration_id"),
            "dlc": metadata.get("dlc"),
            "data_hex": metadata.get("data_hex"),
            "bit_rate_switch": metadata.get("bit_rate_switch"),
            "simulation_tick": metadata.get("simulation_tick"),
            "simulated": metadata.get("simulated", False),
        })

    return {
        "total_frames": total,
        "returned_count": len(frames),
        "frames": frames,
        "simulated_only": True,
    }


@app.get("/api/simulation/status")
def simulation_status():
    """Return the current software simulation status."""
    return simulation_engine.status()


@app.post("/api/simulation/configure")
def configure_simulation(request: SimulationConfigRequest):
    """Configure the simulation while it is stopped."""
    try:
        return simulation_engine.configure(
            vehicle_count=request.vehicle_count,
            interval_seconds=request.interval_seconds,
        )
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error
    except RuntimeError as error:
        raise HTTPException(status_code=409, detail=str(error)) from error


@app.post("/api/simulation/start")
def start_simulation():
    try:
        return simulation_engine.start()
    except RuntimeError as error:
        raise HTTPException(status_code=409, detail=str(error)) from error


@app.post("/api/simulation/pause")
def pause_simulation():
    try:
        return simulation_engine.pause()
    except RuntimeError as error:
        raise HTTPException(status_code=409, detail=str(error)) from error


@app.post("/api/simulation/resume")
def resume_simulation():
    try:
        return simulation_engine.resume()
    except RuntimeError as error:
        raise HTTPException(status_code=409, detail=str(error)) from error


@app.post("/api/simulation/stop")
def stop_simulation():
    try:
        return simulation_engine.stop()
    except RuntimeError as error:
        raise HTTPException(status_code=409, detail=str(error)) from error


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host="127.0.0.1", port=8000)
