"""Auth boundary and shape of the two public faces of the bridge."""

import asyncio

from fastapi.testclient import TestClient

from kira_bridge.app import app, kira
from kira_bridge.router import Answer

TOKEN = "test-token"


def client() -> TestClient:
    return TestClient(app)


def test_healthz_is_public():
    with client() as c:
        resp = c.get("/healthz")
        assert resp.status_code == 200
        assert resp.json()["ok"] is True


def test_api_requires_the_token():
    with client() as c:
        assert c.get("/api/status").status_code == 401
        assert c.get("/api/state").status_code == 401
        assert c.post("/api/command", json={"text": "hi"}).status_code == 401
        # wrong token
        assert c.get("/api/state", headers={"Authorization": "Bearer nope"}).status_code == 401


def test_state_returns_transcript_with_token():
    with client() as c:
        resp = c.get("/api/state", headers={"Authorization": f"Bearer {TOKEN}"})
        assert resp.status_code == 200
        body = resp.json()
        assert {"transcript", "camera_events", "brain"} <= body.keys()


def test_brain_mode_validation():
    with client() as c:
        headers = {"Authorization": f"Bearer {TOKEN}"}
        bad = c.put("/api/brain", json={"mode": "turbo"}, headers=headers)
        assert bad.status_code == 422
        missing_endpoint = c.put("/api/brain", json={"mode": "remote"}, headers=headers)
        assert missing_endpoint.status_code == 422


def test_openai_compatible_shape_without_touching_the_network(monkeypatch):
    async def fake_handle(text, **kwargs):
        return Answer(text="Kitchen lights are off.", engine="ha", intent="action_done")

    monkeypatch.setattr(kira.router, "handle", fake_handle)

    with client() as c:
        resp = c.post(
            "/v1/chat/completions",
            headers={"Authorization": f"Bearer {TOKEN}"},
            json={
                "model": "kira",
                "messages": [{"role": "user", "content": "lights off"}],
                "stream": False,
            },
        )
        assert resp.status_code == 200
        body = resp.json()
        assert body["object"] == "chat.completion"
        assert body["choices"][0]["message"]["content"] == "Kitchen lights are off."
        assert body["kira"]["engine"] == "ha"


def test_streaming_returns_sse_and_done(monkeypatch):
    async def fake_handle(text, **kwargs):
        return Answer(text="Hello.", engine="hermes")

    monkeypatch.setattr(kira.router, "handle", fake_handle)

    with client() as c:
        with c.stream(
            "POST",
            "/v1/chat/completions",
            headers={"Authorization": f"Bearer {TOKEN}"},
            json={"model": "kira", "stream": True,
                  "messages": [{"role": "user", "content": "hi"}]},
        ) as resp:
            assert resp.status_code == 200
            body = "".join(resp.iter_text())
    assert "chat.completion.chunk" in body
    assert body.strip().endswith("data: [DONE]")


def test_unknown_camera_is_rejected():
    with client() as c:
        resp = c.post(
            "/api/intruder",
            headers={"Authorization": f"Bearer {TOKEN}"},
            json={"camera": "../etc/passwd"},
        )
        assert resp.status_code == 422


def test_failed_auth_is_throttled_per_address():
    import kira_bridge.app as app_module

    app_module._AUTH_FAILURES.clear()
    try:
        with client() as c:
            for _ in range(app_module._AUTH_MAX_FAILURES):
                assert c.get(
                    "/api/state", headers={"Authorization": "Bearer nope"}
                ).status_code == 401
            throttled = c.get(
                "/api/state", headers={"Authorization": "Bearer nope"}
            )
            assert throttled.status_code == 429
            assert throttled.headers["retry-after"] == "60"
            # A valid token still works: behind the tunnel every request has the
            # same client address, so 20 bad guesses must not lock out the owner.
            assert c.get(
                "/api/state", headers={"Authorization": f"Bearer {TOKEN}"}
            ).status_code == 200
            # The window is cleared by the good request; a new bad guess is 401.
            assert c.get(
                "/api/state", headers={"Authorization": "Bearer nope"}
            ).status_code == 401
    finally:
        app_module._AUTH_FAILURES.clear()


def test_long_inputs_are_rejected(monkeypatch):
    async def fake_handle(text, **kwargs):
        return Answer(text="ok", engine="ha")

    # Do not touch the shared upstream clients: earlier tests closed them.
    monkeypatch.setattr(kira.router, "handle", fake_handle)
    headers = {"Authorization": f"Bearer {TOKEN}"}
    with client() as c:
        assert c.post(
            "/api/command", json={"text": "x" * 2001}, headers=headers
        ).status_code == 422
        assert c.post(
            "/api/web/ask", json={"question": "x" * 2001}, headers=headers
        ).status_code == 422
        assert c.post(
            "/api/library/items",
            json={"title": "x" * 301, "artist": "Band"},
            headers=headers,
        ).status_code == 422
        # And a normal one still works.
        normal = c.post("/api/command", json={"text": "lights off"}, headers=headers)
        assert normal.status_code == 200
        assert normal.json()["text"] == "ok"


def test_net_offline_endpoint_is_the_visible_household_switch(monkeypatch):
    published = []

    async def fake_publish(topic, payload):
        published.append((topic, payload))

    monkeypatch.setattr(kira.ha, "publish_mqtt", fake_publish)
    headers = {"Authorization": f"Bearer {TOKEN}"}
    try:
        with client() as c:
            off = c.put("/api/net/offline", json={"manual_offline": True}, headers=headers)
            assert off.status_code == 200
            body = off.json()
            assert body["manual_offline"] is True
            assert body["up"] is False
            assert kira.gate.manual_offline is True
            assert published[-1][0] == "kira/net"
            assert published[-1][1]["manual_offline"] is True

            on = c.put("/api/net/offline", json={"manual_offline": False}, headers=headers)
            assert on.status_code == 200
            assert on.json()["manual_offline"] is False
            assert kira.gate.manual_offline is False
            assert published[-1][1]["manual_offline"] is False
    finally:
        kira.gate.set_manual_offline(False)


def test_bridge_needs_no_account_or_billing_configuration():
    import dataclasses

    from kira_bridge.config import settings as bridge_settings

    names = {field.name for field in dataclasses.fields(bridge_settings)}
    forbidden = ("account", "subscription", "billing", "stripe", "checkout")
    assert not {name for name in names if any(word in name for word in forbidden)}

    # The only credential the core needs is the LAN token, and the process is
    # healthy with exactly the test configuration.
    with client() as c:
        assert c.get("/healthz").status_code == 200


def test_clear_transcript_endpoint_deletes_the_sqlite_rows():
    headers = {"Authorization": f"Bearer {TOKEN}"}
    kira.store.add_transcript("user", "something private", "ha")
    assert kira.store.recent_transcript(5)

    with client() as c:
        assert c.delete("/api/transcript").status_code == 401
        resp = c.delete("/api/transcript", headers=headers)
        assert resp.status_code == 200
        assert resp.json()["cleared"] >= 1
        assert kira.store.recent_transcript(5) == []


def test_snapshot_hosts_allow_the_box_and_reject_a_foreign_host():
    from kira_bridge.app import _allowed_snapshot

    # The HA automation builds Frigate URLs with KIRA_HOST, not the compose name.
    assert _allowed_snapshot("http://192.168.1.20:5000/api/events/evt-1/snapshot.jpg")
    assert _allowed_snapshot("http://frigate.invalid/api/events/evt-1/snapshot.jpg")
    assert not _allowed_snapshot("http://foreign.invalid/snap.jpg")
    assert not _allowed_snapshot("file:///etc/passwd")
    assert not _allowed_snapshot("http://192.168.1.20:abc/snap.jpg")
    assert not _allowed_snapshot("http://192.168.1.20:99999/snap.jpg")


def test_intruder_snapshot_falls_back_to_frigate_by_event_id(monkeypatch):
    import httpx

    from kira_bridge import app as app_module

    seen = []

    def handler(request):
        seen.append(str(request.url))
        return httpx.Response(200, content=b"\xff\xd8\xff\xe0" + b"\x00" * 16)

    real_async_client = httpx.AsyncClient

    def fake_client(*args, **kwargs):
        kwargs.pop("timeout", None)
        return real_async_client(transport=httpx.MockTransport(handler))

    monkeypatch.setattr(app_module.httpx, "AsyncClient", fake_client)
    body = {
        "snapshot_url": "http://foreign.invalid/api/events/evt-1/snapshot.jpg",
        "event_id": "evt-1",
    }
    assert app_module._snapshot_urls(body) == [
        "http://frigate.invalid/api/events/evt-1/snapshot.jpg"
    ]
    data = asyncio.run(app_module._fetch_snapshot(body))
    assert data is not None and data.startswith(b"\xff\xd8\xff")
    assert seen == ["http://frigate.invalid/api/events/evt-1/snapshot.jpg"]


def test_status_maps_wyoming_services_by_name_and_counts_idle_ollama(monkeypatch):
    import dataclasses

    import kira_bridge.status as status_module

    class FakeHA:
        async def api_ok(self):
            return True

        async def states(self, domain):
            return []

    class FakeHermes:
        async def healthy(self):
            return True, {"model": "hermes-agent"}

    class FakeOllama:
        async def loaded_models(self):
            return []  # healthy but idle: no model loaded right now

        async def up(self):
            return True

    async def fake_describe(address):
        return address == "wake:10400"

    async def fake_http(url):
        return False

    monkeypatch.setattr(status_module, "wyoming_describe", fake_describe)
    monkeypatch.setattr(status_module, "_http_up", fake_http)
    settings = dataclasses.replace(
        kira.settings,
        wyoming={"openWakeWord": "wake:10400", "Whisper": "whisper:10300", "Piper": "piper:10200"},
    )
    result = asyncio.run(
        status_module.collect(settings, FakeHA(), FakeHermes(), FakeOllama(), kira.store)
    )
    assert result["services"]["openwakeword"] is True
    assert result["services"]["whisper"] is False
    assert result["services"]["piper"] is False
    assert result["services"]["ollama"] is True


def test_nvidia_smi_line_becomes_gpu_metrics():
    from kira_bridge.status import _parse_nvidia_smi

    parsed = _parse_nvidia_smi("37, 45, 1500, 12288, NVIDIA GeForce RTX 3060\n")
    assert parsed == {
        "present": True,
        "busy_percent": 37,
        "temp_c": 45.0,
        "vram_used_mb": 1500,
        "vram_total_mb": 12288,
        "name": "NVIDIA GeForce RTX 3060",
    }
    assert _parse_nvidia_smi("") is None
    assert _parse_nvidia_smi("N/A, 45, 1500, 12288, RTX") is None


def test_store_connections_enforce_foreign_keys():
    conn = kira.store._connect()
    try:
        assert conn.execute("PRAGMA foreign_keys").fetchone()[0] == 1
    finally:
        conn.close()


def test_store_connections_close_when_the_with_block_ends():
    import sqlite3

    import pytest

    with kira.store._connect() as conn:
        assert conn.execute("SELECT 1").fetchone()[0] == 1
    with pytest.raises(sqlite3.ProgrammingError):
        conn.execute("SELECT 1")


def test_chat_completions_rejects_bad_json_and_message_shapes():
    headers = {"Authorization": f"Bearer {TOKEN}"}
    with client() as c:
        bad_json = c.post(
            "/v1/chat/completions",
            headers={**headers, "Content-Type": "application/json"},
            content=b"{not json",
        )
        assert bad_json.status_code == 422
        not_list = c.post(
            "/v1/chat/completions", headers=headers, json={"messages": "hi"}
        )
        assert not_list.status_code == 422
        not_object = c.post(
            "/v1/chat/completions", headers=headers, json=[]
        )
        assert not_object.status_code == 422


def test_web_search_limit_is_validated():
    headers = {"Authorization": f"Bearer {TOKEN}"}
    with client() as c:
        for limit in ("abc", 0, 11, -1):
            resp = c.post(
                "/api/web/search", json={"query": "news", "limit": limit}, headers=headers
            )
            assert resp.status_code == 422, limit


def test_intruder_accepts_non_list_zones(monkeypatch):
    from kira_bridge import app as app_module

    async def fake_snapshot(_body):
        return None

    async def fake_announce(_entity, _message):
        pass

    async def fake_publish(_topic, _payload):
        pass

    monkeypatch.setattr(app_module, "_fetch_snapshot", fake_snapshot)
    monkeypatch.setattr(kira.ha, "announce", fake_announce)
    monkeypatch.setattr(kira.ha, "publish_mqtt", fake_publish)
    event_id = "evt-zones-test"
    with client() as c:
        resp = c.post(
            "/api/intruder",
            headers={"Authorization": f"Bearer {TOKEN}"},
            json={"camera": "front_door", "event_id": event_id, "zones": 5, "speak": False},
        )
    assert resp.status_code == 200
    events = kira.store.recent_camera_events(20)
    stored = next(event for event in events if event["id"] == event_id)
    assert stored["zones"] == []


def test_camera_event_snapshot_quotes_the_event_id(monkeypatch):
    import asyncio

    import httpx

    from kira_bridge import app as app_module

    seen = []

    def handler(request):
        seen.append(str(request.url))
        return httpx.Response(200, content=b"\xff\xd8\xff\xe0" + b"\x00" * 16)

    real_async_client = httpx.AsyncClient

    def fake_client(*args, **kwargs):
        kwargs.pop("timeout", None)
        return real_async_client(transport=httpx.MockTransport(handler))

    monkeypatch.setattr(app_module.httpx, "AsyncClient", fake_client)
    resp = asyncio.run(app_module.camera_event_snapshot("../snapshot"))
    assert resp.status_code == 200
    assert seen == ["http://frigate.invalid/api/events/..%2Fsnapshot/snapshot.jpg?bbox=1"]


def test_second_lifespan_reopens_the_upstream_clients():
    with client() as first:
        assert first.get("/healthz").status_code == 200
    assert kira.ha._client.is_closed is True
    with client() as second:
        assert second.get("/healthz").status_code == 200
        assert kira.ha._client.is_closed is False
        assert kira.hermes._client.is_closed is False
        assert kira.ollama._client.is_closed is False
