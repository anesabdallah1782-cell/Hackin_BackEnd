#!/bin/sh
set -e
echo "Applying database migrations..."
alembic upgrade head
if [ "${SEED_ON_STARTUP:-false}" = "true" ]; then
    echo "Seeding sample data (only if the database is empty)..."
    python seed.py || true
fi
exec "$@"
