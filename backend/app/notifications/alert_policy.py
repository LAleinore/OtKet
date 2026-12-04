"""Alert policy: what the system may send automatically.

Defaults are conservative:
* An unverified ML anomaly never triggers a mass notification (optionally an in-app notice to security).
* A *verified* emergency (independent rule engine confirms CRITICAL, or an operator verifies the incident)
  automatically alerts staff only (security, coordinators, administration).
* Automatic mass evacuation messages are DISABLED until an administrator enables them, citing the building's
  approved emergency procedure. Otherwise evacuation alerts are sent manually by an administrator.
"""
from __future__ import annotations

import copy
import logging

from sqlalchemy.orm import Session

from app.models import Incident, SystemSetting, utcnow

log = logging.getLogger(__name__)

DEFAULT_POLICY = {
    "auto_staff_alert": True,
    "staff_groups": ["SECURITY", "COORDINATOR", "ADMINISTRATION"],
    "staff_channels": ["sms", "push", "in_app"],
    "anomaly_staff_notice": True,            # in-app only, to security; never SMS, never mass
    "auto_evacuation_enabled": False,
    "auto_evacuation_trigger": "VERIFIED_EMERGENCY",
    "procedure_reference": "",
    "auto_evacuation_approved_by": None,
    "auto_evacuation_approved_at": None,
    "evacuation_channels": ["sms", "push", "in_app", "email"],
    "rate_limit_per_recipient": 5,
    "rate_limit_window_minutes": 10,
}


def _key(building_id: int) -> str:
    return f"alert_policy:{building_id}"


def get_policy(db: Session, building_id: int) -> dict:
    row = db.get(SystemSetting, _key(building_id))
    if row is None:
        row = SystemSetting(key=_key(building_id), value=copy.deepcopy(DEFAULT_POLICY))
        db.add(row)
        db.flush()
    return {**DEFAULT_POLICY, **(row.value or {})}


def update_policy(db: Session, building_id: int, changes: dict, username: str) -> dict:
    pol = get_policy(db, building_id)
    allowed = {"auto_staff_alert", "staff_groups", "staff_channels", "anomaly_staff_notice",
               "auto_evacuation_enabled", "procedure_reference", "evacuation_channels",
               "rate_limit_per_recipient", "rate_limit_window_minutes"}
    for k, v in changes.items():
        if k in allowed and v is not None:
            pol[k] = v
    if changes.get("auto_evacuation_enabled"):
        ref = str(pol.get("procedure_reference") or "").strip()
        if len(ref) < 5:
            raise ValueError("Automatic evacuation alerts can only be enabled with a reference to the building's "
                             "approved emergency procedure and triggering conditions.")
        if not changes.get("confirm"):
            raise ValueError("Confirmation required to enable automatic evacuation alerts.")
        pol["auto_evacuation_approved_by"], pol["auto_evacuation_approved_at"] = username, utcnow().isoformat()
    elif "auto_evacuation_enabled" in changes and not changes["auto_evacuation_enabled"]:
        pol["auto_evacuation_approved_by"] = pol["auto_evacuation_approved_at"] = None
    pol["rate_limit_per_recipient"] = max(1, min(20, int(pol["rate_limit_per_recipient"])))
    pol["rate_limit_window_minutes"] = max(1, min(120, int(pol["rate_limit_window_minutes"])))
    row = db.get(SystemSetting, _key(building_id))
    row.value, row.updated_at = pol, utcnow()
    db.flush()
    return pol


def _building_of(inc: Incident) -> int:
    return inc.room.floor.building_id


def on_verified_emergency(db: Session, outbox, inc: Incident) -> list:
    """Called once when an incident becomes a verified emergency."""
    from app.notifications.notification_dispatcher import DuplicateNotification, dispatch

    bid = _building_of(inc)
    pol = get_policy(db, bid)
    sent = []
    try:
        if pol["auto_staff_alert"]:
            sent.append(dispatch(db, outbox, building_id=bid, message_type="staff_alert", incident_id=inc.id,
                                 groups=pol["staff_groups"], channels=pol["staff_channels"], mode="AUTOMATIC",
                                 created_by="policy:auto-staff-alert"))
    except DuplicateNotification:
        pass
    if pol["auto_evacuation_enabled"] and pol.get("auto_evacuation_approved_by"):
        try:
            sent.append(dispatch(db, outbox, building_id=bid, message_type="fire_emergency", incident_id=inc.id,
                                 channels=pol["evacuation_channels"], mode="AUTOMATIC",
                                 created_by=f"policy:auto-evacuation ({pol['procedure_reference'][:40]})"))
        except DuplicateNotification:
            pass
    return sent


def on_anomaly(db: Session, outbox, inc: Incident) -> None:
    """ML anomaly: never a mass alert. Optional in-app notice for security staff only."""
    from app.notifications.notification_dispatcher import DuplicateNotification, dispatch

    bid = _building_of(inc)
    pol = get_policy(db, bid)
    if not pol["anomaly_staff_notice"]:
        return
    try:
        dispatch(db, outbox, building_id=bid, message_type="anomaly_warning", incident_id=inc.id,
                 groups=["SECURITY"], channels=["in_app"], mode="AUTOMATIC", created_by="policy:anomaly-notice")
    except DuplicateNotification:
        pass
