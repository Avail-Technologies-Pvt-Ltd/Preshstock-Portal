#!/bin/bash
set -e

echo "========================================"
echo "  FreshStock Portal (django-tenants)"
echo "========================================"

mkdir -p /app/logs /app/media /app/staticfiles /app/tmp /app/data

DB_TARGET_HOST="${DB_HOST:-db}"
DB_TARGET_PORT="${DB_PORT:-5432}"

echo "Waiting for PostgreSQL at $DB_TARGET_HOST:$DB_TARGET_PORT..."
MAX_RETRIES=60
RETRY_COUNT=0
while ! nc -z "$DB_TARGET_HOST" "$DB_TARGET_PORT"; do
    RETRY_COUNT=$((RETRY_COUNT + 1))
    if [ "$RETRY_COUNT" -ge "$MAX_RETRIES" ]; then
        echo "[ERROR] PostgreSQL timed out."
        exit 1
    fi
    sleep 1
done
echo "[OK] PostgreSQL is ready!"

echo "Running django-tenants schema migrations..."
python manage.py makemigrations tenants companies catalog sync_gateway --noinput || true
python manage.py migrate_schemas --noinput
echo "[OK] Tenant schema migrations completed!"

echo "Ensuring public and demo tenants exist..."
python manage.py create_public_tenant --create-demo || true
echo "[OK] Tenant initialization complete!"

CURRENT_HASH="${APP_BUILD_HASH:-$(stat -c %Y /app/manage.py 2>/dev/null || echo "unknown")}"
MARKER_FILE="/app/staticfiles/.image_hash"

if [ ! -f "$MARKER_FILE" ] || [ "$(cat "$MARKER_FILE" 2>/dev/null)" != "$CURRENT_HASH" ]; then
    if [ "$DEBUG" = "True" ] || [ "$DEBUG" = "true" ] || [ "$DEBUG" = "1" ]; then
        echo "Dev mode: skipping collectstatic"
    else
        echo "Collecting static files..."
        python manage.py collectstatic --noinput
        echo "$CURRENT_HASH" > "$MARKER_FILE"
    fi
fi

if [ "${GUNICORN_WORKERS:-0}" -gt 0 ] 2>/dev/null; then
    WORKERS="$GUNICORN_WORKERS"
else
    WORKERS=$(python -c "import os; print(min((os.cpu_count() or 1) * 2 + 1, 4))")
fi

if [ "$1" = "gunicorn" ]; then
    echo "[INFO] Starting Gunicorn with $WORKERS workers on port 8000..."
    exec "$@" --workers "$WORKERS"
else
    exec "$@"
fi
