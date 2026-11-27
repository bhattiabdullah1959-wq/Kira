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
# ffprobe validates imported audio; yt-dlp (YouTube search metadata for the music
# router and the read-only YouTube skill) is a Python dependency and is in the lock.
# Neither downloads audio.
RUN apt-get update \
    && apt-get install -y --no-install-recommends ffmpeg \
    && rm -rf /var/lib/apt/lists/* \
    && pip install --no-cache-dir --require-hashes -r requirements.lock

COPY kira_bridge ./kira_bridge

# The SQLite file and the library live on volumes; nothing else is written.
RUN mkdir -p /data/drop /data/music && useradd --uid 1000 --create-home kira \
    && chown -R kira:kira /data /app
USER kira

EXPOSE 8787
HEALTHCHECK --interval=30s --timeout=5s --retries=5 \
  CMD python -c "import urllib.request;urllib.request.urlopen('http://127.0.0.1:8787/healthz')"

CMD ["uvicorn", "kira_bridge.app:app", "--host", "0.0.0.0", "--port", "8787"]
