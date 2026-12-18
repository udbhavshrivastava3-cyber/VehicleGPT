
// Single API client for VehicleGPT.
// The backend base URL comes from the VITE_API_BASE_URL environment variable.

const BASE_URL = import.meta.env.VITE_API_BASE_URL ?? "http://127.0.0.1:8000";

const BASE = `${BASE_URL}`.replace(/\/$/, "");

async function request(path, options = {}) {
  let response;

  try {
    response = await fetch(`${BASE}${path}`, {
      headers: { "Content-Type": "application/json" },
      ...options,
    });
  } catch {
    throw new Error(
      "Could not reach the VehicleGPT backend. Is it running on " + BASE_URL + "?"
    );
  }

  if (!response.ok) {
    let detail = `Request failed (HTTP ${response.status})`;

    try {
      const body = await response.json();
      if (body && typeof body.detail === "string") {
        detail = body.detail;
      }
    } catch {
      // Keep the generic message for non-JSON error responses.
    }

    throw new Error(detail);
  }

  return response.json();
}

export const api = {
  // Existing API methods
  getRoot: () => request("/"),
  getHealth: () => request("/health"),
  getStats: () => request("/api/stats"),

  getVehicles: (page = 1, pageSize = 20) =>
    request(`/api/vehicles?page=${page}&page_size=${pageSize}`),

  getVehicle: (vehicleId) =>
    request(`/api/vehicles/${encodeURIComponent(vehicleId)}`),

  getVehicleTimeseries: (vehicleId, limit = 2000) =>
    request(
      `/api/vehicles/${encodeURIComponent(vehicleId)}/timeseries?limit=${limit}`
    ),

  ask: (question, conversationId = null) =>
    request("/api/ask", {
      method: "POST",
      body: JSON.stringify(
        conversationId
          ? { question, conversation_id: conversationId }
          : { question }
      ),
    }),

  getHistory: (limit = 50) => request(`/api/history?limit=${limit}`),

  clearHistory: () => request("/api/history", { method: "DELETE" }),

  // Central simulation API methods
  getSimulationStatus: () =>
    request("/api/simulation/status"),

  getSimulationCanFrames: (limit = 50) =>
    request(`/api/simulation/can-frames?limit=${encodeURIComponent(limit)}`),

  configureSimulation: (vehicleCount, intervalSeconds) =>
    request("/api/simulation/configure", {
      method: "POST",
      body: JSON.stringify({
        vehicle_count: vehicleCount,
        interval_seconds: intervalSeconds,
      }),
    }),

  startSimulation: () =>
    request("/api/simulation/start", { method: "POST" }),

  pauseSimulation: () =>
    request("/api/simulation/pause", { method: "POST" }),

  resumeSimulation: () =>
    request("/api/simulation/resume", { method: "POST" }),

  stopSimulation: () =>
    request("/api/simulation/stop", { method: "POST" }),
};

export { BASE_URL };
