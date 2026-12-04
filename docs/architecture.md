# FireGuard 360 — Architecture

> Hackathon prototype. All sensor data is **simulated**. FireGuard 360 is not a certified fire
> alarm or life-safety system and does **not** contact emergency services.

## Overview

```
┌────────────────────────── Browser (React + TypeScript) ──────────────────────────┐
│ Overview · Building Monitoring · AI Center · Sensors · Emergency · Incidents ·    │
│ Analytics · Settings          zustand store ◄── WebSocket /ws (+ /api/state poll) │
└───────────────────────────────────────┬──────────────────────────────────────────┘
                                        │ REST /api/*  +  WebSocket /ws
┌───────────────────────────────────────▼──────────────────────────────────────────┐
│ FastAPI (single process)                                                          │
│                                                                                   │
│  SimulationEngine (asyncio task, tick every 2 s, work runs in a worker thread)    │
│    ├─ scenario physics per room ─► simulated sensor readings (temp, smoke index)  │
│    ├─ 60 s sliding window per room                                                │
│    ├─ AnalysisService (batched for all rooms)                                     │
│    │     features ─► Isolation Forest (anomaly) ─► Random Forest (risk class)     │
│    │     RuleEngine (independent, deterministic)                                  │
│    │     combine_status = max(rule status, AI status with ≥60 % probability)      │
│    │     risk score 0–100 + explanation + recommended action                      │
│    ├─ hysteresis (rules escalate instantly; AI needs 2 ticks; de-escalation 3)    │
│    └─ IncidentService ─► incidents, notifications, event log (DB) ─► WS broadcast │
│                                                                                   │
│  REST routers: auth, building, sensors, ai, incidents, simulation, analytics,     │
│                notifications, settings          RBAC: VIEWER < OPERATOR < ADMIN   │
└───────────────────────────────────────┬──────────────────────────────────────────┘
                                        │ SQLAlchemy 2 + Alembic
                         PostgreSQL (production) / SQLite (fallback)
```

FastAPI also serves the built frontend (`frontend/dist`) so the whole product runs from
**one origin and one container**. In development the Vite dev server proxies `/api` and `/ws`.

## Backend modules (`backend/app`)

| Module | Responsibility |
|---|---|
| `core/config.py` | Settings from environment / `.env` (pydantic-settings) |
| `core/security.py` | bcrypt password hashing, JWT (HS256), role checks, `PUBLIC_READ` |
| `database/` | engine/session, Alembic runner (`run_migrations`), seed data |
| `models/entities.py` | ORM: User, Building, Floor, Room, Sensor, SensorReading, AIAnalysis, Incident, Notification, EventLog, SystemSetting |
| `ml/` | feature engineering, synthetic dataset, training, model loading, inference, explanations |
| `services/rule_engine.py` | deterministic safety rules + `combine_status` |
| `services/analysis_service.py` | full pipeline for one or many windows |
| `services/incident_service.py` | incident lifecycle, notifications, activity log |
| `services/realtime.py` | WebSocket hub (thread-safe publish) |
| `simulation/engine.py` | sensor simulator, scenarios, guided demo, reset |
| `api/core_routes.py`, `api/ops_routes.py` | REST API |
| `main.py` | app factory, startup bootstrap, WebSocket, static frontend |

### Startup sequence
1. `alembic upgrade head` (migrations run automatically).
2. Seed (only if empty): 3 demo users, 1 building, 3 floors, 15 rooms, 30 sensors, default
   thresholds and ~3 h of simulated history.
3. Load ML models (if artifacts are missing they are trained automatically — deterministic, seed 42).
4. Load the simulation state from the DB and start the tick loop.

### Safety design
* **The rule engine is independent of the AI.** It evaluates the latest readings against
  configurable thresholds (temperature, smoke index, rate-of-rise, sensor availability, impossible values).
* `combine_status` takes the **more severe** of the rule result and the AI-implied status, so an AI
  prediction of NORMAL can **never** cancel a rule-based CRITICAL alarm (unit-tested).
* The AI may escalate early (WARNING/CRITICAL) only with ≥ 60 % probability mass, sustained 2 ticks.
* A failed temperature sensor does not mask smoke-based alarms (unit-tested).
* Simulation reset restores sensors and closes open incidents with a note; **history is never deleted**.

### Realtime
Every tick broadcasts a `tick` snapshot (all rooms, summary, simulation status) plus `events`,
`notification` and `incident` messages. The client reconnects with back-off and falls back to
polling `/api/state` every 3 s if WebSockets are unavailable.

### Data retention
Readings are stored every tick (30 per 2 s ≈ 1.3 M rows/day). For long-running deployments add a
retention job (e.g. delete readings older than 30 days); AI analyses are stored on status changes and
every 5th tick.

## Frontend (`frontend/src`)

| Folder | Content |
|---|---|
| `layouts/Shell.tsx` | sidebar, top bar (START DEMO, connection, notifications, language, user), login modal, emergency overlay |
| `pages/` | the 8 pages |
| `components/building/` | SVG isometric 3-floor building model, floor tabs, legend |
| `components/RoomDetail.tsx` | live room drawer (readings chart, sensors, AI verdicts, explanation) |
| `hooks/` | zustand store, realtime connection, data fetching |
| `services/api.ts` | REST client (JWT in localStorage) |
| `i18n/` | English and Russian dictionaries; add `kk.ts` for Kazakh |
