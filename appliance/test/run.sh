#!/usr/bin/env bash
# appliance/test/run.sh — do `kira verify`, `kira-acceptance` and `kira update`
# agree about what a box is running?
#
# All three ask appliance/checks.sh the same questions, and the whole point of
# that file is that no two of them can answer differently. That is exactly the
# kind of agreement that rots silently: a caller drifts, its copy of the
# comparison keeps working, and the two commands only disagree on a box nobody is
# looking at. So the questions are asked here against a stub engine, for every
# state a box can be in, and each command's verdict is asserted.
#
#   ./run.sh        silent when everything agrees; prints what disagreed when
#                   something does, and keeps the prepared state as evidence
#   make check      runs this too
#
# Nothing here needs an engine, root, or a build: appliance/test/bin/docker
# answers from files. Nothing is written outside a temporary directory.
#
# The scenarios deliberately separate "the build produced a new image" from "the
# container was recreated". An earlier hand-run suite seeded the container with
# the new image, which made those two indistinguishable — the "compose left it in
# place" case then passed by accident, and with it a rule that had never held.

set -uo pipefail

here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
repo=$(cd "$here/../.." && pwd)
work=$(mktemp -d "${TMPDIR:-/tmp}/kira-check.XXXXXX")
# A passing run leaves nothing behind. A failing one keeps the prepared state —
# the rewritten scripts, the stub files, prepare's log — because that is the
# evidence, and deleting it is how a mystery becomes a guess.
trap 'if [ "${fails:-0}" -eq 0 ]; then rm -rf "$work"; else echo "run.sh: kept $work" >&2; fi' EXIT

stub=$work/stub
export DOCKER_STUB_DIR=$stub
export PATH="$here/bin:$PATH"

k=$work/bin/kira
a=$work/bin/kira-acceptance
mkdir -p "$work/bin" "$work/state" "$work/conf" "$work/srv/media" \
  "$work/share/kira/compose/ai-box" "$work/share/kira/defaults"

# The same layout the Containerfile installs into /usr/share/kira, because the
# scripts read the compose file and the config templates from there.
cp "$repo/compose/ai-box/docker-compose.yml" "$work/share/kira/compose/ai-box/"
cp -R "$repo/config/." "$work/share/kira/defaults/"
cp "$repo/.env.example" "$work/share/kira/defaults/.env.example"
cp -R "$repo/bridge" "$work/share/kira/bridge"
cp -R "$repo/kira-core" "$work/share/kira/kira-core"

# Test values only: no secret from any real deployment appears in this repo.
# The ports are named once and used twice — in the .env the report reads and in
# the list of URLs the curl stub will answer — so the stub cannot be lenient
# about a URL the report no longer asks for.
bridge_port=8787
panel_port=8088
ha_host=127.0.0.1
cat >"$work/conf/.env" <<EOF
KIRA_TOKEN=test-token
KIRA_HERMES_KEY=test-key
KIRA_RESEARCH_KEY=test-research-key
SEARXNG_SECRET=test-secret
PUID=$(id -u)
PGID=$(id -g)
KIRA_MEDIA_ROOT=$work/srv/media
BRIDGE_PORT=$bridge_port
DASHBOARD_PORT=$panel_port
HA_HOST=$ha_host
HASS_TOKEN=test-token
EOF
chmod 600 "$work/conf/.env"

# What the stubs are allowed to answer. Each stub exits 2 on anything outside its
# list, because a stub that answers anything makes every wrong URL, unit name and
# argument pass.
export STUB_URLS="http://127.0.0.1:$bridge_port/healthz http://127.0.0.1:$bridge_port/v1/chat/completions http://127.0.0.1:$panel_port/ http://$ha_host:8123/api/ http://127.0.0.1:11434/api/generate http://127.0.0.1:11434/api/tags"
export STUB_MEDIA="$work/srv/media"

# The scripts hardcode /usr/share/kira and friends; redirect the copies, and
# refuse to run if the redirect stops matching, because a silently unrewritten
# copy would test the host instead of the tree.
rewrite() { # rewrite SCRIPT DEST
  sed -e "s#^\. /usr/local/lib/kira/env.sh#. $repo/appliance/env.sh#" \
    -e "s#^\. /usr/local/lib/kira/checks.sh#. $repo/appliance/checks.sh#" \
    -e "s#/usr/share/kira#$work/share/kira#g" \
    -e "s#/var/lib/kira#$work/state#g" \
    -e "s#/etc/kira#$work/conf#g" \
    "$repo/appliance/$1" >"$2" || return 1
  chmod +x "$2"
}
if ! { rewrite kira "$k" && rewrite acceptance.sh "$a"; }; then
  echo "run.sh: could not prepare the scripts" >&2
  exit 2
fi
for p in "$k" "$a"; do
  grep -qF ". $repo/appliance/checks.sh" "$p" ||
    {
      echo "run.sh: $p does not source checks.sh after rewriting" >&2
      exit 2
    }
  grep -qF "$work/share/kira" "$p" ||
    {
      echo "run.sh: $p still points at /usr/share/kira" >&2
      exit 2
    }
done

# The acceptance report checks what preparation produces — rendered hermes config,
# seeded frigate config, the four media directories. Doing it for real is both
# less code than faking it and keeps `kira prepare` inside the suite.
"$k" prepare >"$work/prepare.log" 2>&1 || {
  echo "run.sh: kira prepare failed:" >&2
  sed 's/^/    /' "$work/prepare.log" >&2
  exit 2
}

hex() { printf "$1%.0s" {1..64}; }
IMG_B="sha256:$(hex 1)"
IMG_P="sha256:$(hex 2)"
IMG_X="sha256:$(hex 9)" # the two services that run pinned images, never rebuilt
OLD="sha256:$(hex a)"
BR="$(sh "$work/share/kira/bridge/stamp.sh")"
PA="$(sh "$work/share/kira/kira-core/stamp.sh")"
[ -n "$BR" ] && [ -n "$PA" ] || {
  echo "run.sh: the source trees did not hash" >&2
  exit 2
}

# --- engine state ----------------------------------------------------------
stub_reset() {
  rm -rf "$stub"
  mkdir -p "$stub"
}
image() { printf '%s\n' "$2" >"$stub/img.$1"; }
label() { printf '%s\n' "$2" >"$stub/label.$1"; }
container() { printf '%s\n' "$2" >"$stub/ctr.$1"; }
status() { printf '%s\n' "$2" >"$stub/state.$1"; }
flag() { : >"$stub/$1"; }
healthy() {
  image kira-ai-bridge "$IMG_B"
  label kira-ai-bridge "$BR"
  container kira-bridge "$IMG_B"
  image kira-ai-kira-core "$IMG_P"
  label kira-ai-kira-core "$PA"
  container kira-core "$IMG_P"
  # ollama and hermes run pinned images that kira update never touches; the
  # acceptance report expects all four containers to exist.
  container kira-ollama "$IMG_X"
  container kira-hermes "$IMG_X"
}

# --- assertions ------------------------------------------------------------
fails=0
scenarios=0
reported=0
name=
out=
rc=0
bad() {
  printf '  FAIL  %s: %s\n' "$name" "$*" >&2
  fails=$((fails + 1))
  # The assertion says what was expected; the command's own FAIL/WARN lines say
  # what happened. Printed once per run, not once per failed assertion.
  if [ "$reported" = 0 ]; then
    printf '%s\n' "$out" | grep -E '^ +(FAIL|WARN) ' | sed 's/^ */        /' >&2
    reported=1
  fi
  return 0
}
run_cmd() {
  scenarios=$((scenarios + 1))
  reported=0
  out=$("$@" 2>&1)
  rc=$?
  # Every report truncates image IDs on purpose: 8 characters for a hash, 12 for
  # an ID. A full one appearing means a caller stopped using release_short.
  printf '%s\n' "$out" | grep -qE '\b[0-9a-f]{64}\b' &&
    bad "printed a full 64-character image ID"
  return 0
}
want_rc() { [ "$rc" = "$1" ] || bad "exit $rc, wanted $1"; }
want() { case "$out" in *"$1"*) ;; *) bad "output does not mention: $1" ;; esac }
want_not() { case "$out" in *"$1"*) bad "output should not mention: $1" ;; esac }
want_n() { # want_n WHAT PATTERN COUNT
  local n
  n=$(printf '%s\n' "$out" | grep -cE "$2")
  [ "$n" = "$3" ] || bad "$1: $n, wanted $3"
}

# For --json: the document itself must be the only thing on stdout, so stderr is
# dropped rather than merged.
run_stdout() {
  scenarios=$((scenarios + 1))
  reported=0
  out=$("$@" 2>/dev/null)
  rc=$?
  return 0
}

# run.sh writes its own .env above, so a key the shipped example has may not be in
# it. Replace-or-append, then assert the edit landed: a sed that matches nothing is
# the quiet way a test can end up asserting a value it never set.
set_key() { # set_key KEY VALUE
  if grep -q "^$1=" "$work/conf/.env"; then
    sed -i "s|^$1=.*|$1=$2|" "$work/conf/.env"
  else
    printf '%s=%s\n' "$1" "$2" >>"$work/conf/.env"
  fi
  grep -q "^$1=$2$" "$work/conf/.env" || {
    echo "run.sh: could not set $1 in .env" >&2
    exit 2
  }
}

# ==========================================================================
# kira verify — one PASS/FAIL line per fact, exit 1 if anything is off
# ==========================================================================

name="verify: everything matches"
stub_reset
healthy
run_cmd "$k" verify
want_rc 0
want_n "PASS lines" '^PASS' 12
want_n "FAIL lines" '^FAIL' 0
want "all checks passed"

name="verify: bridge image carries no stamp"
stub_reset
healthy
label kira-ai-bridge none
run_cmd "$k" verify
want_rc 1
want_n "PASS lines" '^PASS' 11
want_n "FAIL lines" '^FAIL' 1
want "carries no kira.sources label"

name="verify: bridge image predates the release"
stub_reset
healthy
label kira-ai-bridge deadbeef
run_cmd "$k" verify
want_rc 1
want_n "PASS lines" '^PASS' 11
want_n "FAIL lines" '^FAIL' 1
want "is stamped deadbeef…"
want "but this release hashes to"

name="verify: container runs the previous image"
stub_reset
healthy
container kira-bridge "$OLD"
run_cmd "$k" verify
want_rc 1
want_n "PASS lines" '^PASS' 11
want_n "FAIL lines" '^FAIL' 1
want "runs aaaaaaaaaaaa…"
want "but kira-ai-bridge is"

name="verify: container is gone"
stub_reset
healthy
rm -f "$stub/ctr.kira-bridge"
run_cmd "$k" verify
want_rc 1
want_n "PASS lines" '^PASS' 10
want_n "FAIL lines" '^FAIL' 2
want "does not exist — the stack is not running"
want "state is 'unknown'"

name="verify: container exists but stopped"
stub_reset
healthy
status kira-bridge exited
run_cmd "$k" verify
want_rc 1
want_n "PASS lines" '^PASS' 11
want_n "FAIL lines" '^FAIL' 1
want "state is 'exited', not running"

name="verify: image was never built"
stub_reset
healthy
rm -f "$stub/img.kira-ai-bridge"
run_cmd "$k" verify
want_rc 1
want_n "PASS lines" '^PASS' 9
want_n "FAIL lines" '^FAIL' 1
# The absent image is one finding with the right cause, not a missing label.
want "is not a known image"
want_not "did not apply build.labels"

# --------------------------------------------------------------------------
# assembled is not working — the three checks that used to be acceptance-only
# --------------------------------------------------------------------------
# A box can carry the right stamp, run the right container and still answer
# nothing: the bridge up with a dead dependency, the 4 TB disk never attached,
# a secret the boot never generated. Those are the failures `kira verify` is
# meant to catch unattended, so each one is a verdict here.

name="verify: the bridge answers but is unhealthy"
stub_reset
healthy
flag health-fail
run_cmd "$k" verify
want_rc 1
want_n "PASS lines" '^PASS' 11
want_n "FAIL lines" '^FAIL' 1
want "bridge is not answering on :$bridge_port/healthz"
want "503"

name="verify: the media disk was never attached"
stub_reset
healthy
flag no-mount
run_cmd "$k" verify
want_rc 1
want_n "PASS lines" '^PASS' 9
want_n "FAIL lines" '^FAIL' 1
want "is not a mount point"
want "attach the disk"

name="verify: a media directory is missing"
stub_reset
healthy
rmdir "$work/srv/media/drop"
run_cmd "$k" verify
want_rc 1
want_n "PASS lines" '^PASS' 11
want_n "FAIL lines" '^FAIL' 1
want "media: missing under"
want "drop"
mkdir -p "$work/srv/media/drop"

name="verify: media directories have the wrong owner"
stub_reset
healthy
set_key PUID 4242
run_cmd "$k" verify
want_rc 1
want_n "PASS lines" '^PASS' 11
want_n "FAIL lines" '^FAIL' 1
want "media: wrong owner:"
want "expected 4242:$(id -g)"
set_key PUID "$(id -u)"

name="verify: a required secret is empty"
stub_reset
healthy
set_key KIRA_RESEARCH_KEY ""
run_cmd "$k" verify
want_rc 1
want_n "PASS lines" '^PASS' 11
want_n "FAIL lines" '^FAIL' 1
want "secrets: empty in"
want "KIRA_RESEARCH_KEY"
set_key KIRA_RESEARCH_KEY test-research-key

name="verify: the secrets file is readable by everyone"
stub_reset
healthy
chmod 644 "$work/conf/.env"
run_cmd "$k" verify
want_rc 1
want_n "PASS lines" '^PASS' 11
want_n "FAIL lines" '^FAIL' 1
want "mode is 644, expected 600"
chmod 600 "$work/conf/.env"

# --json is for whatever watches the box from outside: one document on stdout,
# nothing else, and the same exit code the human report gives.
name="verify --json: a healthy box is one document"
stub_reset
healthy
run_stdout "$k" verify --json
want_rc 0
want '"ok": true'
want '"checked": 12'
want '"failed": 0'
want_not "PASS"
printf '%s' "$out" | python3 -c 'import json,sys; d=json.load(sys.stdin); assert d["ok"] is True and d["checked"] == 12 and d["failed"] == 0, d' ||
  bad "stdout is not the documented JSON document"

name="verify --json: a fault is reported in the document and the exit code"
stub_reset
healthy
flag no-mount
run_stdout "$k" verify --json
want_rc 1
want '"ok": false'
want '"failed": 1'
want_not "PASS"
printf '%s' "$out" | python3 -c 'import json,sys; d=json.load(sys.stdin); assert d["ok"] is False and d["failed"] == 1, d' ||
  bad "stdout is not the documented JSON document"

name="verify: an unknown option is refused"
run_cmd "$k" verify --frobnicate
want_rc 1
want "usage: kira verify [--json]"

# This is why release_perms has no "missing" status: verify refuses to start
# without a .env, so every check after the guard may assume the file exists. The
# guard was doing that job untested.
name="verify: no .env at all stops before any check"
mv "$work/conf/.env" "$work/conf/.env.away"
run_cmd "$k" verify
mv "$work/conf/.env.away" "$work/conf/.env"
want_rc 1
want "is missing; run: kira prepare"
want_not "PASS"

# ==========================================================================
# kira-acceptance — the same verdicts, softened to warnings, never a failure
# ==========================================================================

name="acceptance: everything matches"
stub_reset
healthy
run_cmd "$a"
want_rc 0
want "RESULT: pass"
want "0 failed"
want "0 warned"
want "image was built from the sources this release ships"
want "runs the image its tag points at"
# Positive assertions, not just "nothing failed": these are the lines the mountpoint
# and systemctl stubs have to produce, so a stub asked something it does not model
# turns a PASS into a SKIP or a FAIL here instead of passing quietly.
want "is a mount point"
want "kira.service is enabled"
want "systemd reached running"

name="acceptance: bridge image carries no stamp"
stub_reset
healthy
label kira-ai-bridge none
run_cmd "$a"
want_rc 0
want "RESULT: pass"
want "0 failed"
want "1 warned"
want "carries no source stamp"
want "run: kira update"

name="acceptance: panel image predates the release"
stub_reset
healthy
label kira-ai-kira-core deadbeef
run_cmd "$a"
want_rc 0
want "RESULT: pass"
want "0 failed"
want "1 warned"
want "predates the shipped sources"
want "run: kira update"

name="acceptance: panel container runs the previous image"
stub_reset
healthy
container kira-core "$OLD"
run_cmd "$a"
want_rc 0
want "RESULT: pass"
want "0 failed"
want "1 warned"
want "while kira-ai-kira-core is"
want "run: kira update"

name="acceptance: panel container is gone"
stub_reset
healthy
rm -f "$stub/ctr.kira-core"
run_cmd "$a"
want_rc 0
want "RESULT: pass"
want "0 failed"
want "0 warned"
want "does not exist, so its image cannot be compared"

name="acceptance: panel image was never built"
stub_reset
healthy
rm -f "$stub/img.kira-ai-kira-core"
run_cmd "$a"
want_rc 0
want "RESULT: pass"
want "0 failed"
want "0 warned"
want "does not exist, so nothing can be compared"

# ==========================================================================
# kira update — same facts, but a miss stops before the stack is touched
# ==========================================================================

name="update: rebuild replaces both containers"
stub_reset
run_cmd "$k" update
want_rc 0
want "image stamped"
want "read back from"
want "runs the image just built"
want "stack restarted from the rebuilt images"

name="update: build fails, containers untouched"
stub_reset
flag build-fail
run_cmd "$k" update
want_rc 1
want "build failed — the running containers were left untouched"

name="update: compose leaves the old container in place"
stub_reset
container kira-bridge "$OLD"
flag norecreate-bridge
run_cmd "$k" update
want_rc 1
want "runs aaaaaaaaaaaa…"
want "not the image this release built"
want "--force-recreate bridge"

name="update: no container after a successful compose up"
stub_reset
flag absent-panel
run_cmd "$k" update
want_rc 1
want "does not exist (or could not be inspected) after compose up returned 0"

name="update: the build lost the stamp"
stub_reset
flag badlabel
run_cmd "$k" update
want_rc 1
want "is stamped 'deadbeef'"
want "where this release's sources hash to"
want_not "stack restarted"

name="update: container has the new image but is not up"
stub_reset
status kira-bridge exited
run_cmd "$k" update
want_rc 0
want "has the image just built but its state is 'exited'"

# ==========================================================================
# The agreement itself: two defects, one engine state, three commands
# ==========================================================================

name="agreement: verify and acceptance find the same two defects"
stub_reset
healthy
label kira-ai-bridge deadbeef
container kira-core "$OLD"
run_cmd "$k" verify
want_rc 1
want_n "verify FAIL lines" '^FAIL' 2
want "is stamped deadbeef…"
want "but kira-ai-kira-core is"
run_cmd "$a"
want_rc 0
want_n "acceptance FAIL lines" '^FAIL' 0
want "2 warned"
want "predates the shipped sources"
want "while kira-ai-kira-core is"

# ==========================================================================
# kira's own verbs: the usage line, and `models` against a stub engine
# ==========================================================================
# Placed before the prepare runs below, so `.env` is still the suite's own and the
# model names are the code's defaults rather than whatever a scenario just set.

name="kira: no subcommand prints the usage line"
stub_reset
run_cmd "$k"
want_rc 1
want "usage: kira {prepare|models|update|verify}"

name="kira: an unknown subcommand prints the same usage line"
stub_reset
run_cmd "$k" frobnicate
want_rc 1
want "usage: kira {prepare|models|update|verify}"

name="models: pulls, builds and reports both models"
stub_reset
healthy
run_cmd "$k" models
want_rc 0
want "pulling hermes3"                      # the base image, untagged
want "creating hermes3:8b-64k with num_ctx" # the 64k build from the Modelfile
want "pulling qwen2.5vl:7b"
want "models ready: hermes3:8b-64k, qwen2.5vl:7b"
want_not "warm-up request failed"

name="models: a failed vision pull warns and still finishes"
stub_reset
healthy
flag "fail-pull.qwen2.5vl:7b"
run_cmd "$k" models
want_rc 0
want "vision model pull failed"
want "models ready: hermes3:8b-64k"

name="models: a failed warm-up warns and still finishes"
stub_reset
healthy
flag "fail-warmup"
run_cmd "$k" models
want_rc 0
want "warm-up request failed"
want "models ready: hermes3:8b-64k"

# ==========================================================================
# kira prepare — a second boot must not undo what the first one made
# ==========================================================================
# Setup already ran prepare once, so these are the runs every boot repeats. Two
# different promises, deliberately separated:
#
#   preserved — the secrets and the files the operator may edit. A regenerated
#               token locks the bridge out of its own configuration, and a
#               reseeded alias file throws away their vocabulary.
#   rewritten — the rendered config and hermes's .env are *derived*, and
#               prepare's own comment says so ("written from the current .env
#               every boot, so adding HASS_TOKEN later takes effect"). Pinning
#               them to stay byte-identical would pin the bug, so the test asks
#               for identical output while the inputs are unchanged, and for the
#               new value to arrive after the input changes.

name="prepare: a second run keeps secrets and local edits"
stub_reset
set_key KIRA_TOKEN hand-written-token
printf '# a local alias edit\n' >>"$work/conf/aliases.yaml"
cfg_before=$(sha256sum <"$work/state/hermes/config.yaml")
henv_before=$(sha256sum <"$work/state/hermes/.env")
run_cmd "$k" prepare
want_rc 0
want_not "generated"               # every secret was already present
want_not "created $work/conf/.env" # no envelope rebuilt from the example
want_not "seeded $work/conf/aliases.yaml"
grep -q '^KIRA_TOKEN=hand-written-token$' "$work/conf/.env" ||
  bad "KIRA_TOKEN was regenerated: the hand-written value is gone"
grep -qF '# a local alias edit' "$work/conf/aliases.yaml" ||
  bad "conf/aliases.yaml was overwritten"
[ "$cfg_before" = "$(sha256sum <"$work/state/hermes/config.yaml")" ] ||
  bad "rendered config changed although nothing it derives from did"
[ "$henv_before" = "$(sha256sum <"$work/state/hermes/.env")" ] ||
  bad "hermes .env changed although the .env it is built from did not"

# The reason hermes's .env is rebuilt every boot, quoted from the function: adding
# HASS_TOKEN later has to take effect on the next boot. This is that sentence as a
# test — a token rotated in .env must reach the file hermes reads.
name="prepare: a rotated HASS_TOKEN reaches hermes's environment"
set_key HASS_TOKEN test-token-rotated
run_cmd "$k" prepare
want_rc 0
want_not "generated"
grep -q '^HASS_TOKEN=test-token-rotated$' "$work/state/hermes/.env" ||
  bad "hermes .env still carries the previous HASS_TOKEN"
grep -q '^HASS_TOKEN=test-token$' "$work/state/hermes/.env" &&
  bad "hermes .env still has the old token as well as the new one"

name="prepare: a changed .env reaches the rendered config"
set_key KIRA_BRAIN_MODEL test-brain-64k
run_cmd "$k" prepare
want_rc 0
grep -q 'test-brain-64k' "$work/state/hermes/config.yaml" ||
  bad "the new KIRA_BRAIN_MODEL did not reach the rendered config"
grep -q '^KIRA_TOKEN=hand-written-token$' "$work/conf/.env" ||
  bad "re-rendering also regenerated the token"

# ==========================================================================
# The stubs themselves: a guard that nothing runs is only a comment
# ==========================================================================
# Each stub must exit 2 on a call it does not model. The verdict runs above only
# make modelled calls, so nothing else would notice a deleted guard; over-strict
# stubs are caught by those same runs, which need their answers.
#
# One case per dispatch layer an appliance call goes through. envsubst is absent
# on purpose: it is a filter, every input is valid, and there is no "does not
# model" to refuse.
guard() { # guard STUB ARGS...
  local stub="$1"
  shift
  name="guard: $stub refuses '$*'"
  run_cmd "$here/bin/$stub" "$@"
  want_rc 2
}

# Grouped by stub: docker has seven because it has seven ways in (command,
# compose verb, two inspect formats, and exec's service, program and action);
# every other stub has one. The arguments themselves say what is not modelled, so
# only the case that could pass for the wrong reason carries a note.
guard docker ps
guard docker compose logs kira-bridge
guard docker image inspect -f '{{.RepoTags}}' kira-ai-bridge
guard docker inspect -f '{{.Name}}' kira-bridge
guard docker compose exec -T redis ollama pull hermes3
guard docker compose exec -T ollama python -V
guard docker compose exec -T ollama ollama rm hermes3

# curl refuses in four places: no URL, an unmodelled URL, an unmodelled flag and an
# unmodelled write-out. The flag case gets an allowed URL because the stub parses
# flags first — a refused URL would hide whether the flag guard still exists. The
# no-URL case pins the contract, not a branch: with that branch gone the URL check
# answers the same way, and only the message on stderr differs.
guard curl
guard curl http://127.0.0.1:9999/
guard curl -I "http://127.0.0.1:$bridge_port/healthz"
guard curl -w '%{errormsg}' "http://127.0.0.1:$bridge_port/healthz"

# One line each, one branch each.
guard systemctl is-enabled nginx.service
guard bootc status --verbose
guard mountpoint -q /mnt/elsewhere
guard nvidia-smi --query-gpu=name

# ==========================================================================
if [ "$fails" -eq 0 ]; then
  printf 'test: ok — %s runs against the stub engine, no verdict disagreed\n' "$scenarios"
  exit 0
fi
printf 'test: FAILED — %s wrong verdict(s) across %s stub runs\n' "$fails" "$scenarios" >&2
exit 1
