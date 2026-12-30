"""`heard`: the operator's words a comms message carries, composed as a ruling's `said`,
and the refusal for each message rounds can't read. Every quote and name is invented."""

from __future__ import annotations

from types import SimpleNamespace

import pytest
from conftest import SENDERS, operator_words
from moxi import modules
from moxi.config import ConfigError

from moxi_rounds import heard, ruling
from moxi_rounds.errors import Refused


def reason(refused: Refused) -> str:
    [unmet] = refused.unmet
    return f"{unmet.reason} | {unmet.fix}"


# -- composing -----------------------------------------------------------------------------

def test_one_quote_with_no_ask_is_kept_exactly_as_it_is():
    quote = 'keep it "as is" ☕ — ü'

    assert heard.compose((quote,), None) == quote


def test_quotes_with_no_ask_are_labeled_said():
    assert heard.compose(("first", "second"), None) == 'Said: "first" "second"'


def test_quotes_with_their_ask_are_labeled_asked_and_said():
    assert (heard.compose(("yes",), "Ship it on Friday?")
            == 'Asked: "Ship it on Friday?" Said: "yes"')
    assert (heard.compose(("yes", "but not the page"), "Ship it?")
            == 'Asked: "Ship it?" Said: "yes" "but not the page"')


# -- reading -------------------------------------------------------------------------------

def test_a_message_whose_words_count_gives_them_composed(real_heard):
    real_heard.answers[41] = operator_words(41, ("go ahead",), "May it land?")

    got = heard.of_message("comms:041")

    assert got == heard.Heard(message=41, said='Asked: "May it land?" Said: "go ahead"')
    assert real_heard.read == [41]


def test_a_quote_of_any_script_comes_back_unchanged(real_heard):
    quote = 'say "när" ✓ 🌱 ł'
    real_heard.answers[7] = operator_words(7, (quote,))

    assert heard.of_message("comms:7").said == quote


def test_words_up_to_the_limit_are_kept_and_past_it_refused(real_heard):
    most = "x" * ruling.SAID_MAX_CHARS
    real_heard.answers[1] = operator_words(1, (most,))
    real_heard.answers[2] = operator_words(2, (most + "x",))

    assert heard.of_message("comms:1").said == most
    with pytest.raises(Refused) as refused:
        heard.of_message("comms:2")

    assert (f"the operator's words in comms message 2 come to "
            f"{ruling.SAID_MAX_CHARS + 1} characters, past the {ruling.SAID_MAX_CHARS}"
            in reason(refused.value))


def test_no_such_message_is_refused_naming_the_pointer_to_check(real_heard):
    real_heard.answers[9] = operator_words(9, found=False)

    with pytest.raises(Refused) as refused:
        heard.of_message("comms:9")

    assert reason(refused.value) == (
        "comms holds no message 9 | check the pointer; if comms' local.retain_days was "
        "set to a positive number, an older message may have been trimmed")


@pytest.mark.parametrize("raised, said, cure", [
    ("offline", "comms offline: the socket is gone",
     "start comms' daemon, then record the ruling again"),
    ("error", "the daemon refused the read",
     "record the ruling again once comms answers"),
    ("config", "comms' config can't be read (config: key 'words.from': a bad name; "
               "fix: name it again)",
     "moxi config comms check, fix what it names, then record the ruling again"),
])
def test_a_comms_that_cant_answer_refuses_with_its_cure(real_heard, raised, said, cure):
    real_heard.raises = {"offline": real_heard.DaemonOffline(said),
                         "error": real_heard.DaemonError(said),
                         "config": ConfigError(None, "words.from", "a bad name",
                                               "name it again")}[raised]

    with pytest.raises(Refused) as refused:
        heard.of_message("comms:3")

    assert reason(refused.value) == (
        f"rounds can't read the operator's words from comms message 3: {said} | {cure}")


def test_no_comms_installed_is_refused_naming_the_update(heard_stand_in, monkeypatch):
    monkeypatch.setattr(heard, "comms_api", heard_stand_in.comms_api)
    monkeypatch.setattr(modules, "available", lambda name: name != "comms")

    with pytest.raises(Refused) as refused:
        heard.of_message("comms:3")

    assert reason(refused.value) == (
        "rounds can't read the operator's words from comms message 3: comms is not "
        "installed | install comms, or update it to one that offers interface 8, then "
        "record the ruling again")


def test_a_comms_offering_interface_7_only_is_refused_naming_the_update(
        heard_stand_in, monkeypatch):
    monkeypatch.setattr(heard, "comms_api", heard_stand_in.comms_api)
    monkeypatch.setattr(modules, "available", lambda name: True)
    asked = []

    def load(name, *, interface=None):
        asked.append((name, interface))
        return SimpleNamespace(ok=False, api=None, reason="comms offers interfaces {7}; "
                                                          "the caller speaks 8")

    monkeypatch.setattr(modules, "load", load)

    with pytest.raises(Refused) as refused:
        heard.of_message("comms:3")

    assert asked == [("comms", heard.INTERFACE)] == [("comms", 8)]
    assert "comms offers interfaces {7}; the caller speaks 8 | install comms, or update" \
        in reason(refused.value)


# -- no words that count, and the cure for each cause -------------------------------------

def test_a_counted_sender_with_no_words_line_is_asked_to_send_them_again(real_heard):
    real_heard.answers[5] = operator_words(5)

    got = heard.of_message("comms:5")

    assert (got.said, got.why) == (None, "it doesn't end in a ::words line.")
    assert got.fix.startswith("ask relay-app to send the operator's words again in its "
                              "message tool's words field")


def test_a_sender_comms_doesnt_count_is_pointed_at_the_counted_ones(real_heard):
    real_heard.answers[5] = operator_words(
        5, author="someone-else", why="someone-else sent it.")

    got = heard.of_message("comms:5")

    assert got.why == "someone-else sent it."
    assert got.fix.startswith("point --record at a message of relay-app or helper-relay "
                              "that relays them, or point --record at the "
                              "<session>@<UTC> moment")
    assert "send the operator's words again" not in got.fix


def test_a_counted_name_that_was_not_standing_is_told_to_provision_it(real_heard):
    real_heard.answers[5] = operator_words(5, author=SENDERS[1], tier="chosen",
                                           why="it was chosen.")

    got = heard.of_message("comms:5")

    assert got.fix.startswith("helper-relay must be provisioned as a standing identity "
                              "before a relay of theirs counts")


def test_the_operators_own_message_with_no_words_points_at_the_page(real_heard):
    real_heard.answers[5] = operator_words(5, author="operator", tier="operator")

    got = heard.of_message("comms:5")

    assert got.fix.startswith("have the operator say it from the comms page's send box")
    assert "moxi comms send" not in got.fix


def test_the_cure_names_only_the_senders_comms_gives(real_heard):
    real_heard.answers[5] = operator_words(5, author="stranger", senders=("only-one",))

    assert "a message of only-one that relays them" in heard.of_message("comms:5").fix


# -- the case, and a reply's cause and cure -------------------------------------------------

#: One answer of comms for each case, as `operator_words` gives it.
CASES = {
    heard.OWN_LANE: operator_words(5, author="operator", tier="operator"),
    heard.NOT_COUNTED: operator_words(5, author="someone-else",
                                      why="someone-else sent it."),
    heard.NOT_STANDING: operator_words(5, author=SENDERS[1], tier="chosen",
                                       why="it was chosen."),
    heard.NO_WORDS: operator_words(5),
}


@pytest.mark.parametrize("cause", list(CASES))
def test_each_cause_is_told_apart_once(cause):
    assert heard.case(CASES[cause]) == cause


def test_a_counted_name_comms_cant_verify_is_not_standing():
    assert heard.case(operator_words(5, attribution="claimed")) == heard.NOT_STANDING


@pytest.mark.parametrize("cause, fix", [
    (heard.OWN_LANE, "have the operator say it from the comms page's send box"),
    (heard.NOT_COUNTED, "point --record at a message of relay-app or helper-relay"),
    (heard.NOT_STANDING, "helper-relay must be provisioned as a standing identity"),
    (heard.NO_WORDS, "ask relay-app to send the operator's words again"),
])
def test_a_rulings_cure_keeps_its_wording_for_each_case(real_heard, cause, fix):
    real_heard.answers[5] = CASES[cause]

    assert heard.of_message("comms:5").fix.startswith(fix)


@pytest.mark.parametrize("cures", ["cli", "tool", "connector", None])
def test_a_reply_from_the_operators_lane_is_told_to_reply_from_their_own_terminal(cures):
    got = heard.unmarked(CASES[heard.OWN_LANE], cures=cures)

    assert got == heard.Unmarked(
        "it came from the operator's own lane with neither the person mark nor the "
        "operator's words",
        "Reply again from your own terminal, or more briefly from the comms page")


@pytest.mark.parametrize("cures", ["cli", "tool", "connector", None])
def test_a_reply_from_a_sender_comms_doesnt_count_is_told_nothing_to_send(cures):
    got = heard.unmarked(CASES[heard.NOT_COUNTED], cures=cures)

    assert got == heard.Unmarked(
        "someone-else may not carry the operator's words",
        "Nothing to send: it stays open until the operator answers, or a name that may "
        "carry their words does (relay-app or helper-relay)")


def test_a_reply_cure_names_only_the_senders_comms_gives():
    got = heard.unmarked(operator_words(5, author="stranger", senders=()), cures="tool")

    assert got.cure.endswith("or a name that may carry their words does")


@pytest.mark.parametrize("cures", ["cli", "tool", "connector", None])
def test_a_reply_from_a_name_not_standing_is_told_to_have_it_provisioned(cures):
    got = heard.unmarked(CASES[heard.NOT_STANDING], cures=cures)

    assert got == heard.Unmarked(
        "helper-relay may carry the operator's words but was not a verified standing "
        "identity when it sent",
        "Have helper-relay provisioned as a standing identity, then reply again with the "
        "operator's words")


@pytest.mark.parametrize("cures, field", [
    ("tool", ": in the words field"),
    ("connector", ": in the words field"),
    ("cli", ": in a message file (--message-file)"),
    (None, ""),
    ("page", ""),
])
def test_a_reply_with_no_words_is_told_where_its_door_takes_them(cures, field):
    got = heard.unmarked(CASES[heard.NO_WORDS], cures=cures)

    assert got == heard.Unmarked(
        "relay-app may carry the operator's words and sent none that count",
        f"Reply again with the operator's exact words{field}")


@pytest.mark.parametrize("cause", list(CASES))
def test_only_the_last_two_causes_ask_for_words_and_only_a_door_names_a_field(cause):
    asks_words = {heard.unmarked(CASES[cause], cures=door).cure
                  for door in ("cli", "tool", "connector", None)}

    if cause in (heard.OWN_LANE, heard.NOT_COUNTED):
        assert not any("with the operator's" in one for one in asks_words)
        assert len(asks_words) == 1
    else:
        assert all("with the operator's" in one for one in asks_words)
    assert not any("field" in one or "--message-file" in one for one in asks_words
                   if cause != heard.NO_WORDS)
