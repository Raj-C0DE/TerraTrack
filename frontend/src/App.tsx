
#!/bin/sh

set -eu

echo "======================================"
echo " TerraTrack Backend Startup"
echo "======================================"

echo "[1/2] Running database migrations..."

alembic upgrade head

echo "[2/2] Starting TerraTrack API..."

exec uvicorn terratrack.main:app \
    --host 0.0.0.0 \
    --port "${PORT:-8000}" \
    --proxy-headers
