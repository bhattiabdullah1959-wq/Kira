"""Thin async clients for the four things the bridge talks to.

Deliberately no framework magic: one httpx client per upstream, explicit
timeouts, and exceptions that the router can turn into a spoken sentence.
"""

from __future__ import annotations

import asyncio
import base64
import json
import logging
from typing import Any

import httpx

from .config import Settings

log = logging.getLogger("kira.clients")


class UpstreamError(RuntimeError):
    """An upstream service failed in a way worth telling the user about."""


# --------------------------------------------------------------------------- HA
class HomeAssistant:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self._client = httpx.AsyncClient(
            base_url=settings.ha_url,
            headers={"Authorization": f"Bearer {settings.ha_token}"},
            timeout=httpx.Timeout(settings.ha_timeout_s, connect=3.0),
        )

    async def close(self) -> None:
        await self._client.aclose()

    async def converse(
        self,
        text: str,
        conversation_id: str | None = None,
        satellite_id: str | None = None,
        language: str | None = None,
    ) -> dict[str, Any]:
        """Ask HA's built-in agent. Raises UpstreamError on transport problems."""
        payload: dict[str, Any] = {
            "text": text,
            "language": language or self.settings.ha_language,
            "agent_id": self.settings.ha_agent_id,
        }
        if conversation_id:
            payload["conversation_id"] = conversation_id
        if satellite_id:
            payload["satellite_id"] = satellite_id
        try:
            resp = await self._client.post("/api/conversation/process", json=payload)
            resp.raise_for_status()
            return resp.json()
        except (httpx.HTTPError, ValueError) as exc:
            raise UpstreamError(f"home assistant: {exc}") from exc

    async def call_service(self, domain: str, service: str, data: dict[str, Any]) -> None:
        try:
            resp = await self._client.post(
                f"/api/services/{domain}/{service}", json=data
            )
            resp.raise_for_status()
        except (httpx.HTTPError, ValueError) as exc:
            raise UpstreamError(f"home assistant service {domain}.{service}: {exc}") from exc

    async def get_state(self, entity_id: str) -> dict[str, Any] | None:
        try:
            resp = await self._client.get(f"/api/states/{entity_id}")
            if resp.status_code == 404:
                return None
            resp.raise_for_status()
            return resp.json()
        except (httpx.HTTPError, ValueError):
            return None

    async def states(self, domain: str | None = None) -> list[dict[str, Any]]:
        try:
            resp = await self._client.get("/api/states")
            resp.raise_for_status()
            states = resp.json()
        except (httpx.HTTPError, ValueError) as exc:
            raise UpstreamError(f"home assistant states: {exc}") from exc
        if domain:
            return [s for s in states if str(s.get("entity_id", "")).startswith(domain + ".")]
        return states

    async def api_ok(self) -> bool:
        try:
            resp = await self._client.get("/api/", timeout=3.0)
            return resp.status_code == 200
        except httpx.HTTPError:
            return False

    async def announce(self, entity_id: str, message: str) -> None:
        await self.call_service(
            "assist_satellite", "announce", {"entity_id": entity_id, "message": message}
        )

    async def publish_mqtt(self, topic: str, payload: dict[str, Any]) -> None:
        """Cheap way to get a value into HA without a broker client.

        HA's own MQTT integration republishes it for its own sensors.
        """
        try:
            await self.call_service(
                "mqtt",
                "publish",
                {"topic": topic, "payload": json.dumps(payload), "retain": True},
            )
        except UpstreamError:
            # Not fatal: the dashboard gets the event over the WebSocket anyway.
            log.debug("mqtt publish via HA failed for %s", topic)


# ------------------------------------------------------------------------ Hermes
class Hermes:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self._client = httpx.AsyncClient(
            base_url=settings.hermes_url,
            headers={
                "Authorization": f"Bearer {settings.hermes_key}",
                "Content-Type": "application/json",
            },
            timeout=httpx.Timeout(settings.hermes_timeout_s, connect=3.0),
        )

    async def close(self) -> None:
        await self._client.aclose()

    async def chat(self, messages: list[dict[str, str]]) -> str:
        payload = {
            "model": self.settings.hermes_model,
            "messages": messages,
            "stream": False,
            "temperature": 0.6,
            "max_tokens": 300,
        }
        headers = {"X-Hermes-Session-Id": self.settings.session_id}
        try:
            resp = await self._client.post(
                "/v1/chat/completions", json=payload, headers=headers
            )
            resp.raise_for_status()
            body = resp.json()
        except (httpx.HTTPError, ValueError) as exc:
            raise UpstreamError(f"hermes: {exc}") from exc
        try:
            return str(body["choices"][0]["message"]["content"] or "")
        except (KeyError, IndexError, TypeError) as exc:
            raise UpstreamError("hermes: unexpected response shape") from exc

    async def healthy(self) -> tuple[bool, dict[str, Any] | None]:
        try:
            resp = await self._client.get("/v1/capabilities", timeout=4.0)
            if resp.status_code != 200:
                return False, None
            return True, resp.json()
        except (httpx.HTTPError, ValueError):
            return False, None


# ------------------------------------------------------------------------ Ollama
class Ollama:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self._client = httpx.AsyncClient(
            base_url=settings.ollama_url,
            timeout=httpx.Timeout(settings.vision_timeout_s, connect=3.0),
        )

    async def close(self) -> None:
        await self._client.aclose()

    async def loaded_models(self) -> list[dict[str, Any]]:
        try:
            resp = await self._client.get("/api/ps", timeout=4.0)
            resp.raise_for_status()
            return resp.json().get("models", [])
        except (httpx.HTTPError, ValueError):
            return []

    async def up(self) -> bool:
        """The server answers, whether or not a model is loaded right now."""
        try:
            resp = await self._client.get("/api/version", timeout=4.0)
            return resp.status_code == 200
        except httpx.HTTPError:
            return False

    async def describe(self, image_bytes: bytes, camera: str) -> str:
        """Ask the vision model for a spoken-style description of the frame."""
        prompt = (
            "This is a security camera frame from the camera called "
            f"{camera.replace('_', ' ')}. Describe the person for the homeowner "
            "in one or two short sentences: what they are wearing, what they are "
            "carrying, and what they appear to be doing. Do not guess who they "
            "are. Do not mention clothing colour details you cannot see. If no "
            "person is clearly visible, say that instead."
        )
        return await self._vision(prompt, image_bytes)

    async def describe_screen(self, image_bytes: bytes) -> str:
        """Describe a screenshot the household shared on purpose.

        Different question from a camera frame: the useful answer is what the
        page or app is and whether something on it looks wrong, not who is in
        the picture.
        """
        prompt = (
            "This is a screenshot of the user's own computer screen. They asked "
            "KIRA what is on it. Describe it for them in two or three short "
            "sentences: which application or page it is, the main thing on it, "
            "and any error, warning or dialog that is visible. Read out a heading "
            "or the error text if that is the clearest answer. Do not invent text "
            "you cannot read. Do not repeat names, e-mail addresses, phone "
            "numbers or account numbers you happen to see."
        )
        return await self._vision(prompt, image_bytes, num_predict=160)

    async def _vision(self, prompt: str, image_bytes: bytes, num_predict: int = 120) -> str:
        payload = {
            "model": self.settings.vision_model,
            "stream": False,
            "messages": [
                {
                    "role": "user",
                    "content": prompt,
                    "images": [base64.b64encode(image_bytes).decode("ascii")],
                }
            ],
            "options": {"num_predict": num_predict, "temperature": 0.3},
        }
        try:
            resp = await self._client.post("/api/chat", json=payload)
            resp.raise_for_status()
            body = resp.json()
        except (httpx.HTTPError, ValueError) as exc:
            raise UpstreamError(f"ollama vision: {exc}") from exc
        message = (body.get("message") or {}).get("content") or ""
        return str(message).strip()


# ----------------------------------------------------------------------- Wyoming
async def wyoming_describe(address: str, timeout: float = 2.0) -> bool:
    """True if a Wyoming service answers `describe` at host:port."""
    host, _, port = address.partition(":")
    try:
        reader, writer = await asyncio.wait_for(
            asyncio.open_connection(host, int(port)), timeout=timeout
        )
    except (OSError, ValueError, asyncio.TimeoutError):
        return False
    try:
        writer.write(b'{"type": "describe"}\n')
        await writer.drain()
        line = await asyncio.wait_for(reader.readline(), timeout=timeout)
        if not line:
            return False
        data = json.loads(line.decode("utf-8", "replace"))
        return bool(data.get("data")) or data.get("type") in {"info", "describe"}
    except (OSError, ValueError, asyncio.TimeoutError):
        return False
    finally:
        writer.close()
        try:
            await writer.wait_closed()
        except OSError:
            pass
