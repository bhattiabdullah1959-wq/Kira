"""Speech in and out for the phone app.

The house's STT and TTS are Wyoming TCP services (whisper on 10300, piper on
10200) already on the compose network. This module is a small client for both,
plus a decode step that turns the phone's recording into 16 kHz mono signed
16-bit PCM (the WAV fast path is pure Python; anything else goes through the
ffmpeg that the bridge image installs anyway).

Voice never leaves the house: audio is sent only to the local Wyoming services
and returned to the phone that asked.
"""

from __future__ import annotations

import asyncio
import io
import logging
import os
import tempfile
import wave

from wyoming.asr import Transcript, Transcribe
from wyoming.audio import AudioChunk, AudioStart, AudioStop
from wyoming.client import AsyncClient
from wyoming.tts import Synthesize

from .config import Settings

log = logging.getLogger("kira.voice")

SAMPLE_RATE = 16000
SAMPLE_WIDTH = 2
CHANNELS = 1
MAX_RECORDING_S = 60
# One Wyoming audio event carries at most this many bytes of PCM.
_PCM_CHUNK = 4096
_STT_TIMEOUT_S = 30.0
_TTS_TIMEOUT_S = 20.0
_FFMPEG_TIMEOUT_S = 20.0


class VoiceError(RuntimeError):
    """A Wyoming speech service could not answer."""


class MediaError(ValueError):
    """The uploaded audio could not be decoded or is not acceptable."""


def pcm_to_wav(pcm: bytes, rate: int, width: int = SAMPLE_WIDTH,
               channels: int = CHANNELS) -> bytes:
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wav:
        wav.setnchannels(channels)
        wav.setsampwidth(width)
        wav.setframerate(rate)
        wav.writeframes(pcm)
    return buf.getvalue()


def _max_pcm_bytes() -> int:
    return SAMPLE_RATE * SAMPLE_WIDTH * CHANNELS * MAX_RECORDING_S


def _wav_fast_path(audio: bytes) -> bytes | None:
    """16 kHz mono 16-bit WAV -> its PCM frames, or None for any other input."""
    try:
        with wave.open(io.BytesIO(audio), "rb") as wav:
            if (wav.getcomptype() != "NONE" or wav.getnchannels() != CHANNELS
                    or wav.getsampwidth() != SAMPLE_WIDTH
                    or wav.getframerate() != SAMPLE_RATE):
                return None
            frames = wav.getnframes()
            if frames > _max_pcm_bytes() // SAMPLE_WIDTH:
                raise MediaError(f"recording is too long (max {MAX_RECORDING_S} seconds)")
            return wav.readframes(frames)
    except (wave.Error, EOFError):
        return None


async def decode_audio(ffmpeg: str, audio: bytes) -> bytes:
    """Phone audio (WAV, m4a, …) -> 16 kHz mono s16le PCM, at most 60 s."""
    if not audio:
        raise MediaError("no audio")
    pcm = _wav_fast_path(audio)
    if pcm is not None:
        if not pcm:
            raise MediaError("recording is empty")
        return pcm

    handle, path = tempfile.mkstemp(prefix="kira-phone-", suffix=".audio")
    try:
        with os.fdopen(handle, "wb") as tmp:
            tmp.write(audio)
        try:
            proc = await asyncio.create_subprocess_exec(
                # Pin the demuxer to the local temp file: uploaded audio must not
                # make ffmpeg fetch a URL (a playlist would otherwise be SSRF).
                ffmpeg, "-nostdin", "-hide_banner", "-loglevel", "error",
                "-protocol_whitelist", "file", "-i", path,
                "-vn", "-ac", str(CHANNELS), "-ar", str(SAMPLE_RATE),
                "-t", str(MAX_RECORDING_S), "-f", "s16le",
                "-protocol_whitelist", "pipe", "pipe:1",
                stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE,
            )
        except OSError as exc:
            raise MediaError("audio conversion is not available") from exc
        try:
            out, err = await asyncio.wait_for(
                proc.communicate(), timeout=_FFMPEG_TIMEOUT_S
            )
        except asyncio.TimeoutError as exc:
            proc.kill()
            await proc.wait()
            raise MediaError("audio conversion timed out") from exc
        if proc.returncode != 0 or not out:
            detail = (err or b"").decode("utf-8", "replace").strip().splitlines()
            log.info("phone audio decode failed: %s", detail[-1] if detail else proc.returncode)
            raise MediaError("audio could not be decoded")
        return out
    finally:
        try:
            os.unlink(path)
        except OSError:
            pass


def _tcp_uri(value: str) -> str:
    """`whisper:10300` or `tcp://whisper:10300` -> a Wyoming client URI."""
    value = (value or "").strip()
    if not value:
        raise VoiceError("Wyoming address is not configured")
    return value if "://" in value else f"tcp://{value}"


class VoiceService:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    def _uri(self, name: str, default: str) -> str:
        wyoming = getattr(self.settings, "wyoming", {}) or {}
        return _tcp_uri(str(wyoming.get(name) or default))

    async def transcribe(self, pcm: bytes) -> str:
        """16 kHz mono s16le PCM -> text via the house whisper service."""
        if not pcm:
            return ""
        client = AsyncClient.from_uri(
            self._uri("Whisper", "whisper:10300"),
            connect_timeout=3.0, read_timeout=_STT_TIMEOUT_S,
        )
        parts: list[str] = []
        try:
            async with client:
                await client.write_event(
                    Transcribe(language=self.settings.ha_language or "en").event()
                )
                for offset in range(0, len(pcm), _PCM_CHUNK):
                    chunk = AudioChunk(
                        audio=pcm[offset:offset + _PCM_CHUNK],
                        rate=SAMPLE_RATE, width=SAMPLE_WIDTH, channels=CHANNELS,
                    )
                    await client.write_event(chunk.event())
                await client.write_event(AudioStop().event())
                while True:
                    event = await client.read_event()
                    if event is None:
                        break
                    if Transcript.is_type(event.type):
                        parts.append(Transcript.from_event(event).text)
                        break
                    if event.type == "error":
                        raise VoiceError(str(event.data.get("text") or "speech service error"))
        except VoiceError:
            raise
        except (OSError, EOFError, TimeoutError, ValueError) as exc:
            raise VoiceError(f"speech recognition unavailable: {exc}") from exc
        return " ".join(part.strip() for part in parts if part.strip()).strip()

    async def synthesize(self, text: str) -> bytes:
        """Text -> WAV bytes from the house piper service."""
        text = (text or "").strip()
        if not text:
            raise VoiceError("no text to speak")
        client = AsyncClient.from_uri(
            self._uri("Piper", "piper:10200"),
            connect_timeout=3.0, read_timeout=_TTS_TIMEOUT_S,
        )
        chunks: list[bytes] = []
        rate = width = channels = None
        try:
            async with client:
                await client.write_event(Synthesize(text=text).event())
                while True:
                    event = await client.read_event()
                    if event is None:
                        break
                    if AudioStart.is_type(event.type):
                        start = AudioStart.from_event(event)
                        rate, width, channels = start.rate, start.width, start.channels
                    elif AudioChunk.is_type(event.type):
                        chunk = AudioChunk.from_event(event)
                        if rate is None:
                            rate, width, channels = chunk.rate, chunk.width, chunk.channels
                        chunks.append(chunk.audio)
                    elif AudioStop.is_type(event.type):
                        break
        except (OSError, EOFError, TimeoutError, ValueError) as exc:
            raise VoiceError(f"speech synthesis unavailable: {exc}") from exc
        pcm = b"".join(chunks)
        if not pcm or not rate:
            raise VoiceError("speech synthesis returned no audio")
        return pcm_to_wav(pcm, int(rate), int(width or SAMPLE_WIDTH),
                          int(channels or CHANNELS))
