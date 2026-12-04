"""Audit trail for security-relevant administrative actions (who / what / when / from where)."""
from __future__ import annotations

from sqlalchemy.orm import Session

from app.models import AuditLog, User, utcnow


def audit(db: Session, user: User | str | None, action: str, target_type: str = "", target_id=None,
          details: dict | None = None, ip: str = "") -> AuditLog:
    if isinstance(user, User):
        uid, name = user.id, user.username
    else:
        uid, name = None, str(user or "system")
    row = AuditLog(user_id=uid, username=name, action=action, target_type=target_type,
                   target_id="" if target_id is None else str(target_id), details=details or {}, ip=ip[:64],
                   created_at=utcnow())
    db.add(row)
    return row


def audit_dict(a: AuditLog) -> dict:
    return {"id": a.id, "username": a.username, "action": a.action, "target_type": a.target_type,
            "target_id": a.target_id, "details": a.details, "ip": a.ip,
            "created_at": a.created_at.isoformat() if a.created_at else None}
