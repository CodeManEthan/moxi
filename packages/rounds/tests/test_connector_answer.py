"""rounds' `answer` connector tool: the connector door to the page's act engine."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from threading import Event
from types import SimpleNamespace

import pytest
from moxi import modules
from moxi_dev.testing import PROC_WAIT_S
from test_app_holds import Teller, wait_for_sender
from test_page_acts import ROUND, PROJECT, kit  # noqa: F401 -- fixture

from moxi import cli, times as moxi_times
from moxi_rounds import asking, connector, folders, log, opening, pageacts, ruling, switches
from connector_kit import call

API = modules.load("connector", interface=2).api
NOW = "2026-01-02T12:04:01Z"


def plain(text, *, between=None):
    return text if between is None else between(text)


def cut(text, env=None):
    return text


class Comms:
    def __init__(self, refuse=()):
        self.sent = []
        self.refuse = set(refuse)

    def send_as(self, module_name, name, to, text):
        who = to[0]
        if who in self.refuse:
            return SimpleNamespace(outcome="offline", message_id=None, recipients=(),
                                   refusal=SimpleNamespace(code="never-bound",
                                                           text="never bound"))
        self.sent.append((who, text))
        return SimpleNamespace(outcome="sent", message_id=str(2000 + len(self.sent)),
                               refusal=None,
                               recipients=(SimpleNamespace(qualified=who,
                                                           delivery="live"),))

    def to(self, name):
        return [text for who, text in self.sent if who == name]


def built(comms, *, now=NOW):
    return connector.build(API, comms=comms, now=lambda: now,
                           secrets=lambda: plain, sessions=lambda: cut)


def answer(comms, entries, **kw):
    _state, provider = built(comms, **kw)
    return call(provider, connector.ANSWER_TOOL, {"answers": entries})[0]


def events(holder=ROUND):
    project, _, slug = holder.partition("/")
    rounds_dir = folders.home(project).rounds_dir
    return log.read(log.round_log(rounds_dir / slug) if slug else log.project_log(rounds_dir))


def test_answer_is_served_by_default_and_is_a_write_tool(kit):  # noqa: F811
    _state, provider = built(Comms())
    tool = next(one for one in provider.tools if one.name == "answer")
    assert tool.description == connector.ANSWER_DESCRIPTION
    assert tool.annotations == {"readOnlyHint": False, "destructiveHint": False,
                                "idempotentHint": False, "openWorldHint": False}
    assert "read-back" not in tool.description
    assert "when a lead can be told" in tool.description
    answer = tool.input_schema["properties"]["answers"]["items"]["properties"]
    assert answer["kind"]["enum"] == [
        "pick", "accept", "reject", "on", "off", "park", "unpark", "done", "set-aside",
        "answered-by", "words", "correct", "explain"]
    assert "Required for pick" in answer["choice"]["description"]
    assert "Required for answered-by" in answer["ruling"]["description"]
    assert "Required for words, correct, and explain" in answer["words"]["description"]
    assert "what the user said" in answer["said"]["description"]
    names = [one.name for one in provider.tools]
    assert names == ["open_questions", "answer", "list_rounds", "show_round",
                     "finished_rounds"]


def test_a_pick_is_recorded_through_the_connector_door(kit):  # noqa: F811
    comms = Comms()
    result = answer(comms, [{"item": f"{ROUND} Q1", "kind": "pick", "choice": "a",
                             "said": "the first one"}])
    [receipt] = result.structured["receipts"]
    assert receipt["state"] == "recorded"
    assert "what was recorded or sent" in result.text
    assert f"{ROUND} Q1: recorded as" in result.text
    assert "page:connector/" in events()[-1]["record"]
    assert "the first one" in comms.to("atlas-lead")[0]


@pytest.mark.parametrize(("item", "kind", "said"), [
    ("B1.M1", "accept", "yes, keep it"),
    ("B1.M1", "reject", "no, drop it"),
    ("Q3", "park", "later"),
])
def test_each_recorded_answer_quotes_said_to_the_lead(kit, item, kind, said):  # noqa: F811
    comms = Comms()
    result = answer(comms, [{"item": f"{ROUND} {item}", "kind": kind, "said": said}])
    assert result.structured["receipts"][0]["state"] == "recorded"
    assert said in comms.to("atlas-lead")[0]


def test_an_unpark_quotes_said_to_the_lead(kit):  # noqa: F811
    ruling.rule(ROUND, item="park:Q3", record="comms:123", by="atlas-lead")
    comms = Comms()
    result = answer(comms, [{"item": f"{ROUND} Q3", "kind": "unpark",
                             "said": "bring it back"}])
    assert result.structured["receipts"][0]["state"] == "recorded"
    assert "bring it back" in comms.to("atlas-lead")[0]


def test_accept_reject_done_park_and_unpark_are_recorded(kit):  # noqa: F811
    comms = Comms()
    result = answer(comms, [
        {"item": f"{ROUND} B1.M1", "kind": "accept", "said": "yes, keep it"},
        {"item": f"{ROUND} B1.W1", "kind": "done", "said": "checked"},
        {"item": f"{ROUND} Q3", "kind": "park", "said": "later"}])
    states = [one["state"] for one in result.structured["receipts"]]
    assert states == ["recorded", "recorded", "recorded"]
    kinds = [one["type"] for one in events()[-3:]]
    assert kinds == ["ruling.recorded", "wait.marked", "ruling.recorded"]
    result2 = answer(comms, [{"item": f"{ROUND} Q3", "kind": "unpark", "said": "back"}])
    assert result2.structured["receipts"][0]["state"] == "recorded"
    result3 = answer(comms, [
        {"item": f"{ROUND} B1.M1", "kind": "reject", "said": "no, drop it"}])
    # B1.M1 was accepted above, so this reject is refused by the record.
    assert result3.structured["receipts"][0]["state"] == "refused"


def switched(round_dir) -> None:
    """The switch N1 of the kit's round, keyless and not answered."""
    log.append(log.round_log(round_dir), switches.RECORDED,
               {"id": "N1", "what": "a row in the export table", "how": "fill it in",
                "needs": "lead"}, by="atlas-lead")


@pytest.mark.parametrize("kind", ["on", "off"])
def test_on_and_off_on_a_switch_are_recorded_through_the_connector_door(
        kit, kind):  # noqa: F811
    switched(kit)
    comms = Comms()

    result = answer(comms, [{"item": f"{ROUND} N1", "kind": kind,
                             "said": f"turn it {kind}"}])

    [receipt] = result.structured["receipts"]
    event = events()[-1]
    assert (event["type"], event["rules"]) == ("ruling.recorded", f"N1={kind}")
    assert event["record"].startswith("page:connector/")
    assert receipt["state"] == "recorded" and receipt["ruling"]["id"] == event["id"]
    assert f"{ROUND} N1: recorded as {event['id']}: N1={kind}" in result.text
    assert f"turn it {kind}" in comms.to("atlas-lead")[0]


def test_on_off_and_accept_on_the_wrong_item_and_a_second_answer_are_refused(
        kit):  # noqa: F811
    switched(kit)
    before = events()

    wrong = answer(Comms(), [
        {"item": f"{ROUND} B1.M1", "kind": "on", "said": "on"},
        {"item": f"{ROUND} N1", "kind": "accept", "said": "yes"}])

    assert [one["state"] for one in wrong.structured["receipts"]] == ["refused", "refused"]
    assert (f"{ROUND} B1.M1: refused: on answers a switch (N<n>), and B1.M1 is none"
            in wrong.text)
    assert f"{ROUND} N1: refused: accept answers a decision, and N1 is a switch" in wrong.text
    assert events() == before
    first = answer(Comms(), [{"item": f"{ROUND} N1", "kind": "on", "said": "on"}])
    assert first.structured["receipts"][0]["state"] == "recorded"
    second = answer(Comms(), [{"item": f"{ROUND} N1", "kind": "off", "said": "off"}])
    assert second.structured["receipts"][0]["state"] == "refused"
    assert f"{ROUND} N1: refused: N1 is already answered, on, by " in second.text


def test_a_read_back_entry_is_refused_as_a_kind_the_tool_does_not_take(kit):  # noqa: F811
    before = events()
    result = answer(Comms(), [{"item": f"{ROUND} C1", "kind": "read-back",
                               "said": "shown"}])
    assert "refused: answer doesn't take read-back" in result.text
    assert events() == before


def test_one_item_named_twice_is_refused_whole(kit):  # noqa: F811
    before = events()
    _state, provider = built(Comms())
    result, _fields = call(provider, connector.ANSWER_TOOL, {"answers": [
        {"item": f"{ROUND} Q1", "kind": "pick", "choice": "a", "said": "a"},
        {"item": f"{ROUND} Q1", "kind": "park", "said": "park it"}]})
    assert result.refusal == "one-entry-per-item"
    assert events() == before


def test_answered_by_records_nothing_and_goes_to_the_lead(kit):  # noqa: F811
    ruled = ruling.rule(ROUND, text="The export is a CSV file.", said="a csv", record="comms:123", by="atlas-lead")
    comms = Comms()
    before = events()
    entry = {"item": f"{ROUND} Q2", "kind": "answered-by", "ruling": ruled.id,
             "said": "that earlier ruling answers it"}
    result = answer(comms, [entry])
    [receipt] = result.structured["receipts"]
    assert receipt["state"] == "sent" and receipt["to"] == "atlas-lead"
    assert (f"{ROUND} Q2: not recorded; sent with your words to atlas-lead, who "
            f"closes it as answered by {ruled.id}") in result.text
    assert "recorded as" not in result.text
    assert events() == before
    [message] = comms.to("atlas-lead")
    assert "that earlier ruling answers it" in message
    assert f"moxi rounds rule {ROUND} Q2 --answered-by {ruled.id}" in message
    # A retry in the same process sends nothing again.
    _state, provider = built(comms)
    # The first call above ran on its own provider; run both on this one.
    call(provider, connector.ANSWER_TOOL, {"answers": [entry]})
    again, _fields = call(provider, connector.ANSWER_TOOL, {"answers": [entry]})
    assert "already sent to atlas-lead by an earlier identical call" in again.text
    assert again.structured["receipts"][0]["repeat"] is True
    assert len(comms.to("atlas-lead")) == 2
    assert events() == before


def test_answered_by_without_said_is_refused_and_sends_nothing(kit):  # noqa: F811
    ruled = ruling.rule(ROUND, text="The export is a CSV file.", said="a csv", record="comms:123", by="atlas-lead")
    comms = Comms()
    result = answer(comms, [{"item": f"{ROUND} Q2", "kind": "answered-by",
                             "ruling": ruled.id}])
    assert "refused: say what the user said" in result.text
    assert comms.sent == []


def test_answered_by_with_no_comms_is_not_sent_and_keeps_nothing(kit):  # noqa: F811
    ruled = ruling.rule(ROUND, text="The export is a CSV file.", said="a csv", record="comms:123", by="atlas-lead")
    _state, provider = connector.build(
        API, comms=lambda: None, now=lambda: NOW,
        secrets=lambda: plain, sessions=lambda: cut)
    result, _fields = call(provider, connector.ANSWER_TOOL, {"answers": [
        {"item": f"{ROUND} Q2", "kind": "answered-by", "ruling": ruled.id,
         "said": "that ruling answers it"}]})
    assert "not recorded and not sent: comms isn't here" in result.text
    assert "your words are not kept, and it is still on your list" in result.text


def test_words_on_a_question_marks_it_answered(kit):  # noqa: F811
    comms = Comms()
    result = answer(comms, [{"item": f"{ROUND} Q2", "kind": "words",
                             "words": "keep it a year", "said": "keep it a year"}])
    assert "marked answered" in result.text
    assert events()[-1]["type"] == "question.answered"


def test_refused_words_are_not_rendered_as_marked_answered(kit):  # noqa: F811
    result = answer(Comms(), [{"item": f"{ROUND} Q999", "kind": "words",
                               "words": "yes", "said": "yes"}])
    [receipt] = result.structured["receipts"]
    assert receipt["state"] == "refused"
    assert "refused:" in result.text
    assert "marked answered" not in result.text

    answer(Comms(), [{"item": f"{ROUND} Q1", "kind": "pick", "choice": "a",
                      "said": "first"}])
    closed = answer(Comms(), [{"item": f"{ROUND} Q1", "kind": "words",
                               "words": "changed", "said": "changed"}])
    assert closed.structured["receipts"][0]["state"] == "refused"
    assert "refused:" in closed.text
    assert f"{ROUND} Q1: marked answered" not in closed.text


def test_a_correct_entry_is_sent_to_the_lead_and_records_nothing(kit):  # noqa: F811
    ruled = ruling.rule(ROUND, text="The export is a CSV file.", said="a csv", record="comms:123", by="atlas-lead")
    comms = Comms()
    before = events()
    result = answer(comms, [{"item": f"{ROUND} {ruled.id}", "kind": "correct",
                             "words": "it is a TSV file", "said": "it is a TSV file"}])
    assert "not recorded; sent with your words to atlas-lead" in result.text
    assert events() == before
    assert comms.to("atlas-lead")


def test_distinct_words_and_said_both_reach_the_lead(kit):  # noqa: F811
    ruled = ruling.rule(ROUND, text="The export is a CSV file.", said="a csv",
                        record="comms:123", by="atlas-lead")
    comms = Comms()
    result = answer(comms, [
        {"item": f"{ROUND} Q1", "kind": "explain", "words": "Why nightly?",
         "said": "Explain the holiday exception too."},
        {"item": f"{ROUND} {ruled.id}", "kind": "correct",
         "words": "The replacement wording.",
         "said": "Keep the holiday exception."},
    ])
    assert [one["state"] for one in result.structured["receipts"]] == ["sent", "sent"]
    [message] = comms.to("atlas-lead")
    for quotation in ("Why nightly?", "Explain the holiday exception too.",
                      "The replacement wording.", "Keep the holiday exception."):
        assert quotation in message
    answer(comms, [{"item": f"{ROUND} Q2", "kind": "words",
                    "words": "Keep it a year.",
                    "said": "Yes, with the holiday exception."}])
    assert "Keep it a year." in comms.to("atlas-lead")[-1]
    assert "Yes, with the holiday exception." in comms.to("atlas-lead")[-1]


def _corrected(which):
    """A ruling of the kind `which` on record: `(holder, its id, the lead told)`."""
    if which == "standing":
        assert cli.main(["projects", "set", PROJECT, "--lead", "kestrel"]) == 0
        ruled = ruling.rule(PROJECT, text="Exports are kept a year.", said="a year",
                            record="comms:123", by="atlas-lead")
        return PROJECT, ruled.id, "kestrel"
    how = {"plain": {"text": "The export is a CSV file.", "said": "a csv"},
           "answer": {"item": "Q1", "chose": "a"},
           "decision": {"item": "B1.M1=accept"}}[which]
    ruled = ruling.rule(ROUND, record="comms:123", by="atlas-lead", **how)
    return ROUND, ruled.id, "atlas-lead"


def _run_unchanged(command, text, said):
    """Run a printed command as a lead does, with only TEXT, SAID and KIND (as work)
    filled in."""
    import shlex
    words = shlex.split(command)
    assert words[:2] == ["moxi", "rounds"]
    filled = {pageacts.TEXT: text, pageacts.SAID: said, pageacts.KIND: "work"}
    return cli.main([filled.get(one, one) for one in words[1:]])


def _quoted(message, after):
    """The lines quoted under the line that ends with `after`, unquoted."""
    lines = message.splitlines()
    start = next(n for n, line in enumerate(lines) if line.endswith(after)) + 1
    quoted = []
    for line in lines[start:]:
        if not line.startswith("    > "):
            break
        quoted.append(line.removeprefix("    > "))
    return "\n".join(quoted)


@pytest.mark.parametrize("which", ["plain", "answer", "decision", "standing"])
def test_a_correction_records_with_the_connectors_act_and_the_typed_words(kit, which):  # noqa: F811
    holder, item, lead = _corrected(which)
    comms = Comms()

    result = answer(comms, [{"item": f"{holder} {item}", "kind": "correct",
                             "said": "no, a TSV file"}])

    [receipt] = result.structured["receipts"]
    pointer = receipt["record"]
    assert pointer.startswith("page:connector/") and pointer.endswith("@" + NOW)
    assert receipt["command"].endswith(f"--said SAID --supersedes {item} --record {pointer}")
    [message] = comms.to(lead)
    assert f"  {receipt['command']}" in message.splitlines()
    assert pageacts.THROUGH_CONNECTOR in message and "Claude app wrote them down" in message
    assert pageacts.UNMARKED not in message and "signed in" not in message
    assert _run_unchanged(receipt["command"], "The export is a TSV file.",
                          "no, a TSV file") == 0
    newest = [one for one in events(holder) if one["type"] == "ruling.recorded"][-1]
    assert newest["supersedes"] == item and newest["record"] == pointer
    assert newest["said"] == "no, a TSV file" and newest["said_from"] == "typed"


def test_said_is_the_quote_and_a_different_words_is_the_apps_own_wording(kit):  # noqa: F811
    holder, item, lead = _corrected("plain")
    comms = Comms()

    answer(comms, [{"item": f"{holder} {item}", "kind": "correct",
                    "said": "no, it's a TSV", "words": "The export is a TSV file."}])

    [message] = comms.to(lead)
    assert _quoted(message, "is not what the operator said, who said:") == "no, it's a TSV"
    assert _quoted(message, pageacts.WORDING) == "The export is a TSV file."
    assert message.index("no, it's a TSV") < message.index(pageacts.WORDING)
    assert message.index(pageacts.WORDING) < message.index("moxi rounds rule")


def test_said_alone_is_one_quote_and_no_wording(kit):  # noqa: F811
    holder, item, lead = _corrected("plain")
    comms = Comms()

    answer(comms, [{"item": f"{holder} {item}", "kind": "correct", "said": "a TSV"}])

    [message] = comms.to(lead)
    assert _quoted(message, "who said:") == "a TSV"
    assert pageacts.WORDING not in message and connector.NO_QUOTE not in message
    assert message.count("    > ") == 1


def test_words_alone_say_there_is_no_exact_quote_and_the_label_is_kept(kit):  # noqa: F811
    holder, item, lead = _corrected("plain")
    comms = Comms()

    result = answer(comms, [{"item": f"{holder} {item}", "kind": "correct",
                             "words": "The export is a TSV file."}])

    [message] = comms.to(lead)
    block = _quoted(message, "who said:")
    assert block == f"{connector.NO_QUOTE}\nThe export is a TSV file."
    assert pageacts.WORDING not in message
    [receipt] = result.structured["receipts"]
    assert _run_unchanged(receipt["command"], "The export is a TSV file.", block) == 0
    newest = [one for one in events(holder) if one["type"] == "ruling.recorded"][-1]
    assert newest["said"].startswith(connector.NO_QUOTE)


@pytest.mark.parametrize(("given", "quote", "wording"), [
    ({"said": "yes, a year", "words": "Keep it a year."}, "yes, a year", "Keep it a year."),
    ({"words": "Keep it a year."}, f"{connector.NO_QUOTE}\nKeep it a year.", None),
])
def test_own_words_on_a_question_take_the_same_quote_and_the_mark_keeps_it(  # noqa: F811
        kit, given, quote, wording):
    comms = Comms()

    answer(comms, [{"item": f"{ROUND} Q2", "kind": "words", **given}])

    marked = events()[-1]
    assert marked["type"] == "question.answered" and marked["words"] == quote
    [message] = comms.to("atlas-lead")
    assert _quoted(message, "In the operator's words:") == quote
    if wording is None:
        assert pageacts.WORDING not in message
    else:
        assert _quoted(message, pageacts.WORDING) == wording


def test_a_retry_of_a_pick_repeats_and_park_unpark_park_records_twice(kit):  # noqa: F811
    comms = Comms()
    state, provider = built(comms)
    entry = {"item": f"{ROUND} Q1", "kind": "pick", "choice": "a", "said": "first"}
    first, _ = call(provider, connector.ANSWER_TOOL, {"answers": [entry]})
    assert "recorded as" in first.text
    second, _ = call(provider, connector.ANSWER_TOOL, {"answers": [entry]})
    assert "already recorded by an earlier identical call" in second.text
    park = {"item": f"{ROUND} Q2", "kind": "park", "said": "later"}
    call(provider, connector.ANSWER_TOOL, {"answers": [park]})
    call(provider, connector.ANSWER_TOOL, {"answers": [
        {"item": f"{ROUND} Q2", "kind": "unpark", "said": "back"}]})
    third, _ = call(provider, connector.ANSWER_TOOL, {"answers": [park]})
    assert "recorded as" in third.text and "already recorded" not in third.text
    assert state is not None


def test_an_unrelated_revocation_does_not_move_an_entry_mark(kit):  # noqa: F811
    comms = Comms()
    _state, provider = built(comms)
    entry = {"item": f"{ROUND} Q1", "kind": "pick", "choice": "a",
             "said": "first"}
    first, _ = call(provider, connector.ANSWER_TOOL, {"answers": [entry]})
    assert first.structured["receipts"][0]["state"] == "recorded"
    parked = ruling.rule(ROUND, item="park:Q2", record="comms:123", by="atlas-lead")
    ruling.rule(ROUND, item=f"revoke:{parked.id}", record="comms:124", by="atlas-lead")
    again, _ = call(provider, connector.ANSWER_TOOL, {"answers": [entry]})
    assert again.structured["receipts"][0]["repeat"] is True
    assert "already recorded" in again.text


def test_the_mark_matches_exact_items_and_nested_report_items(kit, monkeypatch):  # noqa: F811
    history = [
        {"n": 1, "type": "question.asked", "id": "Q1"},
        {"n": 2, "type": "question.asked", "id": "Q10"},
        {"n": 3, "type": "ruling.recorded", "id": "C1", "rules": "park:Q10"},
        {"n": 4, "type": "ruling.recorded", "id": "C2", "rules": "revoke:C1"},
        {"n": 5, "type": "verdict.recorded", "stage": "B2",
         "waits": [{"id": "W1"}], "decisions": [{"id": "M1"}]},
    ]
    monkeypatch.setattr(connector.answering, "read", lambda *a, **kw: (
        ROUND, SimpleNamespace(history=history), None))
    state, _provider = built(Comms())
    assert state._mark(ROUND, "Q1", "none") == 1
    assert state._mark(ROUND, "Q10", "none") == 4
    assert state._mark(ROUND, "B2.W1", "none") == 5
    assert state._mark(ROUND, "B2.M1", "none") == 5


def test_recorded_and_agent_entries_share_one_message_to_a_lead(kit):  # noqa: F811
    comms = Comms()
    result = answer(comms, [
        {"item": f"{ROUND} Q1", "kind": "pick", "choice": "a", "said": "first"},
        {"item": f"{ROUND} B1.M1", "kind": "accept", "said": "also first"},
        {"item": f"{ROUND} Q3", "kind": "explain", "words": "why?", "said": "why?"},
    ])
    assert [one["state"] for one in result.structured["receipts"]] == [
        "recorded", "recorded", "sent"]
    [message] = comms.to("atlas-lead")
    assert "first" in message and "also first" in message and "why?" in message


def test_answered_by_falls_back_to_the_project_lead_and_groups_by_lead(kit):  # noqa: F811
    assert cli.main(["projects", "set", PROJECT, "--lead", "proj-lead"]) == 0
    ruled = ruling.rule(ROUND, text="The export is a CSV file.", said="a csv",
                        record="comms:123", by="atlas-lead")
    opening.open_round("atlas/tax-report", description="report the tax",
                       by="builder-1", flow="fix", lead="tax-lead")
    asking.ask("atlas/tax-report", "Which year is reported?", by="tax-lead",
               origin="comms:123")
    comms = Comms(refuse={"atlas-lead"})
    result = answer(comms, [
        {"item": f"{ROUND} Q2", "kind": "answered-by", "ruling": ruled.id,
         "said": "the csv ruling answers it"},
        {"item": "atlas/tax-report Q1", "kind": "answered-by",
         "ruling": f"{ROUND}:{ruled.id}", "said": "the csv ruling answers it"}])
    assert "sent with your words to proj-lead" in result.text
    assert "sent with your words to tax-lead" in result.text
    assert len(comms.to("proj-lead")) == 1 and len(comms.to("tax-lead")) == 1


def test_fallback_entries_join_the_project_leads_own_message(kit):  # noqa: F811
    assert cli.main(["projects", "set", PROJECT, "--lead", "proj-lead"]) == 0
    opening.open_round("atlas/direct", description="direct to the project lead",
                       by="builder-1", flow="fix", lead="proj-lead")
    asking.ask("atlas/direct", "Why direct?", by="builder-1", origin="comms:123")
    comms = Comms(refuse={"atlas-lead"})
    result = answer(comms, [
        {"item": f"{ROUND} Q1", "kind": "pick", "choice": "a",
         "said": "first"},
        {"item": "atlas/direct Q1", "kind": "explain", "words": "why two?",
         "said": "why two?"},
    ])
    assert [one["state"] for one in result.structured["receipts"]] == ["recorded", "sent"]
    [message] = comms.to("proj-lead")
    assert "first" in message and "why two?" in message


def test_a_lead_shared_across_project_fallback_chains_gets_one_message(
        kit, tmp_path):  # noqa: F811
    assert cli.main(["projects", "set", PROJECT, "--lead", "project-lead"]) == 0
    other_root = tmp_path / "other-project"
    other_root.mkdir()
    assert cli.main(["projects", "add", "other", "--root", str(other_root)]) == 0
    assert cli.main(["projects", "set", "other", "--notes-root",
                     str(tmp_path / "other-notes"), "--lead",
                     "other-project-lead"]) == 0
    opening.open_round("other/check", description="shared lead", by="builder-1",
                       flow="fix", lead="project-lead")
    asking.ask("other/check", "Why this?", by="builder-1", origin="comms:123")
    comms = Comms(refuse={"atlas-lead"})
    result = answer(comms, [
        {"item": f"{ROUND} Q1", "kind": "explain", "words": "first",
         "said": "first"},
        {"item": "other/check Q1", "kind": "explain", "words": "second",
         "said": "second"},
    ])
    assert [one["state"] for one in result.structured["receipts"]] == ["sent", "sent"]
    [message] = comms.to("project-lead")
    assert "first" in message and "second" in message


def test_answered_by_with_no_lead_is_not_sent(kit):  # noqa: F811
    ruled = ruling.rule(ROUND, text="The export is a CSV file.", said="a csv",
                        record="comms:123", by="atlas-lead")
    opening.open_round("atlas/payroll", description="run the payroll",
                       by="builder-1", flow="fix")
    asking.ask("atlas/payroll", "Is the payroll weekly?", by="builder-1",
               origin="comms:123")
    result = answer(Comms(), [
        {"item": "atlas/payroll Q1", "kind": "answered-by",
         "ruling": f"{ROUND}:{ruled.id}", "said": "an earlier ruling answers it"}])
    assert "not recorded and not sent: atlas/payroll has no lead" in result.text
    assert "your words are not kept, and it is still on your list" in result.text


def test_an_explain_entry_is_sent_and_a_redaction_failure_records_nothing(kit):  # noqa: F811
    comms = Comms()
    result = answer(comms, [{"item": f"{ROUND} Q1", "kind": "explain",
                             "words": "why nightly?", "said": "why nightly?"}])
    assert "not recorded; sent with your words to atlas-lead" in result.text

    def broken(text, *, between=None):
        raise RuntimeError("off")

    _state, provider = connector.build(API, comms=Comms(), now=lambda: NOW,
                                       secrets=lambda: broken, sessions=lambda: cut)
    refused, _fields = call(provider, connector.ANSWER_TOOL, {"answers": [
        {"item": f"{ROUND} Q1", "kind": "pick", "choice": "a", "said": "first"}]})
    assert refused.refusal == "redaction-off"


def test_pending_sends_stop_at_the_shared_deadline(kit, monkeypatch):  # noqa: F811
    clock = [0.0]

    class SlowComms(Comms):
        def send_as(self, module_name, name, to, text):
            clock[0] += 8.0
            return super().send_as(module_name, name, to, text)

    entries = []
    for index in range(4):
        holder = f"atlas/budget-{index}"
        opening.open_round(holder, description="budget check", by="builder-1",
                           flow="fix", lead=f"lead-{index}")
        asking.ask(holder, "Why this schedule?", by="builder-1", origin="comms:123")
        entries.append({"item": f"{holder} Q1", "kind": "explain",
                        "words": "why?", "said": "why?"})
    monkeypatch.setattr(connector.time, "monotonic", lambda: clock[0])
    comms = SlowComms()
    state, _provider = built(comms)
    result = state._answer({"answers": entries}, deadline=20.0)
    assert [one["state"] for one in result.structured["receipts"]] == [
        "sent", "sent", "not-run", "not-run"]
    assert len(comms.sent) == 2
    assert clock[0] == 16.0


def test_a_deferred_words_mark_checks_the_deadline_before_writing(
        kit, monkeypatch):  # noqa: F811
    clock = [0.0]

    class SlowComms(Comms):
        def send_as(self, module_name, name, to, text):
            clock[0] += 8.0
            return super().send_as(module_name, name, to, text)

    opening.open_round("atlas/slow", description="slow send", by="builder-1",
                       flow="fix", lead="slow-lead")
    asking.ask("atlas/slow", "Why this schedule?", by="builder-1",
               origin="comms:123")
    monkeypatch.setattr(connector.time, "monotonic", lambda: clock[0])
    writes = []
    original_write = connector.answering.write_marks

    def measured_write(*args, **kwargs):
        writes.append(clock[0])
        return original_write(*args, **kwargs)

    monkeypatch.setattr(connector.answering, "write_marks", measured_write)
    comms = SlowComms()
    state, _provider = built(comms)
    result = state._answer({"answers": [
        {"item": "atlas/slow Q1", "kind": "explain", "words": "why?",
         "said": "why?"},
        {"item": f"{ROUND} Q3", "kind": "words", "words": "yes",
         "said": "yes"},
    ]}, deadline=20.0)
    assert [one["state"] for one in result.structured["receipts"]] == ["sent", "not-run"]
    assert writes == []
    assert len(comms.sent) == 2 and clock[0] == 16.0
    assert "your words were sent to atlas-lead" in result.text


def test_unbound_send_receipts_render_nested_delivery_and_time(kit):  # noqa: F811
    class UnboundComms(Comms):
        def send_as(self, module_name, name, to, text):
            result = super().send_as(module_name, name, to, text)
            result.recipients = (SimpleNamespace(qualified=to[0], delivery="unbound"),)
            return result

    ruled = ruling.rule(ROUND, text="The export is a CSV file.", said="a csv",
                        record="comms:123", by="atlas-lead")
    entry = {"item": f"{ROUND} Q2", "kind": "answered-by", "ruling": ruled.id,
             "said": "that ruling answers it"}
    comms = UnboundComms()
    _state, provider = built(comms)
    first, _fields = call(provider, connector.ANSWER_TOOL, {"answers": [entry]})
    repeat, _fields = call(provider, connector.ANSWER_TOOL, {"answers": [entry]})
    assert "delivered when atlas-lead next starts" in first.text
    assert f"earlier identical call at {moxi_times.moment(NOW)}" in repeat.text


def test_concurrent_identical_agent_entries_send_once(kit):  # noqa: F811
    entered = Event()
    release = Event()
    second_started = Event()

    class BlockingComms(Comms):
        def send_as(self, module_name, name, to, text):
            entered.set()
            assert release.wait(timeout=5)
            return super().send_as(module_name, name, to, text)

    comms = BlockingComms()
    _state, provider = built(comms)
    args = {"answers": [{"item": f"{ROUND} Q1", "kind": "explain",
                         "words": "why?", "said": "why?"}]}

    def second_call():
        second_started.set()
        return call(provider, connector.ANSWER_TOOL, args)[0]

    with ThreadPoolExecutor(max_workers=2) as pool:
        first = pool.submit(lambda: call(provider, connector.ANSWER_TOOL, args)[0])
        assert entered.wait(timeout=5)
        second = pool.submit(second_call)
        assert second_started.wait(timeout=5)
        release.set()
        results = [first.result(timeout=5), second.result(timeout=5)]
    assert len(comms.sent) == 1
    assert sorted(bool(one.structured["receipts"][0].get("repeat"))
                  for one in results) == [False, True]


def test_the_engine_records_answered_by_only_for_the_page(kit):  # noqa: F811
    ruled = ruling.rule(ROUND, text="The export is a CSV file.", said="a csv", record="comms:123", by="atlas-lead")
    comms = Comms()
    draft = pageacts.Draft("actconnector1", ROUND, "Q2", pageacts.ANSWERED_BY,
                           ruling=ruled.id)
    out = pageacts.send([draft], pageacts.EACH, receipts=pageacts.Receipts(),
                        comms=comms, page="connector")
    assert out["receipts"][0]["state"] != pageacts.RECORDED
    assert not any(one.get("answered_by") for one in events())
    draft2 = pageacts.Draft("actpage00001", ROUND, "Q2", pageacts.ANSWERED_BY,
                            ruling=ruled.id)
    out2 = pageacts.send([draft2], pageacts.EACH, receipts=pageacts.Receipts(),
                         comms=comms, page="rounds")
    assert out2["receipts"][0]["state"] == pageacts.RECORDED


# -- words on an item that is no question, and corrections rule takes in no form ----------

def _commands(message):
    return [line.strip() for line in message.splitlines()
            if line.strip().startswith("moxi rounds rule")]


def _still_open(item):
    from moxi_rounds import decisions, state, waits
    held = state.fold(events())
    if item == "B1.M1":
        return decisions.find(held, item).state == decisions.OPEN
    if item == "N1":
        return switches.find(held, item).answer is None
    return any(one.key == item for one in waits.open_of(held))


@pytest.mark.parametrize("item", ["B1.M1", "B1.W1", "N1"])
def test_words_on_an_item_that_is_no_question_record_a_plain_ruling(kit, item):  # noqa: F811
    switched(kit)
    comms = Comms()

    result = answer(comms, [{"item": f"{ROUND} {item}", "kind": "words",
                             "said": "retry it three times"}])

    [receipt] = result.structured["receipts"]
    pointer = receipt["record"]
    assert pointer.startswith("page:connector/") and pointer.endswith("@" + NOW)
    # B2 is not commissioned yet and the round has no kind, so the command names one.
    assert receipt["command"] == (f"moxi rounds rule {ROUND} --text TEXT --said SAID "
                                  f"--build-kind KIND --record {pointer}")
    [message] = comms.to("atlas-lead")
    assert _commands(message) == [receipt["command"]]
    assert pageacts.THROUGH_CONNECTOR in message and "signed in" not in message
    assert f"TEXT names {item}" in message and pageacts.STAGES in message
    assert ("KIND is the kind of build the round's work is, since the round has stages not "
            "yet commissioned and no kind; leave --build-kind out once it has one. The "
            "kinds are: red-main (critical): a fix to a red target, ") in message
    assert _run_unchanged(receipt["command"], f"{item}: retried three times.",
                          "retry it three times") == 0
    newest = [one for one in events() if one["type"] == "ruling.recorded"][-1]
    assert newest["record"] == pointer and newest.get("rules") is None
    assert newest["said"] == "retry it three times" and newest["said_from"] == "typed"
    assert _still_open(item)


@pytest.mark.parametrize(("given", "quote", "wording"), [
    ({"said": "retry it", "words": "A failed export is retried."}, "retry it",
     "A failed export is retried."),
    ({"said": "retry it"}, "retry it", None),
    ({"words": "A failed export is retried."},
     f"{connector.NO_QUOTE}\nA failed export is retried.", None),
])
def test_words_on_a_decision_take_the_same_choice_of_quote(kit, given, quote,  # noqa: F811
                                                           wording):
    comms = Comms()

    answer(comms, [{"item": f"{ROUND} B1.M1", "kind": "words", **given}])

    [message] = comms.to("atlas-lead")
    assert _quoted(message, "B1.M1, in the operator's words:") == quote
    if wording is None:
        assert pageacts.WORDING not in message
    else:
        assert _quoted(message, pageacts.WORDING) == wording


def test_words_in_a_round_with_a_kind_keep_the_plain_form(kit):  # noqa: F811
    ruling.rule(ROUND, text="The export is nightly.", said="nightly", record="comms:122",
                by="atlas-lead", build_kind="work")
    comms = Comms()

    result = answer(comms, [{"item": f"{ROUND} B1.M1", "kind": "words",
                             "said": "retry it three times"}])

    [receipt] = result.structured["receipts"]
    assert receipt["command"] == (f"moxi rounds rule {ROUND} --text TEXT --said SAID "
                                  f"--record {receipt['record']}")
    assert "KIND" not in comms.to("atlas-lead")[0]
    assert _run_unchanged(receipt["command"], "B1.M1: retried three times.",
                          "retry it three times") == 0


def test_answers_through_the_connector_are_taken_in_a_round_that_owes_a_kind(kit):  # noqa: F811
    from moxi_rounds import level_asks
    from moxi_rounds import state as states

    assert level_asks.owes_kind(states.fold(events()))
    ruled = ruling.rule(ROUND, text="The export is a CSV file.", said="a csv",
                        record="comms:123", by="atlas-lead")
    comms = Comms()

    result = answer(comms, [{"item": f"{ROUND} Q1", "kind": "pick", "choice": "a",
                             "said": "the first one"},
                            {"item": f"{ROUND} Q2", "kind": "answered-by",
                             "ruling": ruled.id, "said": "that ruling answers it"}])

    picked, sent = result.structured["receipts"]
    assert picked["state"] == "recorded" and sent["state"] == "sent"
    assert _run_unchanged(sent["command"], "unused", "unused") == 0
    assert [one.get("rules") for one in events() if one["type"] == "ruling.recorded"][-2:] == [
        "Q1", "Q2"]


def test_a_correction_of_a_taking_back_gives_the_pointer_and_no_command(kit):  # noqa: F811
    first = ruling.rule(ROUND, text="The export is a CSV file.", said="a csv",
                        record="comms:123", by="atlas-lead")
    taken = ruling.rule(ROUND, item=f"revoke:{first.id}", record="comms:124",
                        by="atlas-lead")
    comms = Comms()

    result = answer(comms, [{"item": f"{ROUND} {taken.id}", "kind": "correct",
                             "said": "keep it, as a TSV"}])

    [receipt] = result.structured["receipts"]
    pointer = receipt["record"]
    assert "command" not in receipt and pointer.startswith("page:connector/")
    assert "a taking back" in receipt["reason"]
    assert f"--record {pointer} and --build-kind KIND" in receipt["reason"]
    assert "the kinds are: red-main (critical)" in receipt["reason"]
    [message] = comms.to("atlas-lead")
    assert receipt["reason"] in message and _commands(message) == []
    assert _run_unchanged(f"moxi rounds rule {ROUND} --text TEXT --said SAID --build-kind KIND "
                          f"--record {pointer}",
                          "The export is a TSV file.", "keep it, as a TSV") == 0


def test_every_command_the_connector_prints_is_taken_and_the_rest_say_why(kit):  # noqa: F811
    from moxi_rounds import corrections
    switched(kit)
    plain = ruling.rule(ROUND, text="The export is a CSV file.", said="a csv",
                        record="comms:123", by="atlas-lead")
    decided = ruling.rule(ROUND, item="B1.M1=accept", record="comms:125", by="atlas-lead")
    flow = f"C{int(decided.id[1:]) + 1}"
    log.append(log.round_log(kit), "ruling.recorded",
               {"id": flow, "record": "comms:126", "kind": "process", "rules": "flow:full",
                "was": "fix"}, by="atlas-lead")
    comms = Comms()
    entries = [{"item": f"{ROUND} {item}", "kind": "words", "said": f"about {item}"}
               for item in ("B1.W1", "N1")]
    entries += [{"item": f"{ROUND} {ruled}", "kind": "correct", "said": f"not {ruled}"}
                for ruled in (plain.id, decided.id, flow)]

    result = answer(comms, entries)

    receipts = result.structured["receipts"]
    [message] = comms.to("atlas-lead")
    printed = _commands(message)
    assert printed == [one["command"] for one in receipts if one.get("command")]
    assert len(printed) == 4
    for command in printed:
        assert _run_unchanged(command, "The operator's ruling.", "the operator's words") == 0
    [once] = [one for one in receipts if not one.get("command")]
    assert once["item"] == flow and corrections.kind_of("flow:full").again is False
    assert once["reason"].startswith(f"{flow} is a change of flow") and once["reason"] in message


# -- set-aside -------------------------------------------------------------------------------

def held_by_the_app(item, message_id, by="asker-1"):
    from moxi_rounds import asks

    asks.put(ROUND, item, record=f"comms:{message_id}", by=by, to=["claude-app"])


def the_chat():
    """comms as set-aside reads it: the names a chat app acts as, and no teller."""
    return SimpleNamespace(chat_activity=lambda ids=(): SimpleNamespace(
        identities=("claude-app",)))


def test_set_aside_is_refused_while_its_setting_is_off(kit, monkeypatch):  # noqa: F811
    from moxi_rounds import app_holds

    held_by_the_app("Q1", 7001)
    result = answer(Comms(), [{"item": f"{ROUND} Q1", "kind": "set-aside",
                               "said": "skip it"}])

    [receipt] = result.structured["receipts"]
    assert receipt["state"] == "refused"
    assert f"{ROUND} Q1: refused: {connector.SET_ASIDE_OFF}" in result.text
    assert "turned off here" in receipt["reason"] and "stays open" in receipt["reason"]
    assert app_holds.read_journal() == []


def test_set_aside_ends_the_apps_hold_and_leaves_the_question_open(
        kit, write_config, monkeypatch):  # noqa: F811
    from moxi_rounds import app_holds

    write_config("[asking]\nset_aside = true\n")
    monkeypatch.setattr(app_holds, "comms_api", the_chat)
    held_by_the_app("Q1", 7002, by="first-agent")
    held_by_the_app("Q2", 7003, by="first-agent")
    before = len(events())
    comms = Comms()

    result = answer(comms, [
        {"item": f"{ROUND} Q1", "kind": "set-aside", "said": "skip that one"},
        {"item": f"{ROUND} Q2", "kind": "set-aside", "said": "and that"},
        {"item": f"{ROUND} Q3", "kind": "set-aside", "said": "this too"}])
    wait_for_sender()

    receipts = result.structured["receipts"]
    assert [one["state"] for one in receipts] == ["recorded", "recorded", "ignored"]
    assert f"{ROUND} Q1: {connector.SET_ASIDE_DONE}" in result.text
    assert f"{ROUND} Q3: {connector.SET_ASIDE_IGNORED}" in result.text
    (row,) = app_holds.read_journal()
    assert row["reason"] == app_holds.SET_ASIDE
    assert row["said"] == {f"{ROUND}:Q1": "skip that one", f"{ROUND}:Q2": "and that"}
    assert row["record"].startswith("page:connector/")
    assert row["putters"] == {"first-agent": [f"{ROUND}:Q1", f"{ROUND}:Q2"]}
    assert len(events()) == before and comms.sent == []
    assert app_holds.held(["claude-app"]) == []


def test_set_aside_needs_the_users_words(kit, write_config):  # noqa: F811
    write_config("[asking]\nset_aside = true\n")
    held_by_the_app("Q1", 7004)

    result = answer(Comms(), [{"item": f"{ROUND} Q1", "kind": "set-aside"}])

    [receipt] = result.structured["receipts"]
    assert receipt["state"] == "refused" and "exact words" in receipt["reason"]


def test_set_aside_answers_before_its_messages_are_sent(
        kit, write_config, monkeypatch):  # noqa: F811
    from moxi_rounds import app_holds

    write_config("[asking]\nset_aside = true\n")
    teller = Teller()
    monkeypatch.setattr(app_holds, "comms_api", lambda: teller)
    held_by_the_app("Q1", 7010, by="first-agent")
    held_by_the_app("Q2", 7013, by="second-agent")
    sending, go = Event(), Event()
    tell = teller.tell

    def slow(*args, **kwargs):
        sending.set()
        assert go.wait(PROC_WAIT_S)
        return tell(*args, **kwargs)

    def skip(item):
        return answer(Comms(), [{"item": f"{ROUND} {item}", "kind": "set-aside",
                                 "said": "skip it"}])

    monkeypatch.setattr(teller, "tell", slow)
    with ThreadPoolExecutor(max_workers=1) as pool:
        result = pool.submit(skip, "Q1")
        try:
            assert sending.wait(PROC_WAIT_S)
            sender = app_holds._sender
            assert sender is not None
            for finished in (result, pool.submit(skip, "Q2")):
                [receipt] = finished.result(timeout=PROC_WAIT_S / 2).structured["receipts"]
                assert receipt["state"] == "recorded"
            assert app_holds._sender is sender and teller.posted == []
        finally:
            go.set()
    wait_for_sender()

    assert [to for _key, to, _text in teller.posted] == ["first-agent", "second-agent"]


def test_a_set_aside_that_cant_lock_the_record_says_it_was_not_taken(
        kit, write_config, monkeypatch):  # noqa: F811
    from moxi_rounds import app_holds

    write_config("[asking]\nset_aside = true\n")
    monkeypatch.setattr(app_holds, "comms_api", the_chat)
    monkeypatch.setattr(app_holds.set_aside, "__kwdefaults__",
                        {**app_holds.set_aside.__kwdefaults__, "timeout_s": 0.05})
    held_by_the_app("Q1", 7011)

    with app_holds._APPENDING:
        result = answer(Comms(), [{"item": f"{ROUND} Q1", "kind": "set-aside",
                                   "said": "skip it"}])

    [receipt] = result.structured["receipts"]
    assert receipt["state"] == "refused" and "not set aside" in receipt["reason"]
    assert app_holds.read_journal() == []
    assert len(app_holds.held(["claude-app"])) == 1


def test_two_names_of_one_moved_question_are_one_entry(
        kit, write_config, monkeypatch):  # noqa: F811
    from moxi_rounds import app_holds, moving

    write_config("[asking]\nset_aside = true\n")
    monkeypatch.setattr(app_holds, "comms_api", the_chat)
    held_by_the_app("Q3", 7012)
    moved = moving.move(PROJECT, f"{ROUND}:Q3", record="comms:21", by="atlas-lead")

    result = answer(Comms(), [
        {"item": f"{ROUND} Q3", "kind": "set-aside", "said": "skip it"},
        {"item": f"{PROJECT} {moved.id}", "kind": "set-aside", "said": "that one"}])

    assert result.refusal == "one-entry-per-item"
    assert app_holds.read_journal() == []
