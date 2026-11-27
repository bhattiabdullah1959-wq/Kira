#!/bin/sh
# One definition of "is this box running the release it shipped with", shared by
# `kira verify` and `kira-acceptance` — the same code, so the two cannot disagree
# about whether a box is stamped.
#
# Ships at /usr/local/lib/kira/checks.sh (see appliance/Containerfile) and is
# sourced, never run. It prints nothing by itself and has no opinion about
# severity: that stays with each caller, which is why the failure of one is a
# FAIL and the failure of the other a WARN.
#
#   release_status IMAGE CONTAINER TREE
#
# prints one tab-separated line:
#
#   <stamp> <container> <state> <shipped> <label> <tag-id> <container-id> <state-name>
#
# stamp       ok      the image carries this release's hash
#             no-label  no kira.sources label (or "none"): compose never applied it
#             stale   a different hash: built from other sources
#             no-hash the shipped tree could not be hashed, so nothing to compare
# container   ok      the container runs the image its tag points at
#             no-image     the tag does not exist locally
#             no-container the container does not exist (or cannot be inspected)
#             stale   the container runs some other image
# state       ok | not-running | unknown
#
# Callers read the line with `IFS=$'\t' read -r ...` and word it their own way;
# the verdicts above are the part that must not diverge.

release_status() { # release_status IMAGE CONTAINER TREE
  local image="$1" container="$2" tree="$3"
  local shipped label tag_id ctr_id state stamp container_s state_s

  shipped="$(sh "$tree/stamp.sh" 2>/dev/null || true)"
  label="$(docker image inspect -f '{{index .Config.Labels "kira.sources"}}' "$image" 2>/dev/null || true)"
  tag_id="$(docker image inspect -f '{{.Id}}' "$image" 2>/dev/null || true)"
  ctr_id="$(docker inspect -f '{{.Image}}' "$container" 2>/dev/null || true)"
  state="$(docker inspect -f '{{.State.Status}}' "$container" 2>/dev/null || true)"

  if [ -z "$shipped" ]; then
    stamp=no-hash
  elif [ -z "$label" ] || [ "$label" = "<no value>" ] || [ "$label" = none ]; then
    stamp=no-label
  elif [ "$label" = "$shipped" ]; then
    stamp=ok
  else
    stamp=stale
  fi

  if [ -z "$tag_id" ]; then
    container_s=no-image
  elif [ -z "$ctr_id" ]; then
    container_s=no-container
  elif [ "$ctr_id" != "$tag_id" ]; then
    container_s=stale
  else
    container_s=ok
  fi

  case "$state" in
    running) state_s=ok ;;
    "")      state_s=unknown ;;
    *)       state_s=not-running ;;
  esac

  printf '%s\t%s\t%s\t%s\t%s\t%s\t%s\t%s\n' \
    "$stamp" "$container_s" "$state_s" "$shipped" "$label" "$tag_id" "$ctr_id" "$state"
}

# Image IDs are 64 hex characters; every caller prints a prefix of one. Truncating
# here as well keeps the two reports reading the same.
release_short() { # release_short ID
  local id="${1#sha256:}"
  printf '%s' "${id:0:12}"
}
