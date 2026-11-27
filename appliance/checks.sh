#!/bin/sh
# One definition of "is this box running the release it shipped with", shared by
# `kira verify`, `kira-acceptance` and `kira update` — the same code, so none of
# them can disagree about it.
#
# Ships at /usr/local/lib/kira/checks.sh (see appliance/Containerfile) and is
# sourced, never run. It prints nothing by itself and has no opinion about
# severity or wording: that stays with each caller, which is why the same fact is
# a FAIL from `kira verify` and a WARN from an acceptance run.
#
# Three facts, three functions. Each prints "<status>\t<evidence>" on one line:
#
#   release_stamp IMAGE EXPECTED      ok | no-image | no-label | stale, <label>
#   release_container IMAGE CONTAINER ok | no-image | no-container | stale,
#                                     <tag-id>, <container-id>
#   release_state CONTAINER           ok | not-running | unknown, <state>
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
    ""|"<no value>"|none) printf 'no-label\t%s\n' "$label" ;;
    "$expected")          printf 'ok\t%s\n' "$label" ;;
    *)                    printf 'stale\t%s\n' "$label" ;;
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
    "")      status=unknown ;;
    *)       status=not-running ;;
  esac
  printf '%s\t%s\n' "$status" "$state"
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
