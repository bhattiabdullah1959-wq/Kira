# shellcheck shell=bash
#
# No shebang on purpose: this file is only ever sourced (by the installers and
# the scripts here), never executed, so the directive above rather than a #! line
# tells the linter the dialect.
#
# One parser for .env, shared by the installers and the scripts in this folder.
#
# Sourced, never executed:
#
#   . "$ROOT/scripts/env.sh"
#   HA_HOST="$(env_val HA_HOST)"
#
# .env is a compose file of KEY=value lines, and plenty of valid values are not
# valid shell (KIRA_USER_AGENT contains a space and brackets), so `. .env` would
# abort any script running under `set -e`. This reads one key from ./.env
# instead — the last definition wins — with one layer of surrounding quotes
# stripped, which is the value compose's env_file parsing delivers. That keeps
# KIRA_ALERT_MAP valid JSON and a quoted token free of its quotes.
#
# The appliance keeps its own copy in appliance/kira: that tree is built into a
# separate image and does not ship scripts/.

env_val() { # env_val KEY
  local v
  v="$(sed -n "s/^$1=//p" .env 2>/dev/null | tail -n1)"
  case "$v" in
    \"*\")
      v="${v#\"}"
      v="${v%\"}"
      ;;
    \'*\')
      v="${v#\'}"
      v="${v%\'}"
      ;;
  esac
  printf '%s\n' "$v"
}
