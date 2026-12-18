import { useCallback, useEffect, useState } from "react";
import { AlertCircle, Radio, RefreshCw } from "lucide-react";

function formatTime(timestamp) {
  if (!timestamp) return "—";
  const date = new Date(timestamp);
  return Number.isNaN(date.getTime()) ? timestamp : date.toLocaleTimeString();
}

function formatSignal(signal) {
  return String(signal || "unknown")
    .replaceAll("_", " ")
    .replace(/\b\w/g, (letter) => letter.toUpperCase());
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
