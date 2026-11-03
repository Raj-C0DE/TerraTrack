import logging
from contextlib import asynccontextmanager
from pathlib import Path

from apscheduler.schedulers.asyncio import AsyncIOScheduler
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from sqlalchemy import select, text

from .api import admin_router, rate_limit_middleware, router, websocket_admin
from .config import get_settings
from .db import SessionFactory, engine
from .models import AdminUser
from .scheduler import run_due_reports
from .security import hash_secret

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
logger = logging.getLogger(__name__)
settings = get_settings()


async def ensure_admin_user() -> None:
    async with SessionFactory() as db:
        existing = await db.scalar(select(AdminUser).where(AdminUser.email == settings.admin_email.lower()))
        if not existing:
            db.add(AdminUser(email=settings.admin_email.lower(), password_hash=hash_secret(settings.admin_password)))
            await db.commit()


@asynccontextmanager
async def lifespan(_: FastAPI):
    settings.assert_safe_for_production()
    await ensure_admin_user()
    scheduler = AsyncIOScheduler(timezone=settings.report_timezone)
    if settings.scheduler_enabled:
        # Every-minute execution makes the reporting time configurable in the admin UI.
        scheduler.add_job(run_due_reports, "interval", minutes=1, id="terratrack-reports", replace_existing=True)
        scheduler.start()
    yield
    if scheduler.running:
        scheduler.shutdown(wait=False)
    await engine.dispose()


app = FastAPI(
    title="TerraTrack API",
    version="1.0.0",
    description="Cloud API for crowdsourced road anomaly detection.",
    lifespan=lifespan,
)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PATCH", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type", "X-Device-Api-Key", "X-Registration-Token"],
)
app.middleware("http")(rate_limit_middleware())
app.include_router(router)
app.include_router(admin_router)


@app.get("/health", tags=["system"])
async def health() -> dict[str, str]:
    return {"status": "ok", "service": "terratrack-api"}


@app.get("/ready", tags=["system"])
async def ready() -> dict[str, str]:
    async with SessionFactory() as db:
        await db.execute(text("SELECT 1"))
    return {"status": "ready", "database": "ok"}


@app.websocket("/api/v1/live/ws")
async def live_websocket(websocket):
    await websocket_admin(websocket)


static_directory = Path(__file__).parent / "static"
if static_directory.exists():
    app.mount("/", StaticFiles(directory=static_directory, html=True), name="dashboard")
