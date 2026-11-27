#!/bin/sh
# stamp.sh — one hash over the panel sources, for telling a stale container from a
# current one.
#
# The appliance never builds at boot: kira.service starts whatever images are in
# /var/lib/docker, and `kira update` is what replaces them. So a box can come out
# of `bootc upgrade` still serving the previous panel, and nothing in the running
# container says so. Timestamps cannot answer that — file mtimes inside a bootc
# image are build metadata, not source dates — so this compares content.
#
# Called from two places, over the same tree:
#   kira update       before `docker compose build`, which carries the value into
#                     the image as the kira.sources label (compose build.labels)
#   kira-acceptance   /usr/share/kira/kira-core (the sources this release ships)
# Equal values mean the image was built from these sources; different ones mean it
# predates them, i.e. `kira update` has not run since the upgrade.
#
# Hashed: the Dockerfile (its FROM line is the node/nginx base, so a base bump is
# a stamp change) and the files that decide what the panel serves — package.json
# and its lock, the HTML entry, the build configs, nginx.conf and the container
# entrypoint, plus src/, public/ and docker-entrypoint.d/. Not hashed:
# node_modules, dist/, the e2e tests and their configs, which either are rebuilt
# or never reach the box.
set -eu
cd "$(dirname "$0")"

{
  sha256sum Dockerfile package.json package-lock.json index.html tsconfig.json \
            vite.config.ts postcss.config.js tailwind.config.js nginx.conf
  for d in src public docker-entrypoint.d; do
    [ -d "$d" ] || continue
    find "$d" -type f -print0 | LC_ALL=C sort -z | xargs -0 -r sha256sum
  done
} | sha256sum | cut -d' ' -f1
