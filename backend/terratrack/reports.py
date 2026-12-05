import csv
import io
import logging
from datetime import UTC, date, datetime, time, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from .config import Settings
from .models import Device, PotholeCluster, ProcessedEvent, Report, SensorEvent
from .storage import ReportStorage

logger = logging.getLogger(__name__)


def local_zone(settings: Settings) -> ZoneInfo:
    return ZoneInfo(settings.report_timezone)


def as_utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value.astimezone(UTC)


def period_bounds(period_type: str, anchor: date, settings: Settings) -> tuple[datetime, datetime]:
    zone = local_zone(settings)
    if period_type == "daily":
        start_date = anchor
        end_date = anchor + timedelta(days=1)
    elif period_type == "weekly":
        start_date = anchor - timedelta(days=anchor.weekday())
        end_date = start_date + timedelta(days=7)
    elif period_type == "monthly":
        start_date = anchor.replace(day=1)
        if start_date.month == 12:
            end_date = start_date.replace(year=start_date.year + 1, month=1)
        else:
            end_date = start_date.replace(month=start_date.month + 1)
    else:
        raise ValueError("period_type must be daily, weekly, or monthly")
    return (
        datetime.combine(start_date, time.min, tzinfo=zone).astimezone(UTC),
        datetime.combine(end_date, time.min, tzinfo=zone).astimezone(UTC),
    )


async def _count_events(db: AsyncSession, start: datetime, end: datetime) -> int:
    return int(
        await db.scalar(
            select(func.count(SensorEvent.id)).where(
                SensorEvent.observed_at >= start,
                SensorEvent.observed_at < end,
                SensorEvent.is_simulated.is_(False),
            )
        )
        or 0
    )


async def _top_clusters(db: AsyncSession, start: datetime, end: datetime, limit: int = 10) -> list[dict[str, Any]]:
    query = (
        select(PotholeCluster)
        .where(
            PotholeCluster.last_detected >= start,
            PotholeCluster.last_detected < end,
            PotholeCluster.is_simulated.is_(False),
        )
        .order_by(PotholeCluster.severity.desc(), PotholeCluster.detection_count.desc())
        .limit(limit)
    )
    clusters = (await db.scalars(query)).all()
    return [
        {
            "rank": index,
            "cluster_id": str(cluster.id),
            "latitude": round(cluster.latitude, 7),
            "longitude": round(cluster.longitude, 7),
            "detections": cluster.detection_count,
            "unique_devices": cluster.unique_device_count,
            "average_vibration": round(cluster.average_vibration, 3),
            "maximum_vibration": round(cluster.maximum_vibration, 3),
            "severity": cluster.severity,
            "confidence": cluster.confidence,
            "first_detected": cluster.first_detected.isoformat(),
            "last_detected": cluster.last_detected.isoformat(),
        }
        for index, cluster in enumerate(clusters, start=1)
    ]


async def _active_devices(db: AsyncSession, end: datetime) -> int:
    return int(
        await db.scalar(
            select(func.count(Device.id)).where(
                Device.last_communication.is_not(None),
                Device.last_communication < end,
                Device.last_communication >= end - timedelta(minutes=5),
                Device.is_simulated.is_(False),
            )
        )
        or 0
    )


async def build_report(
    db: AsyncSession,
    period_type: str,
    period_start: datetime,
    period_end: datetime,
    settings: Settings,
    storage: ReportStorage | None,
) -> Report:
    existing = await db.scalar(
        select(Report).where(Report.period_type == period_type, Report.period_start == period_start)
    )
    if existing:
        return existing

    total_events = await _count_events(db, period_start, period_end)
    total_valid_events = int(
        await db.scalar(
            select(func.count(ProcessedEvent.id))
            .join(SensorEvent, SensorEvent.event_id == ProcessedEvent.event_id)
            .where(
                ProcessedEvent.processing_timestamp >= period_start,
                ProcessedEvent.processing_timestamp < period_end,
                ProcessedEvent.classification.in_(["possible_pothole", "ordinary_vibration"]),
                SensorEvent.is_simulated.is_(False),
            )
        )
        or 0
    )
    total_clusters = int(
        await db.scalar(
            select(func.count(PotholeCluster.id)).where(
                PotholeCluster.last_detected >= period_start,
                PotholeCluster.last_detected < period_end,
                PotholeCluster.is_simulated.is_(False),
            )
        )
        or 0
    )
    top_hotspots = await _top_clusters(db, period_start, period_end)
    critical = [hotspot for hotspot in top_hotspots if hotspot["severity"] == "critical"]
    repeated = [hotspot for hotspot in top_hotspots if hotspot["detections"] > 1]
    previous_start = period_start - (period_end - period_start)
    previous_events = await _count_events(db, previous_start, period_start)
    comparison = {
        "previous_period_events": previous_events,
        "event_change": total_events - previous_events,
        "event_change_percent": round((total_events - previous_events) / previous_events * 100, 2)
        if previous_events
        else None,
    }
    metrics = {
        "timezone": settings.report_timezone,
        "top_hotspots": top_hotspots,
        "critical_locations": critical,
        "repeated_locations": repeated,
        "active_devices": await _active_devices(db, period_end),
        "comparison": comparison,
        "note": "Locations are sensor-estimated hotspots; field verification is required.",
    }
    report = Report(
        period_type=period_type,
        period_start=period_start,
        period_end=period_end,
        total_events=total_events,
        total_valid_events=total_valid_events,
        total_clusters=total_clusters,
        metrics=metrics,
        generated_at=datetime.now(UTC),
    )
    db.add(report)
    await db.flush()

    # Files are a cache only: if storage is missing or fails, the report row is still
    # kept and the PDF/CSV are rendered on demand from report.metrics at download time.
    if storage is not None:
        try:
            prefix = f"reports/{period_type}/{period_start.date().isoformat()}-{report.id}"
            report.pdf_key = storage.save(f"{prefix}.pdf", render_pdf(report), "application/pdf")
            report.csv_key = storage.save(f"{prefix}.csv", render_csv(report), "text/csv")
        except Exception:
            logger.exception("could not store report files; they will be rendered on demand")
            report.pdf_key = None
            report.csv_key = None
    return report


def render_csv(report: Report) -> bytes:
    stream = io.StringIO(newline="")
    writer = csv.writer(stream)
    writer.writerow(["TerraTrack report", report.period_type])
    writer.writerow(["Period start", report.period_start.isoformat()])
    writer.writerow(["Period end", report.period_end.isoformat()])
    writer.writerow([])
    writer.writerow(
        [
            "rank",
            "cluster_id",
            "latitude",
            "longitude",
            "detections",
            "unique_devices",
            "average_vibration_mps2",
            "maximum_vibration_mps2",
            "severity",
            "confidence",
        ]
    )
    for hotspot in report.metrics.get("top_hotspots", []):
        writer.writerow(
            [
                hotspot.get("rank"),
                hotspot.get("cluster_id"),
                hotspot.get("latitude"),
                hotspot.get("longitude"),
                hotspot.get("detections"),
                hotspot.get("unique_devices"),
                hotspot.get("average_vibration"),
                hotspot.get("maximum_vibration"),
                hotspot.get("severity"),
                hotspot.get("confidence"),
            ]
        )
    return stream.getvalue().encode("utf-8")


def render_pdf(report: Report) -> bytes:
    stream = io.BytesIO()
    document = SimpleDocTemplate(
        stream,
        pagesize=A4,
        rightMargin=15 * mm,
        leftMargin=15 * mm,
        topMargin=15 * mm,
        bottomMargin=15 * mm,
    )
    styles = getSampleStyleSheet()
    story: list[Any] = [
        Paragraph("TERRATRACK ROAD REPORT", styles["Title"]),
        Paragraph(
            f"{report.period_type.title()} · {report.period_start.isoformat()} to {report.period_end.isoformat()}",
            styles["Normal"],
        ),
        Spacer(1, 8),
    ]
    summary = [
        ["Total events", str(report.total_events)],
        ["Valid processed events", str(report.total_valid_events)],
        ["Pothole clusters", str(report.total_clusters)],
        ["Active devices", str(report.metrics.get("active_devices", 0))],
        ["Previous-period change", str(report.metrics.get("comparison", {}).get("event_change_percent", "n/a"))],
    ]
    summary_table = Table(summary, colWidths=[75 * mm, 80 * mm])
    summary_table.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#eef4f6")),
        ("GRID", (0, 0), (-1, -1), 0.3, colors.HexColor("#c3d5d9")),
        ("FONTNAME", (0, 0), (0, -1), "Helvetica-Bold"),
        ("PADDING", (0, 0), (-1, -1), 6),
    ]))
    story.append(summary_table)
    story.append(Spacer(1, 12))
    story.append(Paragraph("Top estimated hotspots", styles["Heading2"]))
    rows = [["Rank", "Coordinates", "Detections", "Devices", "Severity", "Confidence"]]
    for hotspot in report.metrics.get("top_hotspots", []):
        rows.append([
            str(hotspot.get("rank", "")),
            f"{hotspot.get('latitude')}, {hotspot.get('longitude')}",
            str(hotspot.get("detections", 0)),
            str(hotspot.get("unique_devices", 0)),
            str(hotspot.get("severity", "")),
            str(hotspot.get("confidence", 0)),
        ])
    table = Table(rows, repeatRows=1, colWidths=[14 * mm, 48 * mm, 24 * mm, 20 * mm, 24 * mm, 24 * mm])
    table.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#12343b")),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("GRID", (0, 0), (-1, -1), 0.3, colors.HexColor("#c3d5d9")),
        ("FONTSIZE", (0, 0), (-1, -1), 8),
        ("PADDING", (0, 0), (-1, -1), 5),
    ]))
    story.append(table)
    story.append(Spacer(1, 12))
    story.append(Paragraph(str(report.metrics.get("note", "")), styles["Italic"]))
    document.build(story)
    return stream.getvalue()
