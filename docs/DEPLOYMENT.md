# TerraTrack deployment

## Selected cloud choice: Render

The application is packaged as one container and one managed PostgreSQL/PostGIS database. Render is the selected provider for the first deployment because its managed PostgreSQL service supports PostGIS, its Docker web services support HTTPS, WebSockets, health checks, and custom domains, and its Blueprint can provision the service and database together. The repository includes `render.yaml`.

Create a Render Blueprint from the `terratrack/` project directory. The Blueprint uses:

1. A Render Docker web service for the `Dockerfile`.
2. A Render PostgreSQL 16 database. The first Alembic migration runs `CREATE EXTENSION IF NOT EXISTS postgis`.
3. S3-compatible object storage (Cloudflare R2, AWS S3, or an equivalent) for report files.
4. A Render custom domain. The same HTTPS origin serves the dashboard, API, and Swagger UI.

This avoids a laptop-hosted process and keeps the browser, firmware, API, database, reports, scheduler, and realtime WebSocket on one public origin. Keep the first Render web service at one instance because the scheduler and in-memory WebSocket fanout are process-local; the report uniqueness constraint makes retries safe. For multi-instance scaling, run the scheduler as one dedicated worker and move rate limiting/pub-sub to a managed Redis service.

## Required production environment

Set these as secrets in the cloud service; do not put them in the frontend or firmware repository:

```text
APP_ENV=production
DATABASE_URL=postgresql+asyncpg://...
DATABASE_SYNC_URL=postgresql+psycopg://...
JWT_SECRET=<random 32+ byte secret>
ADMIN_EMAIL=<operator email>
ADMIN_PASSWORD=<strong initial password>
DEVICE_REGISTRATION_TOKEN=<strong separate token>
CORS_ORIGINS=https://<your-domain>
API_BASE_URL=https://<your-domain>
REPORT_TIMEZONE=Asia/Kolkata
REPORT_TIME=23:55
REPORT_STORAGE_BACKEND=s3
S3_ENDPOINT_URL=<provider endpoint, if required>
S3_BUCKET=<private bucket>
S3_REGION=<provider region>
S3_ACCESS_KEY_ID=<secret>
S3_SECRET_ACCESS_KEY=<secret>
SCHEDULER_ENABLED=true
```

The report bucket should be private. Downloads are streamed through authenticated API routes rather than exposing object credentials to the browser.

## Deploy and verify

From a clean checkout, connect the `terratrack/` directory to a Render Blueprint. Fill every `sync: false` variable in the Render dashboard, including the private report bucket credentials and the final custom-domain origin. The image entrypoint runs `alembic upgrade head` before starting Uvicorn. Render's health check is `/ready`; configure an external uptime check for `/health`.

Render's cron schedules use UTC. The application scheduler itself uses `REPORT_TIMEZONE=Asia/Kolkata` and `REPORT_TIME=23:55`, so keep `SCHEDULER_ENABLED=true` on the single web instance. Report files go to object storage rather than the ephemeral Render filesystem.

After the first deploy, run these from a machine with network access to the service:

```powershell
curl https://<your-domain>/health
curl https://<your-domain>/ready
```

Open `https://<your-domain>/docs` and verify that the OpenAPI document loads. Log in using `ADMIN_EMAIL`/`ADMIN_PASSWORD`; immediately rotate the password through the provider or an admin account workflow. The first device key is issued at **Admin settings → Register device** and is displayed once.

## URLs

The repository does not contain cloud credentials or a DNS name, so these values must be filled after the service is provisioned:

```text
Dashboard URL: https://<your-domain>/
API base URL:  https://<your-domain>/api/v1
Swagger URL:   https://<your-domain>/docs
Health URL:    https://<your-domain>/health
Ready URL:     https://<your-domain>/ready
```
