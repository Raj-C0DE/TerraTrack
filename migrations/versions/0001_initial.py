"""Initial TerraTrack PostGIS schema."""

import geoalchemy2
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0001_initial"
down_revision = None
branch_labels = None
depends_on = None


def uuid_type():
    return postgresql.UUID(as_uuid=True)


def timestamp():
    return sa.DateTime(timezone=True)


def upgrade() -> None:
    op.execute("CREATE EXTENSION IF NOT EXISTS postgis")

    op.create_table(
        "devices",
        sa.Column("id", uuid_type(), primary_key=True),
        sa.Column("device_id", sa.String(80), nullable=False),
        sa.Column("api_key_hash", sa.String(128), nullable=False),
        sa.Column("api_key_prefix", sa.String(16), nullable=False),
        sa.Column("is_simulated", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("status", sa.String(20), nullable=False, server_default="offline"),
        sa.Column("registered_at", timestamp(), nullable=False, server_default=sa.func.now()),
        sa.Column("last_communication", timestamp()),
        sa.Column("last_successful_upload", timestamp()),
        sa.Column("firmware_version", sa.String(40)),
        sa.Column("network_registered", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("gps_fix", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("signal_strength", sa.Integer()),
        sa.Column("last_latitude", sa.Float()),
        sa.Column("last_longitude", sa.Float()),
        sa.Column("uptime_seconds", sa.Integer()),
        sa.Column("updated_at", timestamp(), nullable=False, server_default=sa.func.now()),
    )
    op.create_index("ix_devices_device_id", "devices", ["device_id"], unique=True)
    op.create_index("ix_devices_status", "devices", ["status"])

    op.create_table(
        "pothole_clusters",
        sa.Column("id", uuid_type(), primary_key=True),
        sa.Column("location", geoalchemy2.Geography(geometry_type="POINT", srid=4326), nullable=False),
        sa.Column("latitude", sa.Float(), nullable=False),
        sa.Column("longitude", sa.Float(), nullable=False),
        sa.Column("is_simulated", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("detection_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("unique_device_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("average_vibration", sa.Float(), nullable=False, server_default="0"),
        sa.Column("maximum_vibration", sa.Float(), nullable=False, server_default="0"),
        sa.Column("severity", sa.String(20), nullable=False, server_default="low"),
        sa.Column("confidence", sa.Float(), nullable=False, server_default="0"),
        sa.Column("first_detected", timestamp(), nullable=False),
        sa.Column("last_detected", timestamp(), nullable=False),
        sa.Column("updated_at", timestamp(), nullable=False, server_default=sa.func.now()),
    )
    op.create_index("ix_pothole_clusters_severity", "pothole_clusters", ["severity"])
    op.create_index("ix_pothole_clusters_first_detected", "pothole_clusters", ["first_detected"])
    op.create_index("ix_pothole_clusters_last_detected", "pothole_clusters", ["last_detected"])
    op.create_index("ix_pothole_clusters_is_simulated", "pothole_clusters", ["is_simulated"])
    op.create_index("ix_pothole_clusters_location_gist", "pothole_clusters", ["location"], postgresql_using="gist")

    op.create_table(
        "sensor_events",
        sa.Column("id", uuid_type(), primary_key=True),
        sa.Column("event_id", sa.String(100), nullable=False),
        sa.Column("device_id", sa.String(80), sa.ForeignKey("devices.device_id", ondelete="RESTRICT"), nullable=False),
        sa.Column("location", geoalchemy2.Geography(geometry_type="POINT", srid=4326), nullable=False),
        sa.Column("latitude", sa.Float(), nullable=False),
        sa.Column("longitude", sa.Float(), nullable=False),
        sa.Column("acceleration_x", sa.Float(), nullable=False),
        sa.Column("acceleration_y", sa.Float(), nullable=False),
        sa.Column("acceleration_z", sa.Float(), nullable=False),
        sa.Column("gyroscope_x", sa.Float()),
        sa.Column("gyroscope_y", sa.Float()),
        sa.Column("gyroscope_z", sa.Float()),
        sa.Column("vibration_magnitude", sa.Float(), nullable=False),
        sa.Column("event_type", sa.String(40), nullable=False, server_default="possible_pothole"),
        sa.Column("gps_accuracy", sa.Float()),
        sa.Column("observed_at", timestamp(), nullable=False),
        sa.Column("received_at", timestamp(), nullable=False, server_default=sa.func.now()),
        sa.Column("firmware_version", sa.String(40)),
        sa.Column("processing_status", sa.String(20), nullable=False, server_default="pending"),
        sa.Column("is_simulated", sa.Boolean(), nullable=False, server_default=sa.false()),
    )
    op.create_index("ix_sensor_events_event_id", "sensor_events", ["event_id"], unique=True)
    op.create_index("ix_sensor_events_device_id", "sensor_events", ["device_id"])
    op.create_index("ix_sensor_events_observed_at", "sensor_events", ["observed_at"])
    op.create_index("ix_sensor_events_received_at", "sensor_events", ["received_at"])
    op.create_index("ix_sensor_events_processing_status", "sensor_events", ["processing_status"])
    op.create_index("ix_sensor_events_is_simulated", "sensor_events", ["is_simulated"])
    op.create_index("ix_sensor_events_location_gist", "sensor_events", ["location"], postgresql_using="gist")
    op.create_index("ix_sensor_events_device_observed", "sensor_events", ["device_id", "observed_at"])

    op.create_table(
        "processed_events",
        sa.Column("id", uuid_type(), primary_key=True),
        sa.Column("event_id", sa.String(100), sa.ForeignKey("sensor_events.event_id", ondelete="CASCADE"), nullable=False),
        sa.Column("classification", sa.String(40), nullable=False),
        sa.Column("confidence", sa.Float(), nullable=False),
        sa.Column("severity", sa.String(20), nullable=False),
        sa.Column("reason", sa.Text(), nullable=False),
        sa.Column("processing_timestamp", timestamp(), nullable=False, server_default=sa.func.now()),
        sa.Column("cluster_id", uuid_type(), sa.ForeignKey("pothole_clusters.id", ondelete="SET NULL")),
    )
    op.create_index("ix_processed_events_event_id", "processed_events", ["event_id"], unique=True)
    op.create_index("ix_processed_events_classification", "processed_events", ["classification"])
    op.create_index("ix_processed_events_severity", "processed_events", ["severity"])
    op.create_index("ix_processed_events_cluster_id", "processed_events", ["cluster_id"])

    op.create_table(
        "admin_users",
        sa.Column("id", uuid_type(), primary_key=True),
        sa.Column("email", sa.String(255), nullable=False),
        sa.Column("password_hash", sa.String(255), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("created_at", timestamp(), nullable=False, server_default=sa.func.now()),
        sa.Column("last_login", timestamp()),
    )
    op.create_index("ix_admin_users_email", "admin_users", ["email"], unique=True)

    op.create_table(
        "device_health_logs",
        sa.Column("id", uuid_type(), primary_key=True),
        sa.Column("device_id", sa.String(80), sa.ForeignKey("devices.device_id", ondelete="CASCADE"), nullable=False),
        sa.Column("network_registered", sa.Boolean(), nullable=False),
        sa.Column("gps_fix", sa.Boolean(), nullable=False),
        sa.Column("signal_strength", sa.Integer()),
        sa.Column("last_successful_upload", timestamp()),
        sa.Column("uptime_seconds", sa.Integer()),
        sa.Column("recorded_at", timestamp(), nullable=False, server_default=sa.func.now()),
    )
    op.create_index("ix_device_health_logs_device_id", "device_health_logs", ["device_id"])
    op.create_index("ix_device_health_logs_recorded_at", "device_health_logs", ["recorded_at"])

    op.create_table(
        "reports",
        sa.Column("id", uuid_type(), primary_key=True),
        sa.Column("period_type", sa.String(20), nullable=False),
        sa.Column("period_start", timestamp(), nullable=False),
        sa.Column("period_end", timestamp(), nullable=False),
        sa.Column("total_events", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("total_valid_events", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("total_clusters", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("metrics", postgresql.JSONB(), nullable=False, server_default="{}"),
        sa.Column("pdf_key", sa.String(500)),
        sa.Column("csv_key", sa.String(500)),
        sa.Column("generated_at", timestamp(), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("period_type", "period_start", name="uq_reports_period"),
    )
    op.create_index("ix_reports_period_type", "reports", ["period_type"])
    op.create_index("ix_reports_period_start", "reports", ["period_start"])

    op.create_table(
        "system_settings",
        sa.Column("key", sa.String(100), primary_key=True),
        sa.Column("value", sa.Text(), nullable=False),
        sa.Column("updated_at", timestamp(), nullable=False, server_default=sa.func.now()),
    )
    op.create_table(
        "system_logs",
        sa.Column("id", uuid_type(), primary_key=True),
        sa.Column("level", sa.String(20), nullable=False),
        sa.Column("message", sa.Text(), nullable=False),
        sa.Column("context", postgresql.JSONB()),
        sa.Column("created_at", timestamp(), nullable=False, server_default=sa.func.now()),
    )
    op.create_index("ix_system_logs_level", "system_logs", ["level"])
    op.create_index("ix_system_logs_created_at", "system_logs", ["created_at"])


def downgrade() -> None:
    op.drop_table("system_logs")
    op.drop_table("system_settings")
    op.drop_table("reports")
    op.drop_table("device_health_logs")
    op.drop_table("admin_users")
    op.drop_table("processed_events")
    op.drop_table("sensor_events")
    op.drop_table("pothole_clusters")
    op.drop_table("devices")
