import { Inbox, RotateCcw } from "lucide-react";

export default function ChatMessage({ message, onRetry }) {
  if (message.role === "user") {
    return (
      <div className="message-row user">
        <div className="message-bubble user-bubble">{message.text}</div>
      </div>
    );
  }

  if (message.loading) {
    return (
      <div className="message-row assistant">
        <div className="message-bubble assistant-bubble typing" aria-label="Assistant is thinking">
          <span className="typing-dot" />
          <span className="typing-dot" />
          <span className="typing-dot" />
          <span className="typing-label">Analyzing telemetry…</span>
        </div>
      </div>
    );
  }

  if (message.kind === "error") {
    return (
      <div className="message-row assistant">
        <div className="message-bubble error-bubble" role="alert">
          <p>{message.text}</p>
          {onRetry && (
            <button className="retry-btn" onClick={onRetry}>
              <RotateCcw size={13} aria-hidden="true" />
              Retry
            </button>
          )}
        </div>
      </div>
    );
  }

  return (
    <div className="message-row assistant">
      <div className={`message-bubble assistant-bubble ${message.success === false ? "unanswered" : ""}`}>
        <p>{message.text}</p>
        <div className="message-meta">
          {message.clarification && (
            <span className="meta-tag warning">needs clarification</span>
          )}
          {message.mode && (
            <span className="meta-tag">
              mode: {message.mode}
            </span>
          )}
          {message.source && (
            <span className="meta-tag">{message.source}</span>
          )}
          {message.evidence?.plan && message.evidence?.plan !== "clarification" && (
            <span
              className="meta-tag"
              title="Validated query plan executed against the telemetry database"
            >
              {message.evidence.plan}
            </span>
          )}
          {message.success === false && (
            <span className="meta-tag warning">no data invented</span>
          )}
        </div>
      </div>
    </div>
  );
}

export function EmptyState({ title, hint }) {
  return (
    <div className="empty-state">
      <Inbox size={20} aria-hidden="true" />
      <p className="empty-title">{title}</p>
      {hint && <p className="empty-hint">{hint}</p>}
    </div>
  );
}
