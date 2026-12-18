import { useRef, useState } from "react";
import { SendHorizonal } from "lucide-react";

const MAX_LENGTH = 500;

export default function MessageInput({ onSubmit, disabledSend = false }) {
  const [value, setValue] = useState("");
  const [sending, setSending] = useState(false);
  const textareaRef = useRef(null);

  const canSend = value.trim().length > 0 && !sending && !disabledSend;

  const submit = async () => {
    if (!canSend) return;
    const question = value;
    setValue("");
    setSending(true);
    try {
      await onSubmit(question);
    } finally {
      setSending(false);
      textareaRef.current?.focus();
    }
  };

  const handleKeyDown = (event) => {
    if (event.key === "Enter" && !event.shiftKey) {
      event.preventDefault();
      submit();
    }
    // Shift+Enter falls through and inserts a newline
  };

  return (
    <form
      className="message-input"
      onSubmit={(event) => {
        event.preventDefault();
        submit();
      }}
    >
      <label className="sr-only" htmlFor="question-input">
        Ask a question about the recorded telemetry
      </label>
      <textarea
        id="question-input"
        ref={textareaRef}
        value={value}
        onChange={(event) => setValue(event.target.value.slice(0, MAX_LENGTH))}
        onKeyDown={handleKeyDown}
        placeholder={
          disabledSend
            ? "Backend offline \u2014 start the FastAPI server to ask questions"
            : "Ask about recorded speeds, records or a specific vehicle\u2026"
        }
        rows={2}
        maxLength={MAX_LENGTH}
        disabled={sending}
      />
      <div className="input-footer">
        <span className="char-counter" aria-live="off">
          {value.length}/{MAX_LENGTH}
        </span>
        <span className="input-hint" aria-hidden="true">
          Enter to send · Shift+Enter for a new line
        </span>
        <button
          type="submit"
          className="send-btn"
          disabled={!canSend}
          aria-label="Send question"
        >
          <SendHorizonal size={15} aria-hidden="true" />
          {sending ? "Sending\u2026" : "Send"}
        </button>
      </div>
    </form>
  );
}
