# KIRA bridge — the router between Home Assistant Assist and Hermes Agent.
FROM python:3.12-slim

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
