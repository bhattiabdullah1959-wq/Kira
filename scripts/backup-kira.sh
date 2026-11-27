#!/usr/bin/env bash
# Back up the bridge database, safely, while the bridge is running.
#
#   ./scripts/backup-kira.sh                # -> ./backups/kira-YYYYmmdd-HHMMSS.sqlite3
#   BACKUP_DIR=/mnt/nas/kira ./scripts/backup-kira.sh
#
# The library itself is ordinary files: back it up with your normal file backup
# (data/music and data/drop). This script only covers the SQLite state, using
# Python's online backup API, then checks integrity before keeping the file.
set -Eeuo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
DB="${KIRA_DB:-$ROOT/data/kira.sqlite3}"
DIR="${BACKUP_DIR:-$ROOT/backups}"
KEEP="${BACKUP_KEEP:-14}"
STAMP="$(date -u +%Y%m%d-%H%M%S)"
OUT="$DIR/kira-$STAMP.sqlite3"

[ -f "$DB" ] || {
  echo "backup: no database at $DB" >&2
  exit 1
}
mkdir -p "$DIR"

DB="$DB" OUT="$OUT" python3 - <<'PY'
import os
import sqlite3

source = sqlite3.connect(os.environ["DB"])
target = sqlite3.connect(os.environ["OUT"])
with target:
    source.backup(target)
check = target.execute("PRAGMA integrity_check;").fetchone()[0]
target.close()
source.close()
if check != "ok":
    raise SystemExit(f"backup: integrity check failed ({check})")
PY

# Keep the newest N; never delete anything that is not ours. find rather than
# `ls | tail`, so the pruning still works when $DIR is a NAS mount or a path with
# spaces in it.
find "$DIR" -maxdepth 1 -type f -name 'kira-*.sqlite3' -printf '%T@\t%p\n' 2>/dev/null |
  sort -rn | tail -n +"$((KEEP + 1))" | cut -f2- | while read -r old; do
  rm -f -- "$old"
done

echo "backup: wrote $OUT (integrity ok)"
