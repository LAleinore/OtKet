"""API integration tests: health, auth/RBAC, building data, sensor readings, AI endpoints,
incident lifecycle, simulation reset and input validation."""
from __future__ import annotations

from sqlalchemy import func, select

from app.database.session import SessionLocal
from app.models import Incident, SensorReading
from tests.conftest import room_id


# ------------------------------------------------------------------ system
def test_health(client):
    r = client.get("/api/health")
    assert r.status_code == 200
    d = r.json()
    assert d["status"] == "ok" and d["database"] == "ok" and d["models_loaded"] is True


def test_database_seeded(client):
    b = client.get("/api/buildings").json()
    assert len(b) == 1
    detail = client.get(f"/api/buildings/{b[0]['id']}").json()
    rooms = [r for f in detail["floors"] for r in f["rooms"]]
    assert len(detail["floors"]) == 3 and len(rooms) == 15
    assert {"Server Room", "Kitchen", "Main Office"} <= {r["name"] for r in rooms}


# ------------------------------------------------------------------ auth / RBAC
def test_login_rejects_bad_password(client):
    assert client.post("/api/auth/login", json={"username": "admin", "password": "wrong"}).status_code == 401


def test_me(client, admin):
    assert client.get("/api/auth/me", headers=admin).json()["role"] == "ADMIN"


def test_write_actions_require_role(client, viewer):
    assert client.post("/api/simulation/reset").status_code == 401
    assert client.post("/api/simulation/reset", headers=viewer).status_code == 403


def test_thresholds_admin_only(client, operator, admin):
    body = {"temp_warning": 45}
    assert client.put("/api/settings/thresholds", json=body, headers=operator).status_code == 403
    assert client.put("/api/settings/thresholds", json=body, headers=admin).status_code == 200


# ------------------------------------------------------------------ sensors
def test_sensor_readings_recorded(client, fresh_sim):
    with SessionLocal() as db:
        before = db.scalar(select(func.count()).select_from(SensorReading))
    fresh_sim.tick()
    with SessionLocal() as db:
        after = db.scalar(select(func.count()).select_from(SensorReading))
    assert after - before == 30  # 15 rooms x (temperature + smoke)
    sensors = client.get("/api/sensors").json()
    assert len(sensors) == 30
    rid = room_id("Server Room")
    readings = client.get(f"/api/rooms/{rid}/readings").json()
    assert len(readings) > 0


# ------------------------------------------------------------------ AI endpoints
def test_ai_metrics_present(client):
    d = client.get("/api/ai/metrics").json()
    assert 0 < d["classifier"]["accuracy"] <= 1
    m = d["anomaly_detector"]["metrics"]
    assert 0 <= m["roc_auc"] <= 1 and 0 <= m["precision"] <= 1 and 0 <= m["recall"] <= 1
    assert d["dataset"]["synthetic"] is True


def test_ai_analyze_window(client):
    window = [{"t": i * 2, "temperature": 40 + i * 2, "smoke": 0.1 + i * 0.02} for i in range(30)]
    r = client.post("/api/ai/analyze", json={"window": window})
    assert r.status_code == 200
    d = r.json()
    assert d["final_status"] == "CRITICAL"
    assert set(d["probabilities"]) == {"NORMAL", "WARNING", "CRITICAL", "SENSOR_FAULT"}
    assert 0 <= d["anomaly_score"] <= 1 and d["is_anomaly"] is True


def test_ai_analyze_room(client, fresh_sim):
    fresh_sim.tick()
    r = client.post("/api/ai/analyze", json={"room_id": room_id("Kitchen")})
    assert r.status_code == 200 and r.json()["final_status"] in ("NORMAL", "WARNING", "CRITICAL", "SENSOR_FAULT")


# ------------------------------------------------------------------ validation
def test_input_validation(client, operator):
    assert client.post("/api/ai/analyze", json={"window": []}).status_code == 422
    unordered = [{"t": 5, "temperature": 20, "smoke": 0}, {"t": 1, "temperature": 20, "smoke": 0}]
    assert client.post("/api/ai/analyze", json={"window": unordered}).status_code == 422
    assert client.post("/api/simulation/start", json={"room_id": 1, "scenario": "meteor"},
                       headers=operator).status_code == 422
    assert client.post("/api/simulation/start", json={"room_id": 9999, "scenario": "combined_fire"},
                       headers=operator).status_code == 404
    assert client.post("/api/auth/login", json={"username": ""}).status_code == 422


# ------------------------------------------------------------------ simulation + incidents
def _run_until(engine, pred, max_ticks=120):
    for _ in range(max_ticks):
        engine.tick()
        if pred():
            return True
    return False


def test_fire_creates_incident_ack_resolve(client, operator, fresh_sim):
    rid = room_id("Server Room")
    r = client.post("/api/simulation/start", json={"room_id": rid, "scenario": "combined_fire"}, headers=operator)
    assert r.status_code == 200
    assert _run_until(fresh_sim, lambda: fresh_sim.rooms[rid].status == "CRITICAL")
    # Keep going until the independent rule engine also confirms CRITICAL (AI may escalate first).
    assert _run_until(fresh_sim, lambda: (fresh_sim.rooms[rid].last or {}).get("rule_status") == "CRITICAL")
    fresh_sim.tick()

    incs = client.get("/api/incidents", params={"room_id": rid, "severity": "CRITICAL", "status": "ACTIVE"}).json()
    assert incs, "a CRITICAL incident must be stored"
    inc = incs[0]
    assert inc["is_simulated"] is True and inc["rule_result"] == "CRITICAL"
    assert inc["explanation"] and inc["recommended_action"]

    notes = client.get("/api/notifications", headers=operator).json()
    assert any(n.get("incident_id") == inc["id"] for n in (notes["items"] if isinstance(notes, dict) else notes))

    a = client.post(f"/api/incidents/{inc['id']}/acknowledge", headers=operator)
    assert a.status_code == 200 and a.json()["status"] == "ACKNOWLEDGED"
    assert client.post(f"/api/incidents/{inc['id']}/acknowledge", headers=operator).status_code == 409
    res = client.post(f"/api/incidents/{inc['id']}/resolve", json={"note": "drill"}, headers=operator)
    assert res.status_code == 200 and res.json()["status"] == "RESOLVED"

    detail = client.get(f"/api/incidents/{inc['id']}").json()
    kinds = [e["event_type"] for e in detail["timeline"]]
    assert "acknowledged" in kinds and "resolved" in kinds


def test_reset_restores_normal_and_keeps_history(client, operator, fresh_sim):
    rid = room_id("Kitchen")
    client.post("/api/simulation/start", json={"room_id": rid, "scenario": "rapid_overheat"}, headers=operator)
    _run_until(fresh_sim, lambda: fresh_sim.rooms[rid].status != "NORMAL", 60)
    with SessionLocal() as db:
        n_before = db.scalar(select(func.count()).select_from(Incident))

    assert client.post("/api/simulation/reset", headers=operator).status_code == 200
    for _ in range(4):
        fresh_sim.tick()
    assert all(r.status == "NORMAL" for r in fresh_sim.rooms.values())
    with SessionLocal() as db:
        assert db.scalar(select(func.count()).select_from(Incident)) == n_before  # history kept
        open_ = db.scalar(select(func.count()).select_from(Incident).where(Incident.status != "RESOLVED"))
    assert open_ == 0


def test_sensor_disconnect_raises_fault(client, admin, fresh_sim):
    rid = room_id("Reception")
    sensor = next(s for s in client.get(f"/api/rooms/{rid}/sensors").json() if s["sensor_type"] == "temperature")
    r = client.patch(f"/api/sensors/{sensor['id']}", json={"enabled": False}, headers=admin)
    assert r.status_code == 200
    _run_until(fresh_sim, lambda: fresh_sim.rooms[rid].status == "SENSOR_FAULT", 10)
    assert fresh_sim.rooms[rid].status == "SENSOR_FAULT"


def test_csv_export(client):
    r = client.get("/api/incidents/export")
    assert r.status_code == 200
    assert r.headers["content-type"].startswith("text/csv")
    assert r.text.splitlines()[0].startswith("code,timestamp,severity")
