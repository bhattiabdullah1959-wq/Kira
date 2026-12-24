"""KIRA bridge HTTP + WebSocket surface.

Two faces, one process:

* `/v1/chat/completions` — OpenAI-compatible, for Home Assistant's conversation
  integration. This is what makes Assist speak.
* `/api/*` + `/ws` — the dashboard's data plane and the camera alert hook.

Auth is a single bearer token (`KIRA_TOKEN`). It is a LAN service; it is not
designed to be exposed to the internet, and it will refuse to start without a
token rather than run open. For the optional phone app, `/api/phone/*` also
accepts named tokens from `KIRA_PHONE_TOKENS` with a role (`guest` or `owner`),
so a tunnel can expose the bridge without handing friends the house token.
"""

from __future__ import annotations

import asyncio
import base64
import binascii
import hmac
import json
import logging
import re
import time
import uuid
from contextlib import asynccontextmanager
from typing import Any
from urllib.parse import quote, urlparse

import httpx
from fastapi import Depends, FastAPI, Header, HTTPException, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import JSONResponse, Response, StreamingResponse

from .clients import Hermes, HomeAssistant, Ollama, UpstreamError
from .config import settings
from .events import EventBus
from .library import Library
from .music import MusicRouter
from .net import NetGate
from .phone import (
    PhoneGate,
    PhoneIdentity,
    PhoneRateLimiter,
    guest_answer,
    identify_phone,
)
from .router import KiraRouter, clean_for_speech
from .social import SocialService
from .status import collect
from .store import Store
from .voice import MediaError, VoiceError, VoiceService, decode_audio
from .web import WebTools, research_summariser

log = logging.getLogger("kira.app")
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")

MAX_SNAPSHOT_BYTES = 6 * 1024 * 1024
MAX_PHONE_AUDIO_BYTES = 10 * 1024 * 1024
MAX_PHONE_JSON_BYTES = 64 * 1024


class Kira:
    def __init__(self) -> None:
        self.settings = settings
        self.store = Store(settings.db_path, settings.transcript_limit)
        self.bus = EventBus()
        self.ha = HomeAssistant(settings)
        self.hermes = Hermes(settings)
        self.ollama = Ollama(settings)
        self.router = KiraRouter(settings, self.ha, self.hermes, self.store, self.bus)

        # Optional layers. Every one is gated by `self.gate`; none is required
        # for the house to work, which is the point.
        self.gate = NetGate(settings, self.store, self.bus)
        summariser = (lambda q, e, s: research_summariser(settings, q, e, s)) if settings.research_key else None
        self.web = WebTools(settings, self.store, self.gate, self.bus, summariser=summariser)
        self.router.web = self.web
        # Executors are registered after this class (they use `settings` and the
        # subprocess helper), so the mapping starts empty and is filled below.
        self.social = SocialService(settings, self.store, self.gate, self.bus)
        self.music = MusicRouter(settings, self.store, self.gate, self.bus, self.ha)
        self.library = Library(settings, self.store, self.bus, ha=self.ha)
        self.voice = VoiceService(settings)
        self.phone_limiter = PhoneRateLimiter(settings.phone_rate_per_min)
        self.phone_gate = PhoneGate(settings.phone_max_concurrent)

        self._status_cache: dict[str, Any] = {}
        self._status_task: asyncio.Task | None = None
        self._status_lock = asyncio.Lock()

    async def start(self) -> None:
        if not self.settings.auth_token:
            raise RuntimeError(
                "KIRA_TOKEN is not set. The bridge refuses to run without auth."
            )
        # stop() closes the shared clients; a second lifespan needs them open.
        self.ha.reopen()
        self.hermes.reopen()
        self.ollama.reopen()
        self._status_task = asyncio.create_task(self._status_loop())
        self.gate.start()
        self.library.start()

    async def stop(self) -> None:
        if self._status_task:
            self._status_task.cancel()
            try:
                await self._status_task
            except asyncio.CancelledError:
                pass
        await self.gate.stop()
        await self.library.stop()
        await self.web.close()
        await self.ha.close()
        await self.hermes.close()
        await self.ollama.close()

    async def _status_loop(self) -> None:
        while True:
            try:
                self._status_cache = await collect(
                    self.settings, self.ha, self.hermes, self.ollama, self.store
                )
                self.bus.publish({"type": "status", **self._status_cache})
            except asyncio.CancelledError:
                raise
            except Exception as exc:  # noqa: BLE001 - keep the loop alive
                log.warning("status collection failed: %s", exc)
            await asyncio.sleep(10)

    async def status(self) -> dict[str, Any]:
        if self._status_cache:
            return self._status_cache
        async with self._status_lock:
            if not self._status_cache:
                self._status_cache = await collect(
                    self.settings, self.ha, self.hermes, self.ollama, self.store
                )
        return self._status_cache


kira = Kira()


@asynccontextmanager
async def lifespan(_app: FastAPI):
    await kira.start()
    log.info("KIRA bridge up; HA=%s Hermes=%s", settings.ha_url, settings.hermes_url)
    yield
    await kira.stop()


app = FastAPI(title="KIRA bridge", version="1.0.0", lifespan=lifespan)


@app.middleware("http")
async def auth_guard(request: Request, call_next):  # type: ignore[no-untyped-def]
    """Token check plus failed-attempt throttling, before any route runs.

    Middleware rather than a dependency: it sees the real Request, and it also
    covers routes added later without anyone remembering to add `Auth`.
    `/healthz` stays public; `/ws` carries its token in the query string and
    checks it itself.
    """
    path = request.url.path
    if not (path.startswith("/api/") or path.startswith("/v1/")):
        return await call_next(request)

    expected = kira.settings.auth_token
    if not expected:
        return JSONResponse({"detail": "bridge has no KIRA_TOKEN configured"}, status_code=503)

    key = _client_key(request)
    now = time.monotonic()

    header = request.headers.get("authorization", "")
    provided = header[7:].strip() if header.lower().startswith("bearer ") else ""
    identity: PhoneIdentity | None = None
    if _token_matches(provided, expected):
        identity = PhoneIdentity(name="owner", role="owner", token="")
    elif path.startswith("/api/phone/"):
        identity = identify_phone(provided, kira.settings.phone_tokens)
    elif identify_phone(provided, kira.settings.phone_tokens) is not None:
        # A valid phone token used outside the phone API is not a bad guess.
        _AUTH_FAILURES.pop(key, None)
        return JSONResponse({"detail": "this token is limited to the phone API"}, status_code=403)
    if identity is None:
        # Check the token first, then count the failure. Behind the tunnel every
        # request shares one client address, so a lockout checked before the
        # token would let one stranger with 20 bad guesses stop every friend.
        recent = _auth_attempts(key, now)
        if len(recent) >= _AUTH_MAX_FAILURES:
            return JSONResponse({"detail": "too many failed attempts"}, status_code=429,
                                headers={"Retry-After": "60"})
        recent.append(now)
        _AUTH_FAILURES[key] = recent
        return JSONResponse({"detail": "unauthorized"}, status_code=401)

    _AUTH_FAILURES.pop(key, None)
    request.state.phone = identity
    return await call_next(request)


# ------------------------------------------------------------------- auth
# A LAN service, but a long token is still guessable if it is short and the port
# is forwarded. Failed attempts are counted per client address.
_AUTH_FAILURES: dict[str, list[float]] = {}
_AUTH_WINDOW_S = 300.0
_AUTH_MAX_FAILURES = 20
MAX_TEXT_CHARS = 2000
MAX_TITLE_CHARS = 300


def _client_key(request: Request) -> str:
    return request.client.host if request.client else "unknown"


def _auth_attempts(key: str, now: float) -> list[float]:
    recent = [stamp for stamp in _AUTH_FAILURES.get(key, []) if now - stamp < _AUTH_WINDOW_S]
    if recent:
        _AUTH_FAILURES[key] = recent
    else:
        _AUTH_FAILURES.pop(key, None)
    return recent


def _token_matches(provided: str, expected: str) -> bool:
    """Constant-time compare on bytes: compare_digest rejects non-ASCII str."""
    return bool(provided) and hmac.compare_digest(
        provided.encode("utf-8"), expected.encode("utf-8")
    )


def require_token(authorization: str | None = Header(default=None)) -> None:
    expected = kira.settings.auth_token
    if not expected:
        raise HTTPException(status_code=503, detail="bridge has no KIRA_TOKEN configured")
    provided = ""
    if authorization and authorization.lower().startswith("bearer "):
        provided = authorization[7:].strip()
    if not _token_matches(provided, expected):
        raise HTTPException(status_code=401, detail="unauthorized")


Auth = Depends(require_token)


def _identity(request: Request) -> PhoneIdentity:
    """The caller of a /api/phone/* route; the middleware already checked it."""
    identity = getattr(request.state, "phone", None)
    if not isinstance(identity, PhoneIdentity):
        raise HTTPException(status_code=401, detail="unauthorized")
    return identity


def _phone_limit(identity: PhoneIdentity) -> None:
    if not kira.phone_limiter.allow(identity):
        raise HTTPException(
            status_code=429, detail="too many requests, wait a minute",
            headers={"Retry-After": "60"},
        )


def _phone_enter() -> None:
    """Take one of the phone turn slots, or say the box is busy."""
    if not kira.phone_gate.acquire():
        raise HTTPException(
            status_code=503, detail="Kira is busy right now. Try again in a moment.",
            headers={"Retry-After": "5"},
        )


async def _read_limited_body(request: Request, limit: int, too_large: str) -> bytes:
    """Read a request body up to `limit` bytes; stop at once when it crosses.

    A Content-Length check alone can be bypassed with chunked encoding, so the
    stream itself is counted. Used on the guest-reachable phone routes.
    """
    declared = request.headers.get("content-length")
    if declared:
        try:
            if int(declared) > limit:
                raise HTTPException(status_code=413, detail=too_large)
        except ValueError:
            pass
    chunks: list[bytes] = []
    total = 0
    async for chunk in request.stream():
        total += len(chunk)
        if total > limit:
            raise HTTPException(status_code=413, detail=too_large)
        chunks.append(chunk)
    return b"".join(chunks)


async def _phone_reply(identity: PhoneIdentity, text: str, speak: bool) -> dict[str, Any]:
    """One phone turn. Owners get the house router; guests get research only."""
    if identity.is_owner:
        answer = await kira.router.handle(text, source="text")
        reply, engine = answer.text, answer.engine
    else:
        reply, engine = await guest_answer(kira.settings, kira.web, text)

    audio_b64 = None
    if speak and reply:
        try:
            audio_b64 = base64.b64encode(await kira.voice.synthesize(reply)).decode("ascii")
        except VoiceError as exc:
            log.warning("phone TTS failed: %s", exc)
    return {
        "text": text,
        "reply": reply,
        "engine": engine,
        "audio": audio_b64,
        "audio_mime": "audio/wav" if audio_b64 else None,
    }


def _required_text(body: dict[str, Any], field: str, limit: int = MAX_TEXT_CHARS) -> str:
    """Trimmed, non-empty, bounded. Every route that takes free text uses this."""
    value = body.get(field)
    if not isinstance(value, str) or not value.strip():
        raise HTTPException(status_code=422, detail=f"{field} is required")
    if len(value) > limit:
        raise HTTPException(status_code=422, detail=f"{field} is too long (max {limit} characters)")
    return value.strip()


# ------------------------------------------------------------------ helpers
def _last_user_message(messages: list[dict[str, Any]]) -> str:
    for message in reversed(messages or []):
        if message.get("role") != "user":
            continue
        content = message.get("content")
        if isinstance(content, str):
            return content
        if isinstance(content, list):
            parts = [p.get("text", "") for p in content if isinstance(p, dict) and p.get("type") == "text"]
            return " ".join(part for part in parts if part)
    return ""


def _allowed_snapshot(url: str) -> bool:
    """Only our own Frigate and HA hosts may be fetched (no SSRF).

    KIRA_HOST is allowed too: the shipped HA automation builds Frigate URLs
    with this box's LAN address (`http://<KIRA_HOST>:5000/...`), while the
    bridge itself reaches Frigate as `http://frigate:5000`.
    """
    try:
        parsed = urlparse(url)
        parsed.port  # raises ValueError for a non-numeric or out-of-range port
    except ValueError:
        return False
    if parsed.scheme not in {"http", "https"} or not parsed.hostname:
        return False
    allowed = {
        urlparse(kira.settings.frigate_url).hostname,
        urlparse(kira.settings.ha_url).hostname,
        kira.settings.kira_host or None,
    }
    return parsed.hostname in {host for host in allowed if host}


def _snapshot_urls(body: dict[str, Any]) -> list[str]:
    """The image URLs an intruder request may try, in order.

    A supplied URL is used only when its host is allowed. With an event id the
    bridge then has Frigate's own event snapshot as a fallback, so an alert
    still gets its picture when the URL names the box by its LAN address and
    KIRA_HOST was not set.
    """
    url = str(body.get("snapshot_url") or "").strip()
    event_id = str(body.get("event_id") or "").strip()
    urls: list[str] = []
    if url and _allowed_snapshot(url):
        urls.append(url)
    if event_id:
        fallback = f"{kira.settings.frigate_url}/api/events/{quote(event_id, safe='')}/snapshot.jpg"
        if fallback not in urls:
            urls.append(fallback)
    return urls


def _decode_image(value: Any, field: str = "image") -> bytes:
    """Turn a data URL or bare base64 into image bytes, or refuse it.

    The panel sends a data URL from a canvas, but the route accepts bare
    base64 too, so a script can use it. The magic bytes are checked rather
    than trusted: the vision model is handed whatever arrives.
    """
    if not isinstance(value, str) or not value.strip():
        raise HTTPException(status_code=422, detail=f"{field} is required")
    raw = value.strip()
    if raw.startswith("data:"):
        header, _, payload = raw.partition(",")
        if ";base64" not in header:
            raise HTTPException(status_code=422, detail="image must be base64-encoded")
        raw = payload
    try:
        data = base64.b64decode(raw, validate=True)
    except (ValueError, binascii.Error) as exc:
        raise HTTPException(status_code=422, detail="image is not valid base64") from exc
    if len(data) > MAX_SNAPSHOT_BYTES:
        raise HTTPException(
            status_code=413,
            detail=f"image is too large (max {MAX_SNAPSHOT_BYTES // (1024 * 1024)} MB)",
        )
    if not (data.startswith(b"\xff\xd8\xff") or data.startswith(b"\x89PNG\r\n\x1a\n")):
        raise HTTPException(status_code=422, detail="image must be a JPEG or PNG")
    return data


async def _fetch_snapshot(body: dict[str, Any]) -> bytes | None:
    for url in _snapshot_urls(body):
        try:
            async with httpx.AsyncClient(timeout=10.0) as client:
                resp = await client.get(url)
        except (httpx.HTTPError, httpx.InvalidURL):
            continue
        if resp.status_code != 200:
            continue
        if len(resp.content) > MAX_SNAPSHOT_BYTES:
            continue
        return resp.content
    return None


async def _youtube_read(action: dict[str, Any], secret: str | None) -> str:
    """Read-only YouTube search. Uses the key when configured, yt-dlp otherwise.

    This is the first social skill because it is the one that already earns its
    keep ("play some jazz"), and because it proves the read path end to end.
    """
    query = (action.get("payload_preview") or action.get("target") or "").strip()
    if not query:
        return "I didn't catch what to search for."
    if settings.youtube_api_key:
        try:
            async with httpx.AsyncClient(timeout=8.0) as client:
                resp = await client.get(
                    "https://www.googleapis.com/youtube/v3/search",
                    params={"part": "snippet", "q": query, "maxResults": 5,
                            "type": "video", "key": settings.youtube_api_key},
                )
                resp.raise_for_status()
                items = resp.json().get("items") or []
            titles = [str((i.get("snippet") or {}).get("title") or "") for i in items]
            return "Top results: " + "; ".join(t for t in titles if t)[:400]
        except (httpx.HTTPError, ValueError):
            pass
    try:
        proc = await asyncio.create_subprocess_exec(
            settings.ytdlp_path, "--no-playlist", "--no-warnings", "--flat-playlist",
            "--print", "%(title)s", f"ytsearch5:{query}",
            stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE,
        )
    except OSError:
        return "YouTube search is not available on this box."
    try:
        out, _ = await asyncio.wait_for(proc.communicate(), timeout=8.0)
    except asyncio.TimeoutError:
        proc.kill()
        await proc.wait()
        return "The search timed out."
    lines = [line.strip() for line in (out or b"").decode("utf-8", "replace").splitlines() if line.strip()]
    if not lines:
        return "I couldn't find that on YouTube."
    return "Top results: " + "; ".join(lines[:5])[:400]


# Read-only YouTube search is the first social executor: it is the one that
# already earns its keep, and it exercises the read path end to end.
kira.social.executors[("youtube", "read")] = _youtube_read


def _two_sentence(text: str, limit: int = 300) -> str:
    cleaned = clean_for_speech(text, limit=limit)
    parts = re.split(r"(?<=[.!?])\s+", cleaned)
    return " ".join(parts[:2]).strip()


def _room_slug(room: str) -> str:
    """`Living Room!` -> `living_room`, the shape HA gives an entity id."""
    return re.sub(r"[^a-z0-9]+", "_", room.strip().lower()).strip("_")


async def _satellite_for_room(room: str) -> str:
    """The speaker in the room the panel is in.

    An entity id wins as given. Otherwise the satellite in that Home Assistant
    area, or whose entity id is that room, or the house naming contract
    (`kira-kitchen` -> `assist_satellite.kira_kitchen`). A room with no speaker is
    still tried, so the panel can say nobody answered instead of the hall
    pretending it spoke.
    """
    room = room.strip()
    if room.startswith("assist_satellite."):
        return room
    slug = _room_slug(room)
    if not slug:
        return kira.settings.default_satellite

    try:
        states = await kira.ha.states("assist_satellite")
    except UpstreamError as exc:
        # The naming contract below is still worth a try, and the announce
        # reports the failure honestly.
        log.debug("satellite lookup failed: %s", exc)
        states = []
    ids = [str(state.get("entity_id") or "") for state in states]
    for entity_id in ids:
        local = _room_slug(entity_id.split(".", 1)[-1])
        if local in {slug, f"kira_{slug}"}:
            return entity_id
    # /api/states carries no area, so ask HA which entities are in that area.
    rendered = await kira.ha.render_template(
        "{% set aid = area_id(room) %}"
        "{{ (area_entities(aid) if aid else []) | join(',') }}",
        {"room": room},
    )
    area_ids = {part.strip() for part in (rendered or "").split(",") if part.strip()}
    for entity_id in ids:
        if entity_id in area_ids:
            return entity_id
    return f"assist_satellite.kira_{slug}"


# ------------------------------------------------------------------ routes
@app.get("/healthz")
async def healthz() -> dict[str, Any]:
    return {"ok": True, "service": "kira-bridge", "version": "1.0.0"}


@app.get("/")
async def root() -> dict[str, Any]:
    return {
        "service": "KIRA bridge",
        "docs": "/docs",
        "endpoints": [
            "/v1/chat/completions",             "/api/command", "/api/status", "/api/state",
            "/api/phone/me", "/api/phone/chat", "/api/phone/voice",
            "/api/brain", "/api/intruder", "/api/cameras", "/api/vision/screen", "/ws",
        ],
    }


# ---------------------------------------------------- OpenAI-compatible (Assist)
@app.post("/v1/chat/completions")
async def chat_completions(
    request: Request,
    authorization: str | None = Header(default=None),
) -> Response:
    require_token(authorization)
    try:
        body = await request.json()
    except ValueError as exc:
        raise HTTPException(status_code=422, detail="body must be JSON") from exc
    if not isinstance(body, dict):
        raise HTTPException(status_code=422, detail="body must be a JSON object")
    messages = body.get("messages") or []
    if not isinstance(messages, list) or not all(isinstance(m, dict) for m in messages):
        raise HTTPException(status_code=422, detail="messages must be a list of objects")
    text = _last_user_message(messages)
    satellite = request.headers.get("x-kira-satellite") or None
    conversation_id = request.headers.get("x-kira-conversation") or None

    answer = await kira.router.handle(
        text, satellite_id=satellite, source="voice", conversation_id=conversation_id
    )
    model = body.get("model") or kira.settings.hermes_model
    created = int(time.time())
    completion_id = f"chatcmpl-{uuid.uuid4().hex[:12]}"

    if body.get("stream"):
        async def events():
            chunk = {
                "id": completion_id,
                "object": "chat.completion.chunk",
                "created": created,
                "model": model,
                "choices": [{"index": 0, "delta": {"role": "assistant", "content": answer.text},
                             "finish_reason": None}],
            }
            yield f"data: {json.dumps(chunk)}\n\n"
            done = dict(chunk, choices=[{"index": 0, "delta": {}, "finish_reason": "stop"}])
            yield f"data: {json.dumps(done)}\n\n"
            yield "data: [DONE]\n\n"

        return StreamingResponse(events(), media_type="text/event-stream")

    return JSONResponse({
        "id": completion_id,
        "object": "chat.completion",
        "created": created,
        "model": model,
        "choices": [{
            "index": 0,
            "message": {"role": "assistant", "content": answer.text},
            "finish_reason": "stop",
        }],
        "usage": {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0},
        "kira": answer.as_dict(),
    })


# ---------------------------------------------------------------- dashboard API
@app.post("/api/command", dependencies=[Auth])
async def command(body: dict[str, Any]) -> dict[str, Any]:
    text = _required_text(body, "text")
    answer = await kira.router.handle(
        text,
        satellite_id=body.get("satellite_id"),
        source="text",
        conversation_id=body.get("conversation_id"),
    )
    return answer.as_dict()


@app.delete("/api/transcript", dependencies=[Auth])
async def clear_transcript() -> dict[str, Any]:
    cleared = kira.store.clear_transcript()
    kira.bus.publish({"type": "transcript_cleared", "cleared": cleared})
    return {"cleared": cleared}


@app.get("/api/state", dependencies=[Auth])
async def state() -> dict[str, Any]:
    return {
        "transcript": kira.store.recent_transcript(40),
        "camera_events": kira.store.recent_camera_events(6),
        "brain": {
            "mode": kira.store.get_setting("brain_mode", "local"),
            "remote_endpoint": kira.store.get_setting("brain_remote_endpoint", ""),
        },
        "runs": kira.store.recent_runs(10),
        "net": kira.gate.snapshot(),
        "last_web": kira.store.last_web_turn(),
        "social": {
            "social_off": kira.store.flag("social_off", default=True),
            "guest_mode": kira.store.flag("guest_mode"),
            "pending": kira.store.pending_social(),
            "services": kira.store.social_services(),
        },
        "library": {
            "wanted": kira.store.wanted_items(limit=50),
            "imports": kira.store.recent_imports(10),
            "auto_add": kira.store.flag("library_auto_add"),
        },
        "music": {
            "order": kira.music.order(),
            "recent": kira.store.recent_music_plays(10),
        },
    }


# ------------------------------------------------------------------ phone app
# These routes accept either KIRA_TOKEN or a named phone token (see phone.py).
# The auth middleware has already resolved `request.state.phone`.
@app.get("/api/phone/me")
async def phone_me(request: Request) -> dict[str, Any]:
    identity = _identity(request)
    return {
        "name": identity.name,
        "role": identity.role,
        "voice": True,
        "version": "1.0.0",
    }


@app.post("/api/phone/chat")
async def phone_chat(request: Request) -> dict[str, Any]:
    identity = _identity(request)
    _phone_limit(identity)
    raw = await _read_limited_body(
        request, MAX_PHONE_JSON_BYTES, "request body is too large"
    )
    try:
        body = json.loads(raw)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail="body must be JSON") from exc
    if not isinstance(body, dict):
        raise HTTPException(status_code=422, detail="body must be a JSON object")
    text = _required_text(body, "text")
    _phone_enter()
    try:
        return await _phone_reply(identity, text, bool(body.get("speak", True)))
    finally:
        kira.phone_gate.release()


@app.post("/api/phone/voice")
async def phone_voice(request: Request) -> dict[str, Any]:
    """Raw audio body (WAV 16 kHz mono preferred; m4a and others via ffmpeg)."""
    identity = _identity(request)
    _phone_limit(identity)
    audio = await _read_limited_body(
        request, MAX_PHONE_AUDIO_BYTES, "recording is too large (max 10 MB)"
    )
    if not audio:
        raise HTTPException(status_code=422, detail="audio body is required")
    _phone_enter()
    try:
        try:
            pcm = await decode_audio(kira.settings.ffmpeg_path, audio)
        except MediaError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        try:
            transcript = await kira.voice.transcribe(pcm)
        except VoiceError as exc:
            log.warning("phone STT failed: %s", exc)
            raise HTTPException(status_code=502, detail="speech recognition is not available") from exc
        if not transcript.strip():
            return {
                "transcript": "", "text": "", "reply": "I didn't catch that.",
                "engine": "stt", "audio": None, "audio_mime": None,
            }
        result = await _phone_reply(identity, transcript, True)
        return {"transcript": transcript, **result}
    finally:
        kira.phone_gate.release()


# ---------------------------------------------------------------- gate and web
@app.get("/api/net", dependencies=[Auth])
async def net_state() -> dict[str, Any]:
    return kira.gate.snapshot()


@app.put("/api/net/offline", dependencies=[Auth])
async def net_offline(body: dict[str, Any]) -> dict[str, Any]:
    snapshot = kira.gate.set_manual_offline(bool(body.get("manual_offline")))
    await kira.ha.publish_mqtt("kira/net", snapshot)
    return snapshot


@app.post("/api/web/ask", dependencies=[Auth])
async def web_ask(body: dict[str, Any]) -> dict[str, Any]:
    return await kira.web.ask(_required_text(body, "question"))


@app.post("/api/web/search", dependencies=[Auth])
async def web_search(body: dict[str, Any]) -> dict[str, Any]:
    query = _required_text(body, "query", MAX_TITLE_CHARS)
    raw_limit = body.get("limit", 5)
    try:
        limit = int(raw_limit if raw_limit not in (None, "") else 5)
    except (TypeError, ValueError) as exc:
        raise HTTPException(status_code=422, detail="limit must be an integer") from exc
    if not 1 <= limit <= 10:
        raise HTTPException(status_code=422, detail="limit must be between 1 and 10")
    try:
        return {"ok": True, "results": await kira.web.search(query, limit)}
    except PermissionError as exc:
        return {"ok": False, "reason": str(exc), "results": []}
    except RuntimeError as exc:
        return {"ok": False, "reason": "error", "detail": str(exc), "results": []}


@app.post("/api/web/read", dependencies=[Auth])
async def web_read(body: dict[str, Any]) -> dict[str, Any]:
    url = str(body.get("url") or "").strip()
    if not url:
        raise HTTPException(status_code=422, detail="url is required")
    try:
        return {"ok": True, **(await kira.web.read(url))}
    except PermissionError as exc:
        return {"ok": False, "reason": str(exc)}
    except (RuntimeError, ValueError) as exc:
        return {"ok": False, "reason": "error", "detail": str(exc)}


# --------------------------------------------------------------------- social
@app.get("/api/social/actions", dependencies=[Auth])
async def social_actions(limit: int = 30) -> dict[str, Any]:
    return {"actions": kira.store.recent_social_actions(limit), **kira.social.status()}


@app.post("/api/social/request", dependencies=[Auth])
async def social_request(body: dict[str, Any]) -> dict[str, Any]:
    payload = body.get("payload") or ""
    if not isinstance(payload, str) or len(payload) > MAX_TEXT_CHARS:
        raise HTTPException(status_code=422, detail="payload must be a string under 2000 characters")
    return await kira.social.request(
        str(body.get("service") or ""),
        str(body.get("kind") or ""),
        body.get("target"),
        payload,
    )


@app.post("/api/social/{action_id}/confirm", dependencies=[Auth])
async def social_confirm(action_id: str, body: dict[str, Any]) -> dict[str, Any]:
    return await kira.social.confirm(
        action_id, str(body.get("decision") or "no"),
        decided_by=str(body.get("decided_by") or "ui"),
    )


@app.put("/api/social/off", dependencies=[Auth])
async def social_off(body: dict[str, Any]) -> dict[str, Any]:
    return kira.social.set_off(bool(body.get("off", True)))


@app.put("/api/social/{service}/enabled", dependencies=[Auth])
async def social_enabled(service: str, body: dict[str, Any]) -> dict[str, Any]:
    try:
        return kira.social.set_enabled(service, bool(body.get("enabled")), body.get("read_only"))
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


# ---------------------------------------------------------------------- music
@app.post("/api/music/play", dependencies=[Auth])
async def music_play(body: dict[str, Any]) -> dict[str, Any]:
    query = _required_text(body, "query", MAX_TITLE_CHARS)
    try:
        return await kira.music.play(query, body.get("room"), body.get("override"))
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@app.get("/api/music/sources", dependencies=[Auth])
async def music_sources() -> dict[str, Any]:
    return {
        "order": kira.music.order(),
        "players": kira.settings.media_players,
        "default": kira.settings.default_player,
    }


@app.put("/api/music/sources", dependencies=[Auth])
async def set_music_sources(body: dict[str, Any]) -> dict[str, Any]:
    order = body.get("order")
    if not isinstance(order, list):
        raise HTTPException(status_code=422, detail="order must be a list of source names")
    return {"order": kira.music.set_order([str(item) for item in order])}


# -------------------------------------------------------------------- library
@app.get("/api/library/items", dependencies=[Auth])
async def library_items(status: str | None = None, recent: int = 0) -> dict[str, Any]:
    since = None
    if recent:
        since = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() - recent * 86400))
    return {"items": kira.store.wanted_items(status=status, limit=200, added_since=since),
            "auto_add": kira.store.flag("library_auto_add")}


@app.post("/api/library/items", dependencies=[Auth])
async def library_add(body: dict[str, Any]) -> dict[str, Any]:
    title = _required_text(body, "title", MAX_TITLE_CHARS)
    artist = _required_text(body, "artist", MAX_TITLE_CHARS)
    if not artist or not title:
        raise HTTPException(status_code=422, detail="title and artist are required")
    return kira.library.add(
        title=title, artist=artist, album=body.get("album"),
        duration_s=body.get("duration_s"), played_from=body.get("played_from"),
        source_url=body.get("source_url"), note=body.get("note"),
    )


@app.patch("/api/library/items/{item_id}", dependencies=[Auth])
async def library_update(item_id: str, body: dict[str, Any]) -> dict[str, Any]:
    if body.get("status"):
        try:
            item = kira.library.mark(item_id, str(body["status"]))
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
    else:
        item = kira.store.update_wanted(item_id, note=body.get("note"))
    if item is None:
        raise HTTPException(status_code=404, detail="no such item")
    return {"item": item}


@app.delete("/api/library/items/{item_id}", dependencies=[Auth])
async def library_delete(item_id: str) -> dict[str, Any]:
    if not kira.store.delete_wanted(item_id):
        raise HTTPException(status_code=404, detail="no such item")
    return {"ok": True}


@app.post("/api/library/links", dependencies=[Auth])
async def library_links(body: dict[str, Any]) -> dict[str, Any]:
    title = str(body.get("title") or "").strip()
    artist = str(body.get("artist") or "").strip()
    if not title or not artist:
        raise HTTPException(status_code=422, detail="title and artist are required")
    return {"links": kira.library.links(title, artist), "payment": "none — KIRA cannot buy"}


@app.post("/api/library/import", dependencies=[Auth])
async def library_import() -> dict[str, Any]:
    return {"results": await kira.library.scan_once()}


@app.get("/api/library/jobs", dependencies=[Auth])
async def library_jobs(state_filter: str | None = None, limit: int = 20) -> dict[str, Any]:
    jobs = kira.store.recent_imports(limit)
    if state_filter:
        jobs = [job for job in jobs if job.get("state") == state_filter]
    return {"jobs": jobs}


@app.get("/api/status", dependencies=[Auth])
async def status() -> dict[str, Any]:
    return await kira.status()


@app.get("/api/brain", dependencies=[Auth])
async def get_brain() -> dict[str, Any]:
    return {
        "mode": kira.store.get_setting("brain_mode", "local"),
        "remote_endpoint": kira.store.get_setting("brain_remote_endpoint", ""),
        "local_endpoint": kira.settings.ollama_url,
        "model": kira.settings.brain_model,
    }


@app.put("/api/brain", dependencies=[Auth])
async def set_brain(body: dict[str, Any]) -> dict[str, Any]:
    mode = str(body.get("mode") or "").strip().lower()
    if mode not in {"local", "remote", "paused"}:
        raise HTTPException(status_code=422, detail="mode must be local, remote or paused")
    endpoint = str(body.get("endpoint") or "").strip()
    if mode == "remote" and not endpoint and not kira.store.get_setting("brain_remote_endpoint"):
        raise HTTPException(status_code=422, detail="remote mode needs an endpoint")

    kira.store.set_setting("brain_mode", mode)
    if endpoint:
        kira.store.set_setting("brain_remote_endpoint", endpoint)

    # Keep HA's switch honest so the wall panel shows the same thing.
    try:
        await kira.ha.call_service(
            "input_select", "select_option",
            {"entity_id": "input_select.kira_brain", "option": mode},
        )
    except UpstreamError:
        pass

    kira.bus.publish({"type": "brain", "mode": mode, "endpoint": endpoint or None})
    return {
        "mode": mode,
        "remote_endpoint": kira.store.get_setting("brain_remote_endpoint", ""),
        # Hermes reads its endpoint at start-up. Moving the brain for real is a
        # config render + gateway restart, which scripts/gaming-mode.sh does.
        "restart_required": mode == "remote",
        "note": "run scripts/gaming-mode.sh remote <endpoint> to move the model endpoint",
    }


@app.post("/api/intruder", dependencies=[Auth])
async def intruder(body: dict[str, Any]) -> dict[str, Any]:
    camera = str(body.get("camera") or "").strip()
    if not camera:
        raise HTTPException(status_code=422, detail="camera is required")
    if camera not in kira.settings.cameras:
        raise HTTPException(status_code=422, detail=f"unknown camera {camera!r}")

    event_id = str(body.get("event_id") or "").strip() or f"manual-{uuid.uuid4().hex[:12]}"
    speak = bool(body.get("speak", True))
    zones = body.get("zones") or []
    if isinstance(zones, str):
        try:
            zones = json.loads(zones)
        except ValueError:
            zones = []
    zones = [str(zone) for zone in zones][:20] if isinstance(zones, list) else []

    snapshot = await _fetch_snapshot({**body, "camera": camera, "event_id": event_id})
    description = ""
    if snapshot:
        try:
            description = await kira.ollama.describe(snapshot, camera)
        except UpstreamError as exc:
            log.warning("vision failed: %s", exc)

    camera_label = camera.replace("_", " ")
    if description:
        spoken = _two_sentence(f"Someone at the {camera_label}. {description}")
    else:
        spoken = f"Someone is at the {camera_label}, but I couldn't get a clear look."

    satellite = kira.settings.alert_map.get(camera) or kira.settings.default_satellite
    spoken_to = None
    if speak:
        try:
            await kira.ha.announce(satellite, spoken)
            spoken_to = satellite
        except UpstreamError as exc:
            log.warning("announce failed: %s", exc)

    kira.store.upsert_camera_event(
        event_id,
        camera,
        score=body.get("score"),
        zones=zones,
        snapshot_ref=event_id,
        description=description or None,
        spoken_to=spoken_to,
    )
    # HA sensor, so a voice follow-up can read the last event.
    await kira.ha.publish_mqtt("kira/events/last", {
        "camera": camera,
        "description": description or "person detected",
        "at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "event_id": event_id,
    })
    kira.bus.publish({
        "type": "camera_alert",
        "camera": camera,
        "event_id": event_id,
        "description": description,
        "spoken": spoken,
        "spoken_to": spoken_to,
        "score": body.get("score"),
    })
    return {
        "camera": camera,
        "event_id": event_id,
        "description": description,
        "spoken": spoken,
        "spoken_to": spoken_to,
    }


@app.post("/api/vision/screen", dependencies=[Auth])
async def vision_screen(body: dict[str, Any]) -> dict[str, Any]:
    """Look at one screenshot the household shared on purpose.

    The bytes go to the local vision model and nowhere else: not to disk, not
    into the transcript, not into a log line. The answer is spoken in the room
    the panel is in (`room`, the panel's own setting), and on the default
    satellite when the panel names no room.
    """
    image = _decode_image(body.get("image"))
    speak = bool(body.get("speak", True))
    room = str(body.get("room") or "").strip()[:64]
    satellite = await _satellite_for_room(room)

    try:
        description = await kira.ollama.describe_screen(image)
    except UpstreamError as exc:
        log.warning("screen vision failed (%d bytes): %s", len(image), exc)
        raise HTTPException(status_code=502, detail="the vision model did not answer") from exc
    description = description.strip()
    if not description:
        raise HTTPException(status_code=502, detail="the vision model returned nothing")

    spoken = _two_sentence(description, limit=400)
    spoken_to = None
    if speak and satellite:
        try:
            await kira.ha.announce(satellite, spoken)
            spoken_to = satellite
        except UpstreamError as exc:
            log.warning("screen announce failed: %s", exc)

    at = time.strftime("%Y-%m-%dT%H:%M:%S%z")
    kira.bus.publish({
        "type": "screen_look",
        "description": description,
        "spoken": spoken,
        "spoken_to": spoken_to,
        "at": at,
    })
    return {
        "description": description,
        "spoken": spoken,
        "spoken_to": spoken_to,
        "model": kira.settings.vision_model,
        "at": at,
    }


@app.get("/api/cameras/events", dependencies=[Auth])
async def camera_events() -> dict[str, Any]:
    return {"events": kira.store.recent_camera_events(10)}


@app.get("/api/cameras/{camera}/latest.jpg", dependencies=[Auth])
async def camera_latest(camera: str) -> Response:
    if camera not in kira.settings.cameras:
        raise HTTPException(status_code=404, detail="unknown camera")
    try:
        async with httpx.AsyncClient(timeout=8.0) as client:
            resp = await client.get(f"{kira.settings.frigate_url}/api/{camera}/latest.jpg")
    except httpx.HTTPError as exc:
        raise HTTPException(status_code=502, detail=f"frigate: {exc}") from exc
    if resp.status_code != 200:
        raise HTTPException(status_code=502, detail="no snapshot available")
    return Response(resp.content, media_type="image/jpeg",
                    headers={"Cache-Control": "no-store"})


@app.get("/api/cameras/events/{event_id}/snapshot.jpg", dependencies=[Auth])
async def camera_event_snapshot(event_id: str) -> Response:
    # bbox=1 makes Frigate draw the detection boxes on the image itself, so the
    # dashboard does not have to re-implement coordinate scaling.
    try:
        async with httpx.AsyncClient(timeout=8.0) as client:
            resp = await client.get(
                f"{kira.settings.frigate_url}/api/events/{quote(event_id, safe='')}/snapshot.jpg",
                params={"bbox": 1},
            )
    except httpx.HTTPError as exc:
        raise HTTPException(status_code=502, detail=f"frigate: {exc}") from exc
    if resp.status_code != 200:
        raise HTTPException(status_code=404, detail="no snapshot for that event")
    return Response(resp.content, media_type="image/jpeg",
                    headers={"Cache-Control": "no-store"})


# ------------------------------------------------------------------- WebSocket
@app.websocket("/ws")
async def websocket(websocket: WebSocket) -> None:
    token = websocket.query_params.get("token") or ""
    if not kira.settings.auth_token or not _token_matches(token, kira.settings.auth_token):
        await websocket.close(code=1008)
        return
    await websocket.accept()
    queue = kira.bus.subscribe()
    try:
        await websocket.send_json({"type": "hello", "mode": kira.store.get_setting("brain_mode", "local")})
        status = await kira.status()
        await websocket.send_json({"type": "status", **status})
        while True:
            try:
                event = await asyncio.wait_for(queue.get(), timeout=20.0)
                await websocket.send_json(event)
            except asyncio.TimeoutError:
                await websocket.send_json({"type": "ping", "t": time.time()})
    except WebSocketDisconnect:
        pass
    except Exception as exc:  # noqa: BLE001
        log.debug("websocket closed: %s", exc)
    finally:
        kira.bus.unsubscribe(queue)
