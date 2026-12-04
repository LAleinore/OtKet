"""Recipient management: validation, CSV import, serialisation (with data minimisation)."""
from __future__ import annotations

import csv
import io
import re

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Floor, Recipient, utcnow

GROUPS = ("EMPLOYEE", "ADMINISTRATION", "SECURITY", "VISITOR", "COORDINATOR")
CHANNELS = ("sms", "push", "email", "in_app")
CONSENT = ("GRANTED", "PENDING", "WITHDRAWN")
E164_RE = re.compile(r"^\+[1-9]\d{7,14}$")
KZ_RE = re.compile(r"^\+7(7\d{9}|[0-6]\d{9})$")
EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
MAX_CSV_ROWS = 2000


def normalize_phone(raw: str | None) -> str | None:
    """Return an E.164 number or raise ValueError. Kazakhstan formats 8 7xx ... / 7xx ... are accepted."""
    if raw is None or not str(raw).strip():
        return None
    s = re.sub(r"[\s\-().]", "", str(raw).strip())
    if s.startswith("00"):
        s = "+" + s[2:]
    if re.fullmatch(r"8\d{10}", s):          # domestic KZ format 8 7xx xxx xx xx
        s = "+7" + s[1:]
    elif re.fullmatch(r"7\d{10}", s):
        s = "+" + s
    elif re.fullmatch(r"7\d{9}", s):          # 7xx xxx xx xx without the country code
        s = "+7" + s
    if not E164_RE.match(s):
        raise ValueError(f"Invalid phone number '{raw}' (expected E.164, e.g. +77011234567)")
    if s.startswith("+7") and not KZ_RE.match(s):
        raise ValueError(f"Invalid Kazakhstan/Russia number '{raw}'")
    return s


def validate_email(raw: str | None) -> str | None:
    if raw is None or not str(raw).strip():
        return None
    s = str(raw).strip()
    if not EMAIL_RE.match(s) or len(s) > 255:
        raise ValueError(f"Invalid email '{raw}'")
    return s


def clean_channels(channels) -> list[str]:
    out = [c for c in (channels or []) if c in CHANNELS]
    return list(dict.fromkeys(out)) or ["sms"]


def mask_phone(p: str | None) -> str | None:
    return None if not p else p[:4] + "•" * max(0, len(p) - 7) + p[-3:]


def recipient_dict(r: Recipient, floor_numbers: dict[int, int] | None = None, full: bool = False,
                   location: dict | None = None) -> dict:
    d = {"id": r.id, "building_id": r.building_id, "user_id": r.user_id, "full_name": r.full_name,
         "phone": r.phone if full else mask_phone(r.phone), "email": r.email if full else
         (r.email[:2] + "…@" + r.email.split("@")[-1] if r.email else None),
         "floor_id": r.floor_id, "floor_number": (floor_numbers or {}).get(r.floor_id), "zone": r.zone,
         "group": r.group, "role_title": r.role_title, "language": r.language, "channels": r.channels,
         "consent_status": r.consent_status, "consent_at": r.consent_at.isoformat() if r.consent_at else None,
         "registration_status": r.registration_status, "is_simulated": r.is_simulated}
    if location is not None:
        d["location"] = location
    return d


def apply_fields(db: Session, r: Recipient, data: dict, building_id: int) -> None:
    if "full_name" in data:
        name = str(data["full_name"] or "").strip()
        if not name:
            raise ValueError("Name is required")
        r.full_name = name[:128]
    if "phone" in data:
        r.phone = normalize_phone(data["phone"])
    if "email" in data:
        r.email = validate_email(data["email"])
    if "group" in data:
        g = str(data["group"] or "EMPLOYEE").upper()
        if g not in GROUPS:
            raise ValueError(f"Unknown group '{g}'")
        r.group = g
    if "language" in data:
        lang = str(data["language"] or "ru").lower()
        if lang not in ("kk", "ru", "en"):
            raise ValueError("Language must be kk, ru or en")
        r.language = lang
    if "channels" in data:
        r.channels = clean_channels(data["channels"])
    if "floor_number" in data and data["floor_number"] not in (None, ""):
        fl = db.scalar(select(Floor).where(Floor.building_id == building_id,
                                           Floor.floor_number == int(data["floor_number"])))
        if fl is None:
            raise ValueError(f"Floor {data['floor_number']} does not exist")
        r.floor_id = fl.id
    if "zone" in data:
        r.zone = str(data["zone"] or "")[:64]
    if "role_title" in data:
        r.role_title = str(data["role_title"] or "")[:64]
    if "consent_status" in data:
        c = str(data["consent_status"] or "PENDING").upper()
        if c not in CONSENT:
            raise ValueError("Consent must be GRANTED, PENDING or WITHDRAWN")
        if c != r.consent_status:
            r.consent_status = c
            r.consent_at = utcnow() if c == "GRANTED" else r.consent_at
    if "registration_status" in data:
        r.registration_status = str(data["registration_status"] or "REGISTERED").upper()[:16]
    if "sms" in (r.channels or []) and not r.phone:
        raise ValueError("SMS channel requires a phone number")
    if "email" in (r.channels or []) and not r.email:
        raise ValueError("Email channel requires an email address")


def import_csv(db: Session, building_id: int, text: str, simulated: bool) -> dict:
    """Columns: full_name, phone, email, floor, zone, group, role, language, channels (sms|push), consent."""
    reader = csv.DictReader(io.StringIO(text))
    if not reader.fieldnames or "full_name" not in [f.strip() for f in reader.fieldnames]:
        raise ValueError("CSV must have a header row with at least 'full_name' and 'phone'")
    created, errors = 0, []
    existing = {p for (p,) in db.execute(select(Recipient.phone).where(Recipient.building_id == building_id))}
    for i, row in enumerate(reader, start=2):
        if i - 1 > MAX_CSV_ROWS:
            errors.append(f"Stopped after {MAX_CSV_ROWS} rows")
            break
        row = {(k or "").strip(): (v or "").strip() for k, v in row.items()}
        try:
            r = Recipient(building_id=building_id, full_name="", is_simulated=simulated, channels=["sms"])
            apply_fields(db, r, {
                "full_name": row.get("full_name"), "phone": row.get("phone"), "email": row.get("email") or None,
                "floor_number": row.get("floor") or None, "zone": row.get("zone"),
                "group": row.get("group") or "EMPLOYEE", "role_title": row.get("role"),
                "language": row.get("language") or "ru",
                "channels": [c.strip() for c in (row.get("channels") or "sms").replace(";", "|").split("|")],
                "consent_status": row.get("consent") or "PENDING"}, building_id)
            if r.phone and r.phone in existing:
                raise ValueError(f"Duplicate phone {mask_phone(r.phone)}")
            db.add(r)
            existing.add(r.phone)
            created += 1
        except (ValueError, TypeError) as exc:
            errors.append(f"Row {i}: {exc}")
    db.flush()
    return {"created": created, "errors": errors[:50], "error_count": len(errors)}
