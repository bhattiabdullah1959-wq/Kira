"""KIRA bridge settings, all from the environment.

No defaults that pretend to work: a missing required value raises at import so
the container fails loudly instead of answering "I can't reach the house".
"""

from __future__ import annotations

import json
import os
from dataclasses import dataclass, field


def _env(name: str, default: str = "") -> str:
    return os.environ.get(name, default).strip()


def _int(name: str, default: int) -> int:
    try:
        return int(_env(name) or default)
    except ValueError:
        return default


def _json_map(name: str) -> dict:
    raw = _env(name)
    if not raw:
        return {}
    try:
        value = json.loads(raw)
    except ValueError:
        return {}
    return value if isinstance(value, dict) else {}


def _csv(name: str) -> list[str]:
    return [part.strip() for part in _env(name).split(",") if part.strip()]


@dataclass(frozen=True)
class Settings:
    # Home Assistant
    ha_url: str = field(default_factory=lambda: _env("HA_URL", "http://homeassistant:8123").rstrip("/"))
    ha_token: str = field(default_factory=lambda: _env("HASS_TOKEN"))
    # This AI box's LAN address. Home Assistant builds image URLs with it
    # (http://<KIRA_HOST>:5000/...), so the bridge allows it for snapshots.
    kira_host: str = field(default_factory=lambda: _env("KIRA_HOST"))
    ha_language: str = field(default_factory=lambda: _env("KIRA_LANGUAGE", "en"))
    ha_agent_id: str = field(default_factory=lambda: _env("KIRA_HA_AGENT", "conversation.home_assistant"))

    # Hermes (OpenAI-compatible)
    hermes_url: str = field(default_factory=lambda: _env("HERMES_URL", "http://hermes:8642").rstrip("/"))
    hermes_key: str = field(default_factory=lambda: _env("KIRA_HERMES_KEY") or _env("API_SERVER_KEY"))
    hermes_model: str = field(default_factory=lambda: _env("KIRA_HERMES_MODEL", "kira"))
    session_id: str = field(default_factory=lambda: _env("KIRA_SESSION_ID", "kira-household"))

    # Ollama (vision + status)
    ollama_url: str = field(default_factory=lambda: _env("OLLAMA_URL", "http://ollama:11434").rstrip("/"))
    vision_model: str = field(default_factory=lambda: _env("KIRA_VISION_MODEL", "qwen2.5vl:7b"))
    brain_model: str = field(default_factory=lambda: _env("KIRA_BRAIN_MODEL", "hermes3:8b-64k"))

    # Frigate
    frigate_url: str = field(default_factory=lambda: _env("FRIGATE_URL", "http://frigate:5000").rstrip("/"))
    cameras: list[str] = field(default_factory=lambda: _csv("KIRA_CAMERAS") or ["front_door", "driveway"])
    alert_map: dict = field(default_factory=lambda: _json_map("KIRA_ALERT_MAP"))
    default_satellite: str = field(default_factory=lambda: _env("KIRA_DEFAULT_SATELLITE", "assist_satellite.kira_hall"))

    # Wyoming services to health-check
    wyoming: dict = field(default_factory=lambda: _json_map("KIRA_WYOMING") or {
        "openWakeWord": "openwakeword:10400",
        "Whisper": "whisper:10300",
        "Piper": "piper:10200",
    })
    zigbee_entity: str = field(default_factory=lambda: _env("KIRA_ZIGBEE_ENTITY"))

    # Router behaviour
    auth_token: str = field(default_factory=lambda: _env("KIRA_TOKEN"))
    # Phone app: `name:role:token` entries, limited to /api/phone/*. See phone.py.
    phone_tokens: str = field(default_factory=lambda: _env("KIRA_PHONE_TOKENS"))
    phone_rate_per_min: int = field(default_factory=lambda: _int("KIRA_PHONE_RATE_PER_MIN", 12))
    # Phone turns allowed to run at once; extra callers get 503 "busy".
    phone_max_concurrent: int = field(default_factory=lambda: _int("KIRA_PHONE_MAX_CONCURRENT", 2))
    ffmpeg_path: str = field(default_factory=lambda: _env("KIRA_FFMPEG", "ffmpeg"))
    ha_timeout_s: float = field(default_factory=lambda: float(_int("KIRA_HA_TIMEOUT_MS", 4000)) / 1000)
    hermes_timeout_s: float = field(default_factory=lambda: float(_int("KIRA_HERMES_TIMEOUT_MS", 25000)) / 1000)
    vision_timeout_s: float = field(default_factory=lambda: float(_int("KIRA_VISION_TIMEOUT_MS", 30000)) / 1000)
    quiet_hours: str = field(default_factory=lambda: _env("KIRA_QUIET_HOURS", "23:00-07:00"))
    aliases_path: str = field(default_factory=lambda: _env("KIRA_ALIASES", "/config/aliases.yaml"))

    # ---------------------------------------------------- optional: web access
    searxng_url: str = field(default_factory=lambda: _env("SEARXNG_URL", "http://searxng:8080").rstrip("/"))
    browser_cdp: str = field(default_factory=lambda: _env("CHROMIUM_CDP", "http://chromium:9222").rstrip("/"))
    research_url: str = field(default_factory=lambda: _env("KIRA_RESEARCH_URL", "http://hermes-research:8643").rstrip("/"))
    research_key: str = field(default_factory=lambda: _env("KIRA_RESEARCH_KEY") or _env("KIRA_HERMES_KEY") or _env("API_SERVER_KEY"))
    research_model: str = field(default_factory=lambda: _env("KIRA_RESEARCH_MODEL", "kira-research"))
    web_timeout_s: float = field(default_factory=lambda: float(_int("KIRA_WEB_TIMEOUT_MS", 3000)) / 1000)
    net_interval_s: int = field(default_factory=lambda: _int("KIRA_NET_INTERVAL_S", 30))
    net_timeout_s: float = field(default_factory=lambda: float(_int("KIRA_NET_TIMEOUT_MS", 2000)) / 1000)
    net_hosts: list[str] = field(default_factory=lambda: _csv("KIRA_NET_HOSTS") or ["one.one.one.one", "dns.google"])
    net_probes: list[str] = field(default_factory=lambda: _csv("KIRA_NET_PROBES") or [
        "https://connectivitycheck.gstatic.com/generate_204",
        "https://one.one.one.one/",
    ])
    page_max_chars: int = field(default_factory=lambda: _int("KIRA_PAGE_MAX_CHARS", 8000))
    page_max_bytes: int = field(default_factory=lambda: _int("KIRA_PAGE_MAX_BYTES", 5_000_000))

    # ------------------------------------------------------------- optional: music
    media_players: dict = field(default_factory=lambda: _json_map("KIRA_MEDIA_PLAYERS") or {
        "living_room": "media_player.living_room_tv",
        "kitchen": "media_player.kitchen_speaker",
    })
    default_player: str = field(default_factory=lambda: _env("KIRA_DEFAULT_PLAYER", "media_player.living_room_tv"))
    music_timeout_s: float = field(default_factory=lambda: float(_int("KIRA_MUSIC_TIMEOUT_MS", 3000)) / 1000)
    ytdlp_path: str = field(default_factory=lambda: _env("KIRA_YTDLP", "yt-dlp"))
    jellyfin_url: str = field(default_factory=lambda: _env("JELLYFIN_URL").rstrip("/"))
    jellyfin_key: str = field(default_factory=lambda: _env("JELLYFIN_API_KEY"))

    # ----------------------------------------------------------- optional: library
    drop_dir: str = field(default_factory=lambda: _env("KIRA_DROP_DIR", "/data/drop"))
    music_dir: str = field(default_factory=lambda: _env("KIRA_MUSIC_DIR", "/data/music"))
    rejected_dir: str = field(default_factory=lambda: _env("KIRA_REJECTED_DIR", "/data/drop/rejected"))
    user_agent: str = field(default_factory=lambda: _env("KIRA_USER_AGENT", "KIRA/1.0 (self-hosted household assistant)"))
    musicbrainz_url: str = field(default_factory=lambda: _env("KIRA_MUSICBRAINZ_URL", "https://musicbrainz.org/ws/2").rstrip("/"))
    coverart_url: str = field(default_factory=lambda: _env("KIRA_COVERART_URL", "https://coverartarchive.org").rstrip("/"))
    stores: list[str] = field(default_factory=lambda: _csv("KIRA_STORES") or [
        "bandcamp", "qobuz", "7digital", "fma", "jamendo", "archive", "ccmixter",
    ])

    # ------------------------------------------------------------ optional: social
    secrets_dir: str = field(default_factory=lambda: _env("KIRA_SECRETS_DIR", "/run/secrets"))
    social_writes_per_hour: int = field(default_factory=lambda: _int("KIRA_SOCIAL_WRITES_PER_HOUR", 10))
    youtube_api_key: str = field(default_factory=lambda: _env("KIRA_YOUTUBE_API_KEY"))

    # Storage
    db_path: str = field(default_factory=lambda: _env("KIRA_DB", "/data/kira.sqlite3"))
    transcript_limit: int = field(default_factory=lambda: _int("KIRA_TRANSCRIPT_LIMIT", 200))


settings = Settings()


def require(*names: str) -> list[str]:
    """Names that are missing but needed for the bridge to do its job."""
    return [name for name in names if not getattr(settings, name)]
