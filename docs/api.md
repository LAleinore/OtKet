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

## Building designer (blueprint recognition)
| Method | Path | Access | Description |
|---|---|---|---|
| POST | `/api/buildings` | ADMIN | `{name, address?, latitude?, longitude?}` — new (empty) building |
| PATCH | `/api/buildings/{id}` | ADMIN | rename / address / coordinates |
| DELETE | `/api/buildings/{id}` | ADMIN | deletes a building and its uploads. `409` for the demo building or if incidents reference it (history is never deleted) |
| GET | `/api/buildings/{id}/blueprints` | OPERATOR | uploaded drawings with processing status and log |
| POST | `/api/buildings/{id}/blueprints` | ADMIN | multipart `file` (PDF / PNG / JPG / SVG / DXF), `assumed_width_m`, `floor_number?` → AI draft model |
| POST | `/api/buildings/{id}/blueprints/sample` | ADMIN | `{kind: pdf\|png\|svg\|dxf}` — imports a generated sample drawing (demo) |
| GET | `/api/buildings/{id}/model?include_walls=` | read | floors with detected objects, confidence, verification status, sensor recommendations |
| GET | `/api/floors/{id}/plan-image` | read | rendered background image of the floor drawing |
| PATCH | `/api/floors/{id}` | ADMIN | floor number / name / scale |
| POST | `/api/floors/{id}/objects` | ADMIN | add a room, door, exit, stairs, corridor or wall manually |
| PATCH | `/api/objects/{id}` | ADMIN | edit geometry / properties (edited objects become `ADMIN_EDITED`) |
| POST | `/api/objects/{id}/approve` | ADMIN | approve one object |
| DELETE | `/api/objects/{id}` | ADMIN | reject / delete one object |
| POST | `/api/buildings/{id}/approve-all` | ADMIN | `{floor_id?, include_recommendations, confirm: true}` — bulk approval after the administrator has reviewed the draft |
| PATCH | `/api/recommendations/{id}` | ADMIN | approve / reject / move a sensor placement recommendation |
| POST | `/api/buildings/{id}/recommendations/regenerate` | ADMIN | recompute sensor recommendations from approved geometry |
| GET | `/api/buildings/{id}/validation` | OPERATOR | blocking errors and warnings (unapproved objects, rooms without an exit route, …) |
| POST | `/api/buildings/{id}/publish` | ADMIN | `{confirm: true}` — creates rooms + simulated sensors, builds the evacuation graph; refused while validation has errors |

## Evacuation routing
| Method | Path | Access | Description |
|---|---|---|---|
| GET | `/api/buildings/{id}/evacuation` | read | graph summary, blocked / caution spaces, exits |
| GET | `/api/buildings/{id}/evacuation/route?room_id=&algorithm=astar\|dijkstra&accessible=&compare=` | read | safest route to an exit plus an alternative; `compare=true` runs both algorithms |
| POST | `/api/buildings/{id}/evacuation/space-status` | OPERATOR | `{object_id, status: OPEN\|CAUTION\|BLOCKED, reason}` — manual override of a space |
| POST | `/api/buildings/{id}/evacuation/rebuild` | ADMIN | rebuild the graph from approved geometry |

## Emergency communication (all delivery simulated by default)
| Method | Path | Access | Description |
|---|---|---|---|
| GET | `/api/buildings/{id}/emergency/status` | read | banner state, evacuation summary, recipients, providers, policy, recent notifications, timeline |
| POST | `/api/buildings/{id}/emergency/preview` | OPERATOR | `{message_type, incident_id?, floors?, groups?, channels, language: auto\|kk\|ru\|en}` → recipients estimate, exclusions, message previews per language |
| POST | `/api/buildings/{id}/emergency/activate` | ADMIN | same body + `confirm: true, confirmation_text: "EVACUATE"` — queues the evacuation alert |
| POST | `/api/buildings/{id}/emergency/all-clear` | ADMIN | `{message_type: all_clear\|cancellation, incident_id, confirm: true}`; All Clear requires a RESOLVED incident |
| GET | `/api/buildings/{id}/emergency/notifications` | OPERATOR | sent notifications with delivery counters |
| GET | `/api/emergency/notifications/{id}` | OPERATOR | per-recipient delivery records (contacts masked for operators) |
| GET | `/api/emergency/providers` | OPERATOR | SMS / e-mail / push provider status (`live: false` = simulation) |
| POST | `/api/emergency/sms/webhook?token=` | gateway | delivery receipts from a real SMS gateway (requires `SMS_WEBHOOK_TOKEN`) |
| GET / PUT | `/api/buildings/{id}/alert-policy` | OPERATOR / ADMIN | automatic alert policy (staff alert on verified emergency, anomaly notice, …) |
| POST | `/api/incidents/{id}/verify` | OPERATOR | operator verification of an incident (required for policy-driven alerts if the rule engine has not confirmed it) |
| GET | `/api/audit?limit=&action=` | ADMIN | audit log of administrative actions |

## Recipients, geofences, "My safety"
| Method | Path | Access | Description |
|---|---|---|---|
| GET | `/api/buildings/{id}/recipients?group=` | OPERATOR | recipients; contact data masked for operators, full for admins |
| POST | `/api/buildings/{id}/recipients` | ADMIN | create a recipient (`409` on duplicate phone in the same building) |
| PATCH / DELETE | `/api/recipients/{id}` | ADMIN | edit / erase personal data |
| POST | `/api/buildings/{id}/recipients/import` | ADMIN | `{csv, simulated}` CSV import with per-row validation report |
| POST | `/api/buildings/{id}/recipients/demo` | ADMIN | adds clearly **SIMULATED** demo recipients (fictional `+7 700 …` numbers, simulated locations) and default geofences; idempotent. Returns `{created, total, simulated: true}` |
| GET / PUT | `/api/buildings/{id}/geofences` | read / ADMIN | INSIDE_BUILDING, NEAR_BUILDING, AREA_500M, AREA_1KM radii and policies |
| POST | `/api/buildings/{id}/geo/simulate` | ADMIN | `{recipient_id, distance_m, accuracy_m}` — simulated location, only for simulated recipients |
| GET | `/api/me/safety` | any user | the signed-in user's recipient profile, consent, latest alert |
| POST | `/api/me/location-consent` | any user | `{granted}` — grant / withdraw location consent |
| POST | `/api/me/location` | any user | `{latitude, longitude, accuracy}` — foreground browser location (with consent); only the distance and zone class are stored, never the raw coordinates |
| POST | `/api/me/acknowledge` | any user | `{notification_id, status: RECEIVED\|SAFE\|NEED_HELP}` acknowledgement |

## WebSocket `/ws`
Server → client JSON messages:
* `{"type":"tick", ts, tick_no, rooms:[...], summary:{...}, simulation:{...}}` — every tick
* `{"type":"events", items:[...]}` — new activity-feed events
* `{"type":"notification", item:{...}}`
* `{"type":"incident", item:{...}}` — created or updated incident

Client may send `ping`; the server answers `{"type":"pong"}`.
