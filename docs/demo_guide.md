# FireGuard 360 — Demo guide (INNOFEST Qyzylorda 2026)

Total time: **about 3 minutes**. The guided demo itself takes ~85 seconds and can be repeated any number of times.

## Before you present
1. Start the app (`docker compose up` or the local commands in the README) and open `http://localhost:8000`.
2. Sign in with the demo admin account (**admin / FireGuard!2026**) via the user button in the top bar.
3. Make sure the top bar shows **Live** (WebSocket) and the system status is **Normal**.
   If an earlier run left alerts open, go to **Emergency Center → Reset simulation**.
4. Optional: switch the language to Russian with the **EN / RU** selector.

## Script

| Time | What to show | What to say |
|---|---|---|
| 0:00 | **Overview** — 3-floor building model, all 15 rooms green, KPI cards | "This is a business centre with 15 rooms and 30 simulated IoT sensors. Everything is normal." |
| 0:15 | Click **START DEMO** in the top bar | "One click starts a repeatable scenario in the Server Room." The *Demo progress* checklist appears. |
| 0:15–0:30 | Readings stream, steps 1–2 tick | "Temperature and smoke readings arrive every 2 seconds." |
| ~0:35 | Server Room turns **amber** — *AI classification raises early WARNING* | "The temperature is only ~25 °C — far below any fixed threshold — but the Random Forest recognises the rising pattern and warns early." |
| ~1:05 | *Isolation Forest detects anomalous pattern* | "The unsupervised detector, trained only on normal data, flags the behaviour as anomalous." |
| ~1:35 | Room turns **red**, **EMERGENCY ALERT** overlay, notification bell | "Now the fire develops quickly. The independent rule engine confirms CRITICAL. The AI can never cancel a rule-based alarm." |
| 1:40 | Click the Server Room → room drawer | Show the live chart, the three verdicts (AI / Rules / Final), risk factors and the **explanation** generated from actual readings. |
| 2:00 | **Emergency Center** | Show the incident details, recommended actions, and point at: "The system does **not** call emergency services — the operator calls 112 / 101." Click **Acknowledge**, then **Resolve** with a note. |
| 2:20 | **AI Intelligence Center** | Pipeline, class probabilities, feature importance, metrics from the held-out *synthetic* test split, **What-if** sliders. |
| 2:40 | **Incident History** → **Export CSV**; **Analytics** | "Every alert is stored with readings, AI output and operator actions." |
| 2:50 | **Emergency Center → Reset simulation** | "Reset brings the building back to normal; history is kept." |

## Judges' scenario — from a floor plan to an evacuation alert (18 steps, ~8 minutes)

Everything below runs in the browser, signed in as **admin**. All sensor data, recipients and message
delivery are **simulated** and labelled *SIMULATED* in the interface; no real SMS is ever sent in the
default configuration (`NOTIFICATIONS_DEMO_MODE=true`).

| # | Step | Where / what to click | What the judges see |
|---|---|---|---|
| 1 | Admin opens Building Management | Sidebar → **Building Designer**, then **New building** (e.g. "Qyzylorda Office") | Empty building, status *Draft* |
| 2 | Admin uploads a sample plan | **Use a sample plan → PDF** (or upload your own PDF / PNG / JPG / SVG / DXF) | Drawing is stored and processing starts |
| 3 | AI processes the drawing | Processing log under the upload | Steps: vector/raster extraction, scale, OCR of labels, wall/room detection |
| 4 | AI identifies rooms, doors, corridors, exits | Plan editor, floor tabs | Coloured overlay: rooms, corridor, stairs, doors, exits — each with a confidence value and status *AI_DETECTED* |
| 5 | Editable building model | Click any object | Move, resize, rename, change type, delete, or add objects manually (*ADMIN_EDITED*) |
| 6 | Admin verifies the result | **Validation** panel | Errors / warnings (e.g. a room with no route to an exit). Publishing is blocked while errors remain |
| 7 | Sensor recommendations | **Sensor placement suggestions** (toggle + panel) | Recommended temperature + smoke positions per room, with reasons (simulated devices, not a certified design) |
| 8 | Admin approves the model | **Approve all on this floor** (for each floor, with the review checkbox) → **Publish model** with confirmation | Rooms and simulated sensors are created; the evacuation graph is built |
| 9 | Building appears on the dashboard | Building selector in the top bar → **Building** page (3D / 2D) | The new building with its floors and live (simulated) sensor values |
| 10 | Simulated fire | **Emergency Center** → choose a room (e.g. Server Room) → **SIMULATE FIRE** | Temperature and smoke rise in that room |
| 11 | AI analyses the readings | Room drawer / **AI Center** | Random Forest class probabilities, Isolation Forest anomaly score, explanation |
| 12 | Safety engine evaluates the event | Incident card | Rule engine confirms WARNING → CRITICAL independently of the AI; the incident becomes *verified* |
| 13 | Emergency center displays the incident | Emergency Center banner | **CONFIRMED EMERGENCY**, incident code, timeline |
| 14 | Evacuation route | **Open 2D evacuation plan** → click a room | Safest route (A*, Dijkstra comparison), blocked / caution zones, alternative route |
| 15 | Admin previews notifications | **ACTIVATE EVACUATION ALERT** | Estimated recipients, exclusions (no consent, outside geofence…), message previews in kk / ru / en |
| 16 | Admin activates the demo alert | Type **EVACUATE** → **Send alert** | "Alert #N queued for N recipients (SIMULATED delivery — no real SMS sent)" |
| 17 | Notification simulator shows delivery | Notifications card | Delivered / failed counters per channel, labelled *SIMULATED*; one test number deliberately fails |
| 18 | Timeline records everything | Emergency Center → **Emergency timeline** | Fire, AI anomaly, rule confirmation, verification, alert queued, delivery summary |

**Recipients for a new building.** A newly imported building has no recipients, so step 15 shows *0
recipients* and a link to the Recipients page. Open **Recipients & Alerts → Add demo recipients**: it adds 24
clearly simulated recipients (fictional `+7 700 …` numbers, simulated locations) and default geofences.
Nothing is ever sent to these numbers. The pre-seeded demo building already has recipients.

**Ending the scenario.** Resolve the incident (Emergency Center → **Resolve**), then **Send ALL CLEAR**
(it is refused until an authorised person has resolved the incident). Finally **Reset simulation**.

## Other scenarios (Emergency Center)
Select a room, then: **SIMULATE FIRE** (combined heat + smoke), Gradual overheating, Rapid temperature
rise, Smoke increase, Sudden smoke, Sensor failure (−127 °C error values), Sensor disconnection, Stop simulation.
Sensor scenarios show that a **SENSOR_FAULT** is reported separately from a fire.

## Talking points / honest disclaimers
* Data is simulated; models are trained on a documented synthetic dataset. Metrics are real for that data,
  not certified real-world detection rates.
* The smoke value is a simulated normalized index (0–1).
* No automatic call to emergency services — an integration would require a verified, certified provider.

## Troubleshooting
| Symptom | Fix |
|---|---|
| Top bar shows *Polling* | WebSocket blocked by a proxy; the app still updates every 3 s. |
| START DEMO asks for login | Sign in as admin or operator (viewer is read-only). |
| Demo stuck / leftover alerts | Emergency Center → Reset simulation, then START DEMO again. |
| Port 8000 busy | Run uvicorn with `--port 8080` and open that port. |
