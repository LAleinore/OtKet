# FireGuard 360

**AI-powered smart fire safety management platform** — hackathon prototype for INNOFEST Qyzylorda 2026.

> ⚠️ **Prototype disclaimer.** All sensor data is **simulated**. The models are trained on a documented
> **synthetic** dataset. FireGuard 360 is **not** a certified fire alarm or life-safety system and it does
> **not** contact emergency services automatically — operators must call **112 / 101** themselves.

---

## 1. Problem
Conventional fire alarms in offices react only when a fixed threshold is crossed, give operators little
context, and treat a broken sensor the same as silence. Facility teams need earlier warnings, a clear
picture of *where* and *why*, and a record of every event.

## 2. Solution
FireGuard 360 monitors every room of a building through (simulated) temperature and smoke sensors and
combines two independent layers:

* a **deterministic safety rule engine** (thresholds, rate-of-rise, sensor health) that always has the final word on alarms, and
* an **AI layer** — an Isolation Forest anomaly detector plus a Random Forest risk classifier — that spots
  dangerous *patterns* early and explains them in plain language.

The AI can raise an early warning but can **never cancel** a rule-based CRITICAL alarm.

## 3. Main features
* Live 3-floor isometric building model with 15 clickable rooms, colour-coded by status
* Real-time updates over WebSocket (with automatic polling fallback)
* AI Intelligence Center: class probabilities, anomaly score, risk score breakdown, feature contributions,
  explanation, model metrics and a what-if simulator
* Emergency Center with 8 simulation scenarios and a one-click **SIMULATE FIRE**
* **START DEMO**: a repeatable ~85-second guided scenario with a progress checklist
* Incident lifecycle (active → acknowledged → resolved) with timeline, notifications and activity feed
* Incident history with filters and CSV export; analytics with trends and CSV exports
* Sensor management (enable/disable, maintenance, health), configurable thresholds
* Role-based access (ADMIN / OPERATOR / VIEWER), JWT auth
* English and Russian UI, partial Kazakh (missing strings fall back to English)

**Advanced modules** (details: [docs/advanced_features.md](docs/advanced_features.md)):
* **Building Designer** — upload a floor plan (PDF / PNG / JPG / SVG / DXF) or a generated sample; computer
  vision + vector parsing detect rooms, doors, corridors, stairs and exits with confidence values; every
  element is reviewed, edited and approved by an administrator before the model is published
* **Sensor placement suggestions** for temperature and smoke devices (simulated, not a certified design)
* **2D digital twin and evacuation routing** — A* / Dijkstra on a graph built from the approved geometry,
  avoiding blocked and caution zones, with an alternative route
* **Emergency communication** — alert preview, typed confirmation (`EVACUATE`), multilingual messages
  (kk / ru / en), per-recipient delivery tracking, All Clear / cancellation, full timeline.
  Delivery is **simulated by default**; no real SMS is sent unless a gateway is explicitly configured
* **Recipients & geofences** — consent management, CSV import, masked contacts for operators,
  one-click simulated demo recipients, privacy-preserving location (distance class only)
* **My Safety** page for employees (consent, latest alert, "I am safe" / "I need help")

## 4. Architecture
React SPA ⇄ FastAPI (REST + WebSocket) ⇄ PostgreSQL/SQLite. The sensor simulator, AI pipeline, rule
engine and incident service run inside the API process. FastAPI also serves the built frontend, so the
product is a **single origin / single container**. Details: [docs/architecture.md](docs/architecture.md).

## 5. Technologies
**Frontend:** React 18, TypeScript, Vite, Tailwind CSS, Recharts, Lucide icons, Framer Motion, zustand, React Router.
**Backend:** Python, FastAPI, Pydantic v2, SQLAlchemy 2, Alembic, PyJWT, bcrypt, WebSockets.
**AI/ML:** scikit-learn (IsolationForest, RandomForestClassifier), NumPy, pandas, joblib.
**Database:** PostgreSQL (production) with SQLite fallback.
**Tests:** pytest, Vitest + Testing Library. **Deployment:** Docker, docker-compose, Render blueprint.

## 6. AI explanation
Each room keeps a 60-second window of readings. 15 features (current/mean/max values, slopes in °C/min,
smoke change, heat-smoke index, sensor availability, share of impossible readings) feed:
1. **Isolation Forest** (trained on normal windows only) → anomaly score 0–1;
2. **Random Forest** → probabilities for NORMAL / WARNING / CRITICAL / SENSOR_FAULT;
3. **Rule engine** → status and reasons.

Final status = the more severe of the rule status and the AI status (AI needs ≥ 60 % probability).
A 0–100 risk score, risk factors, an explanation built from the actual readings and recommended actions
are produced for every room every 2 seconds. Full details and metrics: [docs/ml_documentation.md](docs/ml_documentation.md).

Held-out **synthetic** test split (2,500 windows): Random Forest accuracy **0.9928**, macro F1 **0.9928**
(5-fold CV 0.9896 ± 0.0024); Isolation Forest ROC AUC **0.9709**, precision 0.9946, recall 0.6864.
These numbers describe the simulated scenarios only.

## 7. Installation
Requirements: **Python 3.11+** (tested with 3.13), **Node.js 18+** (tested with 22), npm.
PostgreSQL 14+ is optional (SQLite is used when `DATABASE_URL` is empty).

```bash
git clone <your-repo-url> fireguard360
cd fireguard360
cp .env.example .env          # Windows: copy .env.example .env  — then edit SECRET_KEY

# backend
cd backend
python -m venv .venv
# Windows: .venv\Scripts\activate     macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt

# frontend
cd ../frontend
npm install
```

## 8. Running locally
**Option A — one origin (recommended for demos):**
```bash
cd frontend && npm run build          # creates frontend/dist
cd ../backend && uvicorn app.main:app --host 127.0.0.1 --port 8000
```
Open http://localhost:8000. API docs: http://localhost:8000/docs.

**Option B — development with hot reload (two terminals):**
```bash
cd backend && uvicorn app.main:app --reload --port 8000
cd frontend && npm run dev             # http://localhost:5173 (proxies /api and /ws)
```
Run **one** backend process/worker: the simulation runs inside it.

## 9. Database setup
* **SQLite (default):** nothing to do — `backend/fireguard360.db` is created on first start.
* **PostgreSQL:**
  ```sql
  CREATE USER fireguard WITH PASSWORD 'change-me';
  CREATE DATABASE fireguard360 OWNER fireguard;
  ```
  then set `DATABASE_URL=postgresql+psycopg2://fireguard:change-me@localhost:5432/fireguard360` in `.env`.

Migrations (`backend/migrations`, Alembic) run automatically at startup. Manual use:
```bash
cd backend
alembic upgrade head
alembic revision --autogenerate -m "describe change"   # after editing models
```
Seed data (3 users, building, 15 rooms, 30 sensors, thresholds, ~3 h history) is inserted only into an empty database.

## 10. Model training
Trained models are included in `ml/models/`. To retrain (deterministic, seed 42, < 1 minute):
```bash
cd backend
python -m app.ml.train
```
This regenerates `ml/datasets/synthetic_sensor_dataset.csv`, the two `.joblib` models and
`model_metadata.json` (metrics, confusion matrix, feature importances). Restart the backend afterwards.
If model files are missing at startup they are trained automatically.

## 11. Running tests
```bash
cd backend && python -m pytest          # 56 tests: API, auth/RBAC, rules, ML, incidents, simulation, blueprint recognition,
                                        #   publishing, evacuation routing, notifications, recipients, geofences, privacy
cd frontend && npm test                 # 8 tests: navigation, building model, AI page, alerts, overlay, simulation controls, …
cd frontend && npm run typecheck
```
Backend tests use a temporary SQLite database and drive the simulation tick by tick.

## 12. Deployment
**Docker + PostgreSQL:**
```bash
cp .env.example .env        # set SECRET_KEY, add POSTGRES_PASSWORD=<strong password>
docker compose up --build   # http://localhost:8000
```
**Single container** (any Docker host): `docker build -t fireguard360 .` then run with
`-e DATABASE_URL=... -e SECRET_KEY=... -p 8000:8000`. The image builds the frontend, installs the backend,
and exposes a health check at `/api/health`.

**Render.com:** push the repo to GitHub, then *New → Blueprint* and select the repository; `render.yaml`
creates the web service and a PostgreSQL database and generates `SECRET_KEY`. Set the seed passwords in
the dashboard. Free instances sleep when idle, which pauses the simulation.

Other hosts (Railway, Fly.io, a VPS) work with the same Dockerfile. Use a **single instance**, and make sure
the proxy supports WebSockets (the UI falls back to polling otherwise).

## 13. Demo instructions
1. Sign in as **admin**. 2. Click **START DEMO** in the top bar. 3. Watch the Server Room go
normal → AI early warning → anomaly → rule-confirmed CRITICAL with an emergency overlay (~80 s).
4. Open the room, the Emergency Center and the AI Center to explain the result. 5. **Reset simulation** to repeat.

**Judges' scenario (18 steps):** create a building → import a sample plan → review the AI-detected
rooms, doors, corridors and exits → approve → publish → simulate a fire → AI + rule engine verify it →
evacuation route → preview and send a **simulated** evacuation alert → delivery results → timeline.
For a newly created building use **Recipients & Alerts → Add demo recipients** first (simulated recipients
with fictional numbers). Step-by-step table: [docs/demo_guide.md](docs/demo_guide.md).

## 14. Demo credentials
| Role | Username | Password | Can |
|---|---|---|---|
| ADMIN | `admin` | `FireGuard!2026` | everything, incl. thresholds and sensor settings |
| OPERATOR | `operator` | `Operator!2026` | run simulations, acknowledge/resolve incidents |
| VIEWER | `viewer` | `Viewer!2026` | read-only |

> 🔒 **These are demo passwords and must be changed before any production deployment** — set
> `SEED_*_PASSWORD` in the environment *before the first start* (accounts are created only when the users
> table is empty) and set a strong `SECRET_KEY`. With `ENVIRONMENT=production` the app refuses to start
> with the development secret key.

## 15. Limitations
* Sensor data is simulated; there is no hardware integration yet (MQTT / Modbus gateways would be next).
* ML models are trained and evaluated on synthetic data; real-world accuracy is unknown.
* The smoke value is a normalized simulated index, not a calibrated physical measurement.
* No automatic emergency-service calls, no SMS/e-mail delivery (in-app notifications only).
* Single-process design: one backend instance (the simulator lives in the API process).
* Readings are stored every tick with no retention policy yet.
* Tested locally on Windows with SQLite. The PostgreSQL path, Docker image and Render blueprint are
  provided but were **not** executed in this environment.
* Not certified (e.g. EN 54 / NFPA 72); must not replace a certified fire alarm system.

## 16. Future improvements
Real IoT sensor integration (MQTT), more sensor types (CO, flame, humidity), training on recorded data,
per-room adaptive baselines, floor-plan editor and multi-building support, SMS / Telegram alerts through a
verified provider, Kazakh localisation, data retention and TimescaleDB for readings, mobile app for
on-site staff, evacuation-route guidance on the building model.

---

### Project structure
```
fireguard360/
├── backend/            FastAPI app (app/), Alembic migrations, tests/
├── frontend/           React + TypeScript + Vite app
├── ml/                 models/ (trained artifacts + metadata), datasets/ (synthetic CSV)
├── docs/               architecture, API, ML, demo guide
├── Dockerfile, docker-compose.yml, render.yaml, .env.example
└── README.md
```
