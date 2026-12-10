#!/usr/bin/env bash
# Create a consistent, timestamped backup of the ResolveIQ stack.
#
#   ./scripts/backup.sh
#   BACKUP_DIR=/mnt/backups ./scripts/backup.sh
#
# Requires the stack to be running (`docker compose up -d`).  The PostgreSQL
# dump and the application data archive (Chroma index, checkpoints, uploads) are
# written together with a manifest so restore knows what belongs together.
set -euo pipefail
cd "$(dirname "$0")/.."

STAMP="${STAMP:-$(date -u +%Y%m%dT%H%M%SZ)}"
OUT="${BACKUP_DIR:-backups}"
COMPOSE="${COMPOSE:-docker compose}"

mkdir -p "$OUT"

echo "==> Dumping PostgreSQL"
$COMPOSE exec -T db sh -c \
  'pg_dump -U "$POSTGRES_USER" -d "$POSTGRES_DB" --no-owner --no-privileges' \
  > "$OUT/postgres-$STAMP.sql"

echo "==> Archiving application data"
$COMPOSE exec -T app tar czf - -C /app/backend data > "$OUT/app-data-$STAMP.tgz"

{
  echo "created_utc=$STAMP"
  echo "git_commit=$(git rev-parse HEAD 2>/dev/null || echo unknown)"
  echo "postgres=$OUT/postgres-$STAMP.sql"
  echo "app_data=$OUT/app-data-$STAMP.tgz"
} > "$OUT/manifest-$STAMP.txt"

echo "==> Backup complete"
ls -lh "$OUT"/*"$STAMP"*
