# TerraTrack

TerraTrack is a cloud-first road anomaly detection platform for Arduino UNO R4 devices using an MPU6050 and a SIM7600G-H cellular modem. The repository is intentionally self-contained: the FastAPI service, PostGIS migration, React dashboard, simulator, firmware, deployment files, and operating documentation live together.

## What is implemented

- Authenticated device registration, event ingestion, bulk ingestion, heartbeats, deduplication, and offline-aware device status.
- PostgreSQL/PostGIS models and migration for raw events, processed events, spatial clusters, reports, health history, and audit logs.
- Configurable anomaly classification, cooldown filtering, spatial clustering, severity and confidence scoring.
- Admin JWT authentication, rate limiting middleware, validation, CORS configuration, and API error handling.
- WebSocket event/device broadcasts, analytics endpoints, report generation, PDF/CSV exports, and a timezone-aware scheduler.
- React/TypeScript dashboard pages for overview, live events, map, analytics, devices, reports, and settings.
- Multi-device simulator that marks all generated records as simulation data at registration time.
- A complete UNO R4 `.ino` sketch with MPU6050 sampling, SIM7600 HTTPS, GNSS parsing, EEPROM buffering, retry logic, and health heartbeats.

## Local verification

The repository does not use SQLite. A PostGIS service is required for integration execution:

```powershell
Copy-Item .env.example .env
docker compose up --build
```

Then open:

- Dashboard: http://localhost:5173
- API: http://localhost:8000
- Swagger: http://localhost:8000/docs
- Health: http://localhost:8000/health

The machine used to create this repository did not have Docker or Node/npm installed, so those commands are provided for a host or CI runner with the required toolchain. Python-only syntax and domain checks can be run with:

```powershell
python -m compileall backend simulator tests
python -m pytest
```

## Production

See `docs/DEPLOYMENT.md` and `render.yaml`. The selected deployment is Render web service + Render PostgreSQL/PostGIS + S3-compatible report storage, so the laptop is not part of normal operation. Cloud credentials, DNS, and a real SIM/device are intentionally not fabricated in this repository.
