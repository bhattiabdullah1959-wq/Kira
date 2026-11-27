# KIRA bridge — the router between Home Assistant Assist and Hermes Agent.
#
# The base image is pinned by digest as well as by tag. `3.12-slim` is a moving pointer:
# it is rebuilt for every Python 3.12 patch and every Debian slim rebuild, so two builds of
# this same commit could lay the interpreter on a different OS layer. The digest below fixes
# the image index that was audited on 2026-11-27 — Python 3.12.16 on Debian slim, created
# 2026-11-24 — which is what makes the OS layer as fixed as requirements.lock makes the
# Python layer. It is the index digest, not the amd64 one, so the same line still resolves
# on an arm64 builder; amd64 is sub-manifest
# sha256:4a68d3169325c47e1bafbb86425220f03fbdff6f079a419e8d39407183288217.
#
# To bump: resolve the new digest, then change this line and the pin table in PROGRESS.md in
# the same commit. A wrong digest is refused (404), a stale one is not — so bump on purpose.
#   TOKEN=$(curl -fsS "https://auth.docker.io/token?service=registry.docker.io&scope=repository:library/python:pull" \
#     | python3 -c 'import json,sys;print(json.load(sys.stdin)["token"])')
#   curl -fsSI -H "Authorization: Bearer $TOKEN" \
#     -H 'Accept: application/vnd.oci.image.index.v1+json' \
#     https://registry-1.docker.io/v2/library/python/manifests/3.12-slim | grep -i docker-content-digest
FROM python:3.12-slim@sha256:191083cdf6c7bda8c76158983163ead5d5cf7b77cf3033e805bb0f5296f51b4b

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /app

# Installed from the hashed lock, not from the ranges in requirements.txt: the lock
# names every transitive package, so two builds of this Dockerfile get the same
# fastapi/starlette/pydantic set, and a wheel whose hash does not match cannot install.
# Regenerate after editing requirements.txt (pip-tools 7.7.0, Python 3.12 — the same
# version as this base image):
#   pip-compile --generate-hashes --output-file=requirements.lock requirements.txt
#   pip-compile --generate-hashes --output-file=requirements-dev.lock requirements-dev.txt
COPY requirements.lock ./
# apt-pins.txt stays in the image so this build's pins are readable from inside
# the container. stamp.sh runs during the build (further down) to record which
# sources the image came from; kira-acceptance compares that record with the tree
# the appliance ships.
COPY apt-pins.txt ./
COPY stamp.sh ./stamp.sh
# ffprobe validates imported audio; yt-dlp (YouTube search metadata for the music
# router and the read-only YouTube skill) is a Python dependency and is in the lock.
# Neither downloads audio.
#
# The apt layer is pinned to snapshot.debian.org, not to a rolling mirror. The base
# image's own /etc/apt/sources.list.d/debian.sources records 20261123T000000Z as the
# snapshot it was built from, and these stanzas hold the build to exactly that; the names
# travel in the URI. apt-pins.txt then lists ffmpeg and every package apt resolved for it
# at exact `=` versions, so a changed archive, a yanked version or a dependency reshuffle
# fails the build instead of quietly producing a different image.
#
# Check-Valid-Until is off because every snapshot Release file is expired by design — that
# is what a frozen archive looks like, not a missing signature.
#
# To regenerate apt-pins.txt: bump the base digest first (the snapshot date has to move with
# it, or the pins will not exist there), then point a throwaway apt at the new snapshot,
# seed it with the new base image's /var/lib/dpkg/status, and run
#   apt-get update && apt-get -s install --no-install-recommends ffmpeg
# copying each `Inst <pkg> (<version> ...)` line out as `<pkg>=<version>`.
ARG DEBIAN_SNAPSHOT=20261123T000000Z
RUN printf '%s\n' \
      'Types: deb' \
      "URIs: http://snapshot.debian.org/archive/debian/${DEBIAN_SNAPSHOT}" \
      'Suites: trixie trixie-updates' \
      'Components: main' \
      'Signed-By: /usr/share/keyrings/debian-archive-keyring.pgp' \
      'Check-Valid-Until: no' \
      '' \
      'Types: deb' \
      "URIs: http://snapshot.debian.org/archive/debian-security/${DEBIAN_SNAPSHOT}" \
      'Suites: trixie-security' \
      'Components: main' \
      'Signed-By: /usr/share/keyrings/debian-archive-keyring.pgp' \
      'Check-Valid-Until: no' \
      > /etc/apt/sources.list.d/debian.sources \
    && apt-get -o Acquire::Check-Valid-Until=false update \
    && apt-get install -y --no-install-recommends \
         $(grep -v '^#' apt-pins.txt | tr '\n' ' ') \
    && rm -rf /var/lib/apt/lists/* \
    && pip install --no-cache-dir --require-hashes -r requirements.lock

COPY kira_bridge ./kira_bridge

# Record which sources this image was built from. kira-acceptance takes the same
# hash over the sources the appliance ships and compares the two: equal means this
# image came from that release, different means `kira update` has not run.
RUN sh ./stamp.sh > /usr/local/share/kira/sources.sha

# The SQLite file and the library live on volumes; nothing else is written.
RUN mkdir -p /data/drop /data/music && useradd --uid 1000 --create-home kira \
    && chown -R kira:kira /data /app
USER kira

EXPOSE 8787
HEALTHCHECK --interval=30s --timeout=5s --retries=5 \
  CMD python -c "import urllib.request;urllib.request.urlopen('http://127.0.0.1:8787/healthz')"

CMD ["uvicorn", "kira_bridge.app:app", "--host", "0.0.0.0", "--port", "8787"]
