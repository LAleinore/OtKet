"""Tests for the advanced modules: blueprint import, model publishing, evacuation routing,
emergency notifications, geolocation and access control.

The file name sorts after test_api.py on purpose: publishing an imported building adds monitored
rooms, and the core API tests assert the demo building's fixed room/sensor counts.
"""
from __future__ import annotations

import time
from datetime import timedelta

import pytest

from app.building_ai.document_parser import InvalidDocument, UnsupportedFormat, detect_type
from app.models import LocationPermission, utcnow
from app.notifications import geolocation as geo
from app.notifications import message_templates as tpl
from app.notifications.delivery_tracking import worker
from app.notifications.recipient_service import mask_phone, normalize_phone
from tests.conftest import room_id


def _demo(client) -> int:
    return next(b["id"] for b in client.get("/api/buildings").json() if b["is_demo"])


def _run_until(engine, pred, max_ticks=150):
    for _ in range(max_ticks):
        engine.tick()
        if pred():
            return True
    return False


# ------------------------------------------------------------------ unit: formats, phones, templates, geo
def test_detect_type_rejects_bad_files():
    assert detect_type("plan.pdf", b"%PDF-1.7 ...") == "pdf"
    assert detect_type("scan.png", b"\x89PNG\r\n\x1a\n....") == "png"
    with pytest.raises(UnsupportedFormat):
        detect_type("plan.dwg", b"AC1027\x00\x00")
    with pytest.raises(InvalidDocument):
        detect_type("plan.pdf", b"this is not a pdf")


def test_phone_validation_and_masking():
    assert normalize_phone("8 701 123 45 67") == "+77011234567"
    assert normalize_phone("+7 (701) 123-45-67") == "+77011234567"
    assert normalize_phone("") is None
    for bad in ("12345", "+7 123", "phone", "+7701123456789012"):
        with pytest.raises(ValueError):
            normalize_phone(bad)
    m = mask_phone("+77011234567")
    assert m.endswith("567") and "1234" not in m and "•" in m


def test_sms_segments_and_demo_label():
    assert tpl.sms_segments("a" * 160) == 1 and tpl.sms_segments("a" * 161) == 2
    assert tpl.sms_segments("я" * 70) == 1 and tpl.sms_segments("я" * 71) == 2
    ctx = {"building": "B", "floor": 2, "room": "Server Room", "exit": "East exit"}
    for lang in ("kk", "ru", "en"):
        sim = tpl.render("fire_emergency", lang, ctx, simulated=True)
        real = tpl.render("fire_emergency", lang, ctx, simulated=False)
        assert sim["sms"].startswith("[DEMO]") and not real["sms"].startswith("[DEMO]")


def test_geo_classification_is_conservative():
    now = utcnow()
    assert geo.classify(60, 30, now, 40, 100, now) == geo.INSIDE         # could be 30 m away -> inside
    assert geo.classify(120, 10, now, 40, 100, now) == geo.OUTSIDE
    assert geo.classify(105, 10, now, 40, 100, now) == geo.NEAR
    assert geo.classify(300, 500, now, 40, 100, now) == geo.UNKNOWN      # too inaccurate
    assert geo.classify(10, 5, now - timedelta(hours=1), 40, 100, now) == geo.UNKNOWN  # stale
    assert geo.classify(None, None, None, 40, 100, now) == geo.UNKNOWN
    d = geo.haversine_m(44.8488, 65.4823, 44.8488, 65.4823 + 0.01)
    assert 780 < d < 800  # ~789 m per 0.01 deg longitude at 44.85 N


def test_no_coordinates_are_stored():
    cols = set(LocationPermission.__table__.columns.keys())
    assert not cols & {"latitude", "longitude", "lat", "lon"}


# ------------------------------------------------------------------ access control
def test_rbac_on_new_endpoints(client, viewer, operator):
    bid = _demo(client)
    assert client.post("/api/buildings", json={"name": "X building"}, headers=viewer).status_code == 403
    assert client.post("/api/buildings", json={"name": "X building"}, headers=operator).status_code == 403
    assert client.post(f"/api/buildings/{bid}/publish", json={"confirm": True}, headers=operator).status_code == 403
    assert client.get(f"/api/buildings/{bid}/recipients", headers=viewer).status_code == 403
    assert client.post(f"/api/buildings/{bid}/emergency/preview", json={}, headers=viewer).status_code == 403
    assert client.post(f"/api/buildings/{bid}/emergency/activate",
                       json={"confirm": True, "confirmation_text": "EVACUATE"}, headers=operator).status_code == 403
    assert client.get("/api/audit", headers=operator).status_code == 403
    assert client.post(f"/api/buildings/{bid}/evacuation/space-status",
                       json={"object_id": 1, "status": "BLOCKED"}, headers=viewer).status_code == 403


def test_operator_sees_masked_contacts_admin_full(client, operator, admin):
    bid = _demo(client)
    op = client.get(f"/api/buildings/{bid}/recipients", headers=operator).json()
    ad = client.get(f"/api/buildings/{bid}/recipients", headers=admin).json()
    assert op["contact_data"] == "masked" and ad["contact_data"] == "full"
    assert all("•" in r["phone"] for r in op["items"] if r["phone"])
    assert any(r["phone"] and "•" not in r["phone"] for r in ad["items"])


def test_recipient_phone_validated(client, admin):
    bid = _demo(client)
    r = client.post(f"/api/buildings/{bid}/recipients", json={"full_name": "Bad Phone", "phone": "12ab"}, headers=admin)
    assert r.status_code == 422
    r = client.post(f"/api/buildings/{bid}/recipients",
                    json={"full_name": "Test Person", "phone": "8 701 555 00 11", "is_simulated": True,
                          "consent_status": "GRANTED"}, headers=admin)
    assert r.status_code == 201 and r.json()["phone"] == "+77015550011"
    assert client.post(f"/api/buildings/{bid}/recipients", json={"full_name": "Dup", "phone": "+77015550011"},
                       headers=admin).status_code == 409


# ------------------------------------------------------------------ blueprint import + publishing
def test_upload_rejections(client, admin):
    demo = _demo(client)
    files = {"file": ("plan.pdf", b"%PDF-1.4 fake", "application/pdf")}
    assert client.post(f"/api/buildings/{demo}/blueprints", files=files, headers=admin).status_code == 409
    b = client.post("/api/buildings", json={"name": "Reject Test"}, headers=admin).json()
    # a corrupt file is recorded as a FAILED import with the reason - no geometry is invented
    r = client.post(f"/api/buildings/{b['id']}/blueprints", files={"file": ("x.pdf", b"garbage", "application/pdf")},
                    headers=admin)
    assert r.status_code == 200 and r.json()["blueprint"]["processing_status"] == "FAILED"
    assert "Unrecognised" in r.json()["blueprint"]["processing_log"][0]["message"]
    assert client.get(f"/api/buildings/{b['id']}/model").json()["floors"] == []
    r = client.post(f"/api/buildings/{b['id']}/blueprints", files={"file": ("x.dwg", b"AC1027", "application/octet-stream")},
                    headers=admin)
    assert r.json()["blueprint"]["processing_status"] == "FAILED"
    assert "DXF" in r.json()["blueprint"]["processing_log"][0]["message"]
    empty = client.post(f"/api/buildings/{b['id']}/blueprints", files={"file": ("e.pdf", b"", "application/pdf")},
                        headers=admin)
    assert empty.status_code == 422


def test_delete_building_rules(client, admin, operator):
    demo = _demo(client)
    assert client.delete(f"/api/buildings/{demo}", headers=admin).status_code == 409
    b = client.post("/api/buildings", json={"name": "Rehearsal"}, headers=admin).json()
    assert client.post(f"/api/buildings/{b['id']}/blueprints/sample", json={"kind": "svg"}, headers=admin).status_code == 200
    assert client.delete(f"/api/buildings/{b['id']}", headers=operator).status_code == 403
    assert client.delete(f"/api/buildings/{b['id']}", headers=admin).status_code == 200
    assert all(x["id"] != b["id"] for x in client.get("/api/buildings").json())
    assert client.get(f"/api/buildings/{b['id']}/model").status_code == 404


def test_demo_recipients_for_new_building(client, admin, operator):
    b = client.post("/api/buildings", json={"name": "Alert rehearsal"}, headers=admin).json()
    url = f"/api/buildings/{b['id']}/recipients/demo"
    assert client.post(url, headers=operator).status_code == 403
    r = client.post(url, headers=admin).json()
    assert r["created"] > 10 and r["simulated"] is True
    assert client.post(url, headers=admin).json()["created"] == 0          # idempotent
    items = client.get(f"/api/buildings/{b['id']}/recipients", headers=admin).json()["items"]
    assert items and all(i["is_simulated"] for i in items)
    assert all(i["phone"].startswith("+7700") for i in items if i["phone"])
    zones = {g["zone_type"] for g in client.get(f"/api/buildings/{b['id']}/geofences").json()["geofences"]}
    assert "INSIDE_BUILDING" in zones
    assert client.delete(f"/api/buildings/{b['id']}", headers=admin).status_code == 200


@pytest.fixture(scope="module")
def imported(client, admin):
    """A building imported from the generated sample PDF (3 floors)."""
    b = client.post("/api/buildings", json={"name": "Imported Office", "latitude": 44.85, "longitude": 65.5},
                    headers=admin).json()
    r = client.post(f"/api/buildings/{b['id']}/blueprints/sample", json={"kind": "pdf"}, headers=admin)
    assert r.status_code == 200, r.text
    return b["id"]


def test_import_produces_unverified_draft(client, imported):
    m = client.get(f"/api/buildings/{imported}/model", params={"include_walls": False}).json()
    assert len(m["floors"]) >= 2
    assert m["verification_counts"]["APPROVED"] == 0 and m["verification_counts"]["AI_DETECTED"] > 10
    types = {o["object_type"] for f in m["floors"] for o in f["objects"]}
    assert {"room", "door", "exit", "stairs"} <= types
    assert all(r["approval_status"] == "PROPOSED" for f in m["floors"] for r in f["recommendations"])
    b = next(x for x in client.get("/api/buildings").json() if x["id"] == imported)
    assert b["routable"] is False and b["monitored_rooms"] == 0
    # unverified geometry must not be routable
    ev = client.get(f"/api/buildings/{imported}/evacuation").json()
    assert ev["available"] is False


def test_unverified_model_cannot_be_published(client, admin, imported):
    assert client.post(f"/api/buildings/{imported}/publish", json={"confirm": False}, headers=admin).status_code == 422
    r = client.post(f"/api/buildings/{imported}/publish", json={"confirm": True}, headers=admin)
    assert r.status_code == 409
    assert client.post(f"/api/buildings/{imported}/approve-all", json={"confirm": False}, headers=admin).status_code == 422


def test_edit_marks_manually_corrected(client, admin, imported):
    m = client.get(f"/api/buildings/{imported}/model", params={"include_walls": False}).json()
    room = next(o for o in m["floors"][0]["objects"] if o["object_type"] == "room")
    r = client.patch(f"/api/objects/{room['id']}", json={"properties": {"name": "Renamed room"}}, headers=admin)
    assert r.status_code == 200 and r.json()["verification_status"] == "MANUALLY_CORRECTED"
    bad = client.patch(f"/api/objects/{room['id']}", json={"geometry": {"type": "Polygon", "coordinates": [[0, 0], [1, 1]]}},
                       headers=admin)
    assert bad.status_code == 422


def test_publish_after_review_enables_monitoring_and_routing(client, admin, operator, imported):
    assert client.post(f"/api/buildings/{imported}/approve-all", json={"confirm": True}, headers=admin).status_code == 200
    # The sample drawing is a complete plan: after review it publishes without manual fixes
    # (this is the judges' demo path - every room, including the store under the lift, has a door).
    v = client.get(f"/api/buildings/{imported}/validation", headers=operator).json()
    assert v["ok"], v["errors"]
    m = client.get(f"/api/buildings/{imported}/model", params={"include_walls": False}).json()
    names = {o["properties"].get("name", "").upper() for f in m["floors"] for o in f["objects"] if o["object_type"] == "room"}
    assert "STORE" in names and not any(n.startswith("ROOM ") for n in names), names
    r = client.post(f"/api/buildings/{imported}/publish", json={"confirm": True}, headers=admin)
    assert r.status_code == 200, r.text
    res = r.json()
    assert res["created_rooms"] > 5 and res["created_sensors"] > 0 and res["graph_edges"] > 0
    b = next(x for x in client.get("/api/buildings").json() if x["id"] == imported)
    assert b["routable"] and b["processing_status"] == "PUBLISHED" and b["monitored_rooms"] == res["created_rooms"]
    # floor-to-floor route from an upper floor
    detail = client.get(f"/api/buildings/{imported}").json()
    upper = next(f for f in detail["floors"] if f["floor_number"] == 2)
    rr = client.get(f"/api/buildings/{imported}/evacuation/route", params={"room_id": upper["rooms"][0]["id"]}).json()
    assert rr["status"] == "OK" and rr["primary"]["floors_descended"] >= 1 and rr["primary"]["uses_stairs"]
    # editing a published model keeps routing on the last published graph until re-published
    m = client.get(f"/api/buildings/{imported}/model", params={"include_walls": False}).json()
    room = next(o for o in m["floors"][0]["objects"] if o["object_type"] == "room")
    client.patch(f"/api/objects/{room['id']}", json={"properties": {"name": "Edited"}}, headers=admin)
    b = next(x for x in client.get("/api/buildings").json() if x["id"] == imported)
    assert b["processing_status"] == "CHANGES_PENDING" and b["routable"]


# ------------------------------------------------------------------ evacuation routing (demo building)
def test_astar_and_dijkstra_agree(client):
    bid = _demo(client)
    rid = room_id("Server Room")
    r = client.get(f"/api/buildings/{bid}/evacuation/route", params={"room_id": rid, "compare": True}).json()
    assert r["status"] == "OK"
    c = r["comparison"]
    assert abs(c["astar"]["distance_m"] - c["dijkstra"]["distance_m"]) < 1e-6
    assert c["astar"]["expanded_nodes"] <= c["dijkstra"]["expanded_nodes"]
    assert r["primary"]["exit"]["label"] and r["primary"]["distance_m"] > 0


def test_blocked_space_is_avoided(client, operator):
    bid = _demo(client)
    rid = room_id("Kitchen")
    base = client.get(f"/api/buildings/{bid}/evacuation/route", params={"room_id": rid}).json()
    assert base["status"] == "OK"
    plan = client.get(f"/api/buildings/{bid}/evacuation").json()
    edges = {e["id"]: e for e in plan["edges"]}
    model = client.get(f"/api/buildings/{bid}/model", params={"include_walls": False}).json()
    otype = {o["id"]: o["object_type"] for f in model["floors"] for o in f["objects"]}
    used = [edges[e]["space_object_id"] for e in base["primary"]["edge_ids"] if edges[e]["space_object_id"]]
    target = next(s for s in used if otype.get(s) in ("corridor", "stairs"))
    r = client.post(f"/api/buildings/{bid}/evacuation/space-status",
                    json={"object_id": target, "status": "BLOCKED", "reason": "test"}, headers=operator)
    assert r.status_code == 200
    try:
        after = client.get(f"/api/buildings/{bid}/evacuation/route", params={"room_id": rid}).json()
        plan2 = client.get(f"/api/buildings/{bid}/evacuation").json()
        blocked = {e["id"] for e in plan2["edges"] if e["status"] == "BLOCKED"}
        assert blocked
        if after["status"] == "OK":
            assert not set(after["primary"]["edge_ids"]) & blocked
        else:
            assert after["status"] == "NO_ROUTE"
    finally:
        client.post(f"/api/buildings/{bid}/evacuation/space-status",
                    json={"object_id": target, "status": "OPEN"}, headers=operator)
    again = client.get(f"/api/buildings/{bid}/evacuation/route", params={"room_id": rid}).json()
    assert again["primary"]["distance_m"] == pytest.approx(base["primary"]["distance_m"])


def test_danger_room_blocks_routes_through_it(client, operator, fresh_sim):
    bid = _demo(client)
    rid = room_id("Server Room")
    client.post("/api/simulation/start", json={"room_id": rid, "scenario": "combined_fire"}, headers=operator)
    # AI-only CRITICAL is treated as CAUTION; the rule engine must confirm before the room is a danger zone
    assert _run_until(fresh_sim, lambda: (fresh_sim.rooms[rid].last or {}).get("rule_status") == "CRITICAL")
    plan = client.get(f"/api/buildings/{bid}/evacuation").json()
    assert any(d["room_id"] == rid for d in plan["danger_rooms"])
    # a different room on the same floor still gets a route that never passes the danger room's node
    other = next(r.id for r in fresh_sim.rooms.values() if r.floor_number == fresh_sim.rooms[rid].floor_number
                 and r.id != rid and r.building_id == bid)
    rr = client.get(f"/api/buildings/{bid}/evacuation/route", params={"room_id": other}).json()
    assert rr["status"] == "OK"
    danger_nodes = {n["id"] for n in plan["nodes"] if n["room_id"] == rid}
    edges = {e["id"]: e for e in plan["edges"]}
    for e in rr["primary"]["edge_ids"]:
        assert edges[e]["a"] not in danger_nodes and edges[e]["b"] not in danger_nodes


# ------------------------------------------------------------------ verified emergency -> staff alert only
def test_rule_engine_verification_triggers_staff_alert_not_mass_evacuation(client, operator, admin, fresh_sim):
    bid = _demo(client)
    rid = room_id("Server Room")
    client.post("/api/simulation/start", json={"room_id": rid, "scenario": "combined_fire"}, headers=operator)
    assert _run_until(fresh_sim, lambda: (fresh_sim.rooms[rid].last or {}).get("rule_status") == "CRITICAL")
    fresh_sim.tick()
    incs = client.get("/api/incidents", params={"room_id": rid, "severity": "CRITICAL", "status": "ACTIVE"}).json()
    assert incs and incs[0]["verified"] and incs[0]["verified_by"] == "rule_engine"
    notes = client.get(f"/api/buildings/{bid}/emergency/notifications", headers=operator).json()
    auto = [n for n in notes if n["mode"] == "AUTOMATIC" and n["incident_id"] == incs[0]["id"]]
    assert any(n["message_type"] == "staff_alert" for n in auto)
    assert not any(n["level"] == "EVACUATION_COMMAND" for n in auto), "automatic mass evacuation is disabled by default"
    st = client.get(f"/api/buildings/{bid}/emergency/status").json()
    assert st["emergency_status"] == "VERIFIED_EMERGENCY"

    # All Clear is refused while the incident is open, allowed after an authorized person resolves it
    body = {"message_type": "all_clear", "incident_id": incs[0]["id"], "confirm": True}
    assert client.post(f"/api/buildings/{bid}/emergency/all-clear", json=body, headers=admin).status_code == 409
    client.post(f"/api/incidents/{incs[0]['id']}/resolve", json={"note": "test"}, headers=operator)
    r = client.post(f"/api/buildings/{bid}/emergency/all-clear", json=body, headers=admin)
    assert r.status_code == 200 and r.json()["message_type"] == "all_clear"


def test_auto_evacuation_needs_procedure_and_confirmation(client, admin):
    bid = _demo(client)
    pol = client.get(f"/api/buildings/{bid}/alert-policy", headers=admin).json()
    assert pol["auto_evacuation_enabled"] is False
    assert client.put(f"/api/buildings/{bid}/alert-policy", json={"auto_evacuation_enabled": True, "confirm": True},
                      headers=admin).status_code == 422
    assert client.put(f"/api/buildings/{bid}/alert-policy", json={"auto_evacuation_enabled": True,
                                                                   "procedure_reference": "EP-2026-01"},
                      headers=admin).status_code == 422
    assert client.get(f"/api/buildings/{bid}/alert-policy", headers=admin).json()["auto_evacuation_enabled"] is False


# ------------------------------------------------------------------ manual activation, delivery, dedup
def test_manual_activation_simulated_delivery_and_dedup(client, admin, operator):
    bid = _demo(client)
    pv = client.post(f"/api/buildings/{bid}/emergency/preview", json={"message_type": "evacuation"}, headers=operator)
    assert pv.status_code == 200
    p = pv.json()
    assert p["estimated_recipients"] > 0 and p["simulation"]["any_simulated"]
    assert any("consent" in k for k in p["excluded"]), p["excluded"]
    assert all(v["text"].startswith("[DEMO]") for v in p["sms_preview"].values())

    bad = client.post(f"/api/buildings/{bid}/emergency/activate",
                      json={"message_type": "evacuation", "confirm": True, "confirmation_text": "yes"}, headers=admin)
    assert bad.status_code == 422
    r = client.post(f"/api/buildings/{bid}/emergency/activate",
                    json={"message_type": "evacuation", "confirm": True, "confirmation_text": "EVACUATE"}, headers=admin)
    assert r.status_code == 200, r.text
    n = r.json()
    assert n["is_simulated"] and n["mode"] == "MANUAL" and n["recipient_count"] > 0
    worker.run_once()
    time.sleep(1.7)
    worker.run_once()
    d = client.get(f"/api/emergency/notifications/{n['id']}", headers=admin).json()
    sms = [x for x in d["deliveries"] if x["channel"] == "sms"]
    assert sms, d
    # every attempted SMS went through the simulator (skipped = already notified / rate-limited, never sent)
    bad = [(x["recipient"], x["status"], x["provider"]) for x in sms if x["status"] != "SKIPPED"
           and not (x["is_simulated"] and "sim" in (x["provider"] or "").lower())]
    assert not bad, bad
    assert any(x["status"] == "FAILED" for x in sms), "the 0099 test number simulates a failure"
    assert any(x["status"] == "DELIVERED" for x in sms)
    assert d["status"] in ("PARTIAL", "COMPLETED")
    # repeated activation for the same situation is suppressed
    again = client.post(f"/api/buildings/{bid}/emergency/activate",
                        json={"message_type": "evacuation", "confirm": True, "confirmation_text": "EVACUATE"},
                        headers=admin)
    assert again.status_code == 409
    actions = [a["action"] for a in client.get("/api/audit", headers=admin).json()]
    assert "emergency.evacuation" in actions


def test_my_safety_consent_location_and_ack(client, admin, operator):
    me = client.get("/api/me/safety", headers=operator).json()
    assert me["registered"]
    # no location without consent
    client.post("/api/me/location-consent", json={"granted": False}, headers=operator)
    assert client.post("/api/me/location", json={"latitude": 44.8488, "longitude": 65.4823, "accuracy": 10},
                       headers=operator).status_code == 403
    assert client.post("/api/me/location-consent", json={"granted": True}, headers=operator).status_code == 200
    r = client.post("/api/me/location", json={"latitude": 44.8488, "longitude": 65.4823, "accuracy": 10},
                    headers=operator)
    assert r.status_code == 200 and r.json()["classification"] == geo.INSIDE
    me = client.get("/api/me/safety", headers=operator).json()
    assert me["location"]["classification"] == geo.INSIDE
    if me["messages"]:
        nid = me["messages"][0]["notification_id"]
        assert client.post("/api/me/acknowledge", json={"notification_id": nid, "status": "SAFE"},
                           headers=operator).status_code == 200
    # withdrawing consent deletes the derived location
    client.post("/api/me/location-consent", json={"granted": False}, headers=operator)
    me = client.get("/api/me/safety", headers=operator).json()
    assert me["location"]["classification"] == geo.UNKNOWN and me["location"]["distance_m"] is None


def test_geo_simulation_only_for_simulated_recipients(client, admin):
    bid = _demo(client)
    items = client.get(f"/api/buildings/{bid}/recipients", headers=admin).json()["items"]
    real = next((r for r in items if not r["is_simulated"]), None)
    sim = next(r for r in items if r["is_simulated"])
    if real:
        assert client.post(f"/api/buildings/{bid}/geo/simulate", json={"recipient_id": real["id"], "distance_m": 10},
                           headers=admin).status_code == 403
    r = client.post(f"/api/buildings/{bid}/geo/simulate", json={"recipient_id": sim["id"], "distance_m": 900,
                                                                 "accuracy_m": 15}, headers=admin)
    assert r.status_code == 200 and r.json()["classification"] == geo.OUTSIDE


def test_sms_webhook_requires_configuration(client):
    assert client.post("/api/emergency/sms/webhook", json={"id": "x", "status": "delivered"}).status_code == 404
