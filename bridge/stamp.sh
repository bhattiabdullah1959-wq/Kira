#!/bin/sh
# stamp.sh — one hash over the bridge sources, for telling a stale container from a
# current one.
#
# The appliance never builds at boot: kira.service starts whatever images are in
# /var/lib/docker, and `kira update` is what replaces them. So a box can come out
# of `bootc upgrade` still running the previous bridge, and nothing in the running
# container says so. Timestamps cannot answer that — file mtimes inside a bootc
# image are build metadata, not source dates — so this compares content.
#
# Called from two places, on the same inputs:
#   the image build   bridge/Dockerfile, over the sources copied into /app
#   kira-acceptance   /usr/share/kira/bridge (the sources this release ships)
# The image records the hash in /usr/local/share/kira/sources.sha, so acceptance
# reads a recorded value instead of executing anything inside the container.
# Equal hashes mean the container was built from these sources; different ones
# mean it predates them, i.e. `kira update` has not run since the upgrade.
#
# Hashed: apt-pins.txt, requirements.lock and everything under kira_bridge/ — the
# files that decide what the bridge runs. Not hashed: the Dockerfile and the base
# image digest, which are not in the image to hash (a release that changes only
# the base digest is therefore not detected here; in practice the digest and the
# apt pins move in the same commit, see PROGRESS.md).
set -eu
cd "$(dirname "$0")"

{
  sha256sum apt-pins.txt requirements.lock
  find kira_bridge -type f ! -name '*.pyc' ! -path '*__pycache__*' -print0 \
    | LC_ALL=C sort -z \
    | xargs -0 -r sha256sum
} | sha256sum | cut -d' ' -f1
