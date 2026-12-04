"""SQLAlchemy ORM models for FireGuard 360."""
from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import (
    JSON,
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database.session import Base


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    username: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    email: Mapped[str] = mapped_column(String(255), unique=True)
    full_name: Mapped[str] = mapped_column(String(128), default="")
    password_hash: Mapped[str] = mapped_column(String(255))
    role: Mapped[str] = mapped_column(String(16), default="VIEWER")  # ADMIN | OPERATOR | VIEWER
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class Building(Base):
    __tablename__ = "buildings"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(128))
    address: Mapped[str] = mapped_column(String(255), default="")
    floors_count: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    # Geo position (for geofences); optional
    latitude: Mapped[float | None] = mapped_column(Float, nullable=True)
    longitude: Mapped[float | None] = mapped_column(Float, nullable=True)
    # DRAFT | PROCESSING | NEEDS_REVIEW | FAILED | PUBLISHED  (only PUBLISHED buildings are monitored)
    processing_status: Mapped[str] = mapped_column(String(16), default="PUBLISHED", server_default="PUBLISHED")
    # PENDING | APPROVED
    approval_status: Mapped[str] = mapped_column(String(16), default="APPROVED", server_default="APPROVED")
    approved_by: Mapped[str | None] = mapped_column(String(64), nullable=True)
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    is_demo: Mapped[bool] = mapped_column(Boolean, default=False, server_default="0")

    floors: Mapped[list["Floor"]] = relationship(
        back_populates="building", order_by="Floor.floor_number", cascade="all, delete-orphan"
    )


class Floor(Base):
    __tablename__ = "floors"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    building_id: Mapped[int] = mapped_column(ForeignKey("buildings.id", ondelete="CASCADE"), index=True)
    floor_number: Mapped[int] = mapped_column(Integer)
    name: Mapped[str] = mapped_column(String(64))
    # Plan geometry: coordinates are in metres ("plan units"), origin top-left, y pointing down.
    plan_width: Mapped[float] = mapped_column(Float, default=20, server_default="20")
    plan_height: Mapped[float] = mapped_column(Float, default=8, server_default="8")
    plan_image_path: Mapped[str | None] = mapped_column(String(512), nullable=True)
    # metres per source-drawing unit (pixel, PDF point, DXF unit) and where that scale came from
    scale: Mapped[float | None] = mapped_column(Float, nullable=True)
    scale_source: Mapped[str] = mapped_column(String(16), default="design", server_default="design")  # drawing|admin|assumed|design
    coordinate_system: Mapped[str] = mapped_column(String(64), default="metres; origin top-left; y down",
                                                   server_default="metres; origin top-left; y down")
    height_m: Mapped[float] = mapped_column(Float, default=3.5, server_default="3.5")

    building: Mapped[Building] = relationship(back_populates="floors")
    rooms: Mapped[list["Room"]] = relationship(
        back_populates="floor", order_by="Room.id", cascade="all, delete-orphan"
    )


class Room(Base):
    __tablename__ = "rooms"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    floor_id: Mapped[int] = mapped_column(ForeignKey("floors.id", ondelete="CASCADE"), index=True)
    code: Mapped[str] = mapped_column(String(24), unique=True)  # e.g. F1-R04, B2-F1-R03
    name: Mapped[str] = mapped_column(String(64))
    room_type: Mapped[str] = mapped_column(String(32))  # office | meeting | technical | ...
    # Floor-plan geometry (plan units) used by the digital building visualization
    layout_x: Mapped[float] = mapped_column(Float, default=0)
    layout_y: Mapped[float] = mapped_column(Float, default=0)
    layout_w: Mapped[float] = mapped_column(Float, default=1)
    layout_h: Mapped[float] = mapped_column(Float, default=1)
    # Polygon [[x, y], ...] in floor plan metres (None -> use the layout rectangle)
    polygon: Mapped[list | None] = mapped_column(JSON, nullable=True)
    area_m2: Mapped[float | None] = mapped_column(Float, nullable=True)
    recognition_confidence: Mapped[float | None] = mapped_column(Float, nullable=True)
    # AI_DETECTED | MANUALLY_CORRECTED | APPROVED
    verification_status: Mapped[str] = mapped_column(String(24), default="APPROVED", server_default="APPROVED")

    floor: Mapped[Floor] = relationship(back_populates="rooms")
    sensors: Mapped[list["Sensor"]] = relationship(back_populates="room", order_by="Sensor.id")


class Sensor(Base):
    __tablename__ = "sensors"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    room_id: Mapped[int] = mapped_column(ForeignKey("rooms.id", ondelete="CASCADE"), index=True)
    code: Mapped[str] = mapped_column(String(32), unique=True)  # e.g. TMP-F1-R04
    sensor_type: Mapped[str] = mapped_column(String(16))  # temperature | smoke
    status: Mapped[str] = mapped_column(String(16), default="online")  # online | offline | maintenance
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    last_value: Mapped[float | None] = mapped_column(Float, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    last_seen: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    room: Mapped[Room] = relationship(back_populates="sensors")


class SensorReading(Base):
    __tablename__ = "sensor_readings"
    __table_args__ = (Index("ix_readings_sensor_ts", "sensor_id", "timestamp"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    sensor_id: Mapped[int] = mapped_column(ForeignKey("sensors.id", ondelete="CASCADE"))
    value: Mapped[float] = mapped_column(Float)
    timestamp: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)
    is_simulated: Mapped[bool] = mapped_column(Boolean, default=True)


class AIAnalysis(Base):
    __tablename__ = "ai_analyses"
    __table_args__ = (Index("ix_analysis_room_ts", "room_id", "timestamp"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    room_id: Mapped[int] = mapped_column(ForeignKey("rooms.id", ondelete="CASCADE"))
    predicted_class: Mapped[str] = mapped_column(String(16))
    probabilities: Mapped[dict] = mapped_column(JSON, default=dict)
    confidence: Mapped[float] = mapped_column(Float, default=0)
    anomaly_score: Mapped[float] = mapped_column(Float, default=0)
    is_anomaly: Mapped[bool] = mapped_column(Boolean, default=False)
    risk_score: Mapped[float] = mapped_column(Float, default=0)
    rule_status: Mapped[str] = mapped_column(String(16), default="NORMAL")
    final_status: Mapped[str] = mapped_column(String(16), default="NORMAL", index=True)
    features: Mapped[dict] = mapped_column(JSON, default=dict)
    factors: Mapped[list] = mapped_column(JSON, default=list)
    explanation: Mapped[str] = mapped_column(Text, default="")
    timestamp: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)


class Incident(Base):
    __tablename__ = "incidents"
    __table_args__ = (Index("ix_incident_status_ts", "status", "timestamp"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    room_id: Mapped[int] = mapped_column(ForeignKey("rooms.id", ondelete="CASCADE"), index=True)
    severity: Mapped[str] = mapped_column(String(16), index=True)  # INFO | WARNING | CRITICAL
    event_type: Mapped[str] = mapped_column(String(32), index=True)
    title: Mapped[str] = mapped_column(String(160), default="")
    description: Mapped[str] = mapped_column(Text, default="")
    status: Mapped[str] = mapped_column(String(16), default="ACTIVE")  # ACTIVE | ACKNOWLEDGED | RESOLVED
    temperature: Mapped[float | None] = mapped_column(Float, nullable=True)
    smoke: Mapped[float | None] = mapped_column(Float, nullable=True)
    ai_prediction: Mapped[str | None] = mapped_column(String(16), nullable=True)
    ai_confidence: Mapped[float | None] = mapped_column(Float, nullable=True)
    anomaly_score: Mapped[float | None] = mapped_column(Float, nullable=True)
    risk_score: Mapped[float | None] = mapped_column(Float, nullable=True)
    rule_result: Mapped[str | None] = mapped_column(String(16), nullable=True)
    rule_reasons: Mapped[list] = mapped_column(JSON, default=list)
    explanation: Mapped[str] = mapped_column(Text, default="")
    recommended_action: Mapped[str] = mapped_column(Text, default="")
    is_simulated: Mapped[bool] = mapped_column(Boolean, default=True)
    timestamp: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)
    acknowledged_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    acknowledged_by: Mapped[str | None] = mapped_column(String(64), nullable=True)
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    resolved_by: Mapped[str | None] = mapped_column(String(64), nullable=True)
    resolution_note: Mapped[str] = mapped_column(Text, default="")
    # Verified emergency = confirmed by the independent rule engine or by an authorized operator.
    # ML output alone never sets this.
    verified: Mapped[bool] = mapped_column(Boolean, default=False, server_default="0")
    verified_by: Mapped[str | None] = mapped_column(String(64), nullable=True)
    verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    room: Mapped[Room] = relationship()


class Notification(Base):
    __tablename__ = "notifications"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    # NULL user_id = broadcast notification visible to every user
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=True, index=True)
    incident_id: Mapped[int | None] = mapped_column(
        ForeignKey("incidents.id", ondelete="SET NULL"), nullable=True, index=True
    )
    category: Mapped[str] = mapped_column(String(24), default="system")  # system|warning|critical|sensor|ai
    title: Mapped[str] = mapped_column(String(160))
    message: Mapped[str] = mapped_column(Text, default="")
    severity: Mapped[str] = mapped_column(String(16), default="INFO")
    is_read: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)


class EventLog(Base):
    """Fine-grained activity feed (sensor events, AI updates, acknowledgements...)."""

    __tablename__ = "event_logs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    room_id: Mapped[int | None] = mapped_column(ForeignKey("rooms.id", ondelete="SET NULL"), nullable=True, index=True)
    incident_id: Mapped[int | None] = mapped_column(
        ForeignKey("incidents.id", ondelete="SET NULL"), nullable=True, index=True
    )
    event_type: Mapped[str] = mapped_column(String(32), index=True)
    severity: Mapped[str] = mapped_column(String(16), default="INFO")
    message: Mapped[str] = mapped_column(Text)
    is_simulated: Mapped[bool] = mapped_column(Boolean, default=True)
    timestamp: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)


class SystemSetting(Base):
    __tablename__ = "system_settings"

    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    value: Mapped[dict] = mapped_column(JSON)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
