#!/bin/sh
# Railway start command. The volume is mounted by now, so migrations run
# against the real database before gunicorn takes requests.
set -e
cd "$(dirname "$0")/app"
python manage.py migrate --noinput
python manage.py collectstatic --noinput
# Nightly backup. It checks once an hour, so a deploy or a failed upload only
# delays a copy, and a failure never stops the app. Off until the bucket is set.
if [ -n "$BACKUP_S3_BUCKET" ]; then
  while :; do
    python -m gifts.backup run --if-due || true
    sleep 3600
  done &
else
  echo "Backups are off: BACKUP_S3_BUCKET is not set."
fi
# Threads, so one slow shop page or Google reply doesn't hold up everyone else.
exec gunicorn config.wsgi --bind "0.0.0.0:${PORT:-8000}" --workers 2 --threads 4
