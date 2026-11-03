from datetime import datetime
from typing import Any
from uuid import UUID, uuid4

from geoalchemy2 import Geography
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
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import UUID as PGUUID
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


class Base(DeclarativeBase):
    pass


class Device(Base):
    __tablename__ = "devices"

    id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), primary_key=True, default=uuid4)
    device_id: Mapped[str] = mapped_column(String(80), unique=True, index=True)
    api_key_hash: Mapped[str] = mapped_column(String(128))
    api_key_prefix: Mapped[str] = mapped_column(String(16))
    is_simulated: Mapped[bool] = mapped_column(Boolean, default=False)
    status: Mapped[str] = mapped_column(String(20), default="offline", index=True)
    registered_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    last_communication: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_successful_upload: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    firmware_version: Mapped[str | None] = mapped_column(String(40), nullable=True)
    network_registered: Mapped[bool] = mapped_column(Boolean, default=False)
    gps_fix: Mapped[bool] = mapped_column(Boolean, default=False)
    signal_strength: Mapped[int | None] = mapped_column(Integer, nullable=True)
    last_latitude: Mapped[float | None] = mapped_column(Float, nullable=True)
    last_longitude: Mapped[float | None] = mapped_column(Float, nullable=True)
    uptime_seconds: Mapped[int | None] = mapped_column(Integer, nullable=True)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )

    events: Mapped[list["SensorEvent"]] = relationship(back_populates="device")
    health_logs: Mapped[list["DeviceHealthLog"]] = relationship(back_populates="device")


class SensorEvent(Base):
    __tablename__ = "sensor_events"

    id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), primary_key=True, default=uuid4)
    event_id: Mapped[str] = mapped_column(String(100), unique=True, index=True)
    device_id: Mapped[str] = mapped_column(ForeignKey("devices.device_id", ondelete="RESTRICT"), index=True)
    location: Mapped[Any] = mapped_column(Geography(geometry_type="POINT", srid=4326), nullable=False)
    latitude: Mapped[float] = mapped_column(Float, nullable=False)
    longitude: Mapped[float] = mapped_column(Float, nullable=False)
    acceleration_x: Mapped[float] = mapped_column(Float, nullable=False)
    acceleration_y: Mapped[float] = mapped_column(Float, nullable=False)
    acceleration_z: Mapped[float] = mapped_column(Float, nullable=False)
    gyroscope_x: Mapped[float | None] = mapped_column(Float, nullable=True)
    gyroscope_y: Mapped[float | None] = mapped_column(Float, nullable=True)
    gyroscope_z: Mapped[float | None] = mapped_column(Float, nullable=True)
    vibration_magnitude: Mapped[float] = mapped_column(Float, nullable=False)
    event_type: Mapped[str] = mapped_column(String(40), default="possible_pothole")
    gps_accuracy: Mapped[float | None] = mapped_column(Float, nullable=True)
    observed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    received_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), index=True)
    firmware_version: Mapped[str | None] = mapped_column(String(40), nullable=True)
    processing_status: Mapped[str] = mapped_column(String(20), default="pending", index=True)
    is_simulated: Mapped[bool] = mapped_column(Boolean, default=False, index=True)

    device: Mapped[Device] = relationship(back_populates="events")
    processed: Mapped["ProcessedEvent | None"] = relationship(back_populates="raw_event", uselist=False)


class ProcessedEvent(Base):
    __tablename__ = "processed_events"

    id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), primary_key=True, default=uuid4)
    event_id: Mapped[str] = mapped_column(ForeignKey("sensor_events.event_id", ondelete="CASCADE"), unique=True)
    classification: Mapped[str] = mapped_column(String(40), index=True)
    confidence: Mapped[float] = mapped_column(Float)
    severity: Mapped[str] = mapped_column(String(20), index=True)
    reason: Mapped[str] = mapped_column(Text)
    processing_timestamp: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    cluster_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("pothole_clusters.id", ondelete="SET NULL"), nullable=True, index=True
    )

    raw_event: Mapped[SensorEvent] = relationship(back_populates="processed")
    cluster: Mapped["PotholeCluster | None"] = relationship(back_populates="processed_events")


class PotholeCluster(Base):
    __tablename__ = "pothole_clusters"

    id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), primary_key=True, default=uuid4)
    location: Mapped[Any] = mapped_column(Geography(geometry_type="POINT", srid=4326), nullable=False)
    latitude: Mapped[float] = mapped_column(Float, nullable=False)
    longitude: Mapped[float] = mapped_column(Float, nullable=False)
    is_simulated: Mapped[bool] = mapped_column(Boolean, default=False, index=True)
    detection_count: Mapped[int] = mapped_column(Integer, default=0)
    unique_device_count: Mapped[int] = mapped_column(Integer, default=0)
    average_vibration: Mapped[float] = mapped_column(Float, default=0)
    maximum_vibration: Mapped[float] = mapped_column(Float, default=0)
    severity: Mapped[str] = mapped_column(String(20), default="low", index=True)
    confidence: Mapped[float] = mapped_column(Float, default=0)
    first_detected: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    last_detected: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    processed_events: Mapped[list[ProcessedEvent]] = relationship(back_populates="cluster")


class AdminUser(Base):
    __tablename__ = "admin_users"

    id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), primary_key=True, default=uuid4)
    email: Mapped[str] = mapped_column(String(255), unique=True, index=True)
    password_hash: Mapped[str] = mapped_column(String(255))
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    last_login: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class DeviceHealthLog(Base):
    __tablename__ = "device_health_logs"

    id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), primary_key=True, default=uuid4)
    device_id: Mapped[str] = mapped_column(ForeignKey("devices.device_id", ondelete="CASCADE"), index=True)
    network_registered: Mapped[bool] = mapped_column(Boolean)
    gps_fix: Mapped[bool] = mapped_column(Boolean)
    signal_strength: Mapped[int | None] = mapped_column(Integer, nullable=True)
    last_successful_upload: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    uptime_seconds: Mapped[int | None] = mapped_column(Integer, nullable=True)
    recorded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), index=True)

    device: Mapped[Device] = relationship(back_populates="health_logs")


class Report(Base):
    __tablename__ = "reports"
    __table_args__ = (UniqueConstraint("period_type", "period_start", name="uq_reports_period"),)

    id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), primary_key=True, default=uuid4)
    period_type: Mapped[str] = mapped_column(String(20), index=True)
    period_start: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    period_end: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    total_events: Mapped[int] = mapped_column(Integer, default=0)
    total_valid_events: Mapped[int] = mapped_column(Integer, default=0)
    total_clusters: Mapped[int] = mapped_column(Integer, default=0)
    metrics: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    pdf_key: Mapped[str | None] = mapped_column(String(500), nullable=True)
    csv_key: Mapped[str | None] = mapped_column(String(500), nullable=True)
    generated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class SystemSetting(Base):
    __tablename__ = "system_settings"

    key: Mapped[str] = mapped_column(String(100), primary_key=True)
    value: Mapped[str] = mapped_column(Text)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class SystemLog(Base):
    __tablename__ = "system_logs"

    id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), primary_key=True, default=uuid4)
    level: Mapped[str] = mapped_column(String(20), index=True)
    message: Mapped[str] = mapped_column(Text)
    context: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), index=True)


Index("ix_sensor_events_location_gist", SensorEvent.location, postgresql_using="gist")
Index("ix_pothole_clusters_location_gist", PotholeCluster.location, postgresql_using="gist")
Index("ix_sensor_events_device_observed", SensorEvent.device_id, SensorEvent.observed_at)
Index("ix_processed_events_cluster", ProcessedEvent.cluster_id)
