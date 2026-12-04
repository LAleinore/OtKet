# FireGuard 360 — Advanced Features

This document describes the advanced modules integrated into FireGuard 360: AI Building Designer,
Digital Twin, Smart Evacuation, Emergency Communication, Geo-aware alerts and the upgraded Emergency
Center. It states what each part does, what it does not do and how it was tested.

> **Prototype status.** Sensor data, recipients, SMS/e-mail/push deliveries and recipient locations in the
> demo are **simulated** and labelled as such in the UI. FireGuard 360 does **not** contact emergency
> services, is **not** a certified fire-detection or voice-alarm system, and its sensor-placement
> suggestions and evacuation routes are **not** certified engineering output.

---

## 1. Supported plan formats

| Format | How it is read | Scale |
|---|---|---|
| **PDF** (vector or scanned) | PyMuPDF renders each page; vector text is extracted (labels, floor titles) | From the drawing if a scale is detectable, otherwise *assumed* |
| **PNG / JPG** (scans, photos of plans) | OpenCV, grayscale + adaptive threshold | Assumed (administrator sets the real width) |
| **SVG** | Lines/rects/paths rasterised; `<text>` used as labels; `data-metres-per-unit` on the root element honoured | From the file if declared |
| **DXF** | ezdxf: LINE / LWPOLYLINE / POLYLINE / ARC / TEXT / MTEXT; `$INSUNITS` gives real units; layers named like `FLOOR 2`, `ЭТАЖ 2`, `ҚАБАТ 2` become separate floors | From drawing units |
| **IFC** | Detected; not parsed in this prototype (prepared extension point) | — |
| **DWG** | Rejected with a message: export to DXF or PDF | — |

* Format is detected from magic bytes first, then extension. Max upload 25 MB (`MAX_UPLOAD_MB`), images over
  40 MP are refused.
* A corrupt or unsupported file is recorded as a **FAILED** import with the reason; no geometry is created.
* *Use a sample plan* (PDF / PNG / SVG / DXF) imports a generated synthetic office drawing for demonstrations.

## 2. Recognition technologies

Classical computer vision. No deep-learning model is used and no accuracy figure is claimed.

1. **Wall mask**: adaptive threshold, then morphological opening to keep thick line work (walls) and drop thin
   lines, hatching and text.
2. **Openings (doors)**: gaps in walls up to ≈1.3 m are found by morphological closing along each axis. The
   bridged gap is a door candidate.
3. **Spaces**: walls and doors are closed, then connected components of the free space become room, corridor,
   stair or lift polygons, simplified with Douglas–Peucker. Each space is classified by shape (long and
   thin → corridor) and by its label (e.g. `STAIR`, `ЛЕСТН…`, `САТЫ`, `БАСПАЛДАҚ`).
4. **Exits**: openings between an interior space and the exterior, plus labels such as `EXIT`, `ВЫХОД`, `ШЫҒУ`.
5. **Labels and floors**: vector text from PDF/SVG/DXF. Raster OCR uses Tesseract (`eng+rus+kaz`) *only if
   installed*. Without OCR, unlabeled rooms get placeholder names flagged `label_missing`. Floor numbers come
   from titles like "Floor 2", "2 этаж", "2-қабат", or "Ground floor".
6. **Stair groups**: stairs on different floors whose centroids are within 2.5 m share a group letter (A, B, …).
   Shared groups are what connect floors in the evacuation graph.
7. **Geometry checks** (Shapely): validity, minimum area, self-intersection.

Every detected element is stored with a **confidence** and the state **AI_DETECTED**. Editing makes it
**MANUALLY_CORRECTED**; only an administrator can make it **APPROVED**.

## 3. Known limitations

* Recognition assumes reasonably clean orthogonal architectural drawings. Curved walls, furniture-heavy plans,
  low-resolution photos, hand sketches and plans with dimension chains crossing rooms degrade results.
* Door swings, windows, fire doors, wall ratings and room usage are **not** recognised reliably. Usage comes
  from labels or the administrator.
* Without a stated scale, dimensions are **assumed** (default building width 30 m) and flagged. The
  administrator must set the real width (Floor settings → *Real width*), which rescales all geometry.
* OCR was **not** available in the test environment (Tesseract not installed). Raster label reading is
  therefore untested here; the Docker image installs Tesseract with Russian and Kazakh data.
* IFC is detected but not parsed. DWG must be converted.
* If a drawing cannot be interpreted, the floor keeps the original image and the import is marked
  NEEDS_MANUAL. The administrator draws the geometry in the editor; the system does not invent it.

## 4. Sensor placement methodology (preliminary suggestions)

Planning heuristics (`backend/app/building_ai/sensor_placement.py`). They are **not** a compliance check
against SP RK, EN 54, NFPA 72 or any other standard; a qualified engineer must approve device locations.

| Space | Suggestion |
|---|---|
| Room | 1 smoke detector per ≤ 60 m² (rounded up), placed along the long axis, ≥ 0.5 m from walls; 1 temperature/heat sensor. Kitchens, server, electrical, mechanical and technical rooms get a reason to prefer or add heat detection |
| Corridor | Smoke detector every ≈ 10 m of length, plus an alarm sounder |
| Staircase | 1 smoke detector |
| Exit | Manual call point next to the exit |
| Non-occupiable spaces, lifts | None |

Confidence is reduced by 30 % when the scale was assumed. Suggestions start as **PROPOSED**; the
administrator can move them (→ MODIFIED), approve or reject them. On publish, approved smoke and
temperature suggestions become the room's **simulated** monitoring sensors.

## 5. Evacuation routing algorithm

* **Graph** (`backend/app/evacuation/graph.py`), built only from **APPROVED** geometry when the model is published:
  * Nodes: room centroids, doors, stair landings and exits.
  * Edges: room↔door, door↔door and door↔exit across the same corridor or space, and stair↔stair
    between consecutive floors of the same stair group.
  * Weights: metres walked, or `storey height × 2.5` for a stair flight.
  * Stairs are marked not step-free.
* **Hazards** are recomputed for every request:
  * *Danger*: an incident verified by the rule engine or an operator, or a rule-engine CRITICAL reading.
    Edges through that room are **BLOCKED**; the room the person starts in is only CAUTION, so they can leave it.
  * *Caution*: an unverified or AI-only warning/critical. These edges cost **×3**.
  * Operators can **BLOCK** or **re-open** a room, corridor or staircase manually; the reason is logged and audited.
* **Search**: **A\*** (default) with a straight-line distance heuristic. It is admissible because every edge is
  at least its straight-line length, so A\* returns the same distance as **Dijkstra**. The API's
  `compare=true` returns both, with expanded-node counts.
* **Alternative route**: the shortest path that shares no edge with the primary route (edges inside the start room excepted).
* **Step-free mode**: excludes stairs. If no route exists, the response says that assisted evacuation is
  required per the emergency plan.
* **Estimated time**: 1.2 m/s walking, 0.6 m/s on stairs. This is indicative only.
* **Display**:
  * Green = approved route (animated, with arrows)
  * Light-green dashed = alternative route
  * Yellow = caution
  * Red = blocked
  * Blue = start position
  * Red hatch = danger zone
* Routes are drawn from the backend graph result, **never** from an image. Only approved exits and approved spaces are used.
* Editing a published model sets **CHANGES_PENDING**. Routing keeps using the last published graph until the
  administrator re-validates and re-publishes.

## 6. SMS integration status

| Channel | Status in this build |
|---|---|
| **SMS** | Provider adapter for a generic HTTPS JSON SMS gateway (`SMS_PROVIDER=http`, `SMS_API_URL`, `SMS_API_KEY`, `SMS_SENDER_ID`). **Not tested against a real gateway.** With no provider configured (default) every SMS goes to the **simulator**. Simulated messages are stored as SENT → DELIVERED after ≈1.5 s; numbers ending in `0099` simulate a failure |
| **E-mail** | SMTP adapter (`SMTP_*`). Simulated when `SMTP_HOST` is empty (default). Not tested against a real server |
| **Push** | Web Push is **simulated** (VAPID keys and `pywebpush` would be needed) |
| **In-app** | Live: notifications and the *My Safety* page |
| **Emergency services (101 / 112)** | **Not integrated.** The UI tells operators to call them directly |

* Demo safety: `NOTIFICATIONS_DEMO_MODE=true` (default) and seed recipients are flagged **simulated**, so they
  always use the simulator even when a real provider is configured. The default demonstration cannot send a
  real SMS.
* Messages are labelled `[DEMO]` and delivery records say **simulated**. The UI never says a simulated SMS was delivered.
* Phone numbers are validated and normalised to E.164 (Kazakhstan formats `8 7xx…` and `7xx…` are accepted).
* The SMS preview shows the character count and segment count (GSM-7 160/153, UCS-2 70/67; Cyrillic and Kazakh use UCS-2).
* API keys live only in backend environment variables and are never sent to the frontend. Delivery receipts
  can be posted to `/api/emergency/sms/webhook?token=…` (HMAC-compared token; disabled when unset).
* **Templates**: kk / ru / en for fire emergency, evacuation, smoke warning, zone closure, near-building
  warning, staff alert, anomaly notice, cancellation and All Clear. The Kazakh text needs native-speaker review.

### Who may send what

| Action | Who / when |
|---|---|
| Preview an alert | OPERATOR+ |
| **ACTIVATE EVACUATION ALERT** | ADMIN only, after the confirmation screen and typing `EVACUATE` |
| All Clear | ADMIN, only after the incident has been **resolved** by an authorized person |
| Cancellation (false alarm) | ADMIN, with confirmation |
| Automatic staff alert (security, coordinators, administration) | When an emergency is **verified**, i.e. the independent rule engine confirms CRITICAL or an operator presses *Verify* |
| Unverified ML anomaly | In-app notice to SECURITY only; never SMS, never mass alerts |
| Automatic mass evacuation alert | **Disabled by default.** Can be enabled only by an ADMIN who enters the reference of the building's approved emergency procedure and confirms |
| Repeats | Suppressed per building + incident + type + level (409). Without an incident, a 10-minute window applies. Each recipient: already-notified check and a rate limit (default 5 per 10 min) |

Every send, policy change, recipient change, geometry edit, approval and publish is written to the **audit log** (`/api/audit`, ADMIN).

## 7. Geolocation

* **Sources**: the browser Geolocation API on the *My Safety* page. It is used only while the page is open and
  only after the user grants consent; there is no background tracking. Administrators can set **simulated**
  locations for simulated demo recipients only. A location is **never** derived from a phone number.
* **Distance**: haversine from the building's coordinates.
* **Classes** (configurable geofences per building):

| Class | Default | Default policy |
|---|---|---|
| INSIDE_BUILDING | ≤ 40 m | IMMEDIATE: evacuation message |
| NEAR_BUILDING | ≤ 100 m | WARNING: "stay away from the building" message |
| AREA_500M / AREA_1KM | disabled | NONE |
| LOCATION_UNKNOWN | — | Treated like an occupant: the assigned-floor and group rules apply |

* **Conservative rule**: the class is computed from `distance − GPS accuracy`, the closest the person could be.
  A point outside the boundary with poor accuracy is never treated as "safely outside". Fixes older than
  10 minutes or less accurate than 150 m are UNKNOWN.

## 8. Privacy controls

* **Data minimisation**:
  * Recipients hold name, phone and/or e-mail, group, floor/zone, language, channels and consent.
  * No raw coordinates are stored, only the derived zone, distance, accuracy and time, with no history.
  * Location results are purged after **24 h**.
* **Consent**: per recipient (GRANTED / PENDING / WITHDRAWN) and recorded with a timestamp. Recipients without
  consent are excluded and counted in the preview. Location sharing is separate opt-in consent; withdrawing it
  deletes the stored result immediately.
* **Access control**:
  * Contact data is masked for OPERATORs and shown in full only to ADMINs.
  * VIEWERs cannot see recipients.
  * Deleting a recipient erases their personal data; delivery records keep only the unlinked status.
* **Secrets**: provider credentials are only in backend environment variables.
* **Legal**: these controls are designed with Kazakhstan's personal-data law (Law No. 94-V "On personal data
  and their protection") in mind. This prototype **has not been reviewed for legal compliance**; the
  operator of a real deployment must establish the legal basis, retention periods and processing agreements.

## 9. Test results

Run on 2026-12-04 (Windows 11, Python 3.12 venv, Node 20).

| Suite | Result |
|---|---|
| Backend `pytest` (all) | **56 passed**: 32 core plus 24 in `tests/test_v2_advanced.py` (incl. building deletion rules and simulated demo recipients) |
| Browser check | All 18 judge steps run end to end on a newly created building (sample PDF → 19 rooms / 38 simulated sensors → simulated fire → verified incident → route → simulated alert to 20 recipients → delivery results → timeline → All Clear) |
| Frontend `vitest` | **8 passed**, including the alert-activation flow (send disabled until `EVACUATE` is typed) and operator denial |
| Frontend `tsc` typecheck | clean |

The new backend tests cover:
* Format detection and corrupt, DWG and empty uploads.
* Imports start unverified and cannot be routed or published.
* Edits become MANUALLY_CORRECTED and invalid polygons are rejected.
* Publish after review creates rooms and sensors and enables floor-to-floor routing.
* Edits after publish give CHANGES_PENDING.
* A\* equals Dijkstra and expands no more nodes.
* Operator-blocked spaces are avoided and re-opening restores the route.
* Rule-confirmed danger rooms are routed around.
* Rule-engine verification triggers only an automatic staff alert, with no automatic mass evacuation.
* All Clear is refused until the incident is resolved.
* Automatic evacuation needs a procedure reference and confirmation.
* Manual activation needs ADMIN and `EVACUATE`. Every attempted SMS goes through the simulator, the 0099
  number fails, and a duplicate gives 409.
* Phone validation, masking and duplicates.
* SMS segment counting and the `[DEMO]` label.
* Conservative geo classification (stale, inaccurate, boundary).
* No coordinate columns exist.
* Consent is required before location; withdrawal deletes the result.
* Simulated locations only for simulated recipients.
* RBAC on every new endpoint.
* The webhook is disabled without a token.

**Not tested**: a real SMS gateway, SMTP server or Web Push; OCR (Tesseract not installed locally);
PostgreSQL; the Docker image build.

## 10. Deployment requirements

* Python 3.12 with `backend/requirements.txt`, which adds `opencv-python-headless`, `PyMuPDF`, `ezdxf`,
  `shapely`, `pytesseract` and `python-multipart`.
* System packages (installed by the Dockerfile): `libglib2.0-0`, `libgl1`, `tesseract-ocr`,
  `tesseract-ocr-rus`, `tesseract-ocr-kaz`.
* A writable `UPLOAD_DIR` (default `data/uploads`) for blueprints and floor images. Use a persistent volume in
  production.
* Alembic migrations `0002` (advanced entities) and `0003` (delivery acknowledgements) run automatically at startup.
* **Single worker**: the simulation loop and the delivery worker run inside the API process.
* For real SMS: a contracted gateway, `SMS_PROVIDER=http` plus credentials, `NOTIFICATIONS_DEMO_MODE=false`,
  real recipients with recorded consent, and an end-to-end test with staff phones before go-live.
* HTTPS is required for browser geolocation outside `localhost`.
* Building coordinates (latitude/longitude) must be set for geofencing.
