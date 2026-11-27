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
# Called from two places, over the same tree:
#   kira update       before `docker compose build`, which carries the value into
#                     the image as the kira.sources label (compose build.labels)
#   kira-acceptance   /usr/share/kira/bridge (the sources this release ships)
# Equal values mean the image was built from these sources; different ones mean it
# predates them, i.e. `kira update` has not run since the upgrade.
#
# Hashed: the Dockerfile - which is also where the base image digest lives, so a
# base bump is a stamp change - plus apt-pins.txt, requirements.lock and
# everything under kira_bridge/: the files that decide what the bridge runs.
# The hash covers the whole Dockerfile, so any edit to it (a new RUN, an ENV, a
# changed COPY) moves the stamp, not only the FROM line.
set -eu
cd "$(dirname "$0")"

{
  sha256sum Dockerfile apt-pins.txt requirements.lock
  find kira_bridge -type f ! -name '*.pyc' ! -path '*__pycache__*' -print0 \
    | LC_ALL=C sort -z \
    | xargs -0 -r sha256sum
} | sha256sum | cut -d' ' -f1
