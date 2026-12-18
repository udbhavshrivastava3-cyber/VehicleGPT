
import { useCallback, useEffect, useState } from "react";
import { ChevronLeft, ChevronRight, RotateCcw, X } from "lucide-react";
import { EmptyState } from "./ChatMessage.jsx";

export default function VehicleExplorer({ api }) {
  const PAGE_SIZE = 20;

  const [list, setList] = useState({
    loading: true,
    error: null,
    data: null,
    page: 1,
  });

  const [selected, setSelected] = useState({
    loading: false,
    error: null,
    vehicleId: null,
    data: null,
  });

  const loadPage = useCallback(
    async (page) => {
      setList((s) => ({ ...s, loading: true, error: null }));

      try {
        const data = await api.getVehicles(page, PAGE_SIZE);
        setList({ loading: false, error: null, data, page });
      } catch (error) {
        setList({ loading: false, error: error.message, data: null, page });
      }
    },
    [api]
  );

  useEffect(() => {
    loadPage(1);
  }, [loadPage]);

  const selectVehicle = useCallback(
    async (vehicleId) => {
      setSelected({ loading: true, error: null, vehicleId, data: null });

      try {
        const data = await api.getVehicle(vehicleId);
        setSelected({ loading: false, error: null, vehicleId, data });
      } catch (error) {
        setSelected({
          loading: false,
          error: error.message,
          vehicleId,
          data: null,
        });
      }
    },
    [api]
  );

  const backToList = () => {
    setSelected({
      loading: false,
      error: null,
      vehicleId: null,
      data: null,
    });
  };

  if (selected.vehicleId) {
    return (
      <VehicleDetailPanel
        api={api}
        selected={selected}
        onBack={backToList}
        onRetry={() => selectVehicle(selected.vehicleId)}
      />
    );
  }

  const data = list.data;

  return (
    <section className="vehicle-explorer" aria-label="Vehicle data explorer">
      {list.loading ? (
        <div className="empty-state">
          <p className="empty-title">Loading vehicles...</p>
        </div>
      ) : list.error ? (
        <div className="error-card" role="alert">
          <p>{list.error}</p>
          <button className="retry-btn" onClick={() => loadPage(list.page)}>
            <RotateCcw size={13} aria-hidden="true" />
            Retry
          </button>
        </div>
      ) : data.total_vehicles === 0 ? (
        <EmptyState
          title="No vehicles found in the telemetry database"
          hint="Run backend/import_telemetry.py to load data/vehicle_telemetry.csv into SQLite."
        />
      ) : (
        <>
          <table className="vehicle-table">
            <thead>
              <tr>
                <th scope="col">Vehicle</th>
                <th scope="col">Records</th>
                <th scope="col">Avg speed</th>
                <th scope="col">Max speed</th>
                <th scope="col">Last seen (s)</th>
              </tr>
            </thead>

            <tbody>
              {data.items.map((vehicle) => (
                <tr key={vehicle.vehicle_id}>
                  <td>
                    <button
                      className="vehicle-link"
                      onClick={() => selectVehicle(vehicle.vehicle_id)}
                    >
                      Vehicle {vehicle.vehicle_id}
                    </button>
                  </td>
                  <td>{vehicle.records.toLocaleString()}</td>
                  <td>{vehicle.average_speed_kmh ?? "\u2014"} km/h</td>
                  <td>{vehicle.maximum_speed_kmh ?? "\u2014"} km/h</td>
                  <td>{vehicle.last_time_seconds ?? "\u2014"}</td>
                </tr>
              ))}
            </tbody>
          </table>

          <div className="pagination">
            <button
              className="page-btn"
              disabled={data.page <= 1}
              onClick={() => loadPage(data.page - 1)}
            >
              <ChevronLeft size={14} aria-hidden="true" /> Previous
            </button>

            <span aria-live="polite">
              Page {data.page} of {data.total_pages} ({data.total_vehicles} vehicles)
            </span>

            <button
              className="page-btn"
              disabled={data.page >= data.total_pages}
              onClick={() => loadPage(data.page + 1)}
            >
              Next <ChevronRight size={14} aria-hidden="true" />
            </button>
          </div>
        </>
      )}
    </section>
  );
}

function VehicleDetailPanel({ api, selected, onBack, onRetry }) {
  const data = selected.data;

  const [chartState, setChartState] = useState({
    loading: true,
    error: null,
    data: null,
  });

  const [retryCount, setRetryCount] = useState(0);

  useEffect(() => {
    let active = true;

    async function loadTimeseries() {
      setChartState({ loading: true, error: null, data: null });

      try {
        const result = await api.getVehicleTimeseries(selected.vehicleId, 2000);

        if (active) {
          setChartState({
            loading: false,
            error: null,
            data: result,
          });
        }
      } catch (error) {
        if (active) {
          setChartState({
            loading: false,
            error: error.message,
            data: null,
          });
        }
      }
    }

    loadTimeseries();

    return () => {
      active = false;
    };
  }, [api, selected.vehicleId, retryCount]);

  const points = chartState.data?.points ?? [];

  return (
    <section className="vehicle-detail" aria-label="Vehicle telemetry detail">
      <div className="detail-header">
        <button className="page-btn" onClick={onBack}>
          <ChevronLeft size={14} aria-hidden="true" /> Back to list
        </button>

        <span className="detail-close" title="Close">
          <button
            className="icon-btn"
            onClick={onBack}
            aria-label="Close vehicle detail"
          >
            <X size={14} />
          </button>
        </span>
      </div>

      {selected.loading ? (
        <p className="empty-title">Loading vehicle detail...</p>
      ) : selected.error ? (
        <div className="error-card" role="alert">
          <p>{selected.error}</p>
          <button className="retry-btn" onClick={onRetry}>
            <RotateCcw size={13} aria-hidden="true" /> Retry
          </button>
        </div>
      ) : !data ? (
        <EmptyState
          title={`No telemetry found for vehicle ${selected.vehicleId}`}
          hint="The vehicle may not have appeared during the simulation."
        />
      ) : (
        <>
          <div className="stat-card detail-title">
            <div>
              <div className="stat-value">Vehicle {data.vehicle_id}</div>
              <div className="stat-sub">
                Simulated SUMO telemetry · not real CAN bus / ECU data
              </div>
            </div>
          </div>

          <dl className="detail-grid">
            <Detail
              label="Telemetry records"
              value={data.records.toLocaleString()}
            />
            <Detail
              label="Average speed"
              value={`${data.average_speed_kmh ?? "\u2014"} km/h`}
            />
            <Detail
              label="Minimum speed"
              value={`${data.minimum_speed_kmh ?? "\u2014"} km/h`}
            />
            <Detail
              label="Maximum speed"
              value={`${data.maximum_speed_kmh ?? "\u2014"} km/h`}
            />
            <Detail
              label="Average acceleration"
              value={`${data.average_acceleration_mps2 ?? "\u2014"} m/s²`}
            />
            <Detail
              label="Observed time range"
              value={
                data.first_time_seconds != null
                  ? `${data.first_time_seconds} – ${data.last_time_seconds} s`
                  : "\u2014"
              }
            />
            <Detail label="Roads" value={data.roads_count} />
            <Detail label="Lanes" value={data.lanes_count} />
          </dl>

          <div className="timeseries-section">
            <div className="timeseries-heading">
              <div>
                <h3>Vehicle Time-Series Analysis</h3>
                <p>
                  Recorded SUMO simulation samples for Vehicle {data.vehicle_id}
                </p>
              </div>

              {!chartState.loading && chartState.data && (
                <span className="chart-sample-count">
                  {chartState.data.point_count.toLocaleString()} samples
                </span>
              )}
            </div>

            {chartState.loading ? (
              <div className="chart-message">
                Loading time-series data...
              </div>
            ) : chartState.error ? (
              <div className="chart-message chart-error" role="alert">
                <p>Could not load vehicle charts: {chartState.error}</p>
                <button
                  className="retry-btn"
                  onClick={() => setRetryCount((count) => count + 1)}
                >
                  <RotateCcw size={13} aria-hidden="true" />
                  Retry charts
                </button>
              </div>
            ) : points.length === 0 ? (
              <div className="chart-message">
                No time-series samples are available for this vehicle.
              </div>
            ) : (
              <>
                <TimeSeriesChart
                  title="Speed vs Simulation Time"
                  points={points}
                  valueKey="speed_kmh"
                  color="#38bdf8"
                  unit="km/h"
                />

                <TimeSeriesChart
                  title="Acceleration vs Simulation Time"
                  points={points}
                  valueKey="acceleration_mps2"
                  color="#a78bfa"
                  unit="m/s²"
                />
              </>
            )}

            <p className="chart-footnote">
              X-axis represents elapsed simulation time in seconds, not
              real-world clock time. Source: recorded SUMO simulation data.
            </p>
          </div>
        </>
      )}
    </section>
  );
}


function TimeSeriesChart({ title, points, valueKey, color, unit }) {
  const [hoveredIndex, setHoveredIndex] = useState(null);

  const width = 720;
  const height = 250;
  const left = 58;
  const right = 18;
  const top = 20;
  const bottom = 42;

  const validPoints = points
    .map((point, originalIndex) => ({
      ...point,
      originalIndex,
      xValue: Number(point.time_seconds),
      yValue: Number(point[valueKey]),
    }))
    .filter(
      (point) =>
        Number.isFinite(point.xValue) &&
        Number.isFinite(point.yValue)
    );

  if (validPoints.length === 0) {
    return (
      <div className="chart-card">
        <h4>{title}</h4>
        <div className="chart-message">No valid samples to plot.</div>
      </div>
    );
  }

  const xValues = validPoints.map((point) => point.xValue);
  const yValues = validPoints.map((point) => point.yValue);

  const minX = Math.min(...xValues);
  const maxX = Math.max(...xValues);
  const rawMinY = Math.min(...yValues);
  const rawMaxY = Math.max(...yValues);

  const yPadding =
    rawMinY === rawMaxY
      ? Math.max(Math.abs(rawMinY) * 0.1, 1)
      : (rawMaxY - rawMinY) * 0.12;

  const minY = rawMinY - yPadding;
  const maxY = rawMaxY + yPadding;

  const plotWidth = width - left - right;
  const plotHeight = height - top - bottom;

  const scaleX = (value) =>
    left + ((value - minX) / (maxX - minX || 1)) * plotWidth;

  const scaleY = (value) =>
    top + ((maxY - value) / (maxY - minY)) * plotHeight;

  const path = validPoints
    .map((point, index) => {
      const x = scaleX(point.xValue);
      const y = scaleY(point.yValue);
      return `${index === 0 ? "M" : "L"} ${x.toFixed(2)} ${y.toFixed(2)}`;
    })
    .join(" ");

  const yTicks = Array.from({ length: 5 }, (_, index) =>
    maxY - (index / 4) * (maxY - minY)
  );

  const xTicks = Array.from({ length: 5 }, (_, index) =>
    minX + (index / 4) * (maxX - minX)
  );

  const activePoint =
    hoveredIndex === null ? null : validPoints[hoveredIndex];

  return (
    <div className="chart-card">
      <h4>{title}</h4>

      {activePoint && (
        <div className="chart-tooltip" aria-live="polite">
          <strong>{activePoint.xValue.toFixed(2)} seconds</strong>
          <span>
            {activePoint.yValue.toFixed(3)} {unit}
          </span>
        </div>
      )}

      {!activePoint && (
        <div className="chart-tooltip chart-tooltip-hint">
          Hover over the chart line to inspect a sample
        </div>
      )}

      <div className="chart-svg-wrapper">
        <svg
          viewBox={`0 0 ${width} ${height}`}
          className="timeseries-svg"
          role="img"
          aria-label={`${title}, ${validPoints.length} recorded samples`}
          onMouseLeave={() => setHoveredIndex(null)}
        >
          {yTicks.map((tick, index) => {
            const y = scaleY(tick);

            return (
              <g key={`y-${index}`}>
                <line
                  x1={left}
                  y1={y}
                  x2={width - right}
                  y2={y}
                  className="chart-grid-line"
                />
                <text
                  x={left - 9}
                  y={y + 4}
                  textAnchor="end"
                  className="chart-axis-label"
                >
                  {tick.toFixed(1)}
                </text>
              </g>
            );
          })}

          {xTicks.map((tick, index) => {
            const x = scaleX(tick);

            return (
              <g key={`x-${index}`}>
                <line
                  x1={x}
                  y1={top}
                  x2={x}
                  y2={height - bottom}
                  className="chart-grid-line chart-grid-vertical"
                />
                <text
                  x={x}
                  y={height - bottom + 19}
                  textAnchor="middle"
                  className="chart-axis-label"
                >
                  {tick.toFixed(0)}
                </text>
              </g>
            );
          })}

          <path
            d={path}
            fill="none"
            stroke={color}
            strokeWidth="2"
            strokeLinejoin="round"
            strokeLinecap="round"
          />

          {activePoint && (
            <>
              <line
                x1={scaleX(activePoint.xValue)}
                y1={top}
                x2={scaleX(activePoint.xValue)}
                y2={height - bottom}
                stroke={color}
                strokeDasharray="4 4"
                opacity="0.65"
              />
              <circle
                cx={scaleX(activePoint.xValue)}
                cy={scaleY(activePoint.yValue)}
                r="5"
                fill={color}
                stroke="var(--bg-panel)"
                strokeWidth="2"
              />
            </>
          )}

          {validPoints.map((point, index) => (
            <circle
              key={`${point.originalIndex}-${index}`}
              cx={scaleX(point.xValue)}
              cy={scaleY(point.yValue)}
              r="10"
              fill="transparent"
              style={{ cursor: "crosshair" }}
              onMouseEnter={() => setHoveredIndex(index)}
              onFocus={() => setHoveredIndex(index)}
              onBlur={() => setHoveredIndex(null)}
              tabIndex={0}
              aria-label={`${point.xValue.toFixed(2)} seconds, ${point.yValue.toFixed(3)} ${unit}`}
            />
          ))}

          <text
            x={width / 2}
            y={height - 5}
            textAnchor="middle"
            className="chart-axis-title"
          >
            Simulation Time (seconds)
          </text>

          <text
            transform={`translate(15 ${height / 2}) rotate(-90)`}
            textAnchor="middle"
            className="chart-axis-title"
          >
            {unit}
          </text>
        </svg>
      </div>

      <div className="chart-range">
        <span>Min: {rawMinY.toFixed(2)} {unit}</span>
        <span>Max: {rawMaxY.toFixed(2)} {unit}</span>
      </div>
    </div>
  );
}
                    
                 
function Detail({ label, value }) {
  return (
    <div className="detail-item">
      <dt>{label}</dt>
      <dd>{value}</dd>
    </div>
  );
}
