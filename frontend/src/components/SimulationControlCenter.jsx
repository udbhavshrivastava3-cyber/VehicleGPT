
import { useCallback, useEffect, useState } from "react";
import CanFrameMonitor from "./CanFrameMonitor.jsx";
import {
  Activity,
  Play,
  Pause,
  RotateCcw,
  Square,
  Settings,
  Radio,
  AlertCircle,
  CheckCircle2,
} from "lucide-react";

const INITIAL_STATUS = {
  state: "stopped",
  vehicle_count: 5,
  interval_seconds: 1,
  simulation_tick: 0,
  last_result: null,
  last_error: null,
  simulated_only: true,
};

export default function SimulationControlCenter({ api }) {
  const [status, setStatus] = useState(INITIAL_STATUS);
  const [vehicleCount, setVehicleCount] = useState(5);
  const [intervalSeconds, setIntervalSeconds] = useState(1);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState(null);
  const [lastUpdated, setLastUpdated] = useState(null);

  const refreshStatus = useCallback(async () => {
    try {
      const result = await api.getSimulationStatus();
      setStatus(result);
      setLastUpdated(new Date());
      setError(null);
    } catch (err) {
      setError(err.message);
    }
  }, [api]);

  useEffect(() => {
    refreshStatus();

    const timer = setInterval(refreshStatus, 2000);
    return () => clearInterval(timer);
  }, [refreshStatus]);

  const runAction = async (action) => {
    setLoading(true);
    setError(null);

    try {
      const result = await action();
      setStatus(result);
      setLastUpdated(new Date());
      await refreshStatus();
    } catch (err) {
      setError(err.message);
      await refreshStatus();
    } finally {
      setLoading(false);
    }
  };

  const configure = () =>
    runAction(() =>
      api.configureSimulation(
        Number(vehicleCount),
        Number(intervalSeconds)
      )
    );

  const start = () => runAction(() => api.startSimulation());
  const pause = () => runAction(() => api.pauseSimulation());
  const resume = () => runAction(() => api.resumeSimulation());
  const stop = () => runAction(() => api.stopSimulation());

  const running = status.state === "running";
  const paused = status.state === "paused";
  const stopped = status.state === "stopped";
  const stateLabel =
    status.state.charAt(0).toUpperCase() + status.state.slice(1);

  return (
    <div className="simulation-page">
      <div className="simulation-intro">
        <div>
          <div className="simulation-eyebrow">
            <Radio size={15} />
            SOFTWARE SIMULATION ENVIRONMENT
          </div>
          <h2>Simulation Control Center</h2>
          <p>
            Configure and control virtual vehicles generating synchronized
            telemetry data.
          </p>
        </div>

        <div className="simulation-mode-badge">
          <span className="simulation-mode-dot" />
          SIMULATED DATA ONLY
        </div>
      </div>

      {error && (
        <div className="simulation-alert error" role="alert">
          <AlertCircle size={17} />
          {error}
        </div>
      )}

      <section className="simulation-status-panel">
        <div className="simulation-panel-heading">
          <div>
            <span className="simulation-label">ENGINE STATUS</span>
            <h3>Simulation Overview</h3>
          </div>
          <div className={`simulation-state ${status.state}`}>
            <span />
            {stateLabel}
          </div>
        </div>

        <div className="simulation-metrics">
          <div className="simulation-metric">
            <Activity size={19} />
            <span>Simulation Tick</span>
            <strong>{status.simulation_tick}</strong>
          </div>

          <div className="simulation-metric">
            <Radio size={19} />
            <span>Virtual Vehicles</span>
            <strong>{status.vehicle_count}</strong>
          </div>

          <div className="simulation-metric">
            <Activity size={19} />
            <span>Interval</span>
            <strong>{status.interval_seconds}s</strong>
          </div>
        </div>

        <div className="simulation-update">
          Last status update:{" "}
          {lastUpdated ? lastUpdated.toLocaleTimeString() : "Waiting..."}
        </div>
      </section>

      <section className="simulation-panel">
        <div className="simulation-panel-heading">
          <div>
            <span className="simulation-label">CONFIGURATION</span>
            <h3>Simulation Settings</h3>
          </div>
          <Settings size={20} />
        </div>

        <div className="simulation-config-grid">
          <label className="simulation-field">
            <span>Number of virtual vehicles</span>
            <input
              type="number"
              min="1"
              max="20"
              value={vehicleCount}
              onChange={(e) => setVehicleCount(e.target.value)}
              disabled={!stopped || loading}
            />
            <small>Allowed range: 1–20 vehicles</small>
          </label>

          <label className="simulation-field">
            <span>Simulation interval (seconds)</span>
            <input
              type="number"
              min="0.5"
              max="60"
              step="0.5"
              value={intervalSeconds}
              onChange={(e) => setIntervalSeconds(e.target.value)}
              disabled={!stopped || loading}
            />
            <small>Allowed range: 0.5–60 seconds</small>
          </label>
        </div>

        <button
          className="simulation-btn secondary"
          onClick={configure}
          disabled={
            !stopped ||
            loading ||
            !Number.isInteger(Number(vehicleCount)) ||
            Number(vehicleCount) < 1 ||
            Number(vehicleCount) > 20 ||
            !Number.isFinite(Number(intervalSeconds)) ||
            Number(intervalSeconds) < 0.5 ||
            Number(intervalSeconds) > 60
          }
        >
          <Settings size={16} />
          Apply Configuration
        </button>
      </section>

      <section className="simulation-panel">
        <div className="simulation-panel-heading">
          <div>
            <span className="simulation-label">ENGINE CONTROLS</span>
            <h3>Simulation Operations</h3>
          </div>
          <Activity size={20} />
        </div>

        <div className="simulation-actions">
          {stopped && (
            <button
              className="simulation-btn primary"
              onClick={start}
              disabled={loading}
            >
              <Play size={17} />
              Start Simulation
            </button>
          )}

          {running && (
            <button
              className="simulation-btn warning"
              onClick={pause}
              disabled={loading}
            >
              <Pause size={17} />
              Pause
            </button>
          )}

          {paused && (
            <button
              className="simulation-btn primary"
              onClick={resume}
              disabled={loading}
            >
              <RotateCcw size={17} />
              Resume
            </button>
          )}

          {!stopped && (
            <button
              className="simulation-btn danger"
              onClick={stop}
              disabled={loading}
            >
              <Square size={16} />
              Stop Simulation
            </button>
          )}
        </div>

        {loading && (
          <p className="simulation-loading">Processing simulation command...</p>
        )}
      </section>

      <section className="simulation-panel">
        <div className="simulation-panel-heading">
          <div>
            <span className="simulation-label">LATEST INGESTION</span>
            <h3>Telemetry Results</h3>
          </div>
          <CheckCircle2 size={20} />
        </div>

        {status.last_result ? (
          <div className="simulation-results">
            <div>
              <span>Inserted signals</span>
              <strong>{status.last_result.inserted_signals ?? 0}</strong>
            </div>
            <div>
              <span>Inserted events</span>
              <strong>{status.last_result.inserted_events ?? 0}</strong>
            </div>
            <div>
              <span>Duplicates skipped</span>
              <strong>{status.last_result.skipped_duplicates ?? 0}</strong>
            </div>
            <div>
              <span>Total inserted</span>
              <strong>{status.last_result.total_inserted ?? 0}</strong>
            </div>
          </div>
        ) : (
          <p className="simulation-empty">
            No ingestion result available yet. Start the simulation to generate
            telemetry.
          </p>
        )}

        {status.last_error && (
          <div className="simulation-alert error">
            <AlertCircle size={17} />
            {status.last_error}
          </div>
        )}
      </section>

      <CanFrameMonitor api={api} />

      <div className="simulation-disclaimer">
        <Radio size={17} />
        <p>
          All vehicles, telemetry, protocol frames, diagnostic information and
          virtual camera detections in this control center are software
          simulations. No physical vehicle or hardware connection is used.
        </p>
      </div>
    </div>
  );
}
