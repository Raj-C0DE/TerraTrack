from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from math import sqrt
from typing import Any

from geoalchemy2.elements import WKTElement
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from .config import Settings
from .models import PotholeCluster, ProcessedEvent, SensorEvent, SystemSetting

G_STANDARD = 9.80665


@dataclass(frozen=True)
class DetectionConfig:
    threshold_mps2: float
    max_gps_accuracy_m: float
    cluster_radius_m: float
    min_unique_devices: int
    cooldown_seconds: int


@dataclass(frozen=True)
class ProcessingResult:
    processed: ProcessedEvent
    cluster: PotholeCluster | None


async def load_detection_config(db: AsyncSession, settings: Settings) -> DetectionConfig:
    values = {
        row.key: row.value
        for row in (await db.scalars(select(SystemSetting))).all()
    }

    def number(key: str, fallback: float) -> float:
        try:
            return float(values.get(key, fallback))
        except (TypeError, ValueError):
            return fallback

    def integer(key: str, fallback: int) -> int:
        try:
            return int(values.get(key, fallback))
        except (TypeError, ValueError):
            return fallback

    return DetectionConfig(
        threshold_mps2=max(0, number("event_threshold_mps2", settings.event_threshold_mps2)),
        max_gps_accuracy_m=max(1, number("max_gps_accuracy_meters", settings.max_gps_accuracy_meters)),
        cluster_radius_m=max(1, number("cluster_radius_meters", settings.cluster_radius_meters)),
        min_unique_devices=max(1, integer("min_unique_device_confirmations", settings.min_unique_device_confirmations)),
        cooldown_seconds=max(0, integer("event_cooldown_seconds", settings.event_cooldown_seconds)),
    )


def point_for(latitude: float, longitude: float) -> WKTElement:
    # WKT is longitude first for PostGIS POINT values.
    return WKTElement(f"POINT({longitude} {latitude})", srid=4326)


def acceleration_magnitude(event: SensorEvent) -> float:
    return sqrt(
        event.acceleration_x**2 + event.acceleration_y**2 + event.acceleration_z**2
    )


def event_signal(event: SensorEvent) -> float:
    # Devices send dynamic vibration magnitude. The accelerometer vector is a
    # second guard so a malformed device payload cannot suppress a real spike.
    dynamic_acceleration = abs(acceleration_magnitude(event) - G_STANDARD)
    return max(float(event.vibration_magnitude), dynamic_acceleration)


def severity_for(signal: float, detections: int, unique_devices: int, minimum_unique: int) -> str:
    confirmation = unique_devices >= minimum_unique
    if signal >= 12 or (signal >= 9 and unique_devices >= 3):
        return "critical"
    if signal >= 8 or (signal >= 6 and confirmation):
        return "high"
    if signal >= 4 or confirmation or detections >= 3:
        return "medium"
    return "low"


def confidence_for(
    signal: float,
    gps_accuracy: float | None,
    detections: int,
    unique_devices: int,
    minimum_unique: int,
) -> float:
    signal_component = min(0.42, max(0.0, signal / 20))
    gps_component = 0.18 if gps_accuracy is None else max(0.0, min(0.18, 0.18 * (1 - gps_accuracy / 100)))
    repetition_component = min(0.22, max(0, detections - 1) * 0.04)
    device_component = min(0.18, unique_devices * 0.06)
    confirmation_bonus = 0.05 if unique_devices >= minimum_unique else 0
    return round(min(0.99, 0.2 + signal_component + gps_component + repetition_component + device_component + confirmation_bonus), 4)


async def _has_recent_anomaly(
    db: AsyncSession,
    event: SensorEvent,
    config: DetectionConfig,
) -> bool:
    if config.cooldown_seconds <= 0:
        return False
    window = timedelta(seconds=config.cooldown_seconds)
    query = (
        select(SensorEvent.id)
        .join(ProcessedEvent, ProcessedEvent.event_id == SensorEvent.event_id)
        .where(
            SensorEvent.device_id == event.device_id,
            SensorEvent.id != event.id,
            SensorEvent.observed_at >= event.observed_at - window,
            SensorEvent.observed_at <= event.observed_at + window,
            ProcessedEvent.classification == "possible_pothole",
            func.ST_DWithin(SensorEvent.location, event.location, config.cluster_radius_m),
        )
        .limit(1)
    )
    return (await db.scalar(query)) is not None


async def _find_cluster(
    db: AsyncSession,
    event: SensorEvent,
    config: DetectionConfig,
) -> PotholeCluster | None:
    query = (
        select(PotholeCluster)
        .where(
            PotholeCluster.is_simulated == event.is_simulated,
            func.ST_DWithin(PotholeCluster.location, event.location, config.cluster_radius_m),
        )
        .order_by(func.ST_Distance(PotholeCluster.location, event.location))
        .limit(1)
        .with_for_update()
    )
    return await db.scalar(query)


async def _refresh_cluster(
    db: AsyncSession,
    cluster: PotholeCluster,
    config: DetectionConfig,
) -> None:
    aggregate = await db.execute(
        select(
            func.count(SensorEvent.id),
            func.count(func.distinct(SensorEvent.device_id)),
            func.avg(SensorEvent.vibration_magnitude),
            func.max(SensorEvent.vibration_magnitude),
            func.avg(SensorEvent.latitude),
            func.avg(SensorEvent.longitude),
            func.min(SensorEvent.observed_at),
            func.max(SensorEvent.observed_at),
            func.avg(SensorEvent.gps_accuracy),
        )
        .join(ProcessedEvent, ProcessedEvent.event_id == SensorEvent.event_id)
        .where(ProcessedEvent.cluster_id == cluster.id)
    )
    row = aggregate.one()
    (
        detection_count,
        unique_devices,
        average_vibration,
        maximum_vibration,
        latitude,
        longitude,
        first_detected,
        last_detected,
        average_accuracy,
    ) = row
    cluster.detection_count = int(detection_count or 0)
    cluster.unique_device_count = int(unique_devices or 0)
    cluster.average_vibration = float(average_vibration or 0)
    cluster.maximum_vibration = float(maximum_vibration or 0)
    cluster.latitude = float(latitude)
    cluster.longitude = float(longitude)
    cluster.location = point_for(cluster.latitude, cluster.longitude)
    cluster.first_detected = first_detected
    cluster.last_detected = last_detected
    cluster.severity = severity_for(
        cluster.maximum_vibration,
        cluster.detection_count,
        cluster.unique_device_count,
        config.min_unique_devices,
    )
    cluster.confidence = confidence_for(
        cluster.maximum_vibration,
        float(average_accuracy) if average_accuracy is not None else None,
        cluster.detection_count,
        cluster.unique_device_count,
        config.min_unique_devices,
    )


async def process_event(
    db: AsyncSession,
    event: SensorEvent,
    settings: Settings,
) -> ProcessingResult:
    config = await load_detection_config(db, settings)
    signal = event_signal(event)
    gps_rejected = event.gps_accuracy is not None and event.gps_accuracy > config.max_gps_accuracy_m
    repeated = await _has_recent_anomaly(db, event, config) if not gps_rejected else False

    if gps_rejected:
        classification = "rejected_gps_accuracy"
        reason = f"GPS accuracy exceeds {config.max_gps_accuracy_m:.1f} m"
        severity = "low"
        confidence = 0.02
        event.processing_status = "rejected"
    elif repeated:
        classification = "duplicate_vibration"
        reason = f"Same-device detection inside {config.cooldown_seconds}s cooldown"
        severity = "low"
        confidence = 0.05
        event.processing_status = "filtered"
    elif signal < config.threshold_mps2:
        classification = "ordinary_vibration"
        reason = f"Signal {signal:.2f} m/s² is below {config.threshold_mps2:.2f} m/s² threshold"
        severity = "low"
        confidence = round(min(0.39, signal / max(config.threshold_mps2, 0.01) * 0.3), 4)
        event.processing_status = "processed"
    else:
        classification = "possible_pothole"
        reason = "Signal crossed threshold and passed GPS/cooldown filters"
        severity = severity_for(signal, 1, 1, config.min_unique_devices)
        confidence = confidence_for(signal, event.gps_accuracy, 1, 1, config.min_unique_devices)
        event.processing_status = "processed"

    processed = ProcessedEvent(
        event_id=event.event_id,
        classification=classification,
        confidence=confidence,
        severity=severity,
        reason=reason,
        processing_timestamp=datetime.now(UTC),
    )
    db.add(processed)
    await db.flush()

    cluster: PotholeCluster | None = None
    if classification == "possible_pothole":
        cluster = await _find_cluster(db, event, config)
        if cluster is None:
            cluster = PotholeCluster(
                location=event.location,
                latitude=event.latitude,
                longitude=event.longitude,
                is_simulated=event.is_simulated,
                first_detected=event.observed_at,
                last_detected=event.observed_at,
            )
            db.add(cluster)
            await db.flush()
        processed.cluster_id = cluster.id
        await db.flush()
        await _refresh_cluster(db, cluster, config)
        processed.severity = cluster.severity
        processed.confidence = cluster.confidence

    return ProcessingResult(processed=processed, cluster=cluster)


def event_broadcast_payload(event: SensorEvent, processed: ProcessedEvent) -> dict[str, Any]:
    return {
        "type": "event",
        "event_id": event.event_id,
        "device_id": event.device_id,
        "latitude": event.latitude,
        "longitude": event.longitude,
        "vibration_magnitude": event.vibration_magnitude,
        "classification": processed.classification,
        "severity": processed.severity,
        "confidence": processed.confidence,
        "timestamp": event.observed_at.isoformat(),
        "received_at": event.received_at.isoformat() if event.received_at else None,
        "is_simulated": event.is_simulated,
    }
