"""Look at one screenshot: the inputs it refuses, and the promise it keeps.

The promise is narrow and worth a test: the image goes to the vision model, the
answer is spoken, and the image itself is not written to the transcript, the
camera events or anywhere else.
"""

import base64

from fastapi.testclient import TestClient

import kira_bridge.app as app_module
from kira_bridge.app import app, kira
from kira_bridge.clients import UpstreamError

TOKEN = "test-token"
HEADERS = {"Authorization": f"Bearer {TOKEN}"}

# The smallest thing that passes the magic-byte check: a real JPEG header.
JPEG = b"\xff\xd8\xff\xe0" + b"\x00" * 32


def client() -> TestClient:
    return TestClient(app)


def data_url(data: bytes = JPEG) -> str:
    return "data:image/jpeg;base64," + base64.b64encode(data).decode("ascii")


def test_screen_look_needs_the_token():
    with client() as c:
        resp = c.post("/api/vision/screen", json={"image": data_url()})
        assert resp.status_code == 401


def test_screen_look_refuses_what_is_not_an_image(monkeypatch):
    called = []

    async def fake_describe(_image):
        called.append(_image)
        return "A page."

    monkeypatch.setattr(kira.ollama, "describe_screen", fake_describe)

    with client() as c:
        assert c.post("/api/vision/screen", json={}, headers=HEADERS).status_code == 422
        assert c.post(
            "/api/vision/screen", json={"image": "not base64 !!"}, headers=HEADERS
        ).status_code == 422
        # Valid base64, but the bytes are text, not a picture.
        text = base64.b64encode(b"hello").decode("ascii")
        assert c.post(
            "/api/vision/screen", json={"image": text}, headers=HEADERS
        ).status_code == 422
        # A data URL that claims to be base64 but carries none.
        assert c.post(
            "/api/vision/screen", json={"image": "data:image/jpeg,abc"}, headers=HEADERS
        ).status_code == 422
    assert called == [], "the model must not see a payload the route refused"


def test_screen_look_refuses_an_oversized_image(monkeypatch):
    monkeypatch.setattr(app_module, "MAX_SNAPSHOT_BYTES", 16)

    async def fake_describe(_image):
        return "A page."

    monkeypatch.setattr(kira.ollama, "describe_screen", fake_describe)
    with client() as c:
        resp = c.post("/api/vision/screen", json={"image": data_url()}, headers=HEADERS)
        assert resp.status_code == 413


def test_screen_look_describes_and_speaks(monkeypatch):
    announced = []

    async def fake_describe(image):
        assert image == JPEG
        return "A browser window with an invoice. One line is red: 'payment failed'."

    async def fake_announce(entity_id, message):
        announced.append((entity_id, message))

    monkeypatch.setattr(kira.ollama, "describe_screen", fake_describe)
    monkeypatch.setattr(kira.ha, "announce", fake_announce)

    before = len(kira.store.recent_transcript(50))
    with client() as c:
        resp = c.post(
            "/api/vision/screen",
            json={"image": data_url()},
            headers=HEADERS,
        )
    assert resp.status_code == 200
    body = resp.json()
    assert body["description"].startswith("A browser window")
    assert body["spoken"] == "A browser window with an invoice. One line is red: 'payment failed'."
    assert body["spoken_to"] == kira.settings.default_satellite
    assert body["model"] == kira.settings.vision_model
    assert announced == [(kira.settings.default_satellite, body["spoken"])]

    # The promise in the docstring: the picture is not kept, only the answer.
    after = kira.store.recent_transcript(50)
    assert len(after) == before
    assert all("invoice" not in str(row) for row in after)


def _satellite_states():
    # Real HA states carry no area_id: areas live in the registry, so the area
    # lookup goes through the template API (render_template below).
    return [
        {
            "entity_id": "assist_satellite.kira_kitchen",
            "state": "idle",
            "attributes": {"friendly_name": "Kitchen satellite"},
        },
        {
            "entity_id": "assist_satellite.kira_hall",
            "state": "idle",
            "attributes": {"friendly_name": "Hall satellite"},
        },
        {
            # A satellite HA named itself; only the area says which room it is in.
            "entity_id": "assist_satellite.wall_panel",
            "state": "idle",
            "attributes": {"friendly_name": "Wall panel"},
        },
    ]


def test_screen_look_finds_the_room_by_area(monkeypatch):
    announced = []
    templates = []

    async def fake_describe(_image):
        return "A settings page."

    async def fake_announce(entity_id, message):
        announced.append(entity_id)

    async def fake_states(domain=None):
        assert domain == "assist_satellite"
        return _satellite_states()

    async def fake_template(template, variables=None):
        templates.append((template, variables))
        assert "area_entities" in template
        return "light.sofa,assist_satellite.wall_panel" if variables == {"room": "living room"} else ""

    monkeypatch.setattr(kira.ollama, "describe_screen", fake_describe)
    monkeypatch.setattr(kira.ha, "announce", fake_announce)
    monkeypatch.setattr(kira.ha, "states", fake_states)
    monkeypatch.setattr(kira.ha, "render_template", fake_template)

    with client() as c:
        resp = c.post(
            "/api/vision/screen",
            json={"image": data_url(), "room": "living room"},
            headers=HEADERS,
        )
    assert resp.status_code == 200
    assert resp.json()["spoken_to"] == "assist_satellite.wall_panel"
    assert announced == ["assist_satellite.wall_panel"]
    assert templates and templates[0][1] == {"room": "living room"}
    assert kira.settings.default_satellite not in announced


def test_screen_look_matches_a_kira_room_entity_id(monkeypatch):
    announced = []

    async def fake_describe(_image):
        return "A settings page."

    async def fake_announce(entity_id, message):
        announced.append(entity_id)

    async def fake_states(domain=None):
        return _satellite_states()

    async def no_template(_template, _variables=None):
        raise AssertionError("entity-id match must not need a template call")

    monkeypatch.setattr(kira.ollama, "describe_screen", fake_describe)
    monkeypatch.setattr(kira.ha, "announce", fake_announce)
    monkeypatch.setattr(kira.ha, "states", fake_states)
    monkeypatch.setattr(kira.ha, "render_template", no_template)

    with client() as c:
        resp = c.post(
            "/api/vision/screen",
            json={"image": data_url(), "room": "Kitchen"},
            headers=HEADERS,
        )
    assert resp.status_code == 200
    assert resp.json()["spoken_to"] == "assist_satellite.kira_kitchen"
    assert announced == ["assist_satellite.kira_kitchen"]


def test_screen_look_uses_the_name_convention_when_ha_is_quiet(monkeypatch):
    announced = []

    async def fake_describe(_image):
        return "A settings page."

    async def fake_announce(entity_id, message):
        announced.append(entity_id)

    async def fake_states(domain=None):
        raise UpstreamError("home assistant states: connection refused")

    async def no_answer(_template, _variables=None):
        return None

    monkeypatch.setattr(kira.ollama, "describe_screen", fake_describe)
    monkeypatch.setattr(kira.ha, "announce", fake_announce)
    monkeypatch.setattr(kira.ha, "states", fake_states)
    monkeypatch.setattr(kira.ha, "render_template", no_answer)

    with client() as c:
        resp = c.post(
            "/api/vision/screen",
            json={"image": data_url(), "room": "Office"},
            headers=HEADERS,
        )
    assert resp.status_code == 200
    assert resp.json()["spoken_to"] == "assist_satellite.kira_office"
    assert announced == ["assist_satellite.kira_office"]


def test_screen_look_keeps_the_description_when_the_room_is_silent(monkeypatch):
    async def fake_describe(_image):
        return "A settings page."

    async def fake_announce(_entity_id, _message):
        raise UpstreamError("home assistant service assist_satellite.announce: 400")

    async def fake_states(domain=None):
        return _satellite_states()

    async def no_answer(_template, _variables=None):
        return ""

    monkeypatch.setattr(kira.ollama, "describe_screen", fake_describe)
    monkeypatch.setattr(kira.ha, "announce", fake_announce)
    monkeypatch.setattr(kira.ha, "states", fake_states)
    monkeypatch.setattr(kira.ha, "render_template", no_answer)

    with client() as c:
        resp = c.post(
            "/api/vision/screen",
            json={"image": data_url(), "room": "garage"},
            headers=HEADERS,
        )
    assert resp.status_code == 200
    body = resp.json()
    assert body["description"] == "A settings page."
    assert body["spoken_to"] is None


def test_screen_look_can_stay_silent(monkeypatch):
    announced = []

    async def fake_describe(_image):
        return "A settings page."

    async def fake_announce(entity_id, message):
        announced.append(entity_id)

    monkeypatch.setattr(kira.ollama, "describe_screen", fake_describe)
    monkeypatch.setattr(kira.ha, "announce", fake_announce)

    with client() as c:
        resp = c.post(
            "/api/vision/screen",
            json={"image": data_url(), "speak": False},
            headers=HEADERS,
        )
    assert resp.status_code == 200
    assert resp.json()["spoken_to"] is None
    assert announced == []


def test_screen_look_survives_a_dead_speaker(monkeypatch):
    async def fake_describe(_image):
        return "A settings page."

    async def fake_announce(_entity_id, _message):
        raise UpstreamError("home assistant: connection refused")

    monkeypatch.setattr(kira.ollama, "describe_screen", fake_describe)
    monkeypatch.setattr(kira.ha, "announce", fake_announce)

    with client() as c:
        resp = c.post("/api/vision/screen", json={"image": data_url()}, headers=HEADERS)
    # The description is the answer; a silent satellite does not lose it.
    assert resp.status_code == 200
    assert resp.json()["spoken_to"] is None


def test_screen_look_reports_a_vision_failure(monkeypatch):
    async def fake_describe(_image):
        raise UpstreamError("ollama vision: connection refused")

    monkeypatch.setattr(kira.ollama, "describe_screen", fake_describe)
    with client() as c:
        resp = c.post("/api/vision/screen", json={"image": data_url()}, headers=HEADERS)
    assert resp.status_code == 502
    assert resp.json()["detail"] == "the vision model did not answer"


def test_screen_look_treats_an_empty_answer_as_a_failure(monkeypatch):
    async def fake_describe(_image):
        return "   "

    monkeypatch.setattr(kira.ollama, "describe_screen", fake_describe)
    with client() as c:
        resp = c.post("/api/vision/screen", json={"image": data_url()}, headers=HEADERS)
    assert resp.status_code == 502
