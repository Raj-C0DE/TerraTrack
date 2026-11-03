from datetime import UTC, datetime
from types import SimpleNamespace

from terratrack.processing import confidence_for, point_for, severity_for
from terratrack.reports import render_csv, render_pdf
from terratrack.schemas import EventIngestRequest


def test_event_schema_rejects_invalid_coordinates() -> None:
    try:
        EventIngestRequest(
            event_id="event-1",
            device_id="TT_DEVICE_001",
            latitude=91,
            longitude=77,
            acceleration_x=0,
            acceleration_y=0,
            acceleration_z=9.8,
            vibration_magnitude=3,
            timestamp=datetime.now(UTC),
        )
    except ValueError as error:
        assert "coordinate" in str(error)
    else:
        raise AssertionError("invalid coordinate was accepted")


def test_severity_requires_signal_or_repeated_confirmation() -> None:
    assert severity_for(2, 1, 1, 2) == "low"
    assert severity_for(4.1, 1, 1, 2) == "medium"
    assert severity_for(8.1, 1, 1, 2) == "high"
    assert severity_for(12.1, 1, 1, 2) == "critical"
    assert severity_for(3, 3, 2, 2) == "medium"


def test_confidence_is_bounded_and_rewards_multiple_devices() -> None:
    single = confidence_for(5, 8, 1, 1, 2)
    crowdsourced = confidence_for(5, 8, 3, 3, 2)
    assert 0 <= single <= 0.99
    assert 0 <= crowdsourced <= 0.99
    assert crowdsourced > single


def test_point_is_longitude_first_wgs84() -> None:
    point = point_for(12.9716, 77.5946)
    assert str(point) == "POINT(77.5946 12.9716)"


def test_report_exports_are_real_artifacts() -> None:
    report = SimpleNamespace(
        period_type="daily",
        period_start=datetime(2026, 11, 2, tzinfo=UTC),
        period_end=datetime(2026, 11, 3, tzinfo=UTC),
        total_events=2,
        total_valid_events=2,
        total_clusters=1,
        metrics={
            "active_devices": 2,
            "comparison": {"event_change_percent": 100},
            "top_hotspots": [{
                "rank": 1,
                "cluster_id": "cluster-1",
                "latitude": 12.9716,
                "longitude": 77.5946,
                "detections": 2,
                "unique_devices": 2,
                "average_vibration": 7.1,
                "maximum_vibration": 9.2,
                "severity": "high",
                "confidence": 0.87,
            }],
            "note": "sensor estimate",
        },
    )
    csv_bytes = render_csv(report)
    pdf_bytes = render_pdf(report)
    assert b"cluster-1" in csv_bytes
    assert csv_bytes.startswith(b"TerraTrack report")
    assert pdf_bytes.startswith(b"%PDF")
