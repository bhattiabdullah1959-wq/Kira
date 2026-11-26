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
            # Even the correct token waits out the window: that is the point.
            assert c.get(
                "/api/state", headers={"Authorization": f"Bearer {TOKEN}"}
            ).status_code == 429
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
