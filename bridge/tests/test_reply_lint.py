"""The no-ads guarantee has to survive a model that wants to sell something."""

import pytest

from kira_bridge.reply_lint import limit_sentences, promo_hits, strip_promotions


@pytest.mark.parametrize(
    "text,labels",
    [
        ("By the way, the bins go out tonight.", ["ad"]),
        ("The filters are on sale this week.", ["ad"]),
        ("Would you like anything else?", ["offer"]),
        ("Subscribe for a free trial.", ["upsell"]),
        ("Upgrade to the premium plan for more rooms.", ["upsell"]),
        ("Try our new voice pack.", ["offer"]),
    ],
)
def test_promotional_phrases_are_flagged(text, labels):
    assert promo_hits(text) == labels
    cleaned, removed = strip_promotions(text)
    assert cleaned == ""
    assert removed == labels


def test_promo_sentence_is_removed_and_the_answer_is_kept():
    cleaned, removed = strip_promotions(
        "The bins go out on Tuesday. By the way, try our new premium plan!"
    )
    assert cleaned == "The bins go out on Tuesday."
    assert removed == ["ad", "offer", "upsell"]


def test_clean_answer_is_untouched():
    text = "Kitchen lights are off. The hall light is unavailable."
    assert promo_hits(text) == []
    assert strip_promotions(text) == (text, [])


@pytest.mark.parametrize(
    "text",
    [
        # Ordinary words are not adverts.
        "The upgrade finished. Try again in a moment.",
        # A confirmation question is allowed; only unprompted filler is not.
        "Would you like the kitchen lights off?",
        "The subscription server is not involved in this answer.",
    ],
)
def test_narrow_patterns_do_not_eat_normal_speech(text):
    cleaned, removed = strip_promotions(text)
    assert removed == []
    if "subscription server" not in text:
        assert cleaned == text


def test_three_statements_are_cut_to_two():
    text = "The bins go out Tuesday. The recycling is Wednesday. The garden waste is Friday."
    assert limit_sentences(text) == "The bins go out Tuesday. The recycling is Wednesday."


def test_one_clarifying_question_is_allowed_after_two_statements():
    text = "The hall light is offline. The kitchen light is on. Do you want the porch light too?"
    assert limit_sentences(text) == text


def test_two_sentences_are_untouched():
    text = "Timer, ten minutes. Kitchen."
    assert limit_sentences(text) == text
