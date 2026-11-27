# shellcheck shell=bash
#
# No shebang on purpose: this file is only ever sourced (by kira and
# kira-acceptance), never executed, so the directive above rather than a #! line
# tells the linter the dialect.
#
# One .env parser for the appliance scripts.
#
# Shipped at /usr/local/lib/kira/env.sh and sourced by /usr/local/bin/kira and
# /usr/local/bin/kira-acceptance, so the two cannot drift apart.
#
# .env is a compose file of KEY=value lines, and not every value is valid shell
# (KIRA_USER_AGENT contains a space and brackets), so `. .env` aborts the boot
# unit. This reads one key from $CONF/.env instead — both scripts set
# CONF=/etc/kira — the last definition wins, with one layer of surrounding
# quotes stripped, which is the value compose's env_file parsing delivers. That
# keeps KIRA_ALERT_MAP valid JSON and a quoted token free of its quotes.
#
# The repo's installers and scripts/ use scripts/env.sh, which reads ./.env;
# the image does not ship that tree.

env_val() { # env_val KEY — reads $CONF/.env
  local v
  v="$(sed -n "s/^$1=//p" "$CONF/.env" 2>/dev/null | tail -n1)"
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
