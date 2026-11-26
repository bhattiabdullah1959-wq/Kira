"""Aliases are the one place to rename a room; an unknown one is never guessed."""

from pathlib import Path

from kira_bridge.aliases import AliasBook

ROOT = Path(__file__).resolve().parents[2]


def test_household_file_loads_room_and_device_aliases():
    book = AliasBook.load(ROOT / "config" / "aliases.yaml")
    assert book.resolve("lounge") == "living room"
    assert book.resolve("hallway") == "hall"
    assert book.resolve("kitchen lights") == "kitchen lights"


def test_alias_expands_to_the_canonical_phrase():
    book = AliasBook.from_text("rooms:\n  living_room: [lounge, front room]\n")
    assert book.expand("turn on the lounge lights") == "turn on the living room lights"
    assert book.expand("front room lamp off") == "living room lamp off"


def test_unknown_alias_is_not_guessed_and_asks():
    book = AliasBook.from_text("rooms:\n  kitchen: [kitchen]\n")
    assert book.resolve("conservatory") is None
    assert book.expand("turn on the conservatory lights") == "turn on the conservatory lights"
    assert "conservatory" in book.question("conservatory")
    assert book.question("conservatory").endswith("Which room or device do you mean?")


def test_duplicate_alias_is_ambiguous_and_left_unexpanded():
    book = AliasBook.from_text(
        "rooms:\n  living_room: [lounge]\n  lounge_room: [lounge]\n"
    )

    assert book.resolve("lounge") is None
    assert book.expand("turn on the lounge lights") == "turn on the lounge lights"
    question = book.question("lounge")
    assert question.startswith('"lounge" could mean ')
    assert "living room" in question
    assert "lounge room" in question
    assert question.endswith("Which one do you mean?")


def test_same_canonical_in_two_sections_is_not_ambiguous():
    book = AliasBook.from_text(
        "rooms:\n  living_room: [lounge]\n"
        "devices:\n  living_room: [lounge]\n"
    )

    assert book.resolve("lounge") == "living room"


def test_three_way_alias_asks_with_all_choices_and_is_left_unexpanded():
    book = AliasBook.from_text(
        "rooms:\n"
        "  living_room: [lounge]\n"
        "  lounge_room: [lounge]\n"
        "  tv_room: [lounge]\n"
    )

    assert book.resolve("lounge") is None
    assert book.ambiguous_in("turn on the lounge lights") == "lounge"
    assert book.expand("turn on the lounge lights") == "turn on the lounge lights"
    question = book.question("lounge")
    assert "living room" in question
    assert "lounge room" in question
    assert "tv room" in question


def test_longer_unambiguous_alias_wins_over_shorter_ambiguous_alias():
    book = AliasBook.from_text(
        "rooms:\n"
        "  living_room: [lounge]\n"
        "  lounge_room: [lounge]\n"
        "devices:\n"
        "  tv_lights: [lounge lights]\n"
    )

    assert book.ambiguous_in("turn on the lounge lights") is None
    assert book.expand("turn on the lounge lights") == "turn on the tv lights"


def test_longer_ambiguous_alias_is_not_partially_expanded():
    book = AliasBook.from_text(
        "rooms:\n"
        "  lounge: [lounge]\n"
        "  living_room: [lounge lights]\n"
        "  lounge_room: [lounge lights]\n"
    )

    assert book.ambiguous_in("turn on the lounge lights") == "lounge lights"
    assert book.expand("turn on the lounge lights") == "turn on the lounge lights"


def test_repeated_key_merges_aliases_instead_of_overwriting_them():
    book = AliasBook.from_text(
        "rooms:\n"
        "  kitchen: [kitchen]\n"
        "  Kitchen: [cookhouse]\n"
    )

    assert book.resolve("kitchen") == "kitchen"
    assert book.resolve("cookhouse") == "kitchen"
