"""IoT sensor simulation engine + live analysis loop.

One engine instance (singleton) owns the simulated physical state of every room. Each tick it:
  1. advances each room's scenario (normal operation, overheating, smoke, fire, faults ...)
  2. produces readings for every enabled+online sensor and persists them (SensorReading)
  3. runs the analysis pipeline for all rooms in one batch (Isolation Forest + Random Forest + rules)
  4. applies status hysteresis, raises incidents / notifications / activity events
  5. broadcasts the new state over WebSocket

The loop is a single asyncio task guarded against duplicates; DB work runs in a worker thread
under a re-entrant lock so API actions (start/stop/reset, sensor toggles) never race a tick.
"""
from __future__ import annotations

import asyncio
import logging
import random
import threading
import time
from collections import deque
from dataclasses import dataclass, field
from datetime import datetime

from sqlalchemy import select, update
from sqlalchemy.orm import Session, selectinload

from app.core.config import get_settings
from app.database.session import session_scope
from app.ml.feature_engineering import WINDOW_SECONDS
from app.models import AIAnalysis, Building, Floor, Incident, Room, Sensor, SensorReading, utcnow
from app.services import incident_service as isvc
from app.services.analysis_service import analyze_many
from app.services.realtime import hub
from app.services.rule_engine import STATUS_RANK, RuleInput
from app.services.settings_service import get_thresholds
from app.simulation.profiles import baseline_for
from app.utils.time import aware, iso

log = logging.getLogger(__name__)

SCENARIOS: dict[str, str] = {
    "normal": "Normal operation",
    "gradual_overheat": "Gradual overheating",
    "rapid_overheat": "Rapid temperature increase",
    "smoke_gradual": "Gradual smoke increase",
    "smoke_sudden": "Sudden smoke increase",
    "combined_fire": "Combined fire scenario (heat + smoke)",
    "sensor_malfunction": "Sensor malfunction",
    "sensor_disconnect": "Sensor disconnection",
    "demo": "Guided demo scenario",
    "cooldown": "Returning to normal",
}

DEMO_STEPS = [
    ("healthy", "Healthy building - all rooms normal"),
    ("normal_readings", "Normal sensor readings streaming"),
    ("gradual_anomaly", "Gradual temperature anomaly begins"),
    ("ai_classification", "AI classification raises early WARNING"),
    ("ai_anomaly", "Isolation Forest detects anomalous pattern"),
    ("rule_critical", "Independent safety rule triggers CRITICAL"),
    ("room_red", "Room highlighted red on the building model"),
    ("notification", "Emergency notification generated"),
    ("explanation", "AI explanation of the threat produced"),
    ("incident_saved", "Incident saved to the database"),
]
DEMO_NORMAL_SECONDS = 12.0
DEMO_GRADUAL_SECONDS = 56.0


@dataclass
class SensorRT:
    id: int
    code: str
    room_id: int
    sensor_type: str
    status: str
    enabled: bool
    last_value: float | None
    last_seen: datetime | None
    fault: str | None = None  # None | "malfunction"


@dataclass
class RoomRT:
    id: int
    code: str
    name: str
    room_type: str
    floor_number: int
    building_id: int
    building_name: str
    base_t: float
    base_s: float
    temp: float
    smoke: float
    sensors: list[SensorRT] = field(default_factory=list)
    scenario: str = "normal"
    scenario_started: float = 0.0
    window: deque = field(default_factory=deque)
    status: str = "NORMAL"
    pending_status: str | None = None
    pending_count: int = 0
    ai_stable: str = "NORMAL"
    ai_pending: str | None = None
    ai_pending_count: int = 0
    anomaly_streak: int = 0
    anomaly_reported: bool = False
    edges: set = field(default_factory=set)
    last: dict | None = None
    last_temp: float | None = None
    last_smoke: float | None = None
    last_update: datetime | None = None
    history: deque = field(default_factory=lambda: deque(maxlen=90))

    def sensor(self, kind: str) -> SensorRT | None:
        return next((s for s in self.sensors if s.sensor_type == kind), None)


@dataclass
class DemoState:
    active: bool = False
    room_id: int | None = None
    started_at: float | None = None
    steps: dict = field(default_factory=dict)  # key -> iso timestamp when reached
    incident_id: int | None = None

    def mark(self, key: str) -> None:
        if self.active and key not in self.steps:
            self.steps[key] = iso(utcnow())

    def to_dict(self) -> dict:
        return {
            "active": self.active, "room_id": self.room_id,
            "elapsed_seconds": round(time.time() - self.started_at, 1) if self.started_at else 0,
            "incident_id": self.incident_id,
            "steps": [{"key": k, "label": lbl, "done_at": self.steps.get(k)} for k, lbl in DEMO_STEPS],
            "completed": self.active and all(k in self.steps for k, _ in DEMO_STEPS),
        }


class SimulationEngine:
    def __init__(self) -> None:
        self.lock = threading.RLock()
        self.rooms: dict[int, RoomRT] = {}
        self.building_name = ""
        self.building_id: int | None = None
        self.tick_no = 0
        self.demo = DemoState()
        self._task: asyncio.Task | None = None
        self._running = False
        self._rng = random.Random(2026)
        self.last_tick_ms = 0.0
        self.loaded = False

    # ------------------------------------------------------------------ setup
    def load(self, db: Session) -> None:
        """Load every monitored room. Room rows only exist for published (administrator-approved)
        building models - drafts imported from blueprints are not monitored until publishing."""
        with self.lock:
            b = db.scalar(select(Building).order_by(Building.is_demo.desc(), Building.id))
            if b is None:
                raise RuntimeError("No building seeded")
            self.building_name, self.building_id = b.name, b.id
            self.rooms.clear()
            self._sync_rooms(db)
            self.loaded = True
            log.info("Simulation engine loaded %d rooms", len(self.rooms))

    def _new_room_rt(self, r: Room) -> RoomRT:
        bt, bs = baseline_for(r.room_type)
        return RoomRT(id=r.id, code=r.code, name=r.name, room_type=r.room_type,
                      floor_number=r.floor.floor_number, building_id=r.floor.building_id,
                      building_name=r.floor.building.name, base_t=bt, base_s=bs, temp=bt, smoke=bs)

    def _sync_rooms(self, db: Session) -> tuple[int, int]:
        """Add new rooms/sensors, drop deleted ones, refresh names. Live state of existing rooms is kept."""
        rooms = db.scalars(
            select(Room).join(Floor).options(selectinload(Room.sensors),
                                             selectinload(Room.floor).selectinload(Floor.building))
            .order_by(Floor.building_id, Floor.floor_number, Room.id)
        ).all()
        seen, added = set(), 0
        for r in rooms:
            seen.add(r.id)
            rt = self.rooms.get(r.id)
            if rt is None:
                rt = self._new_room_rt(r)
                self.rooms[r.id] = rt
                added += 1
            else:
                rt.name, rt.code, rt.floor_number = r.name, r.code, r.floor.floor_number
                rt.building_name = r.floor.building.name
            known = {s.id for s in rt.sensors}
            for s in r.sensors:
                if s.id in known:
                    continue
                srt = SensorRT(id=s.id, code=s.code, room_id=r.id, sensor_type=s.sensor_type, status=s.status,
                               enabled=s.enabled, last_value=s.last_value, last_seen=aware(s.last_seen))
                rt.sensors.append(srt)
                # continue from last persisted value if it is plausible
                if s.last_value is not None and s.status == "online":
                    if s.sensor_type == "temperature" and -40 <= s.last_value <= 80:
                        rt.temp = s.last_value
                    elif s.sensor_type == "smoke" and 0 <= s.last_value <= 0.3:
                        rt.smoke = s.last_value
            live = {s.id for s in r.sensors}
            rt.sensors = [s for s in rt.sensors if s.id in live]
        removed = [rid for rid in self.rooms if rid not in seen]
        for rid in removed:
            del self.rooms[rid]
        return added, len(removed)

    def sync(self) -> dict:
        """Pick up rooms of newly published / re-published buildings (call after the publish commit)."""
        with self.lock, session_scope() as db:
            if not self.loaded:
                self.load(db)
                return {"added": len(self.rooms), "removed": 0}
            added, removed = self._sync_rooms(db)
        log.info("Engine sync: %d room(s) added, %d removed", added, removed)
        return {"added": added, "removed": removed}

    # ------------------------------------------------------------------ loop
    async def run_forever(self) -> None:
        tick = max(0.5, get_settings().simulation_tick_seconds)
        log.info("Simulation loop started (tick %.1fs)", tick)
        while self._running:
            t0 = time.perf_counter()
            try:
                messages = await asyncio.to_thread(self.tick)
                for m in messages:
                    await hub.broadcast(m)
            except Exception:  # keep the loop alive; log and continue
                log.exception("Simulation tick failed")
            elapsed = time.perf_counter() - t0
            await asyncio.sleep(max(0.05, tick - elapsed))

    def start_loop(self) -> None:
        if self._task is not None and not self._task.done():
            return  # never start a duplicate loop
        self._running = True
        self._task = asyncio.get_event_loop().create_task(self.run_forever())

    async def stop_loop(self) -> None:
        self._running = False
        if self._task is not None:
            self._task.cancel()
            try:
                await self._task
            except (asyncio.CancelledError, Exception):
                pass
            self._task = None

    @property
    def loop_running(self) -> bool:
        return self._task is not None and not self._task.done()

    # ------------------------------------------------------------------ physics
    def _noise(self, sd: float) -> float:
        return self._rng.gauss(0, sd)

    def _advance(self, r: RoomRT, dt: float, now_s: float) -> None:
        m = dt / 60.0  # per-minute rates -> per tick
        sc = r.scenario
        el = now_s - r.scenario_started

        def revert(kt=0.2, ks=0.3):
            r.temp += kt * (r.base_t - r.temp) + self._noise(0.12)
            r.smoke += ks * (r.base_s - r.smoke) + self._noise(0.003)

        if sc in ("normal", "sensor_malfunction", "sensor_disconnect"):
            revert()
        elif sc == "cooldown":
            revert(0.12, 0.15)
            if abs(r.temp - r.base_t) < 0.6 and abs(r.smoke - r.base_s) < 0.01:
                r.scenario = "normal"
        elif sc == "gradual_overheat":
            r.temp = min(r.temp + 6.0 * m + self._noise(0.12), 75.0)
            r.smoke += 0.3 * (r.base_s - r.smoke) + self._noise(0.003)
        elif sc == "rapid_overheat":
            r.temp = min(r.temp + 35.0 * m + self._noise(0.3), 115.0)
            r.smoke = min(r.smoke + 0.08 * m + self._noise(0.003), 0.3)
        elif sc == "smoke_gradual":
            r.temp = min(r.temp + 1.0 * m + self._noise(0.12), 40.0)
            r.smoke = min(r.smoke + 0.15 * m + self._noise(0.004), 0.7)
        elif sc == "smoke_sudden":
            if el < dt * 1.5:
                r.smoke = max(r.smoke, 0.28)
            r.temp = min(r.temp + 2.0 * m + self._noise(0.15), 45.0)
            r.smoke = min(r.smoke + 0.6 * m + self._noise(0.006), 0.9)
        elif sc == "combined_fire":
            r.temp = min(r.temp + 26.0 * m + self._noise(0.3), 120.0)
            r.smoke = min(r.smoke + 0.5 * m + self._noise(0.006), 0.95)
        elif sc == "demo":
            if el < DEMO_NORMAL_SECONDS:
                revert()
            elif el < DEMO_NORMAL_SECONDS + DEMO_GRADUAL_SECONDS:
                self.demo.mark("gradual_anomaly")
                r.temp = r.temp + 8.0 * m + self._noise(0.12)
                r.smoke += 0.3 * (r.base_s - r.smoke) + self._noise(0.003)
            else:
                r.temp = min(r.temp + 28.0 * m + self._noise(0.3), 120.0)
                r.smoke = min(r.smoke + 0.55 * m + self._noise(0.006), 0.95)
        r.smoke = max(0.0, r.smoke)

    def _read(self, r: RoomRT, s: SensorRT) -> float | None:
        if not s.enabled or s.status != "online":
            return None
        if s.sensor_type == "temperature":
            v = r.temp
            if s.fault == "malfunction":
                v = -127.0 if self._rng.random() < 0.6 else r.base_t + self._rng.uniform(-12, 12)
            return round(v, 2)
        v = r.smoke
        if s.fault == "malfunction":
            v = -1.0 if self._rng.random() < 0.4 else r.base_s
        return round(v, 4)

    # ------------------------------------------------------------------ tick
    def tick(self) -> list[dict]:
        t_start = time.perf_counter()
        with self.lock, session_scope() as db:
            if not self.loaded:
                self.load(db)
            s = get_settings()
            dt = max(0.5, s.simulation_tick_seconds)
            now = utcnow()
            now_s = now.timestamp()
            th = get_thresholds(db)
            stale = th["stale_after_seconds"]
            self.tick_no += 1
            outbox = isvc.Outbox()

            readings: list[SensorReading] = []
            items = []
            order: list[RoomRT] = []
            for r in self.rooms.values():
                self._advance(r, dt, now_s)
                vals: dict[str, float | None] = {}
                for sn in r.sensors:
                    v = self._read(r, sn)
                    vals[sn.sensor_type] = v
                    if v is not None:
                        readings.append(SensorReading(sensor_id=sn.id, value=v, timestamp=now, is_simulated=True))
                        sn.last_value, sn.last_seen = v, now
                        db.execute(update(Sensor).where(Sensor.id == sn.id).values(last_value=v, last_seen=now))
                tv, sv = vals.get("temperature"), vals.get("smoke")
                r.window.append((now_s, tv, sv))
                while r.window and r.window[0][0] < now_s - WINDOW_SECONDS:
                    r.window.popleft()
                if tv is not None:
                    r.last_temp = tv
                if sv is not None:
                    r.last_smoke = sv
                ts, ss = r.sensor("temperature"), r.sensor("smoke")

                def ok(x: SensorRT | None) -> bool:
                    return bool(x and x.enabled and x.status == "online" and x.last_seen
                                and now_s - x.last_seen.timestamp() <= stale)

                def state(x: SensorRT | None) -> str:
                    if x is None:
                        return "missing"
                    return "disabled" if not x.enabled else x.status

                ri = RuleInput(temperature=tv, smoke=sv, temp_sensor_ok=ok(ts), smoke_sensor_ok=ok(ss),
                               temp_sensor_state=state(ts), smoke_sensor_state=state(ss))
                items.append((list(r.window), ri))
                order.append(r)
            db.add_all(readings)

            outcomes = analyze_many(items, th)
            room_objs = {x.id: x for x in db.scalars(
                select(Room).options(selectinload(Room.floor))).all()}
            if any(r.id not in room_objs for r in order):   # a re-published model removed rooms
                self._sync_rooms(db)
            for r, o in zip(order, outcomes):
                if r.id not in room_objs:
                    continue
                a = o.to_dict()
                a["temperature"] = r.window[-1][1] if r.window else None
                a["smoke"] = r.window[-1][2] if r.window else None
                prev_status = r.status
                self._apply_hysteresis(r, o)
                a["display_status"] = r.status
                r.last = a
                r.last_update = now
                r.history.append({"t": iso(now), "temperature": a["temperature"], "smoke": a["smoke"],
                                  "risk": o.risk_score})
                self._events(db, outbox, r, o, prev_status, room_objs[r.id])
                if r.status != "NORMAL" or prev_status != r.status or self.tick_no % 5 == 0:
                    db.add(AIAnalysis(
                        room_id=r.id, predicted_class=o.ai_prediction, probabilities=o.probabilities,
                        confidence=o.confidence, anomaly_score=o.anomaly_score, is_anomaly=o.is_anomaly,
                        risk_score=o.risk_score, rule_status=o.rule_status, final_status=r.status,
                        features=o.features, factors=o.factors, explanation=o.explanation, timestamp=now))
            self._demo_progress()
            db.flush()
            names = {r.id: r.name for r in self.rooms.values()}
            msgs = outbox.messages(names)
        self.last_tick_ms = (time.perf_counter() - t_start) * 1000
        return [self.snapshot_message()] + msgs

    def _apply_hysteresis(self, r: RoomRT, o) -> None:
        raw = o.final_status
        rr, dr = STATUS_RANK[raw], STATUS_RANK[r.status]
        if rr == dr:
            r.pending_status, r.pending_count = None, 0
        elif rr > dr:
            rule_driven = STATUS_RANK[o.rule_status] >= rr
            if r.pending_status == raw:
                r.pending_count += 1
            else:
                r.pending_status, r.pending_count = raw, 1
            if rule_driven or r.pending_count >= 2:  # safety rules escalate immediately
                r.status, r.pending_status, r.pending_count = raw, None, 0
        else:
            if r.pending_status is not None and STATUS_RANK[r.pending_status] < dr:
                r.pending_count += 1
            else:
                r.pending_count = 1
            r.pending_status = raw
            if r.pending_count >= 3:
                r.status, r.pending_status, r.pending_count = raw, None, 0

        # debounced AI class (for activity feed)
        if o.ai_prediction == r.ai_stable:
            r.ai_pending, r.ai_pending_count = None, 0
        else:
            r.ai_pending_count = r.ai_pending_count + 1 if r.ai_pending == o.ai_prediction else 1
            r.ai_pending = o.ai_prediction

    def _events(self, db: Session, ob: isvc.Outbox, r: RoomRT, o, prev_status: str, room: Room) -> None:
        f = o.features
        a = r.last
        # AI classification change (debounced: 2 consecutive)
        if r.ai_pending is not None and r.ai_pending_count >= 2:
            old, r.ai_stable = r.ai_stable, r.ai_pending
            r.ai_pending, r.ai_pending_count = None, 0
            sev = {"CRITICAL": "CRITICAL", "WARNING": "WARNING", "SENSOR_FAULT": "WARNING"}.get(r.ai_stable, "INFO")
            isvc.log_event(db, ob, "ai_classification",
                           f"AI risk classification updated for {r.name}: {old} -> {r.ai_stable} "
                           f"({o.confidence * 100:.0f}% confidence, risk {o.risk_score:.0f}).", sev, r.id)
            if self.demo.active and r.id == self.demo.room_id and r.ai_stable in ("WARNING", "CRITICAL"):
                self.demo.mark("ai_classification")
        # anomaly detection (sustained)
        r.anomaly_streak = r.anomaly_streak + 1 if o.is_anomaly else 0
        if r.anomaly_streak >= 4 and not r.anomaly_reported:
            r.anomaly_reported = True
            isvc.raise_incident(db, ob, room, "ANOMALY", a, r.building_name)
            if self.demo.active and r.id == self.demo.room_id:
                self.demo.mark("ai_anomaly")
        elif r.anomaly_streak == 0 and r.status == "NORMAL":
            r.anomaly_reported = False
        # temperature / smoke edge events
        if f["temp_rate"] >= 3.0 and f["temp_delta"] >= 3.0 and f["temp_availability"] > 0:
            if "temp" not in r.edges:
                r.edges.add("temp")
                isvc.log_event(db, ob, "temperature_anomaly",
                               f"Temperature anomaly in {r.name}: {f['temp_delta']:+.1f} °C over the window "
                               f"({f['temp_rate']:+.1f} °C/min), now {f['temp_current']:.1f} °C.", "WARNING", r.id)
        elif f["temp_rate"] < 1.0:
            r.edges.discard("temp")
        if f["smoke_delta"] >= 0.05 and f["smoke_availability"] > 0:
            if "smoke" not in r.edges:
                r.edges.add("smoke")
                isvc.log_event(db, ob, "smoke_increase",
                               f"Smoke level increased in {r.name}: index {f['smoke_current']:.2f} "
                               f"({f['smoke_delta']:+.2f} over the window).", "WARNING", r.id)
        elif f["smoke_delta"] < 0.01:
            r.edges.discard("smoke")
        # status transitions -> incidents
        if r.status != prev_status:
            if STATUS_RANK[r.status] > STATUS_RANK[prev_status]:
                inc = isvc.raise_incident(db, ob, room, r.status, a, r.building_name)
                if self.demo.active and r.id == self.demo.room_id and r.status == "CRITICAL":
                    self.demo.incident_id = inc.id
                    for k in ("room_red", "notification", "explanation", "incident_saved"):
                        self.demo.mark(k)
            elif r.status == "NORMAL":
                isvc.log_event(db, ob, "status_normal", f"Conditions in {r.name} returned to normal.", "INFO", r.id)
        elif r.status != "NORMAL":
            isvc.raise_incident(db, ob, room, r.status, a, r.building_name)  # refresh peak snapshot
        if self.demo.active and r.id == self.demo.room_id and o.rule_status == "CRITICAL":
            self.demo.mark("rule_critical")

    def _demo_progress(self) -> None:
        if self.demo.active and self.tick_no and self.demo.started_at:
            if time.time() - self.demo.started_at >= 4:
                self.demo.mark("normal_readings")

    # ------------------------------------------------------------------ control API
    def _room(self, room_id: int) -> RoomRT:
        r = self.rooms.get(room_id)
        if r is None:
            raise KeyError(room_id)
        return r

    def start_scenario(self, room_id: int, scenario: str, user: str = "system") -> dict:
        if scenario not in SCENARIOS or scenario in ("cooldown", "demo"):
            raise ValueError(f"Unknown scenario '{scenario}'")
        with self.lock, session_scope() as db:
            r = self._room(room_id)
            self._clear_faults(db, r, log_it=False)
            r.scenario, r.scenario_started = scenario, time.time()
            ob = isvc.Outbox()
            if scenario == "sensor_malfunction":
                ts = r.sensor("temperature")
                if ts:
                    ts.fault = "malfunction"
            elif scenario == "sensor_disconnect":
                for sn in r.sensors:
                    self._set_status(db, sn, "offline")
                isvc.log_event(db, ob, "sensor_connection_lost",
                               f"Sensor connection lost in {r.name} (simulated disconnection).", "WARNING", r.id)
            isvc.log_event(db, ob, "fire_simulation" if scenario != "normal" else "simulation",
                           f"[SIMULATION] {SCENARIOS[scenario]} started in {r.name} (floor {r.floor_number}) by {user}.",
                           "INFO", r.id)
            db.flush()
            msgs = ob.messages({r.id: r.name})
        self._publish(msgs)
        return self.simulation_status()

    def start_demo(self, room_id: int | None, user: str = "system") -> dict:
        self.reset(user=user, publish=False)
        with self.lock, session_scope() as db:
            if room_id is None:
                room_id = next((r.id for r in self.rooms.values()
                                if r.room_type == "server" and r.building_id == self.building_id),
                               next(iter(self.rooms)))
            r = self._room(room_id)
            r.scenario, r.scenario_started = "demo", time.time()
            self.demo = DemoState(active=True, room_id=r.id, started_at=time.time())
            self.demo.mark("healthy")
            ob = isvc.Outbox()
            isvc.log_event(db, ob, "fire_simulation",
                           f"[DEMO MODE] Guided fire scenario started in {r.name} (floor {r.floor_number}) by {user}.",
                           "INFO", r.id)
            isvc.notify(db, ob, "Demo mode started",
                        f"Guided simulation running in {r.name}. All readings are simulated.", "INFO", "system")
            db.flush()
            msgs = ob.messages({r.id: r.name})
        self._publish([self.snapshot_message()] + msgs)
        return self.simulation_status()

    def stop(self, room_id: int | None = None, user: str = "system") -> dict:
        """Stop active scenarios: rooms cool down naturally; faults are cleared. Incidents stay open."""
        with self.lock, session_scope() as db:
            ob = isvc.Outbox()
            targets = [self._room(room_id)] if room_id else list(self.rooms.values())
            stopped = []
            for r in targets:
                if r.scenario not in ("normal", "cooldown") or any(s.fault or s.status != "online" for s in r.sensors):
                    stopped.append(r.name)
                    self._clear_faults(db, r, log_it=False)
                    r.scenario, r.scenario_started = "cooldown", time.time()
            if self.demo.active and (room_id is None or room_id == self.demo.room_id):
                self.demo.active = False
            if stopped:
                isvc.log_event(db, ob, "simulation", f"[SIMULATION] Stopped by {user}: {', '.join(stopped)}.", "INFO")
            db.flush()
            msgs = ob.messages({})
        self._publish([self.snapshot_message()] + msgs)
        return self.simulation_status()

    def reset(self, user: str = "system", publish: bool = True) -> dict:
        """Restore the initial demo state. Historical readings and incidents are preserved;
        open incidents are closed with a note (never deleted)."""
        with self.lock, session_scope() as db:
            ob = isvc.Outbox()
            for r in self.rooms.values():
                self._clear_faults(db, r, log_it=False)
                for sn in r.sensors:
                    if not sn.enabled:
                        sn.enabled = True
                        db.execute(update(Sensor).where(Sensor.id == sn.id).values(enabled=True))
                r.scenario, r.scenario_started = "normal", time.time()
                r.temp, r.smoke = r.base_t, r.base_s
                r.window.clear()
                r.status, r.pending_status, r.pending_count = "NORMAL", None, 0
                r.ai_stable, r.ai_pending, r.ai_pending_count = "NORMAL", None, 0
                r.anomaly_streak, r.anomaly_reported = 0, False
                r.edges.clear()
                r.last = None
            now = utcnow()
            open_incs = db.scalars(select(Incident).where(Incident.status.in_(isvc.OPEN_STATUSES))).all()
            for inc in open_incs:
                inc.status = "RESOLVED"
                inc.resolved_at = now
                inc.resolved_by = user
                inc.resolution_note = "Closed automatically by simulation reset."
                ob.incidents.append(inc)
            self.demo = DemoState()
            isvc.log_event(db, ob, "simulation_reset",
                           f"[SIMULATION] Reset by {user}: all rooms restored to normal, {len(open_incs)} open "
                           "incident(s) closed. History preserved.", "INFO")
            isvc.notify(db, ob, "Simulation reset", "All rooms restored to the initial demo state.", "INFO", "system")
            db.flush()
            msgs = ob.messages({})
        if publish:
            self._publish([self.snapshot_message()] + msgs)
        return self.simulation_status()

    def set_sensor(self, sensor_id: int, *, enabled: bool | None = None, status: str | None = None,
                   user: str = "system") -> SensorRT:
        with self.lock, session_scope() as db:
            sn = next((s for r in self.rooms.values() for s in r.sensors if s.id == sensor_id), None)
            if sn is None:
                raise KeyError(sensor_id)
            r = self.rooms[sn.room_id]
            ob = isvc.Outbox()
            if enabled is not None and enabled != sn.enabled:
                sn.enabled = enabled
                db.execute(update(Sensor).where(Sensor.id == sn.id).values(enabled=enabled))
                isvc.log_event(db, ob, "sensor_activated" if enabled else "sensor_disabled",
                               f"Sensor {sn.code} in {r.name} {'enabled' if enabled else 'disabled'} by {user}.",
                               "INFO" if enabled else "WARNING", r.id, is_simulated=False)
            if status is not None and status != sn.status:
                self._set_status(db, sn, status)
                if status == "online":
                    sn.fault = None
                    isvc.log_event(db, ob, "sensor_activated", f"Sensor {sn.code} in {r.name} restored by {user}.",
                                   "INFO", r.id)
                elif status == "offline":
                    isvc.log_event(db, ob, "sensor_connection_lost",
                                   f"Sensor connection lost: {sn.code} in {r.name} (simulated by {user}).",
                                   "WARNING", r.id)
                else:
                    isvc.log_event(db, ob, "sensor_maintenance", f"Sensor {sn.code} in {r.name} set to maintenance.",
                                   "INFO", r.id, is_simulated=False)
            db.flush()
            msgs = ob.messages({r.id: r.name})
        self._publish([self.snapshot_message()] + msgs)
        return sn

    def _set_status(self, db: Session, sn: SensorRT, status: str) -> None:
        sn.status = status
        db.execute(update(Sensor).where(Sensor.id == sn.id).values(status=status))

    def _clear_faults(self, db: Session, r: RoomRT, log_it: bool = True) -> None:
        for sn in r.sensors:
            sn.fault = None
            if sn.status == "offline":
                self._set_status(db, sn, "online")

    def _publish(self, msgs: list[dict]) -> None:
        for m in msgs:
            hub.publish(m)

    # ------------------------------------------------------------------ views
    def room_state(self, r: RoomRT) -> dict:
        a = r.last or {}
        return {
            "id": r.id, "code": r.code, "name": r.name, "room_type": r.room_type, "floor_number": r.floor_number,
            "building_id": r.building_id, "building_name": r.building_name, "status": r.status, "scenario": r.scenario, "scenario_label": SCENARIOS.get(r.scenario, r.scenario),
            "temperature": r.last_temp, "smoke": r.last_smoke,
            "risk_score": a.get("risk_score", 0.0), "ai_prediction": a.get("ai_prediction"),
            "confidence": a.get("confidence"), "anomaly_score": a.get("anomaly_score"),
            "is_anomaly": a.get("is_anomaly", False), "rule_status": a.get("rule_status"),
            "probabilities": a.get("probabilities", {}),
            "last_update": iso(r.last_update),
            "sensors": [
                {"id": s.id, "code": s.code, "sensor_type": s.sensor_type, "status": s.status, "enabled": s.enabled,
                 "fault": s.fault, "last_value": s.last_value, "last_seen": iso(s.last_seen)}
                for s in r.sensors
            ],
        }

    def room_detail(self, room_id: int) -> dict:
        with self.lock:
            r = self._room(room_id)
            d = self.room_state(r)
            d["analysis"] = r.last
            d["history"] = list(r.history)
            return d

    def summary(self, building_id: int | None = None) -> dict:
        with self.lock:
            rooms = [r for r in self.rooms.values() if building_id is None or r.building_id == building_id]
            sensors = [s for r in rooms for s in r.sensors]
            statuses = [r.status for r in rooms]
            active = [s for s in sensors if s.enabled and s.status == "online" and not s.fault]
            room_warn = {r.id for r in rooms if r.status == "WARNING"}
            room_fault = {r.id for r in rooms if r.status == "SENSOR_FAULT"}
            warning_sensors = [s for s in sensors if s.room_id in room_warn or s.fault
                               or not s.enabled or s.status != "online"
                               or (s.room_id in room_fault)]
            crit_rooms = {r.id for r in rooms if r.status == "CRITICAL"}
            critical_sensors = [s for s in sensors if s.room_id in crit_rooms]
            normal_sensors = len(sensors) - len({s.id for s in warning_sensors} | {s.id for s in critical_sensors})
            overall = "EMERGENCY" if "CRITICAL" in statuses else \
                "WARNING" if ("WARNING" in statuses or "SENSOR_FAULT" in statuses) else "NORMAL"
            names = {r.building_id: r.building_name for r in rooms}
            return {
                "building_name": names.get(building_id, self.building_name) if building_id else self.building_name,
                "buildings_monitored": len(names),
                "total_rooms": len(rooms),
                "total_sensors": len(sensors),
                "active_sensors": len(active),
                "normal_sensors": normal_sensors,
                "warning_sensors": len({s.id for s in warning_sensors} - {s.id for s in critical_sensors}),
                "critical_sensor_count": len(critical_sensors),
                "rooms_by_status": {k: statuses.count(k) for k in ("NORMAL", "WARNING", "CRITICAL", "SENSOR_FAULT")},
                "system_status": overall,
                "max_risk": max((r.last or {}).get("risk_score", 0.0) for r in rooms) if rooms else 0,
            }

    def simulation_status(self) -> dict:
        with self.lock:
            return {
                "loop_running": self.loop_running,
                "tick_seconds": get_settings().simulation_tick_seconds,
                "tick_no": self.tick_no,
                "last_tick_ms": round(self.last_tick_ms, 1),
                "active_scenarios": [
                    {"room_id": r.id, "room_name": r.name, "floor_number": r.floor_number, "scenario": r.scenario,
                     "label": SCENARIOS[r.scenario], "elapsed_seconds": round(time.time() - r.scenario_started, 1)}
                    for r in self.rooms.values() if r.scenario != "normal"
                ],
                "demo": self.demo.to_dict(),
                "scenarios": [{"key": k, "label": v} for k, v in SCENARIOS.items() if k not in ("cooldown", "demo")],
            }

    def incident_counts(self) -> dict:
        from sqlalchemy import func

        from app.database.session import SessionLocal

        with SessionLocal() as db:
            rows = db.execute(select(Incident.severity, func.count(Incident.id))
                              .where(Incident.status != "RESOLVED").group_by(Incident.severity)).all()
        by = {k: v for k, v in rows}
        return {"critical_alerts": by.get("CRITICAL", 0), "open_incidents": sum(by.values())}

    def snapshot_message(self) -> dict:
        with self.lock:
            summary = self.summary()
            summary.update(self.incident_counts())
            return {
                "type": "tick", "ts": iso(utcnow()), "tick_no": self.tick_no,
                "rooms": [self.room_state(r) for r in self.rooms.values()],
                "summary": summary,
                "simulation": self.simulation_status(),
            }


engine = SimulationEngine()
