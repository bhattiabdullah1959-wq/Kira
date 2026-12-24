"""The optional layers: gate, web, social, music, library.

Everything here is exercised with injected probes/adapters, so the suite is
offline by construction and deterministic.
"""

from __future__ import annotations

import asyncio
import dataclasses
import os
import time
from pathlib import Path

import httpx
import pytest

import kira_bridge.web as web_module
from kira_bridge.config import settings
from kira_bridge.events import EventBus
from kira_bridge.library import Library, ProbeResult
from kira_bridge.music import MusicRouter, SourceFailed
from kira_bridge.net import NetGate
from kira_bridge.social import SocialService
from kira_bridge.store import Store
from kira_bridge.web import WebTools


@pytest.fixture
def store(tmp_path):
    return Store(str(tmp_path / "kira.sqlite3"), 50)


def gate_up(store, bus=None) -> NetGate:
    async def probe():
        return True, 12, "ok"
    return NetGate(settings, store, bus or EventBus(), probe=probe)


def gate_down(store, reason="timeout") -> NetGate:
    async def probe():
        return False, 2000, reason
    return NetGate(settings, store, EventBus(), probe=probe)


# ------------------------------------------------------------------- the gate
def test_gate_reports_measured_state(store):
    gate = gate_up(store)
    ok, reason = asyncio_run(gate.allowed(fresh=True))
    assert ok is True and reason is None
    snapshot = gate.snapshot()
    assert snapshot["up"] is True and snapshot["measured_up"] is True
    assert snapshot["reason"] == "ok"


def test_gate_reports_why_it_is_closed(store):
    gate = gate_down(store, reason="dns")
    ok, reason = asyncio_run(gate.allowed(fresh=True))
    assert ok is False and reason == "dns"
    assert gate.snapshot()["up"] is False


def test_manual_offline_forces_the_gate_closed(store):
    gate = gate_up(store)
    asyncio_run(gate.allowed(fresh=True))
    gate.set_manual_offline(True)
    ok, reason = asyncio_run(gate.allowed())
    assert ok is False and reason == "manual_offline"
    # the measurement is still allowed to be true — the gate is policy, not truth
    assert gate.snapshot()["measured_up"] is True
    gate.set_manual_offline(False)
    assert asyncio_run(gate.allowed())[0] is True


def test_gate_records_history(store):
    gate = gate_up(store)
    asyncio_run(gate.allowed(fresh=True))
    last = store.last_net_check()
    assert last["up"] == 1 and last["reason"] == "ok"


# ---------------------------------------------------------------------- web
def test_live_questions_are_recognised_without_hijacking_house_commands():
    assert web_module.should_look_up("what was the arsenal score")
    assert web_module.should_look_up("look up the opening hours of the tip")
    assert web_module.should_look_up("how much is a train to leeds")
    assert not web_module.should_look_up("turn on the kitchen light")
    assert not web_module.should_look_up("set a timer for ten minutes")


def test_web_ask_offline_is_honest_and_recorded(store):
    gate = gate_down(store, reason="timeout")
    web = WebTools(settings, store, gate, EventBus())
    result = asyncio_run(web.ask("who won last night"))
    assert result["used_web"] is False
    assert result["degraded_reason"] == "timeout"
    assert result["sources"] == []
    turn = store.last_web_turn()
    assert turn["used_web"] == 0 and turn["degraded_reason"] == "timeout"


def test_web_ask_can_skip_recording_for_guests(store):
    gate = gate_down(store, reason="timeout")
    web = WebTools(settings, store, gate, EventBus())
    result = asyncio_run(web.ask("who won last night", record=False))
    assert result["used_web"] is False
    assert store.last_web_turn() is None


def test_web_read_blocks_private_addresses(store):
    web = WebTools(settings, store, gate_up(store), EventBus())
    with pytest.raises(PermissionError):
        asyncio_run(web.read("http://127.0.0.1:8123/api/"))


def test_web_ask_records_sources_when_online(store, monkeypatch):
    monkeypatch.setattr(web_module, "_public_host", lambda host: True)

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/search":
            return httpx.Response(200, json={"results": [
                {"title": "BBC Weather", "url": "https://example.com/weather",
                 "content": "Rain expected."},
            ]})
        return httpx.Response(200, html="<html><title>Weather</title>"
                                       "<body><p>Rain expected after four.</p></body></html>")

    async def summarise(question, extracts, sources):
        return "Rain after four, according to the BBC."

    http = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    web = WebTools(settings, store, gate_up(store), EventBus(), http=http,
                   summariser=summarise)
    result = asyncio_run(web.ask("what's the weather"))
    assert result["used_web"] is True
    assert "BBC" in result["answer"]
    assert result["sources"][0]["url"] == "https://example.com/weather"
    turn = store.last_web_turn()
    assert turn["used_web"] == 1
    assert turn["sources"][0]["title"] == "BBC Weather"


def test_web_read_extracts_readable_text(store, monkeypatch):
    monkeypatch.setattr(web_module, "_public_host", lambda host: True)

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, html="<html><head><title>T</title>"
                                       "<style>x{}</style></head><body>"
                                       "<script>bad()</script><p>Hello &amp; welcome.</p>"
                                       "</body></html>")

    web = WebTools(settings, store, gate_up(store), EventBus(),
                   http=httpx.AsyncClient(transport=httpx.MockTransport(handler)))
    page = asyncio_run(web.read("https://example.com/page"))
    assert page["title"] == "T"
    assert "Hello & welcome." in page["text"]
    assert "bad()" not in page["text"]


# -------------------------------------------------------------------- social
def social_with(store, executors=None, gate=None) -> SocialService:
    return SocialService(settings, store, gate or gate_up(store), EventBus(),
                         executors=executors or {})


def test_social_is_off_by_default(store):
    social = social_with(store)
    result = asyncio_run(social.request("youtube", "read", None, "jazz"))
    assert result == {"blocked": True, "reason": "social_off"}


def test_read_only_blocks_writes_but_allows_reads(store):
    store.set_flag("social_off", False)
    social = social_with(store, executors={
        ("youtube", "read"): lambda action, secret: asyncio.sleep(0, result="jazz results"),
    })
    social.set_enabled("youtube", True, read_only=True)
    write = asyncio_run(social.request("youtube", "post", "@sam", "hello"))
    assert write["blocked"] is True and write["reason"] == "read_only"
    read = asyncio_run(social.request("youtube", "read", None, "jazz"))
    assert read["blocked"] is False and read["result"] == "jazz results"


def test_write_needs_a_fresh_yes_and_cannot_be_skipped(store):
    store.set_flag("social_off", False)
    calls = []

    async def post(action, secret):
        calls.append(action["payload_preview"])
        return "posted"

    social = social_with(store, executors={("youtube", "post"): post})
    social.set_enabled("youtube", True, read_only=False)

    asked = asyncio_run(social.request("youtube", "post", "@sam", "running late"))
    assert asked["state"] == "asked"
    assert asked["readback"] == "Post this to @sam: 'running late'. Confirm?"
    assert calls == []                       # nothing happened yet
    assert store.pending_social()["id"] == asked["pending_id"]

    second = asyncio_run(social.request("youtube", "post", "@sam", "again"))
    assert second["blocked"] is True and second["reason"] == "pending_confirmation"

    done = asyncio_run(social.confirm(asked["pending_id"], "yes", "voice"))
    assert done["state"] == "done" and calls == ["running late"]
    assert store.recent_social_actions(1)[0]["state"] == "done"


def test_declining_never_executes(store):
    store.set_flag("social_off", False)
    calls = []

    async def post(action, secret):
        calls.append(action["id"])
        return "posted"

    social = social_with(store, executors={("youtube", "post"): post})
    social.set_enabled("youtube", True, read_only=False)
    asked = asyncio_run(social.request("youtube", "post", "@sam", "hi"))
    declined = asyncio_run(social.confirm(asked["pending_id"], "no", "ui"))
    assert declined["state"] == "declined" and calls == []


def test_kill_switch_voids_a_pending_action(store):
    store.set_flag("social_off", False)
    social = social_with(store, executors={
        ("youtube", "post"): lambda a, s: asyncio.sleep(0, result="posted"),
    })
    social.set_enabled("youtube", True, read_only=False)
    asked = asyncio_run(social.request("youtube", "post", "@sam", "hi"))
    social.set_off(True)
    result = asyncio_run(social.confirm(asked["pending_id"], "yes", "voice"))
    assert result["state"] == "stale"
    assert store.recent_social_actions(1)[0]["state"] == "voided"


def test_guest_mode_blocks_social(store):
    store.set_flag("social_off", False)
    store.set_flag("guest_mode", True)
    social = social_with(store)
    social.set_enabled("youtube", True, read_only=False)
    result = asyncio_run(social.request("youtube", "post", "@sam", "hi"))
    assert result["blocked"] is True and result["reason"] == "guest_mode"


def test_social_requires_connectivity(store):
    store.set_flag("social_off", False)
    gate = gate_down(store, reason="timeout")
    social = social_with(store, gate=gate)
    social.set_enabled("youtube", True, read_only=True)
    result = asyncio_run(social.request("youtube", "read", None, "jazz"))
    assert result["blocked"] is True and result["reason"] == "timeout"


def test_supported_write_executor_absent_is_reported(store):
    store.set_flag("social_off", False)
    social = social_with(store)
    social.set_enabled("instagram", True, read_only=False)
    asked = asyncio_run(social.request("instagram", "post", None, "hello"))
    done = asyncio_run(social.confirm(asked["pending_id"], "yes", "voice"))
    assert done["state"] == "failed" and done["reason"] == "not_supported"


# --------------------------------------------------------------------- music
def test_music_falls_through_sources_silently(store):
    seen = []

    async def youtube(query, player, router):
        seen.append("youtube")
        raise SourceFailed("blocked")

    async def radio(query, player, router):
        seen.append("radio")
        return {"matched_title": "Jazz FM"}

    async def local(query, player, router):
        seen.append("local")
        return {"matched_title": "Local Jazz"}

    router = MusicRouter(settings, store, gate_up(store), EventBus(), ha=object(),
                         adapters={"youtube": youtube, "radio": radio, "local": local})
    result = asyncio_run(router.play("jazz"))
    assert seen == ["youtube", "radio"]
    assert result["source"] == "radio" and result["badge"] == "RADIO"
    assert result["fallback_from"] == "youtube"
    plays = store.recent_music_plays(5)
    assert {p["source"] for p in plays} == {"youtube", "radio"}


def test_music_all_online_failing_says_so_then_plays_local(store):
    async def fail(query, player, router):
        raise SourceFailed("nope")

    async def local(query, player, router):
        return {"matched_title": "Local Jazz"}

    router = MusicRouter(settings, store, gate_up(store), EventBus(), ha=object(),
                         adapters={"youtube": fail, "radio": fail, "local": local})
    result = asyncio_run(router.play("jazz"))
    assert result["source"] == "local"
    assert "online sources unreachable" in result["note"]


def test_music_offline_skips_online_entirely(store):
    seen = []

    async def anything(query, player, router):
        seen.append("online")
        return {"matched_title": "x"}

    async def local(query, player, router):
        return {"matched_title": "Local Jazz"}

    router = MusicRouter(settings, store, gate_down(store), EventBus(), ha=object(),
                         adapters={"youtube": anything, "radio": anything, "local": local})
    result = asyncio_run(router.play("jazz"))
    assert seen == []
    assert result["source"] == "local"
    assert "internet down" in result["note"]


def test_music_override_goes_straight_to_local(store):
    async def online(query, player, router):
        raise AssertionError("online path must not run")

    async def local(query, player, router):
        return {"matched_title": "Local Jazz"}

    router = MusicRouter(settings, store, gate_up(store), EventBus(), ha=object(),
                         adapters={"youtube": online, "radio": online, "local": local})
    result = asyncio_run(router.play("jazz", override="local"))
    assert result["source"] == "local"


# ------------------------------------------------------------------- library
def make_library(store, tmp_path, probe=None, scanner=None) -> Library:
    # Per-test directories: two import tests must not share a destination.
    cfg = dataclasses.replace(
        settings,
        drop_dir=str(tmp_path / "drop"),
        music_dir=str(tmp_path / "music"),
        rejected_dir=str(tmp_path / "drop" / "rejected"),
    )
    return Library(
        cfg, store, EventBus(), ha=None,
        probe=probe or (lambda path: ProbeResult(
            ok=True, duration_s=200, tags={"title": "Song", "artist": "Band", "album": "Record"})),
        tagger=lambda path: {},
        mb_lookup=lambda artist, title: asyncio.sleep(0, result=None),
        scanner=scanner or (lambda: asyncio.sleep(0, result=True)),
    )


def test_wanted_offer_respects_declines(store, tmp_path):
    library = make_library(store, tmp_path)
    first = library.offer(title="Song", artist="Band")
    assert first["offer"] is True and "wanted list" in first["line"]

    added = library.add(title="Song", artist="Band", played_from="youtube")
    assert added["created"] is True
    again = library.offer(title="Song", artist="Band")
    assert again["offer"] is False and again["reason"] == "already_listed"

    library.decline(added["item"]["id"])
    declined = library.offer(title="Song", artist="Band")
    assert declined["offer"] is False and declined["reason"] == "recently_declined"


def test_auto_add_skips_the_offer(store, tmp_path):
    store.set_flag("library_auto_add", True)
    library = make_library(store, tmp_path)
    result = library.offer(title="Song", artist="Band")
    assert result["offer"] is False and result["reason"] == "auto_added"
    assert result["item"]["status"] == "wanted"


def test_import_tags_files_scans_and_matches(store, tmp_path):
    library = make_library(store, tmp_path)
    library.drop.mkdir(parents=True, exist_ok=True)
    wanted = store.add_wanted(title="Song", artist="Band")

    path = library.drop / "track.mp3"
    path.write_bytes(b"not really audio but a stable hash")
    os.utime(path, (time.time() - 30, time.time() - 30))

    scans = []

    async def scanner():
        scans.append(True)
        return True

    library = make_library(store, tmp_path, scanner=scanner)
    result = asyncio_run(library.import_file(path))
    assert result["state"] == "imported"
    assert result["matched"] is True
    assert result["spoken"] == "Added Song to your library."
    assert scans == [True]
    assert store.wanted_item(wanted["id"])["status"] == "added"
    assert os.path.exists(result["file"])


def test_import_rejects_duplicates_and_corrupt_files(store, tmp_path):
    library = make_library(store, tmp_path)
    library.drop.mkdir(parents=True, exist_ok=True)

    first = library.drop / "a.mp3"
    first.write_bytes(b"same bytes")
    os.utime(first, (time.time() - 30, time.time() - 30))
    assert asyncio_run(library.import_file(first))["state"] == "imported"

    copy = library.drop / "b.mp3"
    copy.write_bytes(b"same bytes")
    os.utime(copy, (time.time() - 30, time.time() - 30))
    duplicate = asyncio_run(library.import_file(copy))
    assert duplicate["state"] == "rejected" and duplicate["reason"] == "duplicate"

    broken = library.drop / "c.mp3"
    broken.write_bytes(b"broken")
    os.utime(broken, (time.time() - 30, time.time() - 30))
    corrupt_library = make_library(
        store, tmp_path,
        probe=lambda p: ProbeResult(ok=False, reason="corrupt"),
    )
    corrupt = asyncio_run(corrupt_library.import_file(broken))
    assert corrupt["state"] == "rejected" and corrupt["reason"] == "corrupt"


def test_links_are_allowlisted_and_have_no_payment(store, tmp_path):
    library = make_library(store, tmp_path)
    links = library.links("Song", "Band")
    assert links, "expected store links"
    allowed = {"bandcamp", "qobuz", "7digital", "fma", "jamendo", "archive", "ccmixter"}
    assert {link["kind"] for link in links} <= allowed
    assert all(link["url"].startswith("https://") or link["url"].startswith("http://")
               for link in links)


def test_router_routes_live_questions_through_the_gate(monkeypatch):
    from kira_bridge.app import kira

    calls = []

    class FakeWeb:
        def should_look_up(self, text):
            return "score" in text

        async def ask(self, question):
            calls.append(question)
            return {"answer": "Two–one, according to the BBC.", "used_web": True,
                    "sources": [{"title": "BBC", "url": "https://example.com"}],
                    "degraded_reason": None}

    async def no_ha(*args, **kwargs):
        return None

    monkeypatch.setattr(kira.router, "web", FakeWeb())
    monkeypatch.setattr(kira.ha, "converse", no_ha)
    answer = asyncio_run(kira.router.handle("what was the score"))
    assert answer.engine == "web"
    assert "BBC" in answer.text
    assert calls == ["what was the score"]


def test_router_refuses_live_questions_with_the_gate_closed(monkeypatch):
    from kira_bridge.app import kira

    class ClosedWeb:
        def should_look_up(self, text):
            return True

        async def ask(self, question):
            return {"answer": "", "used_web": False, "sources": [],
                    "degraded_reason": "manual_offline"}

    async def no_ha(*args, **kwargs):
        return None

    monkeypatch.setattr(kira.router, "web", ClosedWeb())
    monkeypatch.setattr(kira.ha, "converse", no_ha)
    answer = asyncio_run(kira.router.handle("who won last night"))
    assert answer.engine == "local"
    assert "internet is switched off" in answer.text


def test_social_confirmation_uses_utc_not_local_time(store):
    store.set_flag("social_off", False)
    calls = []

    async def post(action, secret):
        calls.append(action["id"])
        return "posted"

    social = social_with(store, executors={("youtube", "post"): post})
    social.set_enabled("youtube", True, read_only=False)
    old_tz = os.environ.get("TZ")
    os.environ["TZ"] = "Europe/Berlin"
    if hasattr(time, "tzset"):
        time.tzset()
    try:
        asked = asyncio_run(social.request("youtube", "post", "@sam", "hi"))
        done = asyncio_run(social.confirm(asked["pending_id"], "yes", "voice"))
    finally:
        if old_tz is None:
            os.environ.pop("TZ", None)
        else:
            os.environ["TZ"] = old_tz
        if hasattr(time, "tzset"):
            time.tzset()
    assert done["state"] == "done" and calls == [asked["pending_id"]]


def test_stale_pending_action_does_not_block_a_new_request(store):
    store.set_flag("social_off", False)
    social = social_with(store, executors={
        ("youtube", "post"): lambda action, secret: asyncio.sleep(0, result="posted"),
    })
    social.set_enabled("youtube", True, read_only=False)
    old = asyncio_run(social.request("youtube", "post", "@sam", "old"))
    with store._connect() as conn:
        conn.execute(
            "UPDATE social_actions SET asked_at = ? WHERE id = ?",
            ("2020-01-01T00:00:00.000000Z", old["pending_id"]),
        )
    fresh = asyncio_run(social.request("youtube", "post", "@sam", "new"))
    assert fresh["blocked"] is False and fresh["state"] == "asked"
    rows = {row["id"]: row for row in store.recent_social_actions(10)}
    assert rows[old["pending_id"]]["state"] == "declined"
    assert rows[old["pending_id"]]["reason"] == "expired"


def test_music_local_miss_is_reported_and_each_source_recorded_once(store):
    async def fail(query, player, router):
        raise SourceFailed("nope")

    router = MusicRouter(settings, store, gate_up(store), EventBus(), ha=object(),
                         adapters={"youtube": fail, "radio": fail, "local": fail})
    result = asyncio_run(router.play("jazz"))
    assert result["ok"] is False and result["source"] == "local"
    assert "not in your local library" in result["note"]
    plays = store.recent_music_plays(10)
    assert sorted(play["source"] for play in plays) == ["local", "radio", "youtube"]


def test_offline_local_miss_returns_a_result_not_an_exception(store):
    async def fail(query, player, router):
        raise SourceFailed("not in the local library")

    router = MusicRouter(settings, store, gate_down(store), EventBus(), ha=object(),
                         adapters={"local": fail})
    result = asyncio_run(router.play("jazz"))
    assert result["ok"] is False and result["source"] == "local"
    assert "not in your local library" in result["note"]


def test_rejected_file_can_be_dropped_again(store, tmp_path):
    library = make_library(
        store, tmp_path, probe=lambda p: ProbeResult(ok=False, reason="corrupt")
    )
    library.drop.mkdir(parents=True, exist_ok=True)
    for name in ("one.mp3", "two.mp3"):
        path = library.drop / name
        path.write_bytes(b"same corrupt bytes")
        os.utime(path, (time.time() - 30, time.time() - 30))
        result = asyncio_run(library.import_file(path))
        assert result["state"] == "rejected" and result["reason"] == "corrupt"
    assert len(list(library.rejected.iterdir())) == 2


def test_quarantine_does_not_overwrite_an_earlier_rejected_file(store, tmp_path):
    library = make_library(
        store, tmp_path, probe=lambda p: ProbeResult(ok=False, reason="corrupt")
    )
    library.drop.mkdir(parents=True, exist_ok=True)
    path = library.drop / "track.mp3"
    for payload in (b"first bad file", b"second bad file"):
        path.write_bytes(payload)
        os.utime(path, (time.time() - 30, time.time() - 30))
        assert asyncio_run(library.import_file(path))["state"] == "rejected"
    names = sorted(item.name for item in library.rejected.iterdir())
    assert names == ["track-1.mp3", "track.mp3"]
    assert (library.rejected / "track.mp3").read_bytes() == b"first bad file"


def test_decline_window_uses_utc_stamps(store, tmp_path):
    import calendar

    old_tz = os.environ.get("TZ")
    os.environ["TZ"] = "Europe/Berlin"
    if hasattr(time, "tzset"):
        time.tzset()
    try:
        library = make_library(store, tmp_path)
        item = library.add(title="Song", artist="Band", played_from="youtube")["item"]
        library.decline(item["id"])
        again = library.offer(title="Song", artist="Band")
    finally:
        if old_tz is None:
            os.environ.pop("TZ", None)
        else:
            os.environ["TZ"] = old_tz
        if hasattr(time, "tzset"):
            time.tzset()
    stamp = store.wanted_item(item["id"])["declined_at"]
    parsed = calendar.timegm(time.strptime(stamp, "%Y-%m-%dT%H:%M:%SZ"))
    assert abs(parsed - time.time()) < 5
    assert again["offer"] is False and again["reason"] == "recently_declined"


def test_public_host_rejects_shared_and_private_ranges():
    assert not web_module._public_host("100.64.0.1")
    assert not web_module._public_host("192.168.1.20")
    assert not web_module._public_host("127.0.0.1")
    assert web_module._public_host("1.1.1.1")


def test_web_read_stops_at_the_size_limit(store, monkeypatch):
    monkeypatch.setattr(web_module, "_public_host", lambda host: True)
    cfg = dataclasses.replace(settings, page_max_bytes=32)

    def handler(request):
        return httpx.Response(200, content=b"x" * 100,
                              headers={"content-type": "text/html"})

    web = WebTools(cfg, store, gate_up(store), EventBus(),
                   http=httpx.AsyncClient(transport=httpx.MockTransport(handler)))
    with pytest.raises(RuntimeError, match="page too large"):
        asyncio_run(web.read("https://example.com/big"))


def test_web_read_turns_network_errors_into_a_reported_error(store, monkeypatch):
    monkeypatch.setattr(web_module, "_public_host", lambda host: True)

    def handler(request):
        raise httpx.ConnectError("refused", request=request)

    web = WebTools(settings, store, gate_up(store), EventBus(),
                   http=httpx.AsyncClient(transport=httpx.MockTransport(handler)))
    with pytest.raises(RuntimeError, match="page unreachable"):
        asyncio_run(web.read("https://example.com/x"))


def asyncio_run(coro):
    return asyncio.run(coro)
