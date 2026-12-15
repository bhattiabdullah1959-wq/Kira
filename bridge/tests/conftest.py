import os
import tempfile

# Must be set before kira_bridge.config is imported anywhere.
_TMP = tempfile.mkdtemp(prefix="kira-tests-")
os.environ.setdefault("KIRA_TOKEN", "test-token")
os.environ["KIRA_DB"] = os.path.join(_TMP, "kira.sqlite3")
os.environ["HA_URL"] = "http://ha.invalid"
os.environ["HERMES_URL"] = "http://hermes.invalid"
os.environ["OLLAMA_URL"] = "http://ollama.invalid"
os.environ["FRIGATE_URL"] = "http://frigate.invalid"
os.environ["KIRA_HOST"] = "192.168.1.20"
os.environ["KIRA_HERMES_KEY"] = "test-hermes-key"
os.environ["KIRA_WYOMING"] = "{}"

# Optional layers: nothing in the suite may touch the real network.
os.environ["SEARXNG_URL"] = "http://searxng.invalid"
os.environ["CHROMIUM_CDP"] = "http://chromium.invalid"
os.environ["KIRA_RESEARCH_URL"] = "http://research.invalid"
os.environ["KIRA_YOUTUBE_API_KEY"] = ""
os.environ["KIRA_YTDLP"] = "/bin/false"
os.environ["JELLYFIN_URL"] = ""
os.environ["JELLYFIN_API_KEY"] = ""
os.environ["KIRA_NET_HOSTS"] = "invalid.test,also-invalid.test"
os.environ["KIRA_NET_PROBES"] = "http://127.0.0.1:9/"
os.environ["KIRA_NET_TIMEOUT_MS"] = "150"
os.environ["KIRA_DROP_DIR"] = os.path.join(_TMP, "drop")
os.environ["KIRA_MUSIC_DIR"] = os.path.join(_TMP, "music")
os.environ["KIRA_REJECTED_DIR"] = os.path.join(_TMP, "drop", "rejected")
os.environ["KIRA_SECRETS_DIR"] = os.path.join(_TMP, "secrets")
