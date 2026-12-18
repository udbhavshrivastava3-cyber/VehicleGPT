
import {
  Activity,
  Car,
  Eraser,
  MessageSquare,
  Plus,
  Radio,
} from "lucide-react";

export default function Sidebar({
  view,
  onNavigate,
  onNewChat,
  recentQuestions,
  onSelectQuestion,
  onClearHistory,
  backendStatus,
  backendUrl,
}) {
  return (
    <aside className="sidebar">
      <div className="brand">
        <div className="brand-icon" aria-hidden="true">
          <Car size={22} />
        </div>
        <div>
          <div className="brand-name">VehicleGPT</div>
          <div className="brand-sub">Telemetry assistant</div>
        </div>
      </div>

      <button className="new-chat-btn" onClick={onNewChat}>
        <Plus size={16} aria-hidden="true" />
        New Chat
      </button>

      <nav className="nav-section" aria-label="Dashboard navigation">
        <div className="section-label">Dashboard</div>

        <button
          className={`nav-item ${view === "chat" ? "active" : ""}`}
          onClick={() => onNavigate("chat")}
          aria-current={view === "chat" ? "page" : undefined}
        >
          <MessageSquare size={16} aria-hidden="true" />
          Assistant Chat
        </button>

        <button
          className={`nav-item ${view === "vehicles" ? "active" : ""}`}
          onClick={() => onNavigate("vehicles")}
          aria-current={view === "vehicles" ? "page" : undefined}
        >
          <Car size={16} aria-hidden="true" />
          Vehicle Data
        </button>

        <button
          className={`nav-item ${view === "simulation" ? "active" : ""}`}
          onClick={() => onNavigate("simulation")}
          aria-current={view === "simulation" ? "page" : undefined}
        >
          <Radio size={16} aria-hidden="true" />
          Simulation Control
        </button>
      </nav>

      <div className="nav-section grow">
        <div className="section-label">Recent questions</div>

        {recentQuestions.length === 0 ? (
          <div className="sidebar-empty">No questions yet</div>
        ) : (
          <ul className="recent-list">
            {recentQuestions.map((question, index) => (
              <li key={index}>
                <button
                  className="recent-item"
                  onClick={() => onSelectQuestion(question)}
                  title="Ask this question again"
                >
                  {question}
                </button>
              </li>
            ))}
          </ul>
        )}

        {recentQuestions.length > 0 && (
          <button
            className="clear-history-btn"
            onClick={onClearHistory}
            title="Clear persisted conversation history on the backend"
          >
            <Eraser size={13} aria-hidden="true" />
            Clear history
          </button>
        )}
      </div>

      <div className="backend-status" aria-label="Backend connection status">
        <Activity size={14} aria-hidden="true" />
        <span
          className={`status-dot ${backendStatus}`}
          aria-hidden="true"
        />
        <span className="status-text">
          {backendStatus === "online"
            ? "Backend online"
            : backendStatus === "checking"
            ? "Checking backend\u2026"
            : "Backend offline"}
        </span>
        <span className="backend-url">{backendUrl}</span>
      </div>
    </aside>
  );
}
