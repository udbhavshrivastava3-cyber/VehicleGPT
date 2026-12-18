import { useEffect, useRef, useState } from "react";
import ChatMessage from "./ChatMessage.jsx";

export default function ChatWindow({ messages, sendError, onRetryLast }) {
  const scrollRef = useRef(null);

  // Keep the latest message in view as the conversation grows.
  useEffect(() => {
    const node = scrollRef.current;
    if (node) node.scrollTop = node.scrollHeight;
  }, [messages]);

  const lastUserMessage = [...messages]
    .reverse()
    .find((message) => message.role === "user");

  return (
    <section
      className="chat-window"
      ref={scrollRef}
      aria-label="Chat conversation"
      aria-live="polite"
    >
      {messages.map((message) => (
        <ChatMessage
          key={message.id}
          message={message}
          onRetry={
            message.kind === "error" && lastUserMessage
              ? () => onRetryLast(lastUserMessage.text)
              : undefined
          }
        />
      ))}
    </section>
  );
}
