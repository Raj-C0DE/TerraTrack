from datetime import datetime
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator


def _validate_coordinate(value: float, *, latitude: bool) -> float:
    limit = 90 if latitude else 180
    if not -limit <= value <= limit:
        raise ValueError("coordinate is outside the valid range")
    return value


class DeviceRegisterRequest(BaseModel):
    device_id: str = Field(min_length=3, max_length=80, pattern=r"^[A-Za-z0-9._-]+$")
    firmware_version: str | None = Field(default=None, max_length=40)
    is_simulated: bool = False


class DeviceRegisterResponse(BaseModel):
    device_id: str
    api_key: str
    message: str


class DeviceHeartbeatRequest(BaseModel):
    device_id: str = Field(min_length=3, max_length=80)
    network_registered: bool
    gps_fix: bool
    signal_strength: int | None = Field(default=None, ge=0, le=99)
    last_successful_upload: datetime | None = None
    firmware_version: str | None = Field(default=None, max_length=40)
    uptime_seconds: int | None = Field(default=None, ge=0)
    latitude: float | None = None
    longitude: float | None = None

    @field_validator("latitude")
    @classmethod
    def latitude_range(cls, value: float | None) -> float | None:
        return None if value is None else _validate_coordinate(value, latitude=True)

    @field_validator("longitude")
    @classmethod
    def longitude_range(cls, value: float | None) -> float | None:
        return None if value is None else _validate_coordinate(value, latitude=False)


class EventIngestRequest(BaseModel):
    event_id: str = Field(min_length=3, max_length=100, pattern=r"^[A-Za-z0-9._:-]+$")
    device_id: str = Field(min_length=3, max_length=80)
    latitude: float
    longitude: float
    acceleration_x: float = Field(ge=-100, le=100)
    acceleration_y: float = Field(ge=-100, le=100)
    acceleration_z: float = Field(ge=-100, le=100)
    gyroscope_x: float | None = Field(default=None, ge=-10000, le=10000)
    gyroscope_y: float | None = Field(default=None, ge=-10000, le=10000)
    gyroscope_z: float | None = Field(default=None, ge=-10000, le=10000)
    vibration_magnitude: float = Field(ge=0, le=1000)
    event_type: str = Field(default="possible_pothole", max_length=40)
    gps_accuracy: float | None = Field(default=None, ge=0, le=10000)
    timestamp: datetime
    firmware_version: str | None = Field(default=None, max_length=40)

    @field_validator("latitude")
    @classmethod
    def latitude_range(cls, value: float) -> float:
        return _validate_coordinate(value, latitude=True)

    @field_validator("longitude")
    @classmethod
    def longitude_range(cls, value: float) -> float:
        return _validate_coordinate(value, latitude=False)

    @field_validator("timestamp")
    @classmethod
    def timestamp_has_timezone(cls, value: datetime) -> datetime:
        if value.tzinfo is None:
            raise ValueError("timestamp must include a UTC offset")
        return value


class BulkEventRequest(BaseModel):
    events: list[EventIngestRequest] = Field(min_length=1, max_length=100)


class IngestResponse(BaseModel):
    accepted: bool
    duplicate: bool = False
    event_id: str
    classification: str | None = None
    cluster_id: UUID | None = None
    message: str


class BulkIngestResponse(BaseModel):
    accepted: int
    duplicates: int
    rejected: int
    results: list[IngestResponse]


class AdminLoginRequest(BaseModel):
    email: str
    password: str


class AdminLoginResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    expires_in: int


class DeviceResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    device_id: str
    status: str
    registered_at: datetime
    last_communication: datetime | None
    last_successful_upload: datetime | None
    firmware_version: str | None
    network_registered: bool
    gps_fix: bool
    signal_strength: int | None
    total_detections: int = 0
    is_simulated: bool


class EventResponse(BaseModel):
    event_id: str
    device_id: str
    latitude: float
    longitude: float
    vibration_magnitude: float
    classification: str
    severity: str
    confidence: float
    timestamp: datetime
    received_at: datetime
    is_simulated: bool


class HotspotResponse(BaseModel):
    cluster_id: UUID
    latitude: float
    longitude: float
    detection_count: int
    unique_device_count: int
    average_vibration: float
    maximum_vibration: float
    severity: str
    confidence: float
    first_detected: datetime
    last_detected: datetime


class AnalyticsOverview(BaseModel):
    total_detections: int
    total_clusters: int
    active_devices: int
    critical_hotspots: int
    today_events: int
    system_status: Literal["healthy", "degraded", "unavailable"]
    daily_series: list[dict[str, Any]]
    severity_distribution: list[dict[str, Any]]


class ReportSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    period_type: str
    period_start: datetime
    period_end: datetime
    total_events: int
    total_valid_events: int
    total_clusters: int
    generated_at: datetime
    metrics: dict[str, Any]


class SettingsResponse(BaseModel):
    event_threshold_mps2: float
    max_gps_accuracy_meters: float
    cluster_radius_meters: float
    min_unique_device_confirmations: int
    event_cooldown_seconds: int
    report_time: str
    report_timezone: str
    data_retention_days: int
    simulation_mode_enabled: bool


class SettingsUpdateRequest(BaseModel):
    event_threshold_mps2: float | None = Field(default=None, ge=0)
    max_gps_accuracy_meters: float | None = Field(default=None, gt=0)
    cluster_radius_meters: float | None = Field(default=None, gt=0)
    min_unique_device_confirmations: int | None = Field(default=None, ge=1)
    event_cooldown_seconds: int | None = Field(default=None, ge=0)
    report_time: str | None = Field(default=None, pattern=r"^([01]\d|2[0-3]):[0-5]\d$")
    data_retention_days: int | None = Field(default=None, ge=1)
    simulation_mode_enabled: bool | None = None
