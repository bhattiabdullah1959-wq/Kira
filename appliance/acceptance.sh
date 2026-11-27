#!/usr/bin/env bash
# kira-acceptance — post-boot checks for the KIRA appliance.
#
# These are the acceptance criteria from docs/appliance-decision.md, run inside
# the booted image:
#
#   kira-acceptance          boot, preparation, units, GPU, media, stack, source
#                            freshness (bridge and panel), Home Assistant, image
#   kira-acceptance --ask    also send one question through the bridge (needs a
#                            pulled model, and takes as long as a cold answer)
#
# Read-only apart from that one optional request. Every check prints PASS, FAIL,
# SKIP or WARN: SKIP means "cannot check on this box" (no GPU in a VM, no media
# disk attached), FAIL means something is actually wrong, and WARN means
# something needs a hand without being a failure — today that is a bridge older
# than the sources this release ships, i.e. a forgotten `kira update`. Exits 1
# only when a check failed.
set -uo pipefail

CONF=/etc/kira
STATE=/var/lib/kira
COMPOSE=/usr/share/kira/compose/ai-box/docker-compose.yml

pass=0 fail=0 skip=0 warned=0
ok()      { printf '  PASS  %s\n' "$*"; pass=$((pass + 1)); }
bad()     { printf '  FAIL  %s\n' "$*"; fail=$((fail + 1)); }
todo()    { printf '  SKIP  %s\n' "$*"; skip=$((skip + 1)); }
warn()    { printf '  WARN  %s\n' "$*"; warned=$((warned + 1)); }
section() { printf '\n== %s\n' "$*"; }

# Parse one value out of /etc/kira/.env. Deliberately not sourced: .env is a
# compose file of KEY=value lines, and not every value is valid shell
# (KIRA_USER_AGENT contains a space and brackets).
# Same parser as kira: the image ships one copy at /usr/local/lib/kira/env.sh,
# and make check keeps either script from growing its own again.
. /usr/local/lib/kira/env.sh

# The stamp and container verdicts come from the same definition `kira verify`
# uses (appliance/checks.sh, shipped at /usr/local/lib/kira/checks.sh). Only the
# severity differs: a stale box is a FAIL there and a WARN here.
. /usr/local/lib/kira/checks.sh

ask=0
for arg in "$@"; do
  case "$arg" in
    --ask) ask=1 ;;
    # Print the header comment and nothing else: from line 2 to the first line of
    # code. A fixed line range here went stale the last time the header grew.
    -h|--help) awk 'NR > 1 && /^set /{exit} NR > 1{print}' "$0"; exit 0 ;;
    *) printf 'unknown option: %s\n' "$arg" >&2; exit 2 ;;
  esac
done

# --------------------------------------------------------------------- system
section "system"
if command -v systemctl >/dev/null 2>&1; then
  state="$(systemctl is-system-running 2>/dev/null || true)"
  case "$state" in
    running) ok "systemd reached running" ;;
    degraded)
      ok "systemd is up (degraded)"
      printf '        failed units: %s\n' "$(systemctl --failed --no-legend --no-pager | awk '{print $1}' | tr '\n' ' ')"
      ;;
    *) bad "systemd state is '${state:-unknown}'" ;;
  esac
  if [ "$(systemctl is-enabled kira.service 2>/dev/null)" = enabled ]; then
    ok "kira.service is enabled"
  else
    bad "kira.service is not enabled"
  fi
  if [ "$(systemctl is-enabled kira-models.service 2>/dev/null)" = enabled ]; then
    bad "kira-models.service is enabled — it must stay out of the boot path"
  else
    ok "kira-models.service is not in the boot path"
  fi
else
  todo "systemctl not available"
fi

# ------------------------------------------------------------------ prepared
section "preparation (kira prepare)"
if [ -s "$CONF/.env" ]; then
  # The mode and presence verdicts are appliance/checks.sh's, the same functions
  # `kira verify` fails on; only the wording and the severity are decided here.
  IFS=$'\t' read -r mode_s mode < <(release_perms "$CONF/.env" 600)
  case "$mode_s" in
    ok)      ok "/etc/kira/.env exists, mode 600" ;;
    missing) bad "/etc/kira/.env is not a file — kira prepare did not run" ;;
    *)       bad "/etc/kira/.env mode is ${mode:-unknown}, expected 600" ;;
  esac
  for key in KIRA_TOKEN KIRA_HERMES_KEY SEARXNG_SECRET; do
    IFS=$'\t' read -r secret_s secret_k < <(release_secret "$key" "$(env_val "$key")")
    if [ "$secret_s" = ok ]; then ok "$key generated" ; else bad "$key is empty in /etc/kira/.env"; fi
  done
else
  bad "/etc/kira/.env missing — kira prepare did not run"
fi

for f in "$STATE/hermes/config.yaml" "$STATE/hermes/.env"; do
  [ -s "$f" ] && ok "$f rendered" || bad "$f missing or empty"
done
[ -f "$STATE/frigate/config.yml" ] && ok "frigate config seeded" || bad "frigate config not seeded"

puid="$(env_val PUID)"; pgid="$(env_val PGID)"
puid="${puid:-1000}"; pgid="${pgid:-1000}"
if [ -d "$STATE/hermes" ]; then
  IFS=$'\t' read -r owner_s owner < <(release_owner "$STATE/hermes" "$puid:$pgid")
  [ "$owner_s" = ok ] && ok "/var/lib/kira/hermes owned by $owner" \
    || bad "/var/lib/kira/hermes owned by ${owner:-?}, expected $puid:$pgid (Hermes cannot write its home)"
fi

# --------------------------------------------------------------------- media
section "media disk"
media="$(env_val KIRA_MEDIA_ROOT)"; media="${media:-/srv/media}"
media_ok=0
IFS=$'\t' read -r mount_s mount_path < <(release_mount "$media")
if [ "$mount_s" = ok ]; then
  media_ok=1
  ok "$media is a mount point"
  for d in frigate music drop movies; do
    if [ -d "$media/$d" ]; then ok "$media/$d exists"; else bad "$media/$d missing"; fi
  done
  [ -d "$media/drop" ] && {
    IFS=$'\t' read -r owner_s owner < <(release_owner "$media/drop" "$puid:$pgid")
    [ "$owner_s" = ok ] && ok "$media/drop owned by $owner" || bad "$media/drop owned by ${owner:-?}, expected $puid:$pgid"
  }
else
  todo "$media is not a mount point — attach/label the 4 TB disk, then restart kira.service"
fi

# ----------------------------------------------------------------------- gpu
section "GPU"
if command -v nvidia-smi >/dev/null 2>&1 && nvidia-smi >/dev/null 2>&1; then
  ok "nvidia-smi reports a card: $(nvidia-smi --query-gpu=name --format=csv,noheader | head -1)"
  if command -v docker >/dev/null 2>&1 && docker info --format '{{json .Runtimes}}' 2>/dev/null | grep -q nvidia; then
    ok "docker has the nvidia runtime"
  else
    bad "docker has no nvidia runtime — the compose GPU reservation will fail"
  fi
else
  todo "no working GPU (expected in a VM without passthrough): the stack still starts on CPU only if the reservation is dropped"
fi

# --------------------------------------------------------------------- stack
section "stack"
if [ "$media_ok" = 1 ]; then
  if [ "$(systemctl is-active kira.service 2>/dev/null)" = active ]; then
    ok "kira.service is active"
  else
    bad "kira.service is not active: journalctl -u kira.service -n 50"
  fi
  if command -v docker >/dev/null 2>&1; then
    for c in kira-bridge kira-ollama kira-hermes; do
      st="$(docker inspect -f '{{.State.Status}}' "$c" 2>/dev/null)"
      [ "$st" = running ] && ok "$c running" || bad "$c is ${st:-absent}"
    done
  else
    todo "docker CLI not available"
  fi
else
  todo "stack checks need $media — kira.service refuses to start without it"
fi

# ---------------------------------------------------------- release freshness
# kira.service starts whatever images are already in /var/lib/docker and never
# builds, so a box that was upgraded but not refreshed keeps running the previous
# bridge and panel, and nothing in those containers says so. Each image carries a
# kira.sources label — a hash of the sources it was built from, the Dockerfile
# (and with it the base reference) included — which `kira update` computes from
# the tree it builds and compose writes in as build.labels. This takes the same
# hash over the sources the appliance ships and compares the two.
#
# A WARN, not a FAIL: a stale container still answers questions. It is just not
# the one this image carries, and it is not getting this release's fixes.
section "release freshness"

# The verdicts below are appliance/checks.sh's, the functions `kira verify` prints
# as PASS/FAIL. Here they are worded as the acceptance report words everything
# else, and the severity is softened: a stale image still answers questions, so it
# is a WARN, never a FAIL.
freshness() { # freshness LABEL IMAGE CONTAINER SHIPPED_TREE
  local label="$1" image="$2" container="$3" tree="$4"
  local shipped stamp img_label container_s tag_id ctr_id state_s state
  if ! command -v docker >/dev/null 2>&1; then
    todo "$label: docker CLI not available, sources cannot be compared"
    return
  fi
  shipped="$(release_sources_hash "$tree")"
  if [ -z "$shipped" ]; then
    warn "$label: could not hash the shipped sources at $tree, comparison skipped"
    return
  fi
  IFS=$'\t' read -r stamp img_label < <(release_stamp "$image" "$shipped")
  if [ "$stamp" = no-image ]; then
    todo "$label: $image does not exist, so nothing can be compared"
    return
  fi
  case "$stamp" in
    ok)       ok "$label image was built from the sources this release ships (${shipped:0:8}…)" ;;
    no-label) warn "$label: the image behind $container carries no source stamp — built before this release or without kira update; run: kira update" ;;
    *)        warn "$label image predates the shipped sources (built ${img_label:0:8}…, release ${shipped:0:8}…) — run: kira update" ;;
  esac

  IFS=$'\t' read -r container_s tag_id ctr_id < <(release_container "$image" "$container")
  case "$container_s" in
    ok)           ok "$label: $container runs the image its tag points at" ;;
    no-container) todo "$label: $container does not exist, so its image cannot be compared" ;;
    *)            warn "$label: $container runs $(release_short "$ctr_id")… while $image is $(release_short "$tag_id")… — run: kira update" ;;
  esac

  # The image is right but the process is not: worth saying once, here, without
  # turning it into a failed acceptance run. "unknown" is not repeated — the
  # container line above already said the container could not be read.
  IFS=$'\t' read -r state_s state < <(release_state "$container")
  if [ "$state_s" = not-running ]; then
    warn "$label: $container state is '${state:-unknown}', not running"
  fi
}

freshness bridge kira-ai-bridge    kira-bridge /usr/share/kira/bridge
freshness panel  kira-ai-kira-core kira-core   /usr/share/kira/kira-core

# --------------------------------------------------------------- loopback API
section "endpoints"
bridge_port="$(env_val BRIDGE_PORT)"; bridge_port="${bridge_port:-8787}"
if command -v curl >/dev/null 2>&1; then
  IFS=$'\t' read -r health_s health_detail < <(release_health "http://127.0.0.1:$bridge_port/healthz")
  if [ "$health_s" = ok ]; then
    ok "bridge answers on :$bridge_port/healthz"
    if [ "$ask" = 1 ]; then
      token="$(env_val KIRA_TOKEN)"
      body="$(curl -fsS --max-time 300 "http://127.0.0.1:$bridge_port/v1/chat/completions" \
        -H "Authorization: Bearer $token" -H 'Content-Type: application/json' \
        -d '{"model":"kira","messages":[{"role":"user","content":"Reply with the single word: ready"}],"max_tokens":32}' 2>/dev/null)"
      case "$body" in
        *choices*) ok "one routed question answered through the bridge" ;;
        *)         bad "bridge did not answer a completion: $body" ;;
      esac
    else
      todo "no routed question sent (pass --ask to try one)"
    fi
  else
    bad "bridge is not answering on :$bridge_port/healthz (curl: ${health_detail:-no error output})"
  fi
  panel_port="$(env_val DASHBOARD_PORT)"; panel_port="${panel_port:-8088}"
  code="$(curl -s -o /dev/null -w '%{http_code}' --max-time 5 "http://127.0.0.1:$panel_port/" 2>/dev/null)"
  [ "$code" = 200 ] && ok "panel answers 200 on :$panel_port" || bad "panel answered '$code' on :$panel_port"
else
  todo "curl not available"
fi

# ----------------------------------------------------------- home assistant
# Talking to Home Assistant is the appliance's whole job: the house only works if
# this answers with the token the bridge and Hermes are configured to use.
section "home assistant"
ha_host="$(env_val HA_HOST)"; ha_host="${ha_host:-192.168.1.10}"
ha_token="$(env_val HASS_TOKEN)"
ha_url="http://$ha_host:8123"
if ! command -v curl >/dev/null 2>&1; then
  todo "curl not available, cannot check $ha_url"
elif [ -z "$ha_token" ]; then
  todo "HASS_TOKEN is empty in /etc/kira/.env, so nothing can reach the house (manual step)"
else
  code="$(curl -s -o /dev/null -w '%{http_code}' --max-time 5 \
    -H "Authorization: Bearer $ha_token" "$ha_url/api/" 2>/dev/null)"
  case "$code" in
    200) ok "Home Assistant answers at $ha_url/api/" ;;
    401|403) bad "Home Assistant at $ha_url rejected HASS_TOKEN (HTTP $code) — create a new long-lived token" ;;
    000|'')
      bad "Home Assistant is not reachable at $ha_url"
      if [ "$ha_host" = "192.168.1.10" ]; then
        printf '        HA_HOST is still the example value; set it in /etc/kira/.env\n'
      fi
      ;;
    *) bad "Home Assistant answered HTTP $code at $ha_url/api/" ;;
  esac
fi

# --------------------------------------------------------------------- image
section "image"
if command -v bootc >/dev/null 2>&1; then
  if ref="$(bootc status 2>/dev/null | sed -n 's/.*image: *//p' | head -1)" && [ -n "$ref" ]; then
    ok "running image: $ref"
  else
    bad "bootc status did not report an image"
  fi
  count="$(bootc status --json 2>/dev/null | grep -o '"imageDigest"' | wc -l)"
  if [ "${count:-0}" -ge 2 ]; then
    ok "$count deployments present — one rollback is available"
  else
    todo "${count:-1} deployment(s): rollback becomes available after the first bootc upgrade"
  fi
else
  todo "bootc not available"
fi

# ------------------------------------------------------------------- summary
section "summary"
printf '  %d passed, %d failed, %d skipped, %d warned\n' "$pass" "$fail" "$skip" "$warned"
if [ "$fail" -gt 0 ]; then
  printf '  RESULT: FAIL\n' >&2
  exit 1
fi
printf '  RESULT: pass\n'
printf '\nNext, by hand (not scripted here):\n'
printf '  bootc upgrade && systemctl reboot   then re-run this script, then: bootc rollback\n'
printf '  kira update                         after an upgrade: rebuild bridge + panel from the new release\n'
printf '  kira verify                         check the images and containers against this release\n'
