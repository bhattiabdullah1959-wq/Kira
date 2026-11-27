#!/usr/bin/env bash
# Bash, not sh: `local` and `${id:0:12}` are bash features, and both callers are
# bash (kira, kira-acceptance). Saying so lets shellcheck read the file as what it
# is instead of reporting every `local` as undefined in POSIX.
#
# One definition of "is this box running the release it shipped with", shared by
# `kira verify`, `kira-acceptance` and `kira update` — the same code, so none of
# them can disagree about it.
#
# Ships at /usr/local/lib/kira/checks.sh (see appliance/Containerfile) and is
# sourced, never run. It prints nothing by itself and has no opinion about
# severity or wording: that stays with each caller, which is why the same fact is
# a FAIL from `kira verify` and a WARN from an acceptance run.
#
# Each function states one fact and prints "<status>\t<evidence>" on one line.
#
# What the box runs:
#
#   release_stamp IMAGE EXPECTED      ok | no-image | no-label | stale, <label>
#   release_container IMAGE CONTAINER ok | no-image | no-container | stale,
#                                     <tag-id>, <container-id>
#   release_state CONTAINER           ok | not-running | unknown, <state>
#
# Whether it works once assembled — the difference between a stack that started
# and an appliance that answers:
#
#   release_health URL                ok | no-curl | unhealthy, <curl's own words>
#   release_mount PATH                ok | not-mounted
#   release_owner PATH EXPECTED       ok | mismatch, <uid:gid>
#   release_perms FILE EXPECTED       ok | wrong, <mode>
#   release_secret VALUE              ok | empty
#
# The evidence is what the caller could not already know: a mode it never asked
# about, an owner it guessed at, curl's error text. A path or a key the caller
# passed in is not echoed back, and there are no "missing" statuses — every caller
# establishes the file exists before asking, so a branch for it would be dead code
# that looks like coverage.
#
# release_secret takes the value rather than reading .env: the parser lives in
# env.sh and is shared too, and this file has no business knowing where /etc/kira
# is. It never prints the value — a check that leaks a token into a log is worse
# than the fault it reports.
#
# EXPECTED is the hash to compare against, and it is not always "this release":
# `kira update` passes the hash it told compose to build, the other two pass one
# computed from the tree on disk. Taking it as a parameter is what lets one
# function serve all three, and splitting the facts is what lets a caller take
# only the ones it needs — update checks the stamp before `compose up` and the
# container after, never both at once.

release_stamp() { # release_stamp IMAGE EXPECTED
  local image="$1" expected="$2" label tag_id
  # A missing image is not an unlabelled one: without this the answer would read
  # "compose did not apply build.labels" for a box that simply never built.
  tag_id="$(docker image inspect -f '{{.Id}}' "$image" 2>/dev/null || true)"
  if [ -z "$tag_id" ]; then
    printf 'no-image\t\n'
    return
  fi
  label="$(docker image inspect -f '{{index .Config.Labels "kira.sources"}}' "$image" 2>/dev/null || true)"
  case "$label" in
    "" | "<no value>" | none) printf 'no-label\t%s\n' "$label" ;;
    "$expected") printf 'ok\t%s\n' "$label" ;;
    *) printf 'stale\t%s\n' "$label" ;;
  esac
}

release_container() { # release_container IMAGE CONTAINER
  local image="$1" container="$2" tag_id ctr_id status
  tag_id="$(docker image inspect -f '{{.Id}}' "$image" 2>/dev/null || true)"
  ctr_id="$(docker inspect -f '{{.Image}}' "$container" 2>/dev/null || true)"
  if [ -z "$tag_id" ]; then
    status=no-image
  elif [ -z "$ctr_id" ]; then
    status=no-container
  elif [ "$ctr_id" != "$tag_id" ]; then
    status=stale
  else
    status=ok
  fi
  printf '%s\t%s\t%s\n' "$status" "$tag_id" "$ctr_id"
}

release_state() { # release_state CONTAINER
  local container="$1" state status
  state="$(docker inspect -f '{{.State.Status}}' "$container" 2>/dev/null || true)"
  case "$state" in
    running) status=ok ;;
    "") status=unknown ;;
    *) status=not-running ;;
  esac
  printf '%s\t%s\n' "$status" "$state"
}

# Is the bridge actually answering? curl -f makes an HTTP error a failure rather
# than content, and both streams are kept: "connection refused" and "503" are
# different findings and the caller should print which one it got.
release_health() { # release_health URL
  local url="$1" why
  if ! command -v curl >/dev/null 2>&1; then
    printf 'no-curl\t\n'
    return
  fi
  if why="$(curl -fsS --max-time 5 "$url" 2>&1 >/dev/null)"; then
    printf 'ok\t%s\n' "$url"
  else
    printf 'unhealthy\t%s\n' "$(printf '%s' "$why" | tr '\n' ' ' | cut -c1-160)"
  fi
}

release_mount() { # release_mount PATH
  if mountpoint -q "$1" 2>/dev/null; then
    printf 'ok\n'
  else
    printf 'not-mounted\n'
  fi
}

# Ownership is a fact about the containers, not the files: they run as PUID:PGID,
# so a root-owned directory under the media root is a write failure waiting to
# happen even though every file in it looks fine.
release_owner() { # release_owner PATH EXPECTED — EXPECTED is uid:gid
  local path="$1" expected="$2" actual
  actual="$(stat -c '%u:%g' "$path" 2>/dev/null || true)"
  if [ "$actual" = "$expected" ]; then
    printf 'ok\t%s\n' "$actual"
  else
    printf 'mismatch\t%s\n' "${actual:-?}"
  fi
}

release_perms() { # release_perms FILE EXPECTED — octal mode, e.g. 600
  local file="$1" expected="$2" mode
  mode="$(stat -c '%a' "$file" 2>/dev/null || true)"
  if [ "$mode" = "$expected" ]; then
    printf 'ok\t%s\n' "$mode"
  else
    printf 'wrong\t%s\n' "${mode:-?}"
  fi
}

# Presence only. An empty KIRA_TOKEN locks the bridge out of its own panel, and an
# empty HASS_TOKEN leaves the house unreachable — both are "the box is assembled
# and useless" rather than "assembled".
release_secret() { # release_secret VALUE
  if [ -n "$1" ]; then
    printf 'ok\n'
  else
    printf 'empty\n'
  fi
}

# The hash of the sources this box ships for one service, or nothing if they
# cannot be hashed (a broken tree is a finding, not a crash).
release_sources_hash() { # release_sources_hash TREE
  sh "$1/stamp.sh" 2>/dev/null || true
}

# Image IDs are 64 hex characters; every caller prints a prefix of one. Truncating
# here as well keeps the three reports reading the same.
release_short() { # release_short ID
  local id="${1#sha256:}"
  printf '%s' "${id:0:12}"
}
