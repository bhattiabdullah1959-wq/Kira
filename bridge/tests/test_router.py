"""The routing rule is the design. If these pass, "lights off" never hits the GPU."""

import asyncio
import os
import tempfile

import pytest

from kira_bridge.clients import UpstreamError
from kira_bridge.config import settings
from kira_bridge.events import EventBus
from kira_bridge.router import KiraRouter, clean_for_speech
from kira_bridge.store import Store


class FakeHA:
    def __init__(self, payload=None, error=False):
        self.payload = payload or {}
        self.error = error
        self.calls = []

    async def converse(self, text, conversation_id=None, satellite_id=None, language=None):
        self.calls.append(text)
        if self.error:
            raise UpstreamError("home assistant: connection refused")
        return self.payload


class FakeHermes:
    def __init__(self, reply="The bins go out on Tuesday.", error=False,
                 error_text="hermes: timeout"):
        self.reply = reply
        self.error = error
        self.error_text = error_text
        self.calls = []

    async def chat(self, messages):
        self.calls.append(messages)
        if self.error:
            raise UpstreamError(self.error_text)
        return self.reply


def make_router(ha, hermes):
    store = Store(os.path.join(tempfile.mkdtemp(prefix="kira-router-"), "k.sqlite3"))
    return KiraRouter(settings, ha, hermes, store, EventBus()), store


def run(coro):
    return asyncio.run(coro)


NO_MATCH = {
    "response": {
        "response_type": "error",
        "data": {"code": "no_intent_match"},
        "speech": {"plain": {"speech": "Sorry, I didn't understand that"}},
    }
}
ACTION_DONE = {
    "response": {
        "response_type": "action_done",
        "data": {"success": [{"type": "entity", "id": "light.kitchen", "name": "Kitchen"}]},
        "speech": {"plain": {"speech": "Turned Kitchen lights off"}},
    },
    "conversation_id": "conv-1",
}
QUERY = {
    "response": {
        "response_type": "query_answer",
        "speech": {"plain": {"speech": "It is 18 degrees outside"}},
    }
}


def test_simple_intent_is_answered_by_home_assistant():
    ha = FakeHA(ACTION_DONE)
    hermes = FakeHermes(error=True)  # must not be needed
    router, _ = make_router(ha, hermes)

    answer = run(router.handle("turn off the kitchen lights", satellite_id="assist_satellite.kira_kitchen"))

    assert answer.engine == "ha"
    # Passed through verbatim: HA's own wording, no invented punctuation.
    assert answer.text == "Turned Kitchen lights off"
    assert answer.conversation_id == "conv-1"
    assert hermes.calls == []
    assert ha.calls == ["turn off the kitchen lights"]


def test_query_answer_also_stays_local():
    router, _ = make_router(FakeHA(QUERY), FakeHermes())
    answer = run(router.handle("what's the temperature outside"))
    assert answer.engine == "ha"
    assert answer.text.startswith("It is 18 degrees")


def test_no_intent_match_falls_through_to_hermes():
    router, _ = make_router(FakeHA(NO_MATCH), FakeHermes())
    answer = run(router.handle("plan a dinner for six with what's in the fridge"))
    assert answer.engine == "hermes"
    assert "Tuesday" in answer.text
    assert answer.latency_ms >= 0


def test_unreachable_ha_still_asks_the_agent():
    """A dead HA must not silence conversation, and must be reported honestly."""
    router, _ = make_router(FakeHA(error=True), FakeHermes())
    answer = run(router.handle("tell me a joke"))
    assert answer.engine == "hermes"
    assert answer.text


def test_dead_brain_degrades_with_a_spoken_line_not_an_exception():
    # A refused connection is "unreachable"; a slow model gets a different line.
    hermes = FakeHermes(error=True, error_text="hermes: connection refused")
    router, _ = make_router(FakeHA(NO_MATCH), hermes)

    answer = run(router.handle("write me a poem about the cat"))
    assert answer.engine == "offline"
    assert "couldn't reach the brain" in answer.text
    assert answer.fallback_reason


def test_slow_brain_gets_a_different_line_than_a_dead_one():
    router, _ = make_router(FakeHA(NO_MATCH), FakeHermes(error=True))  # raises "timeout"
    answer = run(router.handle("think hard about this"))
    assert answer.engine == "offline"
    assert "longer than it should" in answer.text


def test_paused_brain_keeps_fast_commands_working():
    router, store = make_router(FakeHA(NO_MATCH), FakeHermes())
    store.set_setting("brain_mode", "paused")

    answer = run(router.handle("what's the weather"))
    assert answer.engine == "paused"
    assert "paused" in answer.text

    # And HA intents are still tried first, so the house still works.
    router, store = make_router(FakeHA(ACTION_DONE), FakeHermes())
    store.set_setting("brain_mode", "paused")
    answer = run(router.handle("lights off"))
    assert answer.engine == "ha"


def test_transcript_and_run_are_recorded():
    router, store = make_router(FakeHA(ACTION_DONE), FakeHermes())
    run(router.handle("turn on the porch light", satellite_id="assist_satellite.kira_hall"))

    lines = store.recent_transcript(10)
    assert [line["role"] for line in lines] == ["user", "kira"]
    assert lines[1]["text"] == "Turned Kitchen lights off"
    runs = store.recent_runs(5)
    assert runs[0]["engine"] == "ha"
    assert runs[0]["satellite_id"] == "assist_satellite.kira_hall"


@pytest.mark.parametrize(
    "raw,expected",
    [
        ("**Lights** are on.", "Lights are on."),
        ("- one\n- two", "one two"),
        ("See [the docs](https://example.com) for more.", "See the docs for more."),
        ("`light.kitchen` is on", "light.kitchen is on"),
        ("# Heading\nBody", "Heading Body"),
    ],
)
def test_clean_for_speech_strips_markdown(raw, expected):
    assert clean_for_speech(raw) == expected


def test_clean_for_speech_truncates_on_a_sentence():
    text = ("The kitchen lights are on and the hall light is off. "
            "The porch light is unavailable. " + "Extra " * 100)
    out = clean_for_speech(text, limit=90)
    assert len(out) <= 91
    assert out.endswith(".")
    assert "Extra" not in out


AD_ACTION_DONE = {
    "response": {
        "response_type": "action_done",
        "data": {"success": [{"type": "entity", "id": "light.kitchen", "name": "Kitchen"}]},
        "speech": {"plain": {"speech": (
            "Turned Kitchen lights off. By the way, the new Echo is on sale."
        )}},
    },
    "conversation_id": "conv-ad",
}


def test_home_assistant_receipt_keeps_the_action_and_drops_the_advert():
    router, _ = make_router(FakeHA(AD_ACTION_DONE), FakeHermes(error=True))
    answer = run(router.handle("turn off the kitchen lights"))

    assert answer.engine == "ha"
    assert answer.text == "Turned Kitchen lights off."
    assert "sale" not in answer.text.lower()
    assert "by the way" not in answer.text.lower()


def test_model_answer_keeps_the_fact_and_drops_the_pitch():
    hermes = FakeHermes(reply=(
        "The bins go out on Tuesday. By the way, try our new premium plan!"
    ))
    router, _ = make_router(FakeHA(NO_MATCH), hermes)
    answer = run(router.handle("when do the bins go out"))

    assert answer.engine == "hermes"
    assert answer.text == "The bins go out on Tuesday."
    assert "premium" not in answer.text.lower()


def test_promo_only_model_answer_is_never_spoken():
    hermes = FakeHermes(reply="Subscribe for a free trial and upgrade to the premium tier.")
    router, _ = make_router(FakeHA(NO_MATCH), hermes)
    answer = run(router.handle("tell me something"))

    assert answer.engine == "offline"
    assert answer.fallback_reason == "promotional reply removed"
    assert "anything useful" in answer.text
    assert "subscribe" not in answer.text.lower()
    assert "premium" not in answer.text.lower()


def test_model_answer_is_cut_to_two_statements():
    hermes = FakeHermes(reply=(
        "The bins go out Tuesday. The recycling is Wednesday. "
        "The garden waste is Friday. Put them out the night before."
    ))
    router, _ = make_router(FakeHA(NO_MATCH), hermes)
    answer = run(router.handle("when is bin day"))

    assert answer.text == "The bins go out Tuesday. The recycling is Wednesday."


def test_alias_is_expanded_before_home_assistant_sees_it():
    from kira_bridge.aliases import AliasBook

    ha = FakeHA(ACTION_DONE)
    router, _ = make_router(ha, FakeHermes(error=True))
    router.aliases = AliasBook.from_text("rooms:\n  living_room: [lounge]\n")

    run(router.handle("turn on the lounge lights"))

    assert ha.calls == ["turn on the living room lights"]


@pytest.mark.parametrize(
    "phrase",
    [
        "which room is the lounge",
        "what does the lounge mean",
        "what's the alias for the lounge",
    ],
)
def test_router_resolves_each_alias_question_form_locally(phrase):
    from kira_bridge.aliases import AliasBook

    ha = FakeHA(ACTION_DONE)
    router, _ = make_router(ha, FakeHermes(error=True))
    router.aliases = AliasBook.from_text("rooms:\n  living_room: [lounge]\n")

    answer = run(router.handle(phrase))

    assert answer.engine == "local"
    assert answer.intent == "alias"
    assert answer.text == "Lounge means living room."
    assert ha.calls == []


def test_router_asks_about_an_unknown_alias_instead_of_guessing():
    from kira_bridge.aliases import AliasBook

    ha = FakeHA(ACTION_DONE)
    hermes = FakeHermes(error=True)
    router, _ = make_router(ha, hermes)
    router.aliases = AliasBook.from_text("rooms:\n  kitchen: [kitchen]\n")

    answer = run(router.handle("which room is the conservatory"))

    assert answer.engine == "local"
    assert answer.intent == "alias"
    assert answer.fallback_reason == "unknown_alias"
    assert "conservatory" in answer.text
    assert "Which room or device do you mean?" in answer.text
    assert ha.calls == []
    assert hermes.calls == []


def test_unknown_room_in_a_normal_command_goes_to_ha_unchanged():
    from kira_bridge.aliases import AliasBook

    ha = FakeHA(ACTION_DONE)
    router, _ = make_router(ha, FakeHermes(error=True))
    router.aliases = AliasBook.from_text("rooms:\n  kitchen: [kitchen]\n")

    answer = run(router.handle("turn on the lights in the conservatory"))

    assert answer.engine == "ha"
    assert ha.calls == ["turn on the lights in the conservatory"]


def test_ambiguous_alias_asks_with_the_choices():
    from kira_bridge.aliases import AliasBook

    ha = FakeHA(ACTION_DONE)
    router, _ = make_router(ha, FakeHermes(error=True))
    router.aliases = AliasBook.from_text(
        "rooms:\n  living_room: [lounge]\n  lounge_room: [lounge]\n"
    )

    answer = run(router.handle("which room is the lounge"))

    assert answer.engine == "local"
    assert answer.fallback_reason == "unknown_alias"
    assert "living room" in answer.text
    assert "lounge room" in answer.text
    assert "Which one do you mean?" in answer.text
    assert ha.calls == []


def test_ambiguous_alias_in_a_command_asks_before_expansion():
    from kira_bridge.aliases import AliasBook

    ha = FakeHA(ACTION_DONE)
    router, _ = make_router(ha, FakeHermes(error=True))
    router.aliases = AliasBook.from_text(
        "rooms:\n  living_room: [lounge]\n  lounge_room: [lounge]\n"
    )

    answer = run(router.handle("turn on the lounge lights"))

    assert answer.engine == "local"
    assert answer.fallback_reason == "unknown_alias"
    assert "living room" in answer.text
    assert "lounge room" in answer.text
    assert ha.calls == []
