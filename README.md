# VehicleGPT — Local Vehicle Telemetry Assistant

VehicleGPT is a local, offline-first vehicle-information assistant built on
**simulated telemetry from Eclipse SUMO**. It ships with a FastAPI backend that
answers natural-language questions over an SQLite telemetry database, and a
React + Vite chat/dashboard frontend.

> **Honesty note:** this project does **not** use real CAN bus / ECU data —
> all telemetry is **simulated Eclipse SUMO traffic telemetry**, and every
> answer says so. Model integration status: the assistant runs fully offline
> with a deterministic plan pipeline (`mode: "rule_based"`). A model
> provider adapter exists (`backend/model_provider.py`) but **no inference
> endpoint is configured in this environment**, so it is disabled by default
> and the app makes no network calls (see §Model integration status).

---

## 1. Architecture overview

```text
Browser (React + Vite, http://127.0.0.1:5173)
    │  fetch() + JSON, CORS-restricted to the Vite dev origins
    ▼
FastAPI app (app.py, http://127.0.0.1:8000)   ← request handling, validation, CORS
    │
    ├── backend/schemas.py                    ← Pydantic request/response models
    ├── backend/assistant_service.py          ← pipeline glue + conversation context
    │       1. resolve conversation context (per conversation id, bounded)
    │       2. question → structured QUERY PLAN (planner.py or configured model)
    │       3. plan → parameterized SQL (plan_executor.py, read-only connection)
    │       4. answer built ONLY from retrieved rows (numbers never invented)
    │       5. optional configured-model rephrase (number-preserving guard)
    ├── backend/planner.py                    ← NL interpretation + allowlist validation
    ├── backend/plan_executor.py              ← the only place plans become SQL
    ├── backend/model_provider.py             ← optional LLM adapter (disabled by default)
    ├── backend/query_telemetry.py            ← legacy rule engine (fallback layer, preserved)
    └── data/vehiclegpt.db                    ← SQLite: telemetry (~157k rows, 300 vehicles),
                                                chat_history, conversation_state
```

### How questions become answers

The user's question (plus bounded conversation context) is mapped to a
**validated structured plan**, e.g.:

```json
{
  "intent": "compare_vehicle_speeds",
  "vehicle_ids": ["1", "2"],
  "metric": "average_speed",
  "threshold_kmh": null,
  "direction": null,
  "aggregate_scope": null
}
```

Every field is validated against an allowlist (`planner.plan_is_valid`) before
anything executes. No model output ever reaches SQLite as SQL: the statements
live in `backend/plan_executor.py`, are fully parameterized, run aggregated
inside SQLite (no whole-table loads) and on a `PRAGMA query_only = ON`
connection. Questions outside the plan vocabulary fall back to the original
rule engine, and anything still unmatched gets a helpful "I cannot answer that
question yet" — never invented data.

### Questions the assistant now understands (flexible phrasings)

- Fleet counts: "How many vehicles were observed?", "Vehicle count?"
- Averages: "What is the average speed?", "Can you tell me the average speed
  across all recorded vehicles?" (answers both the row-level average and the
  per-vehicle average, clearly labeled)
- Extremes: maximum/minimum/top/lowest speed, "Which vehicle was the
  fastest/slowest and what speed did it reach?"
- Records: total or per vehicle ("How many telemetry records exist?",
  "How many records does vehicle 1 have?")
- Per-vehicle: "Tell me about vehicle 1.", "What is vehicle 1's average
  speed?", "What speed did vehicle 1 reach at 10 s?"
- Comparisons: "Compare the average speeds of vehicles 1 and 2."
- Thresholds: "Which vehicles exceeded 30 km/h?" (+ "How many …")
- Derived metrics: "What is the difference between the maximum and average
  recorded speed?"
- Acceleration: "What does the recorded acceleration tell us?"
- Dataset overview: "Summarize the available telemetry data."
- Congestion: "What can you infer from these records about traffic
  congestion?" (observed facts vs. clearly labeled interpretation)
- Follow-ups within a conversation: "Which vehicle was the fastest?" →
  "What was its average speed?" ("its" resolves to the previous vehicle;
  ambiguous references produce a short clarification question)

If a question needs data the database doesn't have, the assistant explains
what is missing instead of fabricating numbers.

### API endpoints

| Method | Path | Purpose |
|---|---|---|
| GET  | `/` | Project name, version, status, endpoint list |
| GET  | `/health` | Backend + database health probe |
| GET  | `/api/stats` | Records, vehicles, avg/min/max speed, time range |
| GET  | `/api/vehicles?page=&page_size=` | Paginated vehicle list with per-vehicle stats |
| GET  | `/api/vehicles/{vehicle_id}` | Detail stats for one vehicle (404 if unknown) |
| POST | `/api/ask` | Structured answer (see below) |
| POST | `/ask` | Backward-compatible alias of `/api/ask` |
| GET  | `/api/history` | Persisted conversation history (optional `conversation_id` filter) |
| DELETE | `/api/history` | Clear persisted conversation history |

`POST /api/ask` request (both fields optional except `question`):

```json
{
  "question": "Compare the average speeds of vehicles 1 and 2.",
  "conversation_id": "optional-client-generated-id"
}
```

Response (original fields unchanged; `evidence` and `clarification` are new
optional extras so existing clients keep working):

```json
{
  "question": "...",
  "answer": "Vehicle 1: average 39.18 km/h ... ",
  "source": "sqlite_telemetry",
  "mode": "rule_based",
  "success": true,
  "evidence": {"plan": "intent=compare_vehicle_speeds; vehicles=1,2; metric=average_speed", "row_count": 2},
  "clarification": false
}
```

`mode` is `"rule_based"` for deterministic pipeline answers and
`"llm_grounded"` only when a configured model provider actually contributed
while the answer stayed grounded in queried rows. `conversation_id` scopes
follow-up context: different ids never share context. Errors: `422` invalid
input, `404` unknown vehicle, `503` database unavailable. The server binds to
`127.0.0.1` only; CORS is restricted to `http://localhost:5173` and
`http://127.0.0.1:5173`.

---

## 2. Project folder structure

```text
D:\VehicleGPT\
├── app.py                          # FastAPI entry point (uvicorn app:app)
├── requirements.txt                # Backend dependencies
├── README.md
├── backend\
│   ├── query_telemetry.py          # Existing rule-based query engine (preserved)
│   ├── telemetry_service.py        # Read-only SQLite data access layer
│   ├── assistant_service.py        # Answer generation + chat history (LLM swap point)
│   ├── schemas.py                  # Pydantic models
│   └── import_telemetry.py         # One-time CSV → SQLite importer (manual only)
├── frontend\
│   ├── index.html
│   ├── package.json
│   ├── vite.config.js              # dev proxy to the backend (optional convenience)
│   ├── .env.example                # VITE_API_BASE_URL documentation
│   └── src\
│       ├── main.jsx
│       ├── App.jsx
│       ├── api\client.js           # Single API client module
│       ├── components\             # Sidebar, ChatWindow, ChatMessage, MessageInput, StatsCards, VehicleExplorer
│       └── styles\global.css
├── simulator\                      # Eclipse SUMO scenario (city.net.xml, traffic.rou.xml, vehicle.sumocfg, collect_telemetry.py)
├── data\
│   ├── vehicle_telemetry.csv       # Raw telemetry export from SUMO
│   └── vehiclegpt.db               # SQLite database (never recreated at startup)
└── tests\test_api.py               # pytest suite for the API
```

---

## 3. Prerequisites

- Windows 10/11
- Python 3.12+ (developed and tested on Python 3.14)
- Node.js 18+ and npm (frontend)
- Optional: Eclipse SUMO (only if you want to regenerate telemetry data —
  not needed to run the app)

## 4. Install dependencies

Backend (CMD window 1):

```cmd
cd /d D:\VehicleGPT
python -m pip install -r requirements.txt
```

Frontend (CMD window 2):

```cmd
cd /d D:\VehicleGPT\frontend
npm install
```

## 5. Run the application

Backend (CMD window 1):

```cmd
cd /d D:\VehicleGPT
python -m uvicorn app:app --host 127.0.0.1 --port 8000
```

Frontend (CMD window 2):

```cmd
cd /d D:\VehicleGPT\frontend
npm run dev
```

Then open **http://localhost:5173** in your browser.

On startup the backend only *reads* `data\vehiclegpt.db`. It never creates,
deletes, or re-imports the database automatically. To (re)build the database
from the CSV by hand, run explicitly:

```cmd
cd /d D:\VehicleGPT
python backend\import_telemetry.py
```

> ⚠️ That script **replaces all rows** in the `telemetry` table from the CSV.
> Run it only when you actually want to re-import.

Frontend connection configuration: copy `frontend\.env.example` to
`frontend\.env.local` and set `VITE_API_BASE_URL=http://127.0.0.1:8000`
(this is also the default — only needed if you change ports). Restart
`npm run dev` after changing it.

## 6. Test the API

```cmd
curl http://127.0.0.1:8000/health
curl http://127.0.0.1:8000/api/stats
curl "http://127.0.0.1:8000/api/vehicles?page=1&page_size=5"
curl -X POST http://127.0.0.1:8000/api/ask -H "Content-Type: application/json" -d "{\"question\":\"What is the average speed?\"}"
```

Expected for `/api/stats` (with the current dataset):
`{"total_records":157013, "total_vehicles":300, "average_speed_kmh":5.26,
"maximum_speed_kmh":62.22, ...}` — values come from the database at request
time; they are not hardcoded.

Automated tests:

```cmd
cd /d D:\VehicleGPT
python -m pytest tests\ -v
```

## 7. Verify the database connection

```cmd
python -m sqlite3 D:\VehicleGPT\data\vehiclegpt.db "SELECT COUNT(*) FROM telemetry;"
```

(If `sqlite3` is not installed, `curl http://127.0.0.1:8000/health` reports
`database.connected: true` plus record/vehicle counts, and `/health` returns
`status: "degraded"` when the file is missing.)

## 8. Troubleshooting

| Problem | Fix |
|---|---|
| **CORS errors in the browser console** | Make sure the frontend runs on `http://localhost:5173` or `http://127.0.0.1:5173` (the only allowed origins) and the backend is on port 8000. If you changed ports, update `FRONTEND_ORIGINS` in `app.py` and `VITE_API_BASE_URL` in `frontend\.env.local`. |
| **`ModuleNotFoundError: fastapi/uvicorn`** | Run `python -m pip install -r requirements.txt` in the same Python environment the server uses (`python --version` / `python -m pip --version` to check which one). |
| **`Error while binding port 8000` (or 5173)** | Another process holds the port: `netstat -ano | findstr :8000`, then `taskkill /PID <pid> /F` (a stale server may sit on the port even after its launcher was closed — kill the PID that *netstat* reports). Or start on another port (`--port 8001` + matching `VITE_API_BASE_URL`). |
| **`Telemetry database file not found` / 503 responses** | `data\vehiclegpt.db` is missing. Create it with `python backend\import_telemetry.py` (see warning above). |
| **Backend shows "offline" in the UI** | Start the backend first (window 1), then reload the frontend; the sidebar status probes `/health` every 30 s. |
| **Wrong Python being used** | 3.14 is expected; check `python --version`. If multiple Pythons are installed, prefer `py -3.14 -m pip install -r requirements.txt` and `py -3.14 -m uvicorn app:app ...`. |

## 9. Model integration status (GLM / local SLM) — read this

**No inference endpoint is configured in this environment.** GLM is available
to the coding assistant (Freebuff) at development time, but the running
application has no callable model endpoint, so **the app does not call any
model and makes no network requests**. The assistant is honest about this:
every answer reports `mode: "rule_based"` while no provider is configured.

The configuration point exists and is real: `backend/model_provider.py`
speaks the OpenAI-compatible chat-completions protocol. Set these Windows
environment variables (before starting uvicorn) and the adapter activates:

```cmd
set VHGPT_LLM_BASE_URL=http://127.0.0.1:8080/v1
set VHGPT_LLM_API_KEY=optional-if-local
set VHGPT_LLM_MODEL=your-model-id
python -m uvicorn app:app --host 127.0.0.1 --port 8000
```

- **Local vs remote:** the URL decides. A local runtime (e.g. llama.cpp on
  `127.0.0.1`) needs **no internet**; a remote endpoint needs internet.
- **What the model may do when configured:** (1) map the question to one of
  the application's allowlisted intents — the produced plan is re-validated
  by `planner.plan_is_valid`, so the model can never issue SQL or pick
  unapproved fields; (2) rephrase an already-grounded answer, accepted only
  if **every number it outputs also exists in the grounded answer** (checked
  programmatically; otherwise the grounded text is used unchanged).
- **The model can never:** write to the database, execute SQL, or introduce
  numbers that were not retrieved from SQLite.
- Answers produced through a configured provider are labeled
  `mode: "llm_grounded"`.

## 10. Current limitations

- **No model runs by default.** Without `VHGPT_LLM_*` env vars the pipeline
  is deterministic; intent recognition handles a broad but finite phrasing
  vocabulary (see §1), and unmatched questions fall back to the legacy rules,
  then to the honest "cannot answer" message.
- **Context is one vehicle-resolution level.** Follow-ups resolve "its/that
  vehicle" to the last named vehicle(s) in the same conversation id; deep
  multi-hop references ("the second one from before") are not tracked.
- **Data is synthetic.** Telemetry is SUMO-simulated traffic, not real CAN
  bus / ECU / camera / battery data. The UI and all answers state this.
- **No authentication required** — it binds to localhost only.
- Chat history is persisted in `data\vehiclegpt.db`; the browser keeps the
  session conversation in `sessionStorage`. Conversation context rows live
  in a separate `conversation_state` table and contain no personal data
  (only ids, intents and metrics).
- No cloud services, Docker, PostgreSQL or Redis are used or required.
