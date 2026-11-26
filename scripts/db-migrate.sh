#!/usr/bin/env bash
# Apply the checked-in schema to the bridge database.
#
#   ./scripts/db-migrate.sh                 # uses $KIRA_DB or ./data/kira.sqlite3
#   KIRA_DB=/srv/kira/kira.sqlite3 ./scripts/db-migrate.sh
#
# Every layer is CREATE ... IF NOT EXISTS, so running this twice is safe. The
# canonical fresh schema is replica/schema.sql; the bridge re-applies the same
# layers at startup, so a forgotten migration cannot leave the app broken.
set -Eeuo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

DB="${KIRA_DB:-$ROOT/data/kira.sqlite3}"
export KIRA_DB="$DB"
export PYTHONPATH="$ROOT/bridge${PYTHONPATH:+:$PYTHONPATH}"

python3 - <<'PY'
import os
from kira_bridge.store import Store
Store(os.environ["KIRA_DB"])
print(f"db-migrate: schema applied to {os.environ['KIRA_DB']}")
PY
