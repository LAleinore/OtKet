"""Advanced modules: blueprint import, building geometry, evacuation graph,
emergency communication, recipients, geofences and audit log."""
from __future__ import annotations

from datetime import datetime

from sqlalchemy import JSON, Boolean, DateTime, Float, ForeignKey, Index, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.database.session import Base
from app.models.entities import utcnow

# Verification states shared by geometry objects, rooms and sensor recommendations
AI_DETECTED = "AI_DETECTED"
MANUALLY_CORRECTED = "MANUALLY_CORRECTED"
APPROVED = "APPROVED"
VERIFICATION_STATES = (AI_DETECTED, MANUALLY_CORRECTED, APPROVED)

OBJECT_TYPES = ("room", "corridor", "wall", "door", "window", "stairs", "elevator", "exit", "label")


class BuildingBlueprint(Base):
    __tablename__ = "building_blueprints"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    building_id: Mapped[int] = mapped_column(ForeignKey("buildings.id", ondelete="CASCADE"), index=True)
    file_name: Mapped[str] = mapped_column(String(255))
    file_type: Mapped[str] = mapped_column(String(16))  # pdf | png | jpg | svg | dxf | ifc
    storage_path: Mapped[str] = mapped_column(String(512))
    sha256: Mapped[str] = mapped_column(String(64), default="")
    size_bytes: Mapped[int] = mapped_column(Integer, default=0)
    # UPLOADED | PROCESSING | PROCESSED | NEEDS_MANUAL | FAILED
    processing_status: Mapped[str] = mapped_column(String(16), default="UPLOADED")
    processing_log: Mapped[list] = mapped_column(JSON, default=list)
    uploaded_by: Mapped[str | None] = mapped_column(String(64), nullable=True)
    uploaded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class BuildingObject(Base):
    """Architectural element on a floor. Geometry is GeoJSON-like in floor-plan metres:
    {"type": "Polygon", "coordinates": [[x, y], ...]} | {"type": "Point", "coordinates": [x, y]}
    | {"type": "LineString", "coordinates": [[x, y], [x, y]]}."""

    __tablename__ = "building_objects"
    __table_args__ = (Index("ix_bobj_floor_type", "floor_id", "object_type"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    floor_id: Mapped[int] = mapped_column(ForeignKey("floors.id", ondelete="CASCADE"))
    object_type: Mapped[str] = mapped_column(String(16))
    geometry: Mapped[dict] = mapped_column(JSON)
    properties: Mapped[dict] = mapped_column(JSON, default=dict)  # name, room_type, stair_group, label ...
    confidence: Mapped[float | None] = mapped_column(Float, nullable=True)
    verification_status: Mapped[str] = mapped_column(String(24), default=AI_DETECTED)
    source: Mapped[str] = mapped_column(String(16), default="ai")  # ai | manual | seed
    room_id: Mapped[int | None] = mapped_column(ForeignKey("rooms.id", ondelete="SET NULL"), nullable=True, index=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)
    updated_by: Mapped[str | None] = mapped_column(String(64), nullable=True)


class SensorPlacementRecommendation(Base):
    __tablename__ = "sensor_recommendations"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    floor_id: Mapped[int] = mapped_column(ForeignKey("floors.id", ondelete="CASCADE"), index=True)
    room_object_id: Mapped[int | None] = mapped_column(ForeignKey("building_objects.id", ondelete="CASCADE"),
                                                       nullable=True, index=True)
    room_id: Mapped[int | None] = mapped_column(ForeignKey("rooms.id", ondelete="SET NULL"), nullable=True)
    sensor_type: Mapped[str] = mapped_column(String(24))  # smoke | temperature | manual_call_point | sounder
    coordinates: Mapped[list] = mapped_column(JSON)  # [x, y] metres
    reason: Mapped[str] = mapped_column(Text, default="")
    confidence: Mapped[float] = mapped_column(Float, default=0.5)
    # PROPOSED | MODIFIED | APPROVED | REJECTED
    approval_status: Mapped[str] = mapped_column(String(16), default="PROPOSED")


class EvacuationNode(Base):
    __tablename__ = "evacuation_nodes"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    building_id: Mapped[int] = mapped_column(ForeignKey("buildings.id", ondelete="CASCADE"), index=True)
    floor_id: Mapped[int] = mapped_column(ForeignKey("floors.id", ondelete="CASCADE"), index=True)
    node_type: Mapped[str] = mapped_column(String(16))  # room | door | exit | stairs | corridor
    coordinates: Mapped[list] = mapped_column(JSON)  # [x, y] metres
    object_id: Mapped[int | None] = mapped_column(ForeignKey("building_objects.id", ondelete="SET NULL"), nullable=True)
    room_id: Mapped[int | None] = mapped_column(ForeignKey("rooms.id", ondelete="SET NULL"), nullable=True)
    label: Mapped[str] = mapped_column(String(128), default="")


class EvacuationEdge(Base):
    __tablename__ = "evacuation_edges"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    building_id: Mapped[int] = mapped_column(ForeignKey("buildings.id", ondelete="CASCADE"), index=True)
    start_node_id: Mapped[int] = mapped_column(ForeignKey("evacuation_nodes.id", ondelete="CASCADE"), index=True)
    end_node_id: Mapped[int] = mapped_column(ForeignKey("evacuation_nodes.id", ondelete="CASCADE"), index=True)
    distance: Mapped[float] = mapped_column(Float)  # metres (plan units)
    accessibility: Mapped[bool] = mapped_column(Boolean, default=True)  # False for stairs
    available: Mapped[bool] = mapped_column(Boolean, default=True)
    floor_connection: Mapped[bool] = mapped_column(Boolean, default=False)
    # space the edge runs through (room / corridor / stairs object)
    space_object_id: Mapped[int | None] = mapped_column(ForeignKey("building_objects.id", ondelete="SET NULL"),
                                                        nullable=True)
    room_id: Mapped[int | None] = mapped_column(ForeignKey("rooms.id", ondelete="SET NULL"), nullable=True)
    # Base status from the approved plan / operator: OPEN | CAUTION | BLOCKED. Live hazards are overlaid at
    # query time. "OPEN" means "approved passage with no known hazard" - never "certified safe".
    safety_status: Mapped[str] = mapped_column(String(16), default="OPEN")
    status_reason: Mapped[str] = mapped_column(String(255), default="")


class Recipient(Base):
    __tablename__ = "recipients"
    __table_args__ = (Index("ix_recipient_building_group", "building_id", "group"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    building_id: Mapped[int] = mapped_column(ForeignKey("buildings.id", ondelete="CASCADE"))
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True, unique=True)
    full_name: Mapped[str] = mapped_column(String(128))
    phone: Mapped[str | None] = mapped_column(String(20), nullable=True)  # E.164
    email: Mapped[str | None] = mapped_column(String(255), nullable=True)
    floor_id: Mapped[int | None] = mapped_column(ForeignKey("floors.id", ondelete="SET NULL"), nullable=True)
    zone: Mapped[str] = mapped_column(String(64), default="")
    # EMPLOYEE | ADMINISTRATION | SECURITY | VISITOR | COORDINATOR
    group: Mapped[str] = mapped_column(String(16), default="EMPLOYEE")
    role_title: Mapped[str] = mapped_column(String(64), default="")
    language: Mapped[str] = mapped_column(String(2), default="ru")  # kk | ru | en
    channels: Mapped[list] = mapped_column(JSON, default=lambda: ["sms", "in_app"])
    consent_status: Mapped[str] = mapped_column(String(16), default="PENDING")  # GRANTED | PENDING | WITHDRAWN
    consent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    registration_status: Mapped[str] = mapped_column(String(16), default="REGISTERED")  # REGISTERED|INVITED|INACTIVE
    is_simulated: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class LocationPermission(Base):
    """Consent + the latest *derived* location result. Raw coordinates are not stored."""

    __tablename__ = "location_permissions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    recipient_id: Mapped[int] = mapped_column(ForeignKey("recipients.id", ondelete="CASCADE"), unique=True)
    permission_status: Mapped[str] = mapped_column(String(16), default="UNKNOWN")  # GRANTED|DENIED|REVOKED|UNKNOWN
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    classification: Mapped[str | None] = mapped_column(String(24), nullable=True)
    distance_m: Mapped[float | None] = mapped_column(Float, nullable=True)
    accuracy_m: Mapped[float | None] = mapped_column(Float, nullable=True)
    location_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    source: Mapped[str] = mapped_column(String(16), default="browser")  # browser | simulated | native | indoor


class Geofence(Base):
    __tablename__ = "geofences"
    __table_args__ = (UniqueConstraint("building_id", "zone_type", name="uq_geofence_zone"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    building_id: Mapped[int] = mapped_column(ForeignKey("buildings.id", ondelete="CASCADE"), index=True)
    zone_type: Mapped[str] = mapped_column(String(24))  # INSIDE_BUILDING | NEAR_BUILDING | AREA_500M | AREA_1KM
    radius: Mapped[float] = mapped_column(Float)  # metres
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    policy: Mapped[str] = mapped_column(String(16), default="WARNING")  # IMMEDIATE | WARNING | NONE


class EmergencyNotification(Base):
    __tablename__ = "emergency_notifications"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    building_id: Mapped[int] = mapped_column(ForeignKey("buildings.id", ondelete="CASCADE"), index=True)
    incident_id: Mapped[int | None] = mapped_column(ForeignKey("incidents.id", ondelete="SET NULL"),
                                                    nullable=True, index=True)
    created_by: Mapped[str] = mapped_column(String(64))  # username or "policy:auto"
    notification_mode: Mapped[str] = mapped_column(String(16))  # MANUAL | AUTOMATIC
    # ANOMALY_WARNING | SENSOR_ALARM | VERIFIED_EMERGENCY | EVACUATION_COMMAND | ALL_CLEAR
    level: Mapped[str] = mapped_column(String(24))
    message_type: Mapped[str] = mapped_column(String(32))  # template key
    target_zones: Mapped[dict] = mapped_column(JSON, default=dict)  # {"floors": [...], "groups": [...]}
    channels: Mapped[list] = mapped_column(JSON, default=list)
    language: Mapped[str] = mapped_column(String(8), default="auto")
    status: Mapped[str] = mapped_column(String(16), default="DISPATCHING")  # DISPATCHING|COMPLETED|PARTIAL|FAILED
    recipient_count: Mapped[int] = mapped_column(Integer, default=0)
    is_simulated: Mapped[bool] = mapped_column(Boolean, default=True)
    dedup_key: Mapped[str] = mapped_column(String(128), index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class NotificationDelivery(Base):
    __tablename__ = "notification_deliveries"
    __table_args__ = (Index("ix_delivery_recipient_channel", "recipient_id", "channel"),
                      Index("ix_delivery_provider_msg", "provider_message_id"))

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    emergency_notification_id: Mapped[int] = mapped_column(
        ForeignKey("emergency_notifications.id", ondelete="CASCADE"), index=True)
    recipient_id: Mapped[int | None] = mapped_column(ForeignKey("recipients.id", ondelete="SET NULL"), nullable=True)
    channel: Mapped[str] = mapped_column(String(16))  # sms | email | push | in_app
    language: Mapped[str] = mapped_column(String(2), default="ru")
    body: Mapped[str] = mapped_column(Text, default="")
    # QUEUED | SENT | DELIVERED | FAILED | SKIPPED
    delivery_status: Mapped[str] = mapped_column(String(16), default="QUEUED", index=True)
    provider: Mapped[str] = mapped_column(String(32), default="")
    provider_message_id: Mapped[str | None] = mapped_column(String(128), nullable=True)
    error: Mapped[str] = mapped_column(String(255), default="")
    is_simulated: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    delivered_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    # recipient acknowledgement (in-app "I am safe" / "I need help"); only for real app users
    ack_status: Mapped[str | None] = mapped_column(String(16), nullable=True)  # RECEIVED | SAFE | NEED_HELP
    acknowledged_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class AuditLog(Base):
    __tablename__ = "audit_logs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    username: Mapped[str] = mapped_column(String(64))
    action: Mapped[str] = mapped_column(String(64), index=True)
    target_type: Mapped[str] = mapped_column(String(32), default="")
    target_id: Mapped[str] = mapped_column(String(64), default="")
    details: Mapped[dict] = mapped_column(JSON, default=dict)
    ip: Mapped[str] = mapped_column(String(64), default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)
