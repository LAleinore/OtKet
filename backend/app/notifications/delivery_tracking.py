"""Sends queued deliveries through the channel providers and tracks their status.

Simulated deliveries move QUEUED -> SENT -> DELIVERED (simulated) and are labelled is_simulated=True; the API and
UI show them as simulated - they are never reported as real deliveries. Real gateway deliveries stay SENT until
the provider's delivery receipt arrives on the webhook.
"""
from __future__ import annotations

import logging
import threading
import time
from datetime import timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import EmergencyNotification, NotificationDelivery, Recipient, utcnow
from app.notifications.email_provider import get_email_provider
from app.notifications.push_provider import get_push_provider
from app.notifications.sms_provider import get_sms_provider
from app.services import incident_service as isvc
from app.services.realtime import hub

log = logging.getLogger(__name__)
SIM_DELIVERY_DELAY_S = 1.5


def _send(d: NotificationDelivery, r: Recipient | None) -> None:
    simulated = d.is_simulated or r is None or r.is_simulated
    if r is None:
        d.delivery_status, d.error = "FAILED", "Recipient was deleted"
        return
    if d.channel == "sms":
        res = get_sms_provider(simulated).send(r.phone or "", d.body)
    elif d.channel == "email":
        subject = d.body.split(":")[0][:120]
        res = get_email_provider(simulated).send(r.email or "", subject, d.body)
    elif d.channel == "push":
        res = get_push_provider(simulated).send(r.id, d.body[:60], d.body)
    else:
        d.delivery_status, d.error = "SKIPPED", f"Unknown channel {d.channel}"
        return
    d.provider, d.provider_message_id, d.error = res.provider, res.message_id, res.error[:255]
    d.is_simulated = res.simulated or simulated
    d.delivery_status = res.status
    if res.status == "SENT":
        d.sent_at = utcnow()


def process_queue(db: Session, limit: int = 300) -> dict:
    now = utcnow()
    queued = db.scalars(select(NotificationDelivery).where(NotificationDelivery.delivery_status == "QUEUED")
                        .order_by(NotificationDelivery.id).limit(limit)).all()
    recips = {r.id: r for r in db.scalars(select(Recipient).where(
        Recipient.id.in_({d.recipient_id for d in queued if d.recipient_id})))} if queued else {}
    touched = {d.emergency_notification_id for d in queued}
    for d in queued:
        _send(d, recips.get(d.recipient_id))
    # simulated delivery receipts
    cutoff = now - timedelta(seconds=SIM_DELIVERY_DELAY_S)
    for d in db.scalars(select(NotificationDelivery).where(NotificationDelivery.delivery_status == "SENT",
                                                           NotificationDelivery.is_simulated.is_(True),
                                                           NotificationDelivery.sent_at <= cutoff).limit(limit)):
        d.delivery_status, d.delivered_at = "DELIVERED", utcnow()
        touched.add(d.emergency_notification_id)
    db.flush()
    done = finalize(db, touched)
    return {"sent": len(queued), "finalized": done}


def finalize(db: Session, ids: set[int]) -> list[int]:
    done = []
    ob = isvc.Outbox()
    for en in db.scalars(select(EmergencyNotification).where(EmergencyNotification.id.in_(ids),
                                                             EmergencyNotification.status == "DISPATCHING")):
        s = stats(db, en.id)["by_status"]
        pending = s.get("QUEUED", 0)
        sim_pending = db.scalar(select(func.count(NotificationDelivery.id)).where(
            NotificationDelivery.emergency_notification_id == en.id, NotificationDelivery.delivery_status == "SENT",
            NotificationDelivery.is_simulated.is_(True))) or 0
        if pending or sim_pending:
            continue
        ok = s.get("SENT", 0) + s.get("DELIVERED", 0)
        failed = s.get("FAILED", 0)
        en.status = "FAILED" if (failed and not ok) else "PARTIAL" if failed else "COMPLETED"
        en.completed_at = utcnow()
        label = "[SIMULATED] " if en.is_simulated else ""
        isvc.log_event(db, ob, "notification_result",
                       f"{label}Notification #{en.id} ({en.message_type}): {s.get('DELIVERED', 0)} delivered"
                       f"{' (simulated)' if en.is_simulated else ''}, {s.get('SENT', 0)} sent awaiting receipt, "
                       f"{failed} failed, {s.get('SKIPPED', 0)} skipped.",
                       "WARNING" if failed else "INFO", None, en.incident_id, is_simulated=en.is_simulated)
        done.append(en.id)
    db.flush()
    for m in ob.messages({}):
        hub.publish(m)
    if done:
        hub.publish({"type": "emergency_notifications", "ids": done})
    return done


def stats(db: Session, notification_id: int) -> dict:
    rows = db.execute(select(NotificationDelivery.channel, NotificationDelivery.delivery_status,
                             func.count(NotificationDelivery.id))
                      .where(NotificationDelivery.emergency_notification_id == notification_id)
                      .group_by(NotificationDelivery.channel, NotificationDelivery.delivery_status)).all()
    by_status: dict[str, int] = {}
    by_channel: dict[str, dict[str, int]] = {}
    for ch, st, n in rows:
        by_status[st] = by_status.get(st, 0) + n
        by_channel.setdefault(ch, {})[st] = n
    acks = dict(db.execute(select(NotificationDelivery.ack_status, func.count(NotificationDelivery.id))
                           .where(NotificationDelivery.emergency_notification_id == notification_id,
                                  NotificationDelivery.ack_status.is_not(None))
                           .group_by(NotificationDelivery.ack_status)).all())
    sim = db.scalar(select(func.count(NotificationDelivery.id)).where(
        NotificationDelivery.emergency_notification_id == notification_id,
        NotificationDelivery.is_simulated.is_(True))) or 0
    return {"by_status": by_status, "by_channel": by_channel, "acknowledgements": acks, "simulated_deliveries": sim,
            "total": sum(by_status.values())}


def handle_receipt(db: Session, provider_message_id: str, status: str, error: str = "") -> bool:
    d = db.scalar(select(NotificationDelivery).where(NotificationDelivery.provider_message_id == provider_message_id))
    if d is None or d.is_simulated:
        return False
    st = status.upper()
    if st in ("DELIVERED", "DELIVRD"):
        d.delivery_status, d.delivered_at = "DELIVERED", utcnow()
    elif st in ("FAILED", "UNDELIV", "REJECTED", "EXPIRED"):
        d.delivery_status, d.error = "FAILED", (error or st)[:255]
    db.flush()
    finalize(db, {d.emergency_notification_id})
    return True


class DeliveryWorker:
    def __init__(self, interval: float = 1.0) -> None:
        self.interval = interval
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._last_purge = 0.0

    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._run, name="delivery-worker", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        if self._thread:
            self._thread.join(timeout=5)

    def run_once(self) -> dict:
        from app.database.session import session_scope

        with session_scope() as db:
            res = process_queue(db)
            if time.time() - self._last_purge > 600:
                from app.notifications.geolocation import purge_expired

                res["purged_locations"] = purge_expired(db)
                self._last_purge = time.time()
        return res

    def _run(self) -> None:
        while not self._stop.is_set():
            try:
                self.run_once()
            except Exception:  # noqa: BLE001 - keep the worker alive
                log.exception("Delivery worker iteration failed")
            self._stop.wait(self.interval)


worker = DeliveryWorker()
