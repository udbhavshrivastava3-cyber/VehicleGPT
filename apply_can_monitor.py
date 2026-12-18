from __future__ import annotations

from datetime import datetime
from pathlib import Path
import shutil
import sys

ROOT = Path(__file__).resolve().parent
APP = ROOT / "app.py"
CLIENT = ROOT / "frontend" / "src" / "api" / "client.js"
SIM_COMPONENT = ROOT / "frontend" / "src" / "components" / "SimulationControlCenter.jsx"
CSS = ROOT / "frontend" / "src" / "styles" / "global.css"
MONITOR_COMPONENT = ROOT / "frontend" / "src" / "components" / "CanFrameMonitor.jsx"
TEST = ROOT / "tests" / "test_can_monitor.py"

APP_ROUTE_MARKER = '@app.get("/api/simulation/status")'
CLIENT_MARKER = '  getSimulationStatus: () =>\n    request("/api/simulation/status"),'
SIM_INSERT_MARKER = '      <div className="simulation-disclaimer">'

CAN_ROUTE = '''@app.get("/api/simulation/can-frames")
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


'''

MONITOR_JS = '''import { useCallback, useEffect, useState } from "react";
import { AlertCircle, Radio, RefreshCw } from "lucide-react";

function formatTime(timestamp) {
  if (!timestamp) return "—";
  const date = new Date(timestamp);
  return Number.isNaN(date.getTime()) ? timestamp : date.toLocaleTimeString();
}

function formatSignal(signal) {
  return String(signal || "unknown")
    .replaceAll("_", " ")
    .replace(/\\b\\w/g, (letter) => letter.toUpperCase());
}

export default function CanFrameMonitor({ api }) {
  const [data, setData] = useState({ total_frames: 0, returned_count: 0, frames: [] });
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);
  const [updatedAt, setUpdatedAt] = useState(null);

  const refresh = useCallback(async () => {
    try {
      const result = await api.getSimulationCanFrames(50);
      setData(result);
      setError(null);
      setUpdatedAt(new Date());
    } catch (err) {
      setError(err.message || "Unable to load simulated CAN frames.");
    } finally {
      setLoading(false);
    }
  }, [api]);

  useEffect(() => {
    refresh();
    const timer = setInterval(refresh, 3000);
    return () => clearInterval(timer);
  }, [refresh]);

  return (
    <section className="simulation-panel simulation-can-panel">
      <div className="simulation-panel-heading">
        <div>
          <span className="simulation-label">VIRTUAL CAN BUS</span>
          <h3>CAN Frame Monitor</h3>
        </div>
        <div className="simulation-can-toolbar">
          <span className="simulation-can-count">
            {Number(data.total_frames || 0).toLocaleString()} stored frames
          </span>
          <button
            type="button"
            className="simulation-btn secondary simulation-can-refresh"
            onClick={refresh}
            disabled={loading}
            title="Refresh CAN frames"
          >
            <RefreshCw size={15} />
            Refresh
          </button>
        </div>
      </div>

      {error && (
        <div className="simulation-alert error" role="alert">
          <AlertCircle size={16} />
          {error}
        </div>
      )}

      {loading && data.frames.length === 0 ? (
        <p className="simulation-can-empty">Loading decoded CAN frames...</p>
      ) : data.frames.length === 0 ? (
        <div className="simulation-can-empty">
          <Radio size={22} />
          <strong>No virtual CAN frames found</strong>
          <span>Start the simulation to generate and store encoded CAN frames.</span>
        </div>
      ) : (
        <>
          <div className="simulation-can-table-wrap">
            <table className="simulation-can-table">
              <thead>
                <tr>
                  <th>Time</th>
                  <th>Vehicle</th>
                  <th>CAN ID</th>
                  <th>Protocol</th>
                  <th>Decoded signal</th>
                  <th>Value</th>
                  <th>DLC</th>
                  <th>Payload (HEX)</th>
                  <th>Tick</th>
                </tr>
              </thead>
              <tbody>
                {data.frames.map((frame) => (
                  <tr
                    key={`${frame.timestamp}-${frame.vehicle_id}-${frame.arbitration_id}-${frame.signal}`}
                  >
                    <td title={frame.timestamp}>{formatTime(frame.timestamp)}</td>
                    <td className="simulation-can-mono">{frame.vehicle_id}</td>
                    <td className="simulation-can-mono simulation-can-id">{frame.arbitration_id || "—"}</td>
                    <td>
                      <span className="simulation-can-protocol">
                        {frame.protocol || "CAN"}
                      </span>
                    </td>
                    <td>{formatSignal(frame.signal)}</td>
                    <td className="simulation-can-value">
                      {frame.value} <span>{frame.unit}</span>
                    </td>
                    <td>{frame.dlc ?? "—"}</td>
                    <td className="simulation-can-payload">{frame.data_hex || "—"}</td>
                    <td>{frame.simulation_tick ?? "—"}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <div className="simulation-can-footer">
            <span>Showing the latest {data.returned_count} decoded frames</span>
            <span>
              Auto-refresh: 3 seconds
              {updatedAt ? ` · Updated ${updatedAt.toLocaleTimeString()}` : ""}
            </span>
          </div>
        </>
      )}
      <p className="simulation-can-note">
        These are software-generated CAN/CAN-FD frames. Payloads are encoded and decoded
        using VehicleGPT's demo signal mapping; no physical CAN interface is connected.
      </p>
    </section>
  );
}
'''

TEST_PY = '''import json
import sqlite3
from pathlib import Path
import sys

from fastapi.testclient import TestClient

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

import app as app_module  # noqa: E402

client = TestClient(app_module.app)


def test_can_frames_endpoint_returns_decoded_metadata(monkeypatch):
    connection = sqlite3.connect(":memory:")
    connection.row_factory = sqlite3.Row
    connection.execute(
        """
        CREATE TABLE vehicle_signals (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            timestamp TEXT NOT NULL,
            vehicle_id TEXT NOT NULL,
            signal TEXT NOT NULL,
            value REAL NOT NULL,
            unit TEXT NOT NULL,
            source TEXT NOT NULL,
            quality TEXT NOT NULL,
            scenario_id TEXT,
            metadata_json TEXT NOT NULL
        )
        """
    )
    metadata = {
        "protocol": "CAN-FD",
        "arbitration_id": "0x100",
        "dlc": 8,
        "data_hex": "01 C2 00 00 00 00 00 00",
        "bit_rate_switch": True,
        "simulation_tick": 7,
        "simulated": True,
    }
    connection.execute(
        """
        INSERT INTO vehicle_signals (
            timestamp, vehicle_id, signal, value, unit, source,
            quality, scenario_id, metadata_json
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            "2026-12-15T10:00:00.000Z",
            "sim_vehicle_001",
            "vehicle_speed",
            45.0,
            "km/h",
            "can_simulator",
            "valid",
            "central_simulation_v1",
            json.dumps(metadata),
        ),
    )
    connection.commit()
    monkeypatch.setattr(app_module, "get_connection", lambda: connection)

    try:
        response = client.get("/api/simulation/can-frames?limit=10")
        assert response.status_code == 200
        body = response.json()
        assert body["total_frames"] == 1
        assert body["returned_count"] == 1
        assert body["simulated_only"] is True
        frame = body["frames"][0]
        assert frame["vehicle_id"] == "sim_vehicle_001"
        assert frame["arbitration_id"] == "0x100"
        assert frame["protocol"] == "CAN-FD"
        assert frame["data_hex"] == "01 C2 00 00 00 00 00 00"
        assert frame["simulation_tick"] == 7
    finally:
        connection.close()


def test_can_frames_endpoint_validates_limit():
    response = client.get("/api/simulation/can-frames?limit=0")
    assert response.status_code == 422
'''

CSS_ADD = '''
/* ---------------------------------------------------------- virtual CAN monitor */

.simulation-can-panel {
  min-width: 0;
}

.simulation-can-toolbar {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 10px;
}

.simulation-can-count {
  color: var(--text-dim);
  font-size: 0.76rem;
  font-variant-numeric: tabular-nums;
}

.simulation-can-refresh {
  min-height: 34px;
  padding: 6px 11px;
}

.simulation-can-table-wrap {
  width: 100%;
  overflow-x: auto;
  border: 1px solid var(--border);
  border-radius: 9px;
}

.simulation-can-table {
  width: 100%;
  min-width: 1050px;
  border-collapse: collapse;
  background: var(--bg-panel-2);
  font-size: 0.78rem;
  font-variant-numeric: tabular-nums;
}

.simulation-can-table th,
.simulation-can-table td {
  padding: 11px 12px;
  border-bottom: 1px solid var(--border);
  text-align: left;
  white-space: nowrap;
}

.simulation-can-table th {
  position: sticky;
  top: 0;
  z-index: 1;
  background: var(--bg-panel);
  color: var(--text-dim);
  font-size: 0.68rem;
  font-weight: 700;
  letter-spacing: 0.5px;
  text-transform: uppercase;
}

.simulation-can-table tbody tr:last-child td {
  border-bottom: none;
}

.simulation-can-table tbody tr:hover {
  background: rgba(56, 189, 248, 0.055);
}

.simulation-can-mono,
.simulation-can-payload {
  font-family: ui-monospace, "Cascadia Mono", Consolas, monospace;
}

.simulation-can-id {
  color: var(--accent);
  font-weight: 700;
}

.simulation-can-protocol {
  display: inline-block;
  padding: 4px 7px;
  border: 1px solid #28536b;
  border-radius: 5px;
  background: var(--accent-quiet);
  color: var(--accent);
  font-size: 0.68rem;
  font-weight: 700;
}

.simulation-can-value {
  color: var(--success);
  font-weight: 700;
}

.simulation-can-value span {
  color: var(--text-dim);
  font-weight: 400;
}

.simulation-can-payload {
  color: #b8dff2;
  letter-spacing: 0.3px;
}

.simulation-can-empty {
  min-height: 130px;
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 8px;
  color: var(--text-dim);
  text-align: center;
  font-size: 0.84rem;
}

.simulation-can-empty strong {
  color: var(--text);
}

.simulation-can-footer {
  display: flex;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: 8px;
  margin-top: 11px;
  color: var(--text-dim);
  font-size: 0.72rem;
}

.simulation-can-note {
  margin: 12px 0 0;
  color: var(--text-dim);
  font-size: 0.74rem;
  line-height: 1.5;
}

@media (max-width: 560px) {
  .simulation-can-toolbar {
    width: 100%;
    justify-content: space-between;
  }

  .simulation-can-footer {
    flex-direction: column;
  }
}
'''


def require(condition: bool, message: str) -> None:
    if not condition:
        raise RuntimeError(message)


def main() -> int:
    files = [APP, CLIENT, SIM_COMPONENT, CSS]
    for path in files:
        require(path.is_file(), f"Required file not found: {path.relative_to(ROOT)}")

    app_text = APP.read_text(encoding="utf-8")
    client_text = CLIENT.read_text(encoding="utf-8")
    sim_text = SIM_COMPONENT.read_text(encoding="utf-8")
    css_text = CSS.read_text(encoding="utf-8")

    require("import json" not in app_text, "app.py already imports json; inspect before applying a manual merge.")
    require("from backend.event_store import get_connection" not in app_text,
            "app.py already imports get_connection; inspect before applying a manual merge.")
    require(APP_ROUTE_MARKER in app_text and CAN_ROUTE.strip() not in app_text,
            "Could not find the expected simulation route insertion point or route already exists.")
    require(CLIENT_MARKER in client_text and "getSimulationCanFrames" not in client_text,
            "Could not find the expected API client insertion point or method already exists.")
    require("import CanFrameMonitor from \"./CanFrameMonitor.jsx\";" not in sim_text,
            "SimulationControlCenter already imports CanFrameMonitor.")
    require(SIM_INSERT_MARKER in sim_text,
            "Could not find the expected disclaimer insertion point in SimulationControlCenter.jsx.")
    require(not MONITOR_COMPONENT.exists(), "CanFrameMonitor.jsx already exists; refusing to overwrite it.")
    require(not TEST.exists(), "tests/test_can_monitor.py already exists; refusing to overwrite it.")
    require("simulation-can-table" not in css_text,
            "CAN monitor CSS already exists; refusing to append duplicate styles.")

    # Ensure required existing imports/markers are present before any writes.
    require("from backend.ingestion_service import ingest_batch" in app_text,
            "Expected ingestion-service import was not found in app.py.")
    require("import sqlite3" in app_text and "import logging" in app_text,
            "Expected sqlite3/logging imports were not found in app.py.")

    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    backups = []
    for path in files:
        backup = path.with_name(f"{path.name}.before_can_monitor_{stamp}.bak")
        shutil.copy2(path, backup)
        backups.append(backup)

    app_text = app_text.replace("import logging\n", "import logging\nimport json\n", 1)
    app_text = app_text.replace(
        "from backend.ingestion_service import ingest_batch\n",
        "from backend.ingestion_service import ingest_batch\nfrom backend.event_store import get_connection\n",
        1,
    )
    app_text = app_text.replace(
        '    "GET /api/simulation/status",\n',
        '    "GET /api/simulation/status",\n    "GET /api/simulation/can-frames",\n',
        1,
    )
    app_text = app_text.replace(APP_ROUTE_MARKER, CAN_ROUTE + APP_ROUTE_MARKER, 1)

    client_text = client_text.replace(
        CLIENT_MARKER,
        CLIENT_MARKER + '\n\n  getSimulationCanFrames: (limit = 50) =>\n    request(`/api/simulation/can-frames?limit=${encodeURIComponent(limit)}`),',
        1,
    )

    sim_text = sim_text.replace(
        'import { useCallback, useEffect, useState } from "react";\n',
        'import { useCallback, useEffect, useState } from "react";\nimport CanFrameMonitor from "./CanFrameMonitor.jsx";\n',
        1,
    )
    sim_text = sim_text.replace(
        SIM_INSERT_MARKER,
        '      <CanFrameMonitor api={api} />\n\n' + SIM_INSERT_MARKER,
        1,
    )

    updates = {
        APP: app_text,
        CLIENT: client_text,
        SIM_COMPONENT: sim_text,
        CSS: css_text.rstrip() + "\n\n" + CSS_ADD.lstrip(),
    }

    # Write each modified source through a temporary file to avoid partial files.
    for path, content in updates.items():
        temp = path.with_suffix(path.suffix + ".can_monitor_tmp")
        temp.write_text(content, encoding="utf-8", newline="\n")
    for path in updates:
        temp = path.with_suffix(path.suffix + ".can_monitor_tmp")
        temp.replace(path)

    MONITOR_COMPONENT.write_text(MONITOR_JS, encoding="utf-8", newline="\n")
    TEST.write_text(TEST_PY, encoding="utf-8", newline="\n")

    print("CAN Frame Monitor patch applied successfully.")
    for backup in backups:
        print(f"Backup: {backup.relative_to(ROOT)}")
    print("Updated: app.py (read-only GET /api/simulation/can-frames)")
    print("Updated: frontend/src/api/client.js")
    print("Updated: frontend/src/components/SimulationControlCenter.jsx")
    print("Created: frontend/src/components/CanFrameMonitor.jsx")
    print("Updated: frontend/src/styles/global.css")
    print("Created: tests/test_can_monitor.py")
    print("SQLite schema and existing telemetry records were not modified.")
    print("Next: python -m pytest tests/test_can_monitor.py -v")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        print(f"PATCH NOT APPLIED: {exc}", file=sys.stderr)
        raise SystemExit(1)
