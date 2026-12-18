import { Car, Database, Gauge, RotateCcw, Zap } from "lucide-react";

export default function StatsCards({ stats, onRetry }) {
  if (stats.loading) {
    return (
      <div className="stats-cards">
        {[0, 1, 2, 3].map((index) => (
          <div className="stat-card skeleton" key={index} aria-hidden="true" />
        ))}
      </div>
    );
  }

  if (stats.error) {
    return (
      <div className="stats-cards error-card" role="alert">
        <p>Could not load telemetry statistics: {stats.error}</p>
        <button className="retry-btn" onClick={onRetry}>
          <RotateCcw size={13} aria-hidden="true" />
          Retry
        </button>
      </div>
    );
  }

  const data = stats.data;

  return (
    <div className="stats-cards" aria-label="Telemetry summary">
      <StatCard
        icon={<Car size={16} />}
        label="Vehicles observed"
        value={formatNumber(data?.total_vehicles)}
      />
      <StatCard
        icon={<Database size={16} />}
        label="Telemetry records"
        value={formatNumber(data?.total_records)}
      />
      <StatCard
        icon={<Gauge size={16} />}
        label="Average speed"
        value={data?.average_speed_kmh != null ? `${data.average_speed_kmh} km/h` : "\u2014"}
      />
      <StatCard
        icon={<Zap size={16} />}
        label="Maximum speed"
        value={data?.maximum_speed_kmh != null ? `${data.maximum_speed_kmh} km/h` : "\u2014"}
        sub={
          data?.first_time_seconds != null && data?.last_time_seconds != null
            ? `Simulated span ${data.first_time_seconds}\u2013${data.last_time_seconds} s`
            : null
        }
      />
    </div>
  );
}

function StatCard({ icon, label, value, sub }) {
  return (
    <div className="stat-card">
      <div className="stat-icon" aria-hidden="true">
        {icon}
      </div>
      <div>
        <div className="stat-value">{value}</div>
        <div className="stat-label">{label}</div>
        {sub && <div className="stat-sub">{sub}</div>}
      </div>
    </div>
  );
}

function formatNumber(number) {
  return typeof number === "number" ? number.toLocaleString() : "\u2014";
}
