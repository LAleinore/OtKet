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
