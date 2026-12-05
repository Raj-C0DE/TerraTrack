
import logging
from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import delete
from sqlalchemy.ext.asyncio import AsyncSession

from .config import get_settings
from .db import SessionFactory
from .models import DeviceHealthLog, SensorEvent, SystemLog, SystemSetting
from .reports import build_report, period_bounds
from .storage import get_optional_storage

logger = logging.getLogger(__name__)


async def configured_report_time(db: AsyncSession) -> str:
    setting = await db.get(SystemSetting, "report_time")
    return setting.value if setting else get_settings().report_time


async def run_due_reports() -> None:
    """Generate missing reports whenever the scheduler runs.

    Report uniqueness makes repeated executions safe.
    Missing storage is handled through on-demand PDF/CSV rendering.
    """
    settings = get_settings()
    now_local = datetime.now(ZoneInfo(settings.report_timezone))

    async with SessionFactory() as db:
        try:
            report_date = now_local.date() - timedelta(days=1)
            storage = get_optional_storage(settings)

            # Generate yesterday's daily report.
            daily_start, daily_end = period_bounds(
                "daily", report_date, settings
            )
            await build_report(
                db, "daily", daily_start, daily_end, settings, storage
            )

            # Generate weekly reports when yesterday was Sunday.
            if report_date.weekday() == 6:
                weekly_start, weekly_end = period_bounds(
                    "weekly", report_date, settings
                )
                await build_report(
                    db, "weekly", weekly_start, weekly_end, settings, storage
                )

            # Generate monthly reports when yesterday was the month's last day.
            if (report_date + timedelta(days=1)).month != report_date.month:
                monthly_start, monthly_end = period_bounds(
                    "monthly", report_date, settings
                )
                await build_report(
                    db, "monthly", monthly_start, monthly_end, settings, storage
                )

            # Run data-retention cleanup at the configured report time.
            try:
                configured_time = await configured_report_time(db)
                target_hour, target_minute = (
                    int(part) for part in configured_time.split(":", 1)
                )
                target = now_local.replace(
                    hour=target_hour,
                    minute=target_minute,
                    second=0,
                    microsecond=0,
                )

                should_cleanup = (
                    0 <= (now_local - target).total_seconds() < 120
                )

            except (ValueError, TypeError):
                logger.error(
                    "Invalid report time setting: %s",
                    configured_time,
                )
                should_cleanup = False

            if should_cleanup:
                cutoff = now_local - timedelta(
                    days=settings.data_retention_days
                )
                cutoff_utc = cutoff.astimezone(UTC)

                await db.execute(
                    delete(SensorEvent).where(
                        SensorEvent.received_at < cutoff_utc
                    )
                )
                await db.execute(
                    delete(DeviceHealthLog).where(
                        DeviceHealthLog.recorded_at < cutoff_utc
                    )
                )
                await db.execute(
                    delete(SystemLog).where(
                        SystemLog.created_at < cutoff_utc
                    )
                )

            await db.commit()

        except Exception:
            await db.rollback()
            logger.exception("Scheduled report generation failed")
