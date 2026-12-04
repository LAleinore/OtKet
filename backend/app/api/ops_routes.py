"""AI, incidents, simulation, analytics endpoints."""
from __future__ import annotations

import csv
import io
from datetime import datetime, timedelta

import pandas as pd
from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import StreamingResponse
from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from app.core.security import read_access, require_role
from app.database.session import get_db
from app.ml.feature_engineering import FEATURE_LABELS
from app.ml.model_loader import load_models
from app.models import AIAnalysis, EventLog, Floor, Incident, Room, Sensor, SensorReading, User, utcnow
from app.schemas.requests import AnalyzeRequest, DemoStart, ResolveRequest, ScenarioStart, StopRequest
from app.services import incident_service as isvc
from app.services.analysis_service import analyze
from app.services.realtime import hub
from app.services.rule_engine import RuleInput
from app.services.serializers import event_dict, incident_dict
from app.services.settings_service import get_thresholds
from app.simulation.engine import engine
from app.utils.time import aware, iso

router = APIRouter(prefix="/api")


# ----------------------------------------------------------------- AI
@router.get("/ai/status", tags=["ai"])
def ai_status(_=Depends(read_access)):
    m = load_models()
    md = m.metadata
    return {
        "available": True,
        "model_version": md["model_version"],
        "trained_at": md["trained_at"],
        "sklearn_version": md["sklearn_version"],
        "dataset": md["dataset"],
        "window_seconds": md["window_seconds"],
        "feature_names": md["feature_names"],
        "feature_labels": FEATURE_LABELS,
        "classes": md["classes"],
        "models": [
            {"name": "Isolation Forest", "purpose": "Anomaly detection on sensor windows",
             "params": md["anomaly_detector"]["params"], "trained_on": md["anomaly_detector"]["trained_on"]},
            {"name": "Random Forest Classifier", "purpose": "Fire risk classification (4 classes)",
             "params": md["classifier"]["params"], "trained_on": md["dataset"]["train_samples"]},
        ],
        "headline": {
            "accuracy": md["classifier"]["accuracy"], "f1_macro": md["classifier"]["f1_macro"],
            "anomaly_roc_auc": md["anomaly_detector"]["metrics"]["roc_auc"],
        },
    }


@router.get("/ai/metrics", tags=["ai"])
def ai_metrics(_=Depends(read_access)):
    """Evaluation metrics computed on the held-out synthetic test split at training time."""
    md = load_models().metadata
    return {"classifier": md["classifier"], "anomaly_detector": md["anomaly_detector"], "dataset": md["dataset"],
            "trained_at": md["trained_at"], "model_version": md["model_version"]}


@router.post("/ai/analyze", tags=["ai"])
def ai_analyze(body: AnalyzeRequest, db: Session = Depends(get_db), _=Depends(read_access)):
    """Run the full pipeline (features -> Isolation Forest -> Random Forest -> safety rules).

    Provide `room_id` to analyze the room's current live window, or `window` to analyze
    arbitrary readings (what-if analysis; nothing is persisted)."""
    th = get_thresholds(db)
    if body.window is not None:
        win = [(p.t, p.temperature, p.smoke) for p in body.window]
        last = body.window[-1]
        ri = RuleInput(temperature=last.temperature, smoke=last.smoke,
                       temp_sensor_ok=body.temp_sensor_ok and last.temperature is not None,
                       smoke_sensor_ok=body.smoke_sensor_ok and last.smoke is not None,
                       temp_sensor_state="online" if last.temperature is not None else "no data",
                       smoke_sensor_state="online" if last.smoke is not None else "no data")
        return analyze(win, ri, th).to_dict()
    if body.room_id is None:
        raise HTTPException(422, "Provide room_id or window")
    if body.room_id not in engine.rooms:
        raise HTTPException(404, "Room not found")
    d = engine.room_detail(body.room_id)
    if not d.get("analysis"):
        raise HTTPException(409, "No analysis yet for this room - simulation has not ticked")
    return d["analysis"]


@router.get("/ai/analyses", tags=["ai"])
def ai_analyses(room_id: int | None = None, anomalies_only: bool = False, limit: int = Query(100, ge=1, le=1000),
                db: Session = Depends(get_db), _=Depends(read_access)):
    q = select(AIAnalysis)
    if room_id:
        q = q.where(AIAnalysis.room_id == room_id)
    if anomalies_only:
        q = q.where(AIAnalysis.is_anomaly.is_(True))
    rows = db.scalars(q.order_by(AIAnalysis.id.desc()).limit(limit)).all()
    names = dict(db.execute(select(Room.id, Room.name)).all())
    return [{"id": a.id, "room_id": a.room_id, "room_name": names.get(a.room_id), "predicted_class": a.predicted_class,
             "probabilities": a.probabilities, "confidence": a.confidence, "anomaly_score": a.anomaly_score,
             "is_anomaly": a.is_anomaly, "risk_score": a.risk_score, "rule_status": a.rule_status,
             "final_status": a.final_status, "features": a.features, "explanation": a.explanation,
             "timestamp": iso(a.timestamp)} for a in rows]


# ----------------------------------------------------------------- incidents
def _incident_query(severity, status, floor, room_id, event_type, start, end):
    q = select(Incident).join(Room).join(Floor).options(
        selectinload(Incident.room).selectinload(Room.floor).selectinload(Floor.building))
    if severity:
        q = q.where(Incident.severity.in_(severity.upper().split(",")))
    if status:
        q = q.where(Incident.status.in_(status.upper().split(",")))
    if floor:
        q = q.where(Floor.floor_number == floor)
    if room_id:
        q = q.where(Incident.room_id == room_id)
    if event_type:
        q = q.where(Incident.event_type.in_(event_type.split(",")))
    if start:
        q = q.where(Incident.timestamp >= start)
    if end:
        q = q.where(Incident.timestamp <= end)
    return q


@router.get("/incidents", tags=["incidents"])
def list_incidents(severity: str | None = None, status: str | None = None, floor: int | None = None,
                   room_id: int | None = None, event_type: str | None = None,
                   start: datetime | None = None, end: datetime | None = None,
                   limit: int = Query(200, ge=1, le=2000), db: Session = Depends(get_db), _=Depends(read_access)):
    q = _incident_query(severity, status, floor, room_id, event_type, start, end)
    rows = db.scalars(q.order_by(Incident.id.desc()).limit(limit)).all()
    return [incident_dict(i) for i in rows]


@router.get("/incidents/export", tags=["incidents"])
def export_incidents(severity: str | None = None, status: str | None = None, floor: int | None = None,
                     room_id: int | None = None, event_type: str | None = None,
                     start: datetime | None = None, end: datetime | None = None,
                     db: Session = Depends(get_db), _=Depends(read_access)):
    q = _incident_query(severity, status, floor, room_id, event_type, start, end)
    rows = [incident_dict(i) for i in db.scalars(q.order_by(Incident.id.desc())).all()]
    cols = ["code", "timestamp", "severity", "event_type", "status", "building_name", "floor_number", "room_name",
            "temperature", "smoke", "ai_prediction", "ai_confidence", "anomaly_score", "risk_score", "rule_result",
            "explanation", "recommended_action", "acknowledged_by", "acknowledged_at", "resolved_by", "resolved_at",
            "resolution_note", "is_simulated"]
    return _csv(rows, cols, "fireguard360_incidents.csv")


@router.get("/incidents/{incident_id}", tags=["incidents"])
def get_incident(incident_id: int, db: Session = Depends(get_db), _=Depends(read_access)):
    inc = db.get(Incident, incident_id)
    if inc is None:
        raise HTTPException(404, "Incident not found")
    d = incident_dict(inc)
    names = {inc.room_id: inc.room.name}
    d["timeline"] = [event_dict(e, names) for e in db.scalars(
        select(EventLog).where(EventLog.incident_id == incident_id).order_by(EventLog.id)).all()]
    return d


@router.post("/incidents/{incident_id}/acknowledge", tags=["incidents"])
def acknowledge_incident(incident_id: int, db: Session = Depends(get_db),
                         user: User = Depends(require_role("OPERATOR"))):
    inc, ob = isvc.acknowledge(db, incident_id, user)
    for m in ob.messages({inc.room_id: inc.room.name}):
        hub.publish(m)
    return incident_dict(inc)


@router.post("/incidents/{incident_id}/resolve", tags=["incidents"])
def resolve_incident(incident_id: int, body: ResolveRequest | None = None, db: Session = Depends(get_db),
                     user: User = Depends(require_role("OPERATOR"))):
    inc, ob = isvc.resolve(db, incident_id, user, (body.note if body else ""))
    for m in ob.messages({inc.room_id: inc.room.name}):
        hub.publish(m)
    return incident_dict(inc)


@router.get("/events", tags=["incidents"])
def list_events(event_type: str | None = None, severity: str | None = None, room_id: int | None = None,
                floor: int | None = None, start: datetime | None = None, end: datetime | None = None,
                limit: int = Query(300, ge=1, le=5000), db: Session = Depends(get_db), _=Depends(read_access)):
    q = select(EventLog)
    if event_type:
        q = q.where(EventLog.event_type.in_(event_type.split(",")))
    if severity:
        q = q.where(EventLog.severity.in_(severity.upper().split(",")))
    if room_id:
        q = q.where(EventLog.room_id == room_id)
    if floor:
        q = q.where(EventLog.room_id.in_(select(Room.id).join(Floor).where(Floor.floor_number == floor)))
    if start:
        q = q.where(EventLog.timestamp >= start)
    if end:
        q = q.where(EventLog.timestamp <= end)
    names = dict(db.execute(select(Room.id, Room.name)).all())
    return [event_dict(e, names) for e in db.scalars(q.order_by(EventLog.id.desc()).limit(limit)).all()]


# ----------------------------------------------------------------- simulation
@router.get("/simulation/status", tags=["simulation"])
def simulation_status(_=Depends(read_access)):
    return engine.simulation_status()


@router.post("/simulation/start", tags=["simulation"])
def simulation_start(body: ScenarioStart, user: User = Depends(require_role("OPERATOR"))):
    try:
        return engine.start_scenario(body.room_id, body.scenario, user=user.username)
    except KeyError:
        raise HTTPException(404, "Room not found") from None
    except ValueError as e:
        raise HTTPException(422, str(e)) from e


@router.post("/simulation/demo", tags=["simulation"])
def simulation_demo(body: DemoStart | None = None, user: User = Depends(require_role("OPERATOR"))):
    try:
        return engine.start_demo(body.room_id if body else None, user=user.username)
    except KeyError:
        raise HTTPException(404, "Room not found") from None


@router.post("/simulation/stop", tags=["simulation"])
def simulation_stop(body: StopRequest | None = None, user: User = Depends(require_role("OPERATOR"))):
    try:
        return engine.stop(body.room_id if body else None, user=user.username)
    except KeyError:
        raise HTTPException(404, "Room not found") from None


@router.post("/simulation/reset", tags=["simulation"])
def simulation_reset(user: User = Depends(require_role("OPERATOR"))):
    return engine.reset(user=user.username)


# ----------------------------------------------------------------- analytics
def _range(start: datetime | None, end: datetime | None) -> tuple[datetime, datetime]:
    end = aware(end) or utcnow()
    start = aware(start) or end - timedelta(hours=3)
    if start >= end:
        raise HTTPException(422, "start must be before end")
    if end - start > timedelta(days=31):
        raise HTTPException(422, "Range limited to 31 days")
    return start, end


def _bucket(start: datetime, end: datetime) -> str:
    span = (end - start).total_seconds()
    for limit, freq in ((1800, "30s"), (3 * 3600, "5min"), (12 * 3600, "15min"), (3 * 86400, "1h"), (1e18, "6h")):
        if span <= limit:
            return freq
    return "6h"


@router.get("/analytics/overview", tags=["analytics"])
def analytics_overview(start: datetime | None = None, end: datetime | None = None,
                       db: Session = Depends(get_db), _=Depends(read_access)):
    start, end = _range(start, end)
    freq = _bucket(start, end)

    rd = db.execute(
        select(SensorReading.timestamp, SensorReading.value, Sensor.sensor_type, Floor.floor_number)
        .join(Sensor, Sensor.id == SensorReading.sensor_id).join(Room, Room.id == Sensor.room_id)
        .join(Floor, Floor.id == Room.floor_id)
        .where(SensorReading.timestamp >= start, SensorReading.timestamp <= end)
    ).all()
    temp_trend, smoke_trend = [], []
    total_readings = len(rd)
    if rd:
        df = pd.DataFrame(rd, columns=["ts", "value", "type", "floor"])
        df["ts"] = pd.to_datetime(df["ts"], utc=True)
        for kind, target, valid in (("temperature", temp_trend, (-40, 150)), ("smoke", smoke_trend, (0, 1))):
            sub = df[(df["type"] == kind) & df["value"].between(*valid)]
            if sub.empty:
                continue
            piv = (sub.set_index("ts").groupby("floor")["value"].resample(freq).agg(["mean", "max"]).reset_index())
            for ts, grp in piv.groupby("ts"):
                row = {"t": ts.isoformat().replace("+00:00", "Z")}
                for _, g in grp.iterrows():
                    if pd.notna(g["mean"]):
                        row[f"floor{int(g['floor'])}"] = round(float(g["mean"]), 3 if kind == "smoke" else 2)
                        row[f"floor{int(g['floor'])}_max"] = round(float(g["max"]), 3 if kind == "smoke" else 2)
                if len(row) > 1:
                    target.append(row)

    an = db.execute(select(AIAnalysis.timestamp, AIAnalysis.risk_score, AIAnalysis.is_anomaly)
                    .where(AIAnalysis.timestamp >= start, AIAnalysis.timestamp <= end)).all()
    risk_history, anomaly_freq = [], []
    if an:
        adf = pd.DataFrame(an, columns=["ts", "risk", "anom"])
        adf["ts"] = pd.to_datetime(adf["ts"], utc=True)
        g = adf.set_index("ts").resample(freq).agg({"risk": ["mean", "max"], "anom": "sum"})
        for ts, row in g.iterrows():
            if pd.isna(row[("risk", "mean")]):
                continue
            t = ts.isoformat().replace("+00:00", "Z")
            risk_history.append({"t": t, "avg": round(float(row[("risk", "mean")]), 1),
                                 "max": round(float(row[("risk", "max")]), 1)})
            anomaly_freq.append({"t": t, "anomalies": int(row[("anom", "sum")])})

    incs = db.scalars(select(Incident).options(selectinload(Incident.room).selectinload(Room.floor))
                      .where(Incident.timestamp >= start, Incident.timestamp <= end)).all()
    by_sev = {k: 0 for k in ("CRITICAL", "WARNING", "INFO")}
    by_floor: dict[int, dict] = {}
    by_type: dict[str, int] = {}
    ack_times, res_times = [], []
    for i in incs:
        by_sev[i.severity] = by_sev.get(i.severity, 0) + 1
        fl = i.room.floor.floor_number
        by_floor.setdefault(fl, {"floor": f"Floor {fl}", "CRITICAL": 0, "WARNING": 0, "INFO": 0})
        by_floor[fl][i.severity] = by_floor[fl].get(i.severity, 0) + 1
        by_type[i.event_type] = by_type.get(i.event_type, 0) + 1
        if i.acknowledged_at and i.acknowledged_by != "system":
            ack_times.append((aware(i.acknowledged_at) - aware(i.timestamp)).total_seconds())
        if i.resolved_at and i.resolved_by != "system":
            res_times.append((aware(i.resolved_at) - aware(i.timestamp)).total_seconds())
    for f in sorted(db.scalars(select(Floor.floor_number)).all()):
        by_floor.setdefault(f, {"floor": f"Floor {f}", "CRITICAL": 0, "WARNING": 0, "INFO": 0})

    sensors = [s for r in engine.rooms.values() for s in r.sensors]
    avail = {"online": 0, "offline": 0, "maintenance": 0, "disabled": 0, "faulty": 0}
    for s in sensors:
        key = "disabled" if not s.enabled else "faulty" if s.fault else s.status
        avail[key] = avail.get(key, 0) + 1
    expected = len(sensors) * max(1.0, (end - start).total_seconds() / max(engine_tick(), 0.5))
    return {
        "range": {"start": iso(start), "end": iso(end), "bucket": freq},
        "temperature_trend": temp_trend,
        "smoke_trend": smoke_trend,
        "risk_history": risk_history,
        "anomaly_frequency": anomaly_freq,
        "alerts_by_severity": [{"severity": k, "count": v} for k, v in by_sev.items()],
        "incidents_by_floor": [by_floor[k] for k in sorted(by_floor)],
        "incidents_by_type": [{"event_type": k, "count": v} for k, v in sorted(by_type.items(), key=lambda x: -x[1])],
        "sensor_availability": [{"state": k, "count": v} for k, v in avail.items()],
        "summary": {
            "total_readings": total_readings,
            "total_analyses": len(an),
            "total_incidents": len(incs),
            "critical_incidents": by_sev.get("CRITICAL", 0),
            "anomalies_detected": int(sum(x["anomalies"] for x in anomaly_freq)),
            "mean_time_to_acknowledge_s": round(sum(ack_times) / len(ack_times), 1) if ack_times else None,
            "mean_time_to_resolve_s": round(sum(res_times) / len(res_times), 1) if res_times else None,
            "sensor_online_ratio": round(avail["online"] / len(sensors), 3) if sensors else None,
            "data_completeness": round(min(1.0, total_readings / expected), 3) if expected else None,
            "avg_risk": round(sum(a[1] for a in an) / len(an), 1) if an else None,
        },
    }


def engine_tick() -> float:
    from app.core.config import get_settings

    return get_settings().simulation_tick_seconds


@router.get("/analytics/export", tags=["analytics"])
def analytics_export(kind: str = Query("incidents", pattern="^(incidents|readings|events|analyses)$"),
                     start: datetime | None = None, end: datetime | None = None,
                     db: Session = Depends(get_db), _=Depends(read_access)):
    start, end = _range(start, end)
    if kind == "incidents":
        return export_incidents(None, None, None, None, None, start, end, db, None)
    if kind == "readings":
        rows = db.execute(
            select(SensorReading.timestamp, Sensor.code, Sensor.sensor_type, Room.name, Floor.floor_number,
                   SensorReading.value, SensorReading.is_simulated)
            .join(Sensor, Sensor.id == SensorReading.sensor_id).join(Room, Room.id == Sensor.room_id)
            .join(Floor, Floor.id == Room.floor_id)
            .where(SensorReading.timestamp >= start, SensorReading.timestamp <= end)
            .order_by(SensorReading.timestamp).limit(200000)).all()
        data = [{"timestamp": iso(r[0]), "sensor": r[1], "type": r[2], "room": r[3], "floor": r[4], "value": r[5],
                 "is_simulated": r[6]} for r in rows]
        return _csv(data, ["timestamp", "sensor", "type", "room", "floor", "value", "is_simulated"],
                    "fireguard360_readings.csv")
    if kind == "analyses":
        names = dict(db.execute(select(Room.id, Room.name)).all())
        rows = db.scalars(select(AIAnalysis).where(AIAnalysis.timestamp >= start, AIAnalysis.timestamp <= end)
                          .order_by(AIAnalysis.timestamp).limit(200000)).all()
        data = [{"timestamp": iso(a.timestamp), "room": names.get(a.room_id), "predicted_class": a.predicted_class,
                 "confidence": a.confidence, "anomaly_score": a.anomaly_score, "is_anomaly": a.is_anomaly,
                 "risk_score": a.risk_score, "rule_status": a.rule_status, "final_status": a.final_status}
                for a in rows]
        return _csv(data, list(data[0].keys()) if data else ["timestamp"], "fireguard360_ai_analyses.csv")
    names = dict(db.execute(select(Room.id, Room.name)).all())
    rows = db.scalars(select(EventLog).where(EventLog.timestamp >= start, EventLog.timestamp <= end)
                      .order_by(EventLog.timestamp)).all()
    data = [event_dict(e, names) for e in rows]
    return _csv(data, ["timestamp", "event_type", "severity", "room_name", "message", "incident_id", "is_simulated"],
                "fireguard360_events.csv")


def _csv(rows: list[dict], cols: list[str], filename: str) -> StreamingResponse:
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=cols, extrasaction="ignore")
    w.writeheader()
    for r in rows:
        w.writerow(r)
    buf.seek(0)
    return StreamingResponse(iter([buf.getvalue()]), media_type="text/csv",
                             headers={"Content-Disposition": f'attachment; filename="{filename}"'})
