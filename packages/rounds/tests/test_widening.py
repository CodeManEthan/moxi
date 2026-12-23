"""The widening flag's match: whole words, case- and accent-folded, phrases too, each
default entry, and what the operator's words or the ask already hold. Every sentence,
quote and ask here is made up."""

from __future__ import annotations

import pytest

from moxi_rounds import widening

#: The shipped `widening_words`, as `test_settings` pins them.
DEFAULT = ["standing", "always", "never", "every time", "each time", "from now on",
           "without asking", "on its own", "permanently", "for good"]


@pytest.mark.parametrize("entry", DEFAULT)
def test_each_default_entry_is_found_in_a_sentence_that_holds_it(entry):
    sentence = f"Keep the blue theme {entry} on the settings page."
    assert widening.widens(sentence, DEFAULT, said="Asked: theme? Said: blue.") == (entry,)


@pytest.mark.parametrize("sentence", [
    "Keep the blue theme STANDING.",
    "Keep the blue theme Standing.",
    "Keep the blue theme stánding.",
    "Keep the blue theme, standing!",
])
def test_the_match_folds_case_and_accents(sentence):
    assert widening.found(sentence, ["standing"]) == ("standing",)


@pytest.mark.parametrize("sentence, entry", [
    ("The banner is standingly blue.", "standing"),
    ("Everything time-boxed stays short.", "every time"),
    ("The forgood button stays.", "for good"),
    ("Nevertheless, keep it.", "never"),
])
def test_only_whole_words_match(sentence, entry):
    assert widening.found(sentence, [entry]) == ()


@pytest.mark.parametrize("sentence", [
    "Ask each  time.",
    "Ask Each-Time.",
    "Ask each\ntime.",
])
def test_a_phrase_matches_across_spacing_and_punctuation(sentence):
    assert widening.found(sentence, ["each time"]) == ("each time",)


def test_an_entry_in_the_operators_words_is_not_flagged():
    sentence = "Always show the clock in the corner."
    said = 'Asked: "Clock in the corner?" Said: "Yes, always."'
    assert widening.widens(sentence, DEFAULT, said=said) == ()


def test_an_entry_in_the_ask_is_not_flagged():
    sentence = "Never sync the drafts folder."
    assert widening.widens(sentence, DEFAULT, said="No.",
                           asked=["Should the drafts folder never sync?", None]) == ()


def test_an_entry_in_the_option_chosen_is_not_flagged():
    sentence = "Rebuild the index from now on at noon."
    assert widening.widens(sentence, DEFAULT, said="That one.",
                           asked=["When is the index rebuilt?", "From now on, at noon"]) == ()


def test_only_the_entries_neither_holds_are_flagged_in_the_lists_order():
    sentence = "From now on, always and permanently archive old tickets."
    said = "Yes, archive them always."
    assert widening.widens(sentence, DEFAULT, said=said) == ("from now on",
                                                             "permanently")


def test_an_empty_list_turns_the_check_off():
    assert widening.widens("Standing rule: always and never.", [], said="ok") == ()


def test_a_sentence_with_no_entry_is_not_flagged():
    assert widening.widens("Use the green icon on the toolbar.", DEFAULT,
                           said="Green, please.") == ()


def test_an_entry_with_no_word_finds_nothing():
    assert widening.found("Keep it -- standing.", ["--", " ", ""]) == ()


def test_the_warning_names_the_ruling_and_each_word():
    assert widening.warning("C4", ("standing", "always")) == (
        'C4\'s sentence says "standing" and "always", which neither the operator\'s '
        "words nor the ask say. If the operator did not say it, correct the ruling "
        "(--supersedes); if the operator's answer reads two ways, ask which one is "
        "meant.")
    assert widening.warning("C4", ()) is None


def test_a_carried_warning_names_the_ruling_it_came_from():
    said = widening.warning("C9", ("for good",), carried_from="proj-a/other:C2")
    assert said.startswith("C9 carries proj-a/other:C2's flag: proj-a/other:C2's "
                           'sentence says "for good"')
    assert "correct proj-a/other:C2 (--supersedes)" in said
