#!/usr/bin/env bash
# Restore a ResolveIQ backup produced by scripts/backup.sh.
#
#   ./scripts/restore.sh 20261210T101500Z
#   ./scripts/restore.sh 20261210T101500Z --yes
#
# This replaces the PostgreSQL database and the application data directory.
# It is destructive by design; the confirmation prompt can be skipped in an
# automated drill with --yes.
set -euo pipefail
cd "$(dirname "$0")/.."

STAMP="${1:-}"
CONFIRM="${2:-}"
if [[ -z "$STAMP" ]]; then
  echo "usage: scripts/restore.sh <stamp> [--yes]" >&2
  exit 2
fi

OUT="${BACKUP_DIR:-backups}"
COMPOSE="${COMPOSE:-docker compose}"
DUMP="$OUT/postgres-$STAMP.sql"
DATA="$OUT/app-data-$STAMP.tgz"

[[ -f "$DUMP" ]] || { echo "missing $DUMP" >&2; exit 1; }
[[ -f "$DATA" ]] || { echo "missing $DATA" >&2; exit 1; }

if [[ "$CONFIRM" != "--yes" ]]; then
  echo "This will REPLACE the current database and application data with:"
  echo "  $DUMP"
  echo "  $DATA"
  read -r -p "Type the backup stamp to continue: " answer
  [[ "$answer" == "$STAMP" ]] || { echo "aborted"; exit 1; }
fi

echo "==> Restoring PostgreSQL"
$COMPOSE exec -T db sh -c \
  'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -v ON_ERROR_STOP=1' < "$DUMP"

echo "==> Restoring application data"
$COMPOSE exec -T app sh -c 'rm -rf /app/backend/data/*' || true
$COMPOSE exec -T app tar xzf - -C /app/backend < "$DATA"

echo "==> Restarting application"
$COMPOSE restart app

echo "==> Restore complete. Check http://127.0.0.1:\${APP_PORT:-8002}/api/ready"
