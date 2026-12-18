
import { useCallback, useEffect, useState } from "react";
import { Activity, Car, MessageSquare } from "lucide-react";

import Sidebar from "./components/Sidebar.jsx";
import ChatWindow from "./components/ChatWindow.jsx";
import MessageInput from "./components/MessageInput.jsx";
import StatsCards from "./components/StatsCards.jsx";
import VehicleExplorer from "./components/VehicleExplorer.jsx";
import SimulationControlCenter from "./components/SimulationControlCenter.jsx";

import { api, BASE_URL } from "./api/client.js";

const CONVERSATION_KEY = "vehiclegpt_conversation_id";
const MESSAGES_KEY = "vehiclegpt_messages";
const RECENT_KEY = "vehiclegpt_recent_questions";

function createId() {
  return globalThis.crypto?.randomUUID?.() ??
    `${Date.now()}-${Math.random().toString(16).slice(2)}`;
}

function createConversationId() {
  return `vehicle-${createId()}`;
}

function readSession(key, fallback) {
  try {
    const value = sessionStorage.getItem(key);
    return value ? JSON.parse(value) : fallback;
  } catch {
    return fallback;
  }
}

function getAssistantText(result) {
  return (
    result?.answer ??
    result?.response ??
    result?.message ??
    result?.text ??
    "The assistant returned no answer."
  );
}

export default function App() {
  const [view, setView] = useState("chat");

  const [conversationId, setConversationId] = useState(
    () => sessionStorage.getItem(CONVERSATION_KEY) || createConversationId()
  );

  const [messages, setMessages] = useState(() =>
    readSession(MESSAGES_KEY, [
      {
        id: createId(),
        role: "assistant",
        text: "Hello! I am VehicleGPT. Ask me questions about vehicle telemetry, recorded signals, vehicle performance, and simulation data.",
      },
    ])
  );

  const [recentQuestions, setRecentQuestions] = useState(() =>
    readSession(RECENT_KEY, [])
  );

  const [backend, setBackend] = useState("checking");

  const [stats, setStats] = useState({
    loading: true,
    error: null,
    data: null,
  });

  const [sendError, setSendError] = useState(null);

  // Persist the active conversation and messages in this browser session.
  useEffect(() => {
    sessionStorage.setItem(CONVERSATION_KEY, conversationId);
  }, [conversationId]);

  useEffect(() => {
    sessionStorage.setItem(MESSAGES_KEY, JSON.stringify(messages));
  }, [messages]);

  useEffect(() => {
    sessionStorage.setItem(RECENT_KEY, JSON.stringify(recentQuestions));
  }, [recentQuestions]);

  // Check backend availability.
  const checkBackend = useCallback(async () => {
    try {
      await api.getHealth();
      setBackend("online");
    } catch {
      setBackend("offline");
    }
  }, []);

  useEffect(() => {
    checkBackend();

    const timer = setInterval(checkBackend, 30000);
    return () => clearInterval(timer);
  }, [checkBackend]);

  // Load telemetry statistics.
  const loadStats = useCallback(async () => {
    setStats((current) => ({
      ...current,
      loading: true,
      error: null,
    }));

    try {
      const data = await api.getStats();

      setStats({
        loading: false,
        error: null,
        data,
      });
    } catch (error) {
      setStats({
        loading: false,
        error: error.message,
        data: null,
      });
    }
  }, []);

  useEffect(() => {
    loadStats();
  }, [loadStats]);

  // Submit a question to the VehicleGPT backend.
  const sendQuestion = useCallback(
    async (question) => {
      const cleanQuestion = question.trim();
      if (!cleanQuestion) return;

      const userMessage = {
        id: createId(),
        role: "user",
        text: cleanQuestion,
      };

      const loadingMessage = {
        id: createId(),
        role: "assistant",
        loading: true,
      };

      setMessages((current) => [
        ...current,
        userMessage,
        loadingMessage,
      ]);

      setRecentQuestions((current) => [
        cleanQuestion,
        ...current.filter((item) => item !== cleanQuestion),
      ].slice(0, 8));

      setSendError(null);

      try {
        const result = await api.ask(cleanQuestion, conversationId);

        const assistantMessage = {
          id: createId(),
          role: "assistant",
          text: getAssistantText(result),
          success: result?.success,
          mode: result?.mode,
          source: result?.source,
          clarification: result?.clarification,
          evidence: result?.evidence,
        };

        setMessages((current) =>
          current.map((message) =>
            message.id === loadingMessage.id
              ? assistantMessage
              : message
          )
        );

        setSendError(null);
      } catch (error) {
        setMessages((current) =>
          current.map((message) =>
            message.id === loadingMessage.id
              ? {
                  id: createId(),
                  role: "assistant",
                  kind: "error",
                  text: error.message,
                }
              : message
          )
        );

        setSendError(error.message);
      }
    },
    [conversationId]
  );

  // Start a fresh chat without deleting backend records.
  const handleNewChat = () => {
    setConversationId(createConversationId());
    setMessages([
      {
        id: createId(),
        role: "assistant",
        text: "New conversation started. What would you like to know about your vehicle telemetry?",
      },
    ]);
    setSendError(null);
    setView("chat");
  };

  // Clear persisted backend history and local recent questions.
  const handleClearHistory = async () => {
    const confirmed = window.confirm(
      "Clear the persisted VehicleGPT conversation history?"
    );

    if (!confirmed) return;

    try {
      await api.clearHistory();
      setRecentQuestions([]);
      setMessages([
        {
          id: createId(),
          role: "assistant",
          text: "Conversation history cleared. You can start asking new questions.",
        },
      ]);
      setConversationId(createConversationId());
      setSendError(null);
    } catch (error) {
      window.alert(`Could not clear history: ${error.message}`);
    }
  };

  const handleSelectQuestion = (question) => {
    setView("chat");
    sendQuestion(question);
  };

  const pageTitle =
    view === "chat"
      ? "Vehicle Intelligence Assistant"
      : view === "vehicles"
      ? "Vehicle Data Explorer"
      : "Simulation Control Center";

  return (
    <div className="app-shell">
      <Sidebar
        view={view}
        onNavigate={setView}
        onNewChat={handleNewChat}
        recentQuestions={recentQuestions}
        onSelectQuestion={handleSelectQuestion}
        onClearHistory={handleClearHistory}
        backendStatus={backend}
        backendUrl={BASE_URL}
      />

      <main className="main-content">
        <header className="main-header">
          <div className="header-title">
            {view === "chat" ? (
              <MessageSquare size={18} aria-hidden="true" />
            ) : view === "vehicles" ? (
              <Car size={18} aria-hidden="true" />
            ) : (
              <Activity size={18} aria-hidden="true" />
            )}

            <h1>{pageTitle}</h1>
          </div>

          <div className={`connection-badge ${backend}`}>
            <span className="dot" aria-hidden="true" />
            {backend === "online"
              ? "Backend connected"
              : backend === "checking"
              ? "Connecting…"
              : "Backend offline"}
          </div>
        </header>

        {view === "chat" && (
          <section className="chat-view">
            <StatsCards stats={stats} onRetry={loadStats} />

            <ChatWindow
              messages={messages}
              sendError={sendError}
              onRetryLast={sendQuestion}
            />

            <MessageInput
              onSubmit={sendQuestion}
              disabledSend={backend !== "online"}
            />
          </section>
        )}

        {view === "vehicles" && (
          <VehicleExplorer api={api} />
        )}

        {view === "simulation" && (
          <SimulationControlCenter api={api} />
        )}
      </main>
    </div>
  );
}
