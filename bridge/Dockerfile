# KIRA bridge — the router between Home Assistant Assist and Hermes Agent.
FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /app

COPY requirements.txt ./
# ffprobe validates imported audio; yt-dlp resolves YouTube search metadata for
# the music router and the read-only YouTube skill. Neither downloads audio.
RUN apt-get update \
    && apt-get install -y --no-install-recommends ffmpeg \
    && rm -rf /var/lib/apt/lists/* \
    && pip install --no-cache-dir -r requirements.txt yt-dlp

COPY kira_bridge ./kira_bridge

# The SQLite file and the library live on volumes; nothing else is written.
RUN mkdir -p /data/drop /data/music && useradd --uid 1000 --create-home kira \
    && chown -R kira:kira /data /app
USER kira

EXPOSE 8787
HEALTHCHECK --interval=30s --timeout=5s --retries=5 \
  CMD python -c "import urllib.request;urllib.request.urlopen('http://127.0.0.1:8787/healthz')"

CMD ["uvicorn", "kira_bridge.app:app", "--host", "0.0.0.0", "--port", "8787"]
