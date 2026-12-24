"""Phone app: token roles, guest answers, and the voice path.

Wyoming is exercised against a real local TCP server speaking the protocol, not
a stub of our own client. ffmpeg is used only when this machine has it.
"""

from __future__ import annotations

import asyncio
import base64
import dataclasses
import io
import shutil
import wave

import pytest
from fastapi.testclient import TestClient
from wyoming.asr import Transcript
from wyoming.audio import AudioChunk as OutAudioChunk
from wyoming.audio import AudioStart, AudioStop
from wyoming.event import async_read_event, async_write_event

import kira_bridge.app as app_module
from kira_bridge.app import app, kira
from kira_bridge.config import settings
from kira_bridge.phone import (
    GUEST_NO_WEB,
    GUEST_OFFLINE,
    PhoneGate,
    PhoneIdentity,
    PhoneRateLimiter,
    guest_answer,
    identify_phone,
    parse_phone_tokens,
)
from kira_bridge.router import Answer
from kira_bridge.voice import MediaError, VoiceError, VoiceService, decode_audio, pcm_to_wav

TOKEN = "test-token"
ALICE = "guest-token-alice-0001"
OWNER = "owner-token-phone-0001"
PHONE_ENV = f"alice:guest:{ALICE},owner-eve:owner:{OWNER}"


@pytest.fixture(autouse=True)
def _clean_auth_state(monkeypatch):
    app_module._AUTH_FAILURES.clear()
    monkeypatch.setattr(kira, "phone_limiter", PhoneRateLimiter(100))
    monkeypatch.setattr(kira, "phone_gate", PhoneGate(100))
    yield
    app_module._AUTH_FAILURES.clear()


def asyncio_run(coro):
    return asyncio.run(coro)


def client() -> TestClient:
    return TestClient(app)


def phone_settings(**overrides):
    return dataclasses.replace(settings, phone_tokens=PHONE_ENV, **overrides)


# ------------------------------------------------------------------- tokens
def test_parse_phone_tokens_keeps_valid_entries_and_reports_nothing_else():
    entries = parse_phone_tokens(
        f"alice:guest:{ALICE}, bob:OWNER:{OWNER}, bad, carol:admin:1234567890123456, "
        "dave:guest:short, :guest:1234567890123456, eve guest:guest:1234567890123456"
    )
    assert [(e.name, e.role) for e in entries] == [("alice", "guest"), ("bob", "owner")]
    assert parse_phone_tokens("") == []


def test_identify_phone_requires_an_exact_long_token():
    assert identify_phone(ALICE, PHONE_ENV) == PhoneIdentity("alice", "guest", ALICE)
    assert identify_phone(OWNER, PHONE_ENV).is_owner is True
    assert identify_phone("", PHONE_ENV) is None
    assert identify_phone(ALICE[:-1], PHONE_ENV) is None
    assert identify_phone("short", "dave:guest:short") is None


def test_rate_limiter_allows_then_refuses_then_recovers():
    limiter = PhoneRateLimiter(2, window_s=60.0)
    who = PhoneIdentity("alice", "guest", ALICE)
    assert limiter.allow(who, now=0.0) is True
    assert limiter.allow(who, now=1.0) is True
    assert limiter.allow(who, now=2.0) is False
    # Another token has its own window.
    assert limiter.allow(PhoneIdentity("bob", "guest", OWNER), now=2.0) is True
    assert limiter.allow(who, now=61.0) is True


# -------------------------------------------------------------------- guests
class FakeWeb:
    def __init__(self, live: bool, answer: str = "", used: bool = True):
        self.live = live
        self.answer = answer
        self.used = used
        self.asked: list[str] = []
        self.recorded: list[bool] = []

    def should_look_up(self, text: str) -> bool:
        return self.live

    async def ask(self, question: str, *, record: bool = True):
        self.asked.append(question)
        self.recorded.append(record)
        return {"answer": self.answer, "used_web": self.used,
                "sources": [], "degraded_reason": None if self.used else "offline"}


def test_guest_question_goes_to_the_research_profile_not_the_house():
    web = FakeWeb(live=False)
    called = []

    async def chat(text):
        called.append(text)
        return "Paris is the capital of France."

    reply, engine = asyncio_run(guest_answer(settings, web, "what is the capital of France", chat=chat))
    assert reply == "Paris is the capital of France."
    assert engine == "research"
    assert web.asked == []


def test_guest_live_question_uses_the_gated_web_search():
    web = FakeWeb(live=True, answer="It rained all afternoon in Leeds today.")

    async def chat(text):
        raise AssertionError("research chat should not be called for a live question")

    reply, engine = asyncio_run(guest_answer(settings, web, "what is the weather today", chat=chat))
    assert engine == "web"
    assert "rained" in reply
    assert web.asked == ["what is the weather today"]
    # A guest lookup must not be written to the house web log or event stream.
    assert web.recorded == [False]


def test_guest_with_no_web_and_no_brain_says_so():
    async def chat(text):
        return ""

    reply, engine = asyncio_run(guest_answer(settings, None, "hello", chat=chat))
    assert reply == GUEST_OFFLINE and engine == "offline"

    reply, engine = asyncio_run(guest_answer(settings, FakeWeb(live=True, used=False), "news?", chat=chat))
    assert reply == GUEST_NO_WEB and engine == "offline"


# -------------------------------------------------------------- auth scoping
def test_phone_tokens_are_limited_to_the_phone_api(monkeypatch):
    monkeypatch.setattr(kira, "settings", phone_settings())
    with client() as c:
        guest = {"Authorization": f"Bearer {ALICE}"}
        resp = c.get("/api/phone/me", headers=guest)
        assert resp.status_code == 200
        assert resp.json()["name"] == "alice" and resp.json()["role"] == "guest"
        assert resp.json()["voice"] is True

        # The same token cannot touch the house API or the OpenAI face.
        assert c.get("/api/state", headers=guest).status_code == 403
        assert c.post("/api/command", json={"text": "lights off"}, headers=guest).status_code == 403
        assert c.post("/v1/chat/completions", json={"messages": []}, headers=guest).status_code == 403
        assert c.delete("/api/transcript", headers=guest).status_code == 403

        # An owner phone token is also confined to the phone API; KIRA_TOKEN
        # remains the one key that opens everything.
        owner = {"Authorization": f"Bearer {OWNER}"}
        assert c.get("/api/phone/me", headers=owner).json()["role"] == "owner"
        assert c.get("/api/state", headers=owner).status_code == 403
        assert c.get("/api/phone/me", headers={"Authorization": f"Bearer {TOKEN}"}).json()["role"] == "owner"

        assert c.get("/api/phone/me", headers={"Authorization": "Bearer nope"}).status_code == 401
        assert c.get("/api/phone/me").status_code == 401
        assert c.get("/api/phone/me", headers={"Authorization": "Bearer short"}).status_code == 401


def test_guest_chat_never_calls_the_house_router(monkeypatch):
    monkeypatch.setattr(kira, "settings", phone_settings())

    async def house_handle(*args, **kwargs):
        raise AssertionError("guest request reached the house router")

    async def fake_guest(settings_arg, web, text):
        return "The answer from research.", "research"

    async def fake_tts(text):
        return b"RIFFfake"

    monkeypatch.setattr(kira.router, "handle", house_handle)
    monkeypatch.setattr(app_module, "guest_answer", fake_guest)
    monkeypatch.setattr(kira.voice, "synthesize", fake_tts)

    with client() as c:
        resp = c.post(
            "/api/phone/chat",
            headers={"Authorization": f"Bearer {ALICE}"},
            json={"text": "tell me about Saturn"},
        )
        assert resp.status_code == 200
        body = resp.json()
        assert body["reply"] == "The answer from research."
        assert body["engine"] == "research"
        assert base64.b64decode(body["audio"]) == b"RIFFfake"
        assert body["audio_mime"] == "audio/wav"


def test_owner_phone_chat_runs_the_house_router(monkeypatch):
    monkeypatch.setattr(kira, "settings", phone_settings())
    seen = {}

    async def house_handle(text, **kwargs):
        seen["text"] = text
        seen.update(kwargs)
        return Answer(text="Kitchen lights are off.", engine="ha", intent="action_done")

    async def fake_tts(text):
        return pcm_to_wav(b"\x00\x00" * 10, 22050)

    monkeypatch.setattr(kira.router, "handle", house_handle)
    monkeypatch.setattr(kira.voice, "synthesize", fake_tts)

    with client() as c:
        resp = c.post(
            "/api/phone/chat",
            headers={"Authorization": f"Bearer {TOKEN}"},
            json={"text": "lights off"},
        )
        assert resp.status_code == 200
        body = resp.json()
        assert body["reply"] == "Kitchen lights are off."
        assert body["engine"] == "ha"
        assert seen == {"text": "lights off", "source": "text"}
        assert base64.b64decode(body["audio"]).startswith(b"RIFF")


def test_tts_failure_still_returns_the_text(monkeypatch):
    monkeypatch.setattr(kira, "settings", phone_settings())

    async def fake_guest(settings_arg, web, text):
        return "Done.", "research"

    async def broken_tts(text):
        raise VoiceError("piper is down")

    monkeypatch.setattr(app_module, "guest_answer", fake_guest)
    monkeypatch.setattr(kira.voice, "synthesize", broken_tts)

    with client() as c:
        resp = c.post(
            "/api/phone/chat",
            headers={"Authorization": f"Bearer {ALICE}"},
            json={"text": "hello"},
        )
        assert resp.status_code == 200
        assert resp.json()["reply"] == "Done."
        assert resp.json()["audio"] is None


def test_phone_chat_validates_text_and_rate_limits(monkeypatch):
    monkeypatch.setattr(kira, "settings", phone_settings())
    # A refused shape still counts as a request, so two attempts use up a limit of 2.
    monkeypatch.setattr(kira, "phone_limiter", PhoneRateLimiter(2))

    async def fake_guest(settings_arg, web, text):
        return "Hi.", "research"

    async def fake_tts(text):
        return b"RIFFfake"

    monkeypatch.setattr(app_module, "guest_answer", fake_guest)
    monkeypatch.setattr(kira.voice, "synthesize", fake_tts)

    with client() as c:
        guest = {"Authorization": f"Bearer {ALICE}"}
        assert c.post("/api/phone/chat", headers=guest, json={"text": ""}).status_code == 422
        assert c.post("/api/phone/chat", headers=guest, json={"text": "hi"}).status_code == 200
        throttled = c.post("/api/phone/chat", headers=guest, json={"text": "hi again"})
        assert throttled.status_code == 429
        assert throttled.headers["retry-after"] == "60"
        # Another caller is not affected by Alice's window.
        assert c.post(
            "/api/phone/chat", headers={"Authorization": f"Bearer {OWNER}"}, json={"text": "hi"}
        ).status_code == 200


# ------------------------------------------------------------------- voice
async def _start_server(handler):
    server = await asyncio.start_server(handler, "127.0.0.1", 0)
    port = server.sockets[0].getsockname()[1]
    return server, f"tcp://127.0.0.1:{port}"


def test_wyoming_transcribe_round_trip():
    pcm = b"\x01\x02" * 5000
    got = {"audio": b"", "language": None}

    async def scenario():
        async def handle(reader, writer):
            while True:
                event = await async_read_event(reader)
                if event is None:
                    break
                if event.type == "transcribe":
                    got["language"] = event.data.get("language")
                elif event.type == "audio-chunk":
                    got["audio"] += event.payload or b""
                elif event.type == "audio-stop":
                    await async_write_event(Transcript(text="what is the weather").event(), writer)
                    break
            writer.close()

        server, uri = await _start_server(handle)
        service = VoiceService(dataclasses.replace(settings, wyoming={"Whisper": uri}))
        try:
            async with server:
                return await service.transcribe(pcm)
        finally:
            server.close()
            await server.wait_closed()

    text = asyncio_run(scenario())
    assert text == "what is the weather"
    assert got["audio"] == pcm
    assert got["language"] == "en"


def test_wyoming_synthesize_round_trip():
    pcm = b"\x10\x00" * 800

    async def scenario():
        seen = {}

        async def handle(reader, writer):
            event = await async_read_event(reader)
            seen["type"] = event.type
            seen["text"] = event.data.get("text")
            await async_write_event(AudioStart(rate=22050, width=2, channels=1).event(), writer)
            await async_write_event(
                OutAudioChunk(audio=pcm, rate=22050, width=2, channels=1).event(), writer
            )
            await async_write_event(AudioStop().event(), writer)
            writer.close()

        server, uri = await _start_server(handle)
        service = VoiceService(dataclasses.replace(settings, wyoming={"Piper": uri}))
        try:
            async with server:
                wav = await service.synthesize("Hello from Kira.")
        finally:
            server.close()
            await server.wait_closed()
        return wav, seen

    wav, seen = asyncio_run(scenario())
    assert seen == {"type": "synthesize", "text": "Hello from Kira."}
    with wave.open(io.BytesIO(wav), "rb") as parsed:
        assert parsed.getframerate() == 22050
        assert parsed.getnchannels() == 1
        assert parsed.getsampwidth() == 2
        assert parsed.readframes(parsed.getnframes()) == pcm


def test_wyoming_errors_become_voice_errors():
    async def scenario():
        service = VoiceService(dataclasses.replace(
            settings, wyoming={"Whisper": "tcp://127.0.0.1:9", "Piper": "tcp://127.0.0.1:9"}
        ))
        with pytest.raises(VoiceError):
            await service.transcribe(b"\x00\x00")
        with pytest.raises(VoiceError):
            await service.synthesize("hello")

    asyncio_run(scenario())


def test_decode_audio_wav_fast_path():
    pcm = b"\x01\x00" * 1600
    wav = pcm_to_wav(pcm, 16000)
    assert asyncio_run(decode_audio("ffmpeg-that-is-not-used", wav)) == pcm
    with pytest.raises(MediaError):
        asyncio_run(decode_audio("ffmpeg-that-is-not-used", b""))
    empty = io.BytesIO()
    with wave.open(empty, "wb") as out:
        out.setnchannels(1)
        out.setsampwidth(2)
        out.setframerate(16000)
    with pytest.raises(MediaError):
        asyncio_run(decode_audio("ffmpeg-that-is-not-used", empty.getvalue()))


def test_decode_audio_other_rates_use_ffmpeg():
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        pytest.skip("ffmpeg is not on PATH")
    pcm8k = b"\x01\x00" * 8000  # one second at 8 kHz
    wav = pcm_to_wav(pcm8k, 8000)
    out = asyncio_run(decode_audio(ffmpeg, wav))
    assert len(out) == 32000  # one second at 16 kHz, 16-bit mono
    with pytest.raises(MediaError):
        asyncio_run(decode_audio(ffmpeg, b"this is not audio at all"))


def test_phone_voice_end_to_end(monkeypatch):
    """WAV in -> fake whisper -> house router -> fake piper -> WAV out."""
    import threading

    pcm_in = b"\x02\x00" * 1600
    wav_in = pcm_to_wav(pcm_in, 16000)
    pcm_out = b"\x20\x00" * 400
    state: dict = {}
    loop = asyncio.new_event_loop()
    ready = threading.Event()
    stop = asyncio.Event()

    async def main():
        async def whisper(reader, writer):
            while True:
                event = await async_read_event(reader)
                if event is None:
                    break
                if event.type == "audio-chunk":
                    state["stt_audio"] = state.get("stt_audio", b"") + (event.payload or b"")
                elif event.type == "audio-stop":
                    await async_write_event(
                        Transcript(text="turn on the kitchen light").event(), writer
                    )
                    break
            writer.close()

        async def piper(reader, writer):
            event = await async_read_event(reader)
            state["tts_text"] = event.data.get("text")
            await async_write_event(AudioStart(rate=22050, width=2, channels=1).event(), writer)
            await async_write_event(
                OutAudioChunk(audio=pcm_out, rate=22050, width=2, channels=1).event(), writer
            )
            await async_write_event(AudioStop().event(), writer)
            writer.close()

        ws, wu = await _start_server(whisper)
        ps, pu = await _start_server(piper)
        state["wyoming"] = {"Whisper": wu, "Piper": pu}
        ready.set()
        await stop.wait()
        ws.close()
        ps.close()
        await ws.wait_closed()
        await ps.wait_closed()

    def serve():
        asyncio.set_event_loop(loop)
        loop.run_until_complete(main())

    thread = threading.Thread(target=serve, daemon=True)
    thread.start()
    assert ready.wait(timeout=5)
    try:
        test_settings = phone_settings(wyoming=state["wyoming"])
        monkeypatch.setattr(kira, "settings", test_settings)
        monkeypatch.setattr(kira, "voice", VoiceService(test_settings))

        async def house_handle(text, **kwargs):
            return Answer(text="Turned the kitchen light on.", engine="ha")

        monkeypatch.setattr(kira.router, "handle", house_handle)

        with client() as c:
            resp = c.post(
                "/api/phone/voice",
                headers={"Authorization": f"Bearer {TOKEN}", "Content-Type": "audio/wav"},
                content=wav_in,
            )
            assert resp.status_code == 200
            body = resp.json()
            assert body["transcript"] == "turn on the kitchen light"
            assert body["reply"] == "Turned the kitchen light on."
            assert body["engine"] == "ha"
            assert state["stt_audio"] == pcm_in
            assert state["tts_text"] == "Turned the kitchen light on."
            with wave.open(io.BytesIO(base64.b64decode(body["audio"])), "rb") as wav:
                assert wav.getframerate() == 22050
                assert wav.readframes(wav.getnframes()) == pcm_out
    finally:
        loop.call_soon_threadsafe(stop.set)
        thread.join(timeout=5)


def test_phone_voice_rejects_bad_input_and_reports_stt_failure(monkeypatch):
    monkeypatch.setattr(kira, "settings", phone_settings())

    async def no_decode(ffmpeg, audio):
        raise MediaError("audio could not be decoded")

    async def broken_stt(pcm):
        raise VoiceError("whisper is down")

    monkeypatch.setattr(app_module, "decode_audio", no_decode)

    with client() as c:
        headers = {"Authorization": f"Bearer {TOKEN}"}
        assert c.post("/api/phone/voice", headers=headers, content=b"").status_code == 422
        assert c.post("/api/phone/voice", headers=headers, content=b"junk").status_code == 422

    async def passthrough(ffmpeg, audio):
        return b"\x00\x00" * 10

    monkeypatch.setattr(app_module, "decode_audio", passthrough)
    monkeypatch.setattr(kira.voice, "transcribe", broken_stt)

    with client() as c:
        resp = c.post(
            "/api/phone/voice",
            headers={"Authorization": f"Bearer {ALICE}"},
            content=pcm_to_wav(b"\x00\x00" * 10, 16000),
        )
        assert resp.status_code == 502
        assert resp.json()["detail"] == "speech recognition is not available"


def test_valid_phone_token_is_not_locked_out_by_bad_guesses(monkeypatch):
    monkeypatch.setattr(kira, "settings", phone_settings())
    with client() as c:
        wrong = {"Authorization": "Bearer wrong-token-000000"}
        for _ in range(app_module._AUTH_MAX_FAILURES):
            assert c.get("/api/phone/me", headers=wrong).status_code == 401
        assert c.get("/api/phone/me", headers=wrong).status_code == 429
        # One stranger's guesses do not stop Alice from using Kira.
        ok = c.get("/api/phone/me", headers={"Authorization": f"Bearer {ALICE}"})
        assert ok.status_code == 200
        assert ok.json()["name"] == "alice"


def test_phone_bodies_are_capped_even_when_chunked(monkeypatch):
    monkeypatch.setattr(kira, "settings", phone_settings())
    monkeypatch.setattr(app_module, "MAX_PHONE_AUDIO_BYTES", 1024)
    called = []

    async def no_decode(ffmpeg, audio):
        called.append(audio)
        return b""

    monkeypatch.setattr(app_module, "decode_audio", no_decode)

    def chunks():
        for _ in range(4):
            yield b"x" * 400

    with client() as c:
        guest = {"Authorization": f"Bearer {ALICE}", "Content-Type": "audio/wav"}
        resp = c.post("/api/phone/voice", headers=guest, content=chunks())
        assert resp.status_code == 413
        assert resp.json()["detail"] == "recording is too large (max 10 MB)"
        assert called == []


async def _fake_guest(settings_arg, web, text):
    return "Hi.", "research"


def test_phone_gate_says_busy_when_slots_are_full(monkeypatch):
    monkeypatch.setattr(kira, "settings", phone_settings())
    gate = PhoneGate(1)
    assert gate.acquire() is True
    assert gate.acquire() is False
    monkeypatch.setattr(kira, "phone_gate", gate)
    monkeypatch.setattr(app_module, "guest_answer", _fake_guest)

    with client() as c:
        resp = c.post(
            "/api/phone/chat",
            headers={"Authorization": f"Bearer {ALICE}"},
            json={"text": "hello"},
        )
        assert resp.status_code == 503
        assert resp.json()["detail"] == "Kira is busy right now. Try again in a moment."
        assert resp.headers["retry-after"] == "5"
    gate.release()
    assert gate.active == 0 and gate.acquire() is True


def test_decode_audio_pins_ffmpeg_to_the_local_file(monkeypatch):
    seen: dict = {}

    async def fake_exec(*args, **kwargs):
        seen["args"] = list(args)

        class Proc:
            returncode = 0

            async def communicate(self):
                return b"\x00\x00" * 10, b""

        return Proc()

    monkeypatch.setattr(asyncio, "create_subprocess_exec", fake_exec)
    out = asyncio_run(decode_audio("ffmpeg", b"not-a-wav"))
    assert out == b"\x00\x00" * 10
    args = seen["args"]
    i = args.index("-i")
    assert args[i - 2:i] == ["-protocol_whitelist", "file"]
    assert args[args.index("pipe:1") - 2:args.index("pipe:1")] == ["-protocol_whitelist", "pipe"]
    assert "-nostdin" in args
