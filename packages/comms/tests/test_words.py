"""The words line (`moxi_comms.words`): what one is, how it is written and read back, and
the send's refusal of a message whose own text ends in one."""

from __future__ import annotations

import json

import pytest

from moxi_comms import api, asks, envelope, machine_line, words
from moxi_comms.words import SAID_MAX, WORDS_MAX_CHARS, Words, WordsRefused

#: Quotes as people say and type them: embedded double quotes, a backslash, curly quotes,
#: accents, an emoji, and characters outside cp1252.
QUOTES = ('Yes, call it "done" and move on.', "C:\\new\\table", "“Naïve” – très bien…",
          "ship it 🚀", "да, 好的", "  spaces kept  ")
PLANNER = dict(name="planner", scope="proj-a")
R = "reviewer@proj-a"


@pytest.fixture
def backend():
    """`api.send` opens the box's record by the config: the local backend's file."""
    return "local"


def line(**carried) -> str:
    return f"::words {json.dumps(carried, ensure_ascii=False)}"


# --------------------------------------------------------------------------- the shape

@pytest.mark.parametrize("asked", [None, 'Should "B" land first? 🚀'])
def test_words_written_are_read_back_exactly(asked):
    wrote = Words(QUOTES, asked)
    carried = words.compose(wrote)
    assert carried.startswith('::words {"said": [') and envelope.lines(carried) == [carried]
    assert words.parse(carried) == wrote
    assert words.parse(f"The relay's own note.\n\n{carried}\n") == wrote
    for quote in ("🚀", "好的", "…"):
        assert quote in carried, "characters are written as they are"


def test_a_question_left_out_is_not_written():
    assert words.compose(Words(("Yes.",))) == '::words {"said": ["Yes."]}'
    assert words.parse('::words {"said": ["Yes."]}') == Words(("Yes.",), None)


@pytest.mark.parametrize("end", ["", "\r\n", "\r\n\r\n", "\n \t\r\n"])
def test_a_body_with_windows_line_ends_reads_the_same(end):
    body = f"A note.\r\n\r\n{line(said=list(QUOTES), asked='Which?')}{end}"
    assert words.parse(body) == Words(QUOTES, "Which?")


def test_only_the_last_line_with_something_in_it_counts():
    first, last = line(said=["first"]), line(said=["last"])
    assert words.parse(f"{first}\n{last}\n\n") == Words(("last",))
    assert words.parse(f"{first}\nand a word more") is None
    assert words.parse(f"> {first}") is None
    assert words.parse("") is None and words.parse("\n \n") is None


def test_the_line_is_read_from_the_text_under_line_zero():
    whole = machine_line.parse(machine_line.compose([R], line(said=["Yes."])))
    assert words.parse(whole.text) == Words(("Yes.",))


@pytest.mark.parametrize("bad", [
    '::words', '::words ', '::words yes', '::words ["Yes."]', '::words "Yes."',
    '::words {"said": ["Yes."]', '::words {"said": ["Yes."]} and more',
    '::words  {"said": ["Yes."]}', '::words\t{"said": ["Yes."]}',
    '::words{"said": ["Yes."]}', ' ::words {"said": ["Yes."]}',
    '::Words {"said": ["Yes."]}', '::words {}', '::words {"asked": "Which?"}',
    '::words {"said": "Yes."}', '::words {"said": null}', '::words {"said": []}',
    '::words {"said": [1]}', '::words {"said": [["Yes."]]}', '::words {"said": [""]}',
    '::words {"said": ["  "]}', '::words {"said": ["Yes."], "asked": null}',
    '::words {"said": ["Yes."], "asked": ""}', '::words {"said": ["Yes."], "asked": 3}',
    '::words {"said": ["Yes."], "by": "me"}',
    '::words {"said": ["Yes."], "said": ["No."]}',
    '::words {"said": ["one\\ntwo"]}', '::words {"said": ["one\\u2028two"]}',
    '::words {"said": ["\\ud800"]}',
    pytest.param("::words {\"said\": " + "[" * 15000, id="nested past any reader"),
])
def test_a_line_that_is_not_exactly_the_shape_is_prose(bad):
    assert words.parse(f"A note.\n{bad}") is None


# --------------------------------------------------------------------------- the limits

def test_eight_quotes_go_and_nine_do_not():
    assert len(words.validate(["q"] * SAID_MAX).said) == SAID_MAX == 8
    with pytest.raises(WordsRefused, match="9 quotes"):
        words.validate(["q"] * 9)
    assert words.parse(line(said=["q"] * 8)) is not None
    assert words.parse(line(said=["q"] * 9)) is None


def test_the_quotes_and_the_question_hold_1800_characters_together():
    assert WORDS_MAX_CHARS == 1800
    assert words.validate(["a" * 1000, "b" * 700], "c" * 100).asked == "c" * 100
    with pytest.raises(WordsRefused, match="1801 characters"):
        words.validate(["a" * 1000, "b" * 700], "c" * 101)
    assert words.parse(line(said=["🚀" * 1800])) is not None
    assert words.parse(line(said=["🚀" * 1801])) is None


@pytest.mark.parametrize("said, asked, why", [
    ([], None, "no words"), ([], "Which?", "a question with no words"),
    ("Yes.", None, "list of quotes"), ([""], None, "a quote is empty"),
    (["Yes.", " \t"], None, "a quote is empty"), ([3], None, "a quote is not text"),
    (["one\ntwo"], None, "line break"), (["one\r"], None, "line break"),
    (["one\x85two"], None, "line break"), (["\udc80"], None, "UTF-8"),
    (["Yes."], "", "the question is empty"), (["Yes."], "a\nb", "the question holds"),
])
def test_words_that_cannot_go_are_refused_saying_why(said, asked, why):
    with pytest.raises(WordsRefused, match=why):
        words.validate(said, asked)


def test_compose_refuses_what_parse_would_not_read_back():
    with pytest.raises(WordsRefused):
        words.compose(Words(("one\ntwo",)))


# --------------------------------------------------------------------------- the refusal

TYPED = f"The operator agreed.\n{line(said=['Yes.'])}"


def posted(rig) -> int:
    return len(rig.record.history(rig.names_channel))


@pytest.mark.parametrize("flags", [(), ("--check",)])
def test_the_command_refuses_text_ending_in_a_words_line(rig, flags):
    rig.shim(**PLANNER)
    rig.shim(name="reviewer", scope="proj-a")
    before = posted(rig)
    code, out = rig.send(R, TYPED, *flags, sender=PLANNER)
    assert code == 3 and "ends in a ::words line" in out and "Nothing was sent" in out
    assert posted(rig) == before


def test_a_reply_refuses_it_too(rig):
    rig.shim(**PLANNER)
    rig.shim(name="reviewer", scope="proj-a")
    asked = rig.post_as(R, ["planner@proj-a"], "well?")
    before = posted(rig)
    code, out = rig.cli(["reply", asked.id, TYPED], **PLANNER)
    assert code == 3 and "ends in a ::words line" in out
    assert posted(rig) == before


@pytest.mark.parametrize("call", [api.send, api.check])
def test_the_library_refuses_it_for_the_operator_as_for_anyone(rig, call):
    rig.shim(name="reviewer", scope="proj-a")
    before = posted(rig)
    got = call(api.Sender.operator(rig.prov.operator_user_id), R, TYPED + "\r\n\r\n",
               posture=None)
    assert (got.outcome, got.refusal.code, got.message_id) == ("refused", "words-line", None)
    assert posted(rig) == before


def test_a_question_added_after_the_text_does_not_hide_the_line(rig, monkeypatch):
    """The questions a send names go after its text, so the text alone is read too."""
    rig.shim(name="reviewer", scope="proj-a")
    before = posted(rig)
    monkeypatch.setattr(asks, "provider", lambda *a, **k: _Recorder())
    got = api.send(api.Sender.operator(rig.prov.operator_user_id), R, TYPED,
                   posture=None, ask=["Is that right?"])
    assert got.refusal is not None and got.refusal.code == "words-line", got
    assert posted(rig) == before


class _Recorder:
    """An asks provider with no target for the questions: they go in the text."""

    def prepare(self, request):
        return {}


def test_a_line_shown_inside_a_message_is_sent(rig):
    rig.shim(**PLANNER)
    rig.shim(name="reviewer", scope="proj-a")
    code, out = rig.send(R, f"{TYPED}\nThat is the line.", sender=PLANNER)
    assert code == 0, out


def test_a_line_already_in_the_record_still_reads(rig):
    """The refusal is the send's; a message stored with the line carries it."""
    rig.shim(**PLANNER)
    msg = rig.post_as("planner@proj-a", [R], TYPED)
    assert words.parse(api.attributed(msg.id)["text"]) == Words(("Yes.",))
