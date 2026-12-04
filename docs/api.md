# FireGuard 360 — API reference

Base URL: same origin as the app (e.g. `http://localhost:8000`). Interactive docs: **`/docs`** (Swagger) and `/redoc`.

Authentication: `POST /api/auth/login` returns a JWT; send it as `Authorization: Bearer <token>`.
With `PUBLIC_READ=true` (default) read-only endpoints work without a token. Roles: `VIEWER` < `OPERATOR` < `ADMIN`.

Errors are JSON: `{"detail": "..."}`; validation errors return `422` with an `errors` list.

## Auth & system
| Method | Path | Access | Description |
|---|---|---|---|
| POST | `/api/auth/login` | public | `{username, password}` → `{access_token, token_type, user}` |
| GET | `/api/auth/me` | any user | current user |
| GET | `/api/health` | public | DB, models, simulation and WebSocket status |
| GET | `/api/dashboard/summary` | read | KPIs: rooms by status, sensors, alerts, max risk |
| GET | `/api/state` | read | full live snapshot (same payload as the WebSocket `tick` message) |
| GET | `/api/activity?limit=` | read | latest activity-feed events |

## Building & sensors
| Method | Path | Access | Description |
|---|---|---|---|
| GET | `/api/buildings` | read | buildings |
| GET | `/api/buildings/{id}` | read | building with floors, rooms, plan layout |
| GET | `/api/floors/{id}` | read | floor with rooms |
| GET | `/api/rooms/{id}` | read | live room detail: readings history, sensors, latest AI analysis |
| GET | `/api/rooms/{id}/sensors` | read | room sensors |
| GET | `/api/rooms/{id}/readings?limit=` | read | stored readings for the room |
| GET | `/api/sensors` | read | all sensors with health status |
| GET | `/api/sensors/{id}` | read | one sensor |
| GET | `/api/sensors/{id}/readings?limit=` | read | stored readings |
| PATCH | `/api/sensors/{id}` | ADMIN | `{enabled?, status?: online/offline/maintenance}` |

## AI
| Method | Path | Access | Description |
|---|---|---|---|
| GET | `/api/ai/status` | read | model availability, versions, pipeline info |
| GET | `/api/ai/metrics` | read | evaluation metrics written at training time (held-out synthetic test split) |
| POST | `/api/ai/analyze` | read | `{room_id}` → latest live analysis, or `{window: [{t, temperature, smoke}, ...]}` → what-if analysis (not stored) |
| GET | `/api/ai/analyses?room_id=&anomalies_only=&limit=` | read | stored analyses |

Analysis result fields: `ai_prediction`, `probabilities`, `confidence`, `anomaly_score` (0–1), `is_anomaly`,
`rule_status`, `rule_reasons`, `final_status`, `risk_score` (0–100), `risk_components`, `contributions`,
`factors`, `features`, `explanation`, `recommended_action`.

Example:
```bash
curl -X POST http://localhost:8000/api/ai/analyze -H "Content-Type: application/json" \
  -d '{"window":[{"t":0,"temperature":24,"smoke":0.03},{"t":30,"temperature":38,"smoke":0.12},{"t":58,"temperature":61,"smoke":0.4}]}'
```

## Incidents & events
| Method | Path | Access | Description |
|---|---|---|---|
| GET | `/api/incidents?severity=&status=&floor=&room_id=&event_type=&start=&end=&limit=` | read | filtered list (comma-separated values allowed) |
| GET | `/api/incidents/export?...` | read | CSV export with the same filters |
| GET | `/api/incidents/{id}` | read | incident with timeline |
| POST | `/api/incidents/{id}/acknowledge` | OPERATOR | `409` if not ACTIVE |
| POST | `/api/incidents/{id}/resolve` | OPERATOR | `{note?}` |
| GET | `/api/events?...` | read | event log |

## Simulation
| Method | Path | Access | Description |
|---|---|---|---|
| GET | `/api/simulation/status` | read | active scenarios, demo progress, tick info |
| POST | `/api/simulation/start` | OPERATOR | `{room_id, scenario}`; scenarios: `gradual_overheat`, `rapid_overheat`, `smoke_gradual`, `smoke_sudden`, `combined_fire`, `sensor_malfunction`, `sensor_disconnect` |
| POST | `/api/simulation/demo` | OPERATOR | `{room_id?}` — resets and starts the guided demo (Server Room by default) |
| POST | `/api/simulation/stop` | OPERATOR | `{room_id?}` — rooms cool down; incidents stay open |
| POST | `/api/simulation/reset` | OPERATOR | all rooms normal, sensors restored, open incidents closed with a note; history kept |

## Analytics, notifications, settings
| Method | Path | Access | Description |
|---|---|---|---|
| GET | `/api/analytics/overview?start=&end=` | read | trends, risk history, anomaly frequency, incident stats (max 31 days) |
| GET | `/api/analytics/export?kind=incidents\|readings\|events\|analyses&start=&end=` | read | CSV |
| GET | `/api/notifications?limit=` | read | `{items, unread}` |
| POST | `/api/notifications/{id}/read`, `/api/notifications/read-all` | any user | mark read |
| GET | `/api/settings/thresholds` | read | `{values, defaults}` |
| PUT | `/api/settings/thresholds` | ADMIN | partial update; validated (`warning < critical`) |
| GET | `/api/users` | ADMIN | users |

## WebSocket `/ws`
Server → client JSON messages:
* `{"type":"tick", ts, tick_no, rooms:[...], summary:{...}, simulation:{...}}` — every tick
* `{"type":"events", items:[...]}` — new activity-feed events
* `{"type":"notification", item:{...}}`
* `{"type":"incident", item:{...}}` — created or updated incident

Client may send `ping`; the server answers `{"type":"pong"}`.
