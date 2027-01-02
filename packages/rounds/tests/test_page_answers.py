"""The operator's answers sent from rounds' page, run in process as its page server runs
them, with a stand-in for comms' API: who records each kind, the order (record, then
tell), one message per recipient, what a draft with no recipient becomes, a message
comms refuses and its `Send again`, and an act posted twice, before and after the
server's store of receipts is emptied as a restart empties it."""

from __future__ import annotations

import asyncio
import re
import secrets
import shlex
import threading
from types import SimpleNamespace

import pytest
from test_page_acts import (  # noqa: F401 -- the kit is a fixture
    C1_AT, ENDED, PROJECT, ROUND, SAID, everything_logged, folded, kit)
from test_references import SESSION

from moxi_rounds import (actors, asking, corrections, decisions, folders, listing, log,
                         marking, opening, pageacts, pointers, questions, ruling, settling,
                         state, switches, waits, write)
from moxi_rounds.pageacts import (ACCEPT, CORRECT, DONE, EACH, EXPLAIN, KEPT, NOT_TOLD,
                                  OFF, ON, PARK, PICK, RECORDED, REFUSED, REJECT, SENT,
                                  UNPARK, WORDS, ANSWERED_BY, Draft, Receipts)

#: A second round of atlas, with a lead of its own.
OTHER = "atlas/tax-report"
#: A round of atlas with no lead, in a project with none.
LEADLESS = "atlas/payroll"


class Comms:
    """comms' API as the page uses it: each `send_as` is kept and given the next
    message id, unless its recipient is in `refuse`; `roster()` gives `bound`."""

    def __init__(self, bound=("atlas-lead", "tax-lead", "kestrel")):
        self.sent: list[tuple[str, str, tuple[str, ...], str]] = []
        self.refuse: dict[str, str] = {}
        self.bound = bound

    def send_as(self, module_name, name, to, text):
        who = to[0]
        if who in self.refuse:
            return SimpleNamespace(outcome="offline", message_id=None, recipients=(),
                                   refusal=SimpleNamespace(code="offline",
                                                           text=self.refuse[who]))
        self.sent.append((module_name, name, tuple(to), text))
        return SimpleNamespace(outcome="sent", message_id=str(1000 + len(self.sent)),
                               refusal=None,
                               recipients=(SimpleNamespace(qualified=who, delivery="live"),))

    def roster(self):
        return SimpleNamespace(bound=[SimpleNamespace(qualified=one) for one in self.bound])

    def to(self, name):
        return [text for _module, _name, to, text in self.sent if to == (name,)]


@pytest.fixture
def comms():
    return Comms()


@pytest.fixture
def rounds(kit):
    """The kit, with `tax-report` (lead `tax-lead`, Q1) and `payroll` (no lead, Q1),
    and C1, a ruling of the kit's round recorded in the past. Returns the kit's
    folder."""
    opening.open_round(OTHER, description="report the tax", by="builder-1", flow="fix",
                       lead="tax-lead")
    asking.ask(OTHER, "Which year is reported?", by="tax-lead", origin=SAID,
               options=["a=this year", "b=last year"])
    opening.open_round(LEADLESS, description="run the payroll", by="builder-1", flow="fix")
    asking.ask(LEADLESS, "Is the payroll weekly?", by="builder-1", origin=SAID,
               options=["a=weekly", "b=monthly"])
    ruling.rule(ROUND, text="The export is a CSV file.", said="the operator's words", record=SAID, by="atlas-lead",
                at=C1_AT)
    return kit


def act() -> str:
    return secrets.token_urlsafe(32)


def draft(kind, holder=ROUND, item="Q1", **more) -> Draft:
    return Draft(act=more.pop("act", None) or act(), holder=holder, item=item, kind=kind,
                 **more)


def send(drafts, *, comms, receipts=None, to=EACH, person=False):
    return pageacts.send(drafts, to, receipts=Receipts() if receipts is None else receipts,
                         comms=comms, person=person)


def events_of(holder: str) -> list[dict]:
    """`holder`'s log: a round's own, or a project's."""
    project, _, slug = holder.partition("/")
    rounds_dir = folders.home(project).rounds_dir
    return log.read(log.round_log(rounds_dir / slug) if slug else log.project_log(rounds_dir))


def by_act(holder: str, act_id: str) -> list[dict]:
    """The events of `holder`'s log whose pointer holds `act_id`."""
    return [one for one in events_of(holder) if pointers.page_act(one.get("record")) == act_id]


# -- each kind, with its recorder ------------------------------------------------------------

PAGE_DRAFTS = [
    (PICK, ROUND, "Q1", {"chose": "a"}, "ruling.recorded"),
    (ACCEPT, ROUND, "B1.M1", {}, "ruling.recorded"),
    (REJECT, ROUND, "B1.M1", {}, "ruling.recorded"),
    (DONE, ROUND, "B1.W1", {"text": "checked on two phones"}, "wait.marked"),
    (PARK, ROUND, "Q2", {}, "ruling.recorded"),
    (PICK, PROJECT, "P1", {"chose": "b"}, "ruling.recorded"),
]


@pytest.mark.parametrize(("kind", "holder", "item", "more", "event_type"), PAGE_DRAFTS)
def test_the_page_records_its_kinds_with_a_page_pointer_and_tells_the_lead(
        rounds, comms, kind, holder, item, more, event_type):
    one = draft(kind, holder, item, **more)
    to = "atlas-lead" if holder == ROUND else "kestrel"

    answered = send([one], comms=comms, to=EACH if holder == ROUND else to)

    [receipt] = answered["receipts"]
    [event] = by_act(holder, one.act)
    assert event["type"] == event_type
    assert event["actor"] == actors.default()
    assert receipt["state"] == RECORDED and receipt["record"] == event["record"]
    [message] = comms.to(to)
    assert f"{holder} {item}" in message and event["record"] in message
    assert message.endswith(pageacts.NOTHING_TO_RECORD)
    assert receipt["message"]["id"] == answered["messages"][0]["id"]
    assert comms.sent[0][:2] == ("rounds", "rounds")


def test_a_pick_says_the_ruling_it_recorded(rounds, comms):
    [receipt] = send([draft(PICK, chose="a")], comms=comms)["receipts"]

    ruled = receipt["ruling"]
    assert ruled["id"] == folded(rounds).rulings[-1].id
    assert f"recorded as {ruled['id']}: " in comms.to("atlas-lead")[0]
    assert receipt["left"] == 2


def test_a_done_note_is_in_the_message_and_nowhere_in_rounds(rounds, comms):
    one = draft(DONE, item="B1.W1", text="checked on two phones")

    send([one], comms=comms)

    [event] = by_act(ROUND, one.act)
    assert "checked on two phones" not in str(event)
    assert "The operator's note:\n    > checked on two phones" in comms.to("atlas-lead")[0]


@pytest.mark.parametrize("kind", [WORDS, EXPLAIN])
def test_the_agents_kinds_write_nothing_and_go_in_the_message(rounds, comms, kind):
    before = everything_logged(rounds)
    one = draft(kind, item="B1.M1" if kind == WORDS else "Q1", text="nightly, at two")

    [receipt] = send([one], comms=comms, person=True)["receipts"]

    assert everything_logged(rounds) == before
    assert receipt["state"] == SENT
    [message] = comms.to("atlas-lead")
    assert "    > nightly, at two" in message
    if kind == EXPLAIN:
        assert "- atlas/billing-export Q1: When does the export run?" in message
        assert message.endswith(pageacts.NOTHING_TO_RECORD) and receipt.get("command") is None
    else:
        # B2 is not commissioned yet and the round has no kind, so the command names one.
        assert receipt["command"] == (f"moxi rounds rule {ROUND} --text TEXT --said SAID "
                                      f"--build-kind KIND --record {receipt['record']}")
        assert "KIND is the kind of build the round's work is" in message
        assert not message.endswith(pageacts.NOTHING_TO_RECORD)


@pytest.mark.parametrize(("record", "said"), [
    ("comms:1004", ""), (pageacts.THIS_MESSAGE, ""),
    ("page:rounds/k3J9xQ2aZf1T@2026-11-21T04:18:05Z", " --said SAID"),
    (SESSION, " --said SAID"),
    ("https://example.com/notes#answer", " --said SAID"),
    ("PTR", " [--said SAID unless PTR is comms:<digits>]"),
])
def test_the_command_takes_said_only_where_no_message_carries_the_words(rounds, record,
                                                                         said):
    held = pageacts._read(ROUND, None)

    words = pageacts.command(draft(WORDS, item="B1.M1"), held, record)
    correct = pageacts.command(draft(CORRECT, item="C1"), held, record)

    # Words on an item that is no question are a plain ruling, which names no item,
    # and a kind while the round owes one.
    assert words == (f"moxi rounds rule {ROUND} --text TEXT{said} --build-kind KIND "
                     f"--record {record}")
    assert correct == (f"moxi rounds rule {ROUND} --text TEXT{said} --supersedes C1 "
                       f"--record {record}")


def test_own_words_on_a_question_go_with_said_and_the_page_pointer(rounds, comms):
    one = draft(WORDS, item="Q3", text="yes, yearly")

    [receipt] = send([one], comms=comms)["receipts"]

    assert receipt["state"] == RECORDED
    [message] = comms.to("atlas-lead")
    pointer = pageacts.pointer(one.act, receipt["at"])
    assert f"moxi rounds rule {ROUND} Q3 --text TEXT --said SAID --record {pointer}" in message
    assert "TEXT being your wording. SAID is the operator's words, copied unchanged:" in message


SHELL_WORDS = 'costs $5 and `date` too, "quoted" and \\ a backslash\nline two'


@pytest.mark.parametrize(("kind", "item"), [(CORRECT, "C1"), (WORDS, "B1.M1")])
def test_the_operators_words_are_quoted_as_written_and_never_put_in_a_command(rounds, comms,
                                                                               kind, item):
    one = draft(kind, item=item, text=SHELL_WORDS)

    [receipt] = send([one], comms=comms, person=True)["receipts"]

    [message] = comms.to("atlas-lead")
    assert "    > costs $5 and `date` too, \"quoted\" and \\ a backslash\n    > line two" in message
    commands = [line.strip() for line in message.splitlines() if "moxi rounds rule" in line]
    # The command holds only names and ids rounds checks, so every shell reads it alike.
    assert commands and all(re.fullmatch(r"[\w:/<>.@= -]+", line) for line in commands)
    assert re.fullmatch(r"[\w:/.@= -]+", receipt["command"])
    assert "$" not in receipt["command"] and "`" not in receipt["command"]


# -- a correction ---------------------------------------------------------------------------

#: The rulings a correction is tried on: a plain one, an answer, a decision's and a
#: standing one, each as `(holder, the recipient, how it is recorded)`.
CORRECTED = {
    "plain": (ROUND, "atlas-lead", None),
    "answer": (ROUND, "atlas-lead", {"item": "Q1", "chose": "a"}),
    "decision": (ROUND, "atlas-lead", {"item": "B1.M1=accept"}),
    "standing": (PROJECT, "kestrel", {"text": "Exports are kept a year.", "said": "a year"}),
}


def corrected(which: str) -> tuple[str, str, str]:
    """The ruling `which` names, on record: `(holder, its id, who is told)`."""
    holder, to, how = CORRECTED[which]
    if how is None:
        return holder, "C1", to
    ruled = ruling.rule(holder, record=SAID, by="atlas-lead", **how)
    return holder, ruled.id, to


def run_unchanged(command: str, text: str, said: str) -> int:
    """Run a printed command as a lead does, with only `TEXT`, `SAID` and `KIND` (as
    `work`) filled in."""
    from moxi import cli
    words = shlex.split(command)
    assert words[:2] == ["moxi", "rounds"]
    filled = {pageacts.TEXT: text, pageacts.SAID: said, pageacts.KIND: "work"}
    return cli.main([filled.get(one, one) for one in words[1:]])


@pytest.mark.parametrize("which", list(CORRECTED))
def test_a_marked_correction_records_with_its_act_and_the_typed_words(rounds, comms, which):
    holder, item, to = corrected(which)
    one = draft(CORRECT, holder, item, text="a TSV file, not a CSV")

    [receipt] = send([one], comms=comms, to=to, person=True)["receipts"]

    pointer = pageacts.pointer(one.act, receipt["message"]["at"])
    assert receipt["state"] == SENT and receipt["record"] == pointer
    assert receipt["command"].endswith(f"--said SAID --supersedes {item} --record {pointer}")
    [message] = comms.to(to)
    # The message and the receipt give the same command, and the words stay out of it.
    assert f"  {receipt['command']}\n" in message + "\n"
    assert "    > a TSV file, not a CSV" in message and pageacts.UNMARKED not in message
    assert not message.endswith(pageacts.NOTHING_TO_RECORD)

    assert run_unchanged(receipt["command"], "The export is a TSV file.",
                         "a TSV file, not a CSV") == 0

    newest = [event for event in events_of(holder) if event["type"] == "ruling.recorded"][-1]
    assert newest["supersedes"] == item and newest["record"] == pointer
    assert newest["said"] == "a TSV file, not a CSV" and newest["said_from"] == "typed"


def test_an_unmarked_correction_gets_no_command_and_both_ways_out(rounds, comms):
    before = everything_logged(rounds)
    one = draft(CORRECT, item="C1", text="a TSV")

    [receipt] = send([one], comms=comms)["receipts"]

    assert everything_logged(rounds) == before
    assert receipt["state"] == SENT and receipt["reason"] == pageacts.UNMARKED_RECEIPT
    assert "command" not in receipt and "record" not in receipt
    [message] = comms.to("atlas-lead")
    assert "    > a TSV" in message and pageacts.UNMARKED in message
    assert "moxi rounds rule" not in message
    assert not message.endswith(pageacts.NOTHING_TO_RECORD)
    for way in ("through the Claude app", "from a page opened at their own terminal"):
        assert way in message
    for way in ("through the Claude app", "from a page opened at your own terminal"):
        assert way in receipt["reason"]


def test_a_message_with_two_corrections_gives_each_its_own_act(rounds, comms):
    _holder, answer, _to = corrected("answer")
    first, second = draft(CORRECT, item="C1", text="a TSV"), draft(CORRECT, item=answer,
                                                                    text="the second")

    receipts = send([first, second], comms=comms, person=True)["receipts"]

    [message] = comms.to("atlas-lead")
    for one, receipt in zip((first, second), receipts, strict=True):
        assert receipt["record"] == pageacts.pointer(one.act, receipt["message"]["at"])
        assert receipt["command"] in message
    assert receipts[0]["record"] != receipts[1]["record"]


@pytest.mark.parametrize("person", [True, False])
def test_own_words_on_a_question_and_a_pick_read_the_same_with_and_without_the_mark(
        rounds, comms, person):
    words, pick = draft(WORDS, item="Q3", text="yes, yearly"), draft(PICK, chose="a")

    answered, picked = send([words, pick], comms=comms, person=person)["receipts"]

    assert answered["state"] == picked["state"] == RECORDED
    assert "reason" not in answered and "reason" not in picked
    batch, own = comms.to("atlas-lead")
    assert batch.endswith(pageacts.NOTHING_TO_RECORD) and pageacts.UNMARKED not in batch
    assert (f"--text TEXT --said SAID --record {pageacts.pointer(words.act, answered['at'])}"
            in own)


class _Found(SimpleNamespace):
    pass


@pytest.mark.parametrize("found", [
    _Found(ok=False, reason="ui 0.2.9 offers interface 3"),
    _Found(ok=True, api=SimpleNamespace(person=lambda: (_ for _ in ()).throw(OSError("gone")))),
    _Found(ok=True, api=SimpleNamespace(person=lambda: False)),
])
def test_a_ui_without_the_mark_or_a_read_that_fails_is_no_mark(rounds, comms, monkeypatch,
                                                                found):
    from moxi_rounds import pagehandlers
    monkeypatch.setattr(pagehandlers, "RECEIPTS", Receipts())
    monkeypatch.setattr(pagehandlers, "comms_api", lambda: comms)
    real = pagehandlers.modules.load
    monkeypatch.setattr(pagehandlers.modules, "load", lambda name, *args, **kw: (
        found if name == "ui" and kw.get("interface") == 4 else real(name, *args, **kw)))
    body = {"act": [act()], "holder": [ROUND], "item": ["C1"], "kind": [CORRECT],
            "text": ["a TSV"], "to": EACH}

    [receipt] = asyncio.run(pagehandlers.answers(SimpleNamespace(body=body)))["receipts"]

    assert receipt["state"] == SENT and receipt["reason"] == pageacts.UNMARKED_RECEIPT


def test_the_answers_route_reads_the_mark_through_ui_interface_4(rounds, comms, monkeypatch):
    from moxi_rounds import pagehandlers
    asked = []
    real = pagehandlers.modules.load

    def load(name, *args, **kw):
        if name != "ui" or kw.get("interface") != 4:
            return real(name, *args, **kw)
        asked.append((name, kw["interface"]))
        return _Found(ok=True, api=SimpleNamespace(person=lambda: True))
    monkeypatch.setattr(pagehandlers, "RECEIPTS", Receipts())
    monkeypatch.setattr(pagehandlers, "comms_api", lambda: comms)
    monkeypatch.setattr(pagehandlers.modules, "load", load)
    body = {"act": [act()], "holder": [ROUND], "item": ["C1"], "kind": [CORRECT],
            "text": ["a TSV"], "to": EACH}

    [receipt] = asyncio.run(pagehandlers.answers(SimpleNamespace(body=body)))["receipts"]

    assert asked == [("ui", 4)]
    assert receipt["record"].startswith("page:rounds/") and receipt["command"]


# -- the order ----------------------------------------------------------------------------


# -- words on an item that is no question, and corrections rule takes in no form ----------

#: An item of each kind that is no question, in the kit's round.
ITEMS = {"decision": "B1.M1", "job": "B1.W1", "switch": "N1"}


def still_open(round_dir, item: str) -> bool:
    """Whether the item `item` of the kit's round is open, as its own reader says."""
    held = folded(round_dir)
    if item == ITEMS["decision"]:
        return decisions.find(held, item).state == decisions.OPEN
    if item == ITEMS["switch"]:
        return switches.find(held, item).answer is None
    return any(one.key == item for one in waits.open_of(held))


def commands_in(message: str) -> list[str]:
    """Every command a message gives for the operator's words."""
    return [line.strip() for line in message.splitlines()
            if line.strip().startswith("moxi rounds rule")]


def newest_ruling(holder: str = ROUND) -> dict:
    return [one for one in events_of(holder) if one["type"] == "ruling.recorded"][-1]


@pytest.mark.parametrize("which", list(ITEMS))
def test_marked_words_on_an_item_that_is_no_question_record_a_plain_ruling(rounds, comms,
                                                                           which):
    switched(rounds)
    item = ITEMS[which]
    one = draft(WORDS, item=item, text="retry it three times")

    [receipt] = send([one], comms=comms, person=True)["receipts"]

    pointer = pageacts.pointer(one.act, receipt["message"]["at"])
    assert receipt["state"] == SENT and receipt["record"] == pointer
    [message] = comms.to("atlas-lead")
    assert commands_in(message) == [receipt["command"]]
    assert f"TEXT names {item}" in message and f"{item} stays open until" in message
    assert pageacts.STAGES in message and "--stages LIST" in message
    assert "--build-kind KIND --record" in receipt["command"]
    assert ("  KIND is the kind of build the round's work is, since the round has stages "
            "not yet commissioned and no kind; leave --build-kind out once it has one. "
            "The kinds are: red-main (critical): a fix to a red target, ") in message
    assert run_unchanged(receipt["command"], f"{item}: a failed export is retried three "
                         "times.", "retry it three times") == 0
    newest = newest_ruling()
    assert newest["record"] == pointer and newest.get("rules") is None
    assert newest["said"] == "retry it three times" and newest["said_from"] == "typed"
    assert still_open(rounds, item)


def test_in_a_round_with_a_kind_words_and_a_taking_back_keep_the_plain_form(rounds, comms):
    ruling.rule(ROUND, text="The export is nightly.", said="nightly", record=SAID,
                by="atlas-lead", build_kind="work")
    taken = ruling.rule(ROUND, item="revoke:C1", record=SAID, by="atlas-lead")
    words = draft(WORDS, item="B1.M1", text="retry it three times")
    correct = draft(CORRECT, item=taken.id, text="keep it, as a TSV file")

    said, fixed = send([words, correct], comms=comms, person=True)["receipts"]

    assert said["command"] == (f"moxi rounds rule {ROUND} --text TEXT --said SAID "
                               f"--record {said['record']}")
    assert fixed["reason"].endswith(f"Record that ruling with --record {fixed['record']}, "
                                    "TEXT your wording and SAID the words quoted above.")
    [message] = comms.to("atlas-lead")
    assert "KIND" not in message
    assert run_unchanged(said["command"], "B1.M1: a failed export is retried three times.",
                         "retry it three times") == 0


def test_a_pick_and_an_answer_by_a_ruling_are_recorded_in_a_round_that_owes_a_kind(
        rounds, comms):
    from moxi_rounds import level_asks

    assert level_asks.owes_kind(folded(rounds))
    picked, closed = send([draft(PICK, chose="a"),
                           draft(ANSWERED_BY, item="Q2", ruling="C1")],
                          comms=comms)["receipts"]

    assert picked["state"] == closed["state"] == RECORDED
    assert [one.rules for one in folded(rounds).rulings[-2:]] == ["Q1", "Q2"]


def test_unmarked_words_on_a_decision_get_no_command_and_both_ways_out(rounds, comms):
    before = everything_logged(rounds)

    [receipt] = send([draft(WORDS, item="B1.M1", text="retry it")], comms=comms)["receipts"]

    assert everything_logged(rounds) == before
    assert receipt["state"] == SENT and receipt["reason"] == pageacts.UNMARKED_RECEIPT
    assert "command" not in receipt and "record" not in receipt
    [message] = comms.to("atlas-lead")
    assert "    > retry it" in message and pageacts.UNMARKED in message
    assert commands_in(message) == []


def test_words_on_an_item_of_an_ended_round_get_no_command_and_say_why(rounds, comms):
    words = draft(WORDS, ENDED, item="B1.M1", text="retry it")
    correct = draft(CORRECT, ENDED, item="C1", text="the second, not the first")

    said, fixed = send([words, correct], comms=comms, to="atlas-lead",
                       person=True)["receipts"]

    assert "command" not in said and "record" not in said
    assert said["reason"].startswith(f"{ENDED} was dropped, and a round that has ended "
                                     "takes no new ruling")
    [message] = comms.to("atlas-lead")
    assert said["reason"] in message
    # A correction is still taken on an ended round.
    assert commands_in(message) == [fixed["command"]]
    assert run_unchanged(fixed["command"], "The ledger closes on the second.",
                         "the second, not the first") == 0
    assert newest_ruling(ENDED)["supersedes"] == "C1"


@pytest.mark.parametrize("person", [True, False])
def test_a_correction_of_a_taking_back_on_an_ended_round_says_no_ruling_is_taken(
        rounds, comms, person):
    taken = ruling.rule(ENDED, item="revoke:C1", record=SAID, by="atlas-lead")

    [receipt] = send([draft(CORRECT, ENDED, item=taken.id, text="keep it")], comms=comms,
                     to="atlas-lead", person=person)["receipts"]

    assert "command" not in receipt and "record" not in receipt
    assert receipt["reason"].startswith(f"{ENDED} was dropped, and a round that has ended "
                                        "takes no new ruling")
    assert taken.id in receipt["reason"] and "--record" not in receipt["reason"]
    [message] = comms.to("atlas-lead")
    assert receipt["reason"] in message and commands_in(message) == []


def test_a_correction_of_a_taking_back_gives_no_command_and_the_pointer_to_rule_again(
        rounds, comms):
    taken = ruling.rule(ROUND, item="revoke:C1", record=SAID, by="atlas-lead")
    one = draft(CORRECT, item=taken.id, text="keep it, as a TSV file")

    [receipt] = send([one], comms=comms, person=True)["receipts"]

    pointer = pageacts.pointer(one.act, receipt["message"]["at"])
    assert "command" not in receipt and receipt["record"] == pointer
    assert (f"{taken.id} is a taking back, which no second ruling replaces" in receipt["reason"]
            and "what C1 ruled is ruled again" in receipt["reason"]
            and "C1 said: The export is a CSV file." in receipt["reason"]
            and f"--record {pointer} and --build-kind KIND" in receipt["reason"]
            and "KIND the kind of build the round's work is; the kinds are: red-main "
                "(critical)" in receipt["reason"])
    [message] = comms.to("atlas-lead")
    assert receipt["reason"] in message and commands_in(message) == []
    assert run_unchanged(f"moxi rounds rule {ROUND} --text TEXT --said SAID --build-kind KIND "
                         f"--record {pointer}",
                         "The export is a TSV file.", "keep it, as a TSV file") == 0
    assert newest_ruling()["record"] == pointer


def test_an_unmarked_correction_of_a_taking_back_gets_the_way_out(rounds, comms):
    taken = ruling.rule(ROUND, item="revoke:C1", record=SAID, by="atlas-lead")

    [receipt] = send([draft(CORRECT, item=taken.id, text="keep it")], comms=comms)["receipts"]

    assert receipt["reason"] == pageacts.UNMARKED_RECEIPT and "record" not in receipt
    assert pageacts.UNMARKED in comms.to("atlas-lead")[0]


#: A ruling of each kind in `corrections.KINDS`, by the kind's name: the item it rules
#: (None for one that stands on its own) and what else it is recorded with.
EXAMPLES = {
    "a ruling that stands on its own": (None, {"text": "Exports are nightly.",
                                               "said": "nightly"}),
    "an answer": ("Q1", {"chose": "a"}),
    "a parking": ("park:Q2", {}),
    "a narrowing": ("narrow:Q3=none", {}),
    "a withdrawal": ("withdraw:Q3", {"text": "It was never asked.", "said": "never"}),
    "a move": ("move:Q2", {"question": "Q2"}),
    "a taking back": ("revoke:C1", {"revokes": "C1"}),
    "a skip": ("skip:verify-build:B1", {}),
    "a skip of a finish action": ("skip-action:B1=merge", {}),
    "a skip of the pre-check": ("skip-precheck:B1", {}),
    "a skip of the CI wait": ("skip-ci-wait:B1", {}),
    "a change of flow": ("flow:full", {"was": "fix"}),
    "a stage taken out of the plan": ("unstage:B2", {}),
    "a wait taken off a stage": ("unafter:B2=B1", {}),
    "a credit of a fast-forward": ("credit:B1", {}),
    "a ruling of a decision": ("B1.M1=accept", {}),
    "a ruling of a switch": ("N1=on", {}),
    "a kind opened": ("kind:ruled", {}),
}


def test_every_kind_of_ruling_has_an_example():
    assert {kind.name for kind in corrections.KINDS} == set(EXAMPLES)


def on_record(round_dir, name: str) -> str:
    """A ruling of the kind `name` on the kit's round, its id. One ruled again is
    recorded by `rule`; one ruled once is written to the log as `rule` writes it."""
    rules, more = EXAMPLES[name]
    switched(round_dir)
    if corrections.kind_of(rules).again:
        return ruling.rule(ROUND, item=rules, record=SAID, by="atlas-lead", **more).id
    made = f"C{len(folded(round_dir).rulings) + 1}"
    log.append(log.round_log(round_dir), "ruling.recorded",
               {"id": made, "record": SAID, "kind": "process", "rules": rules, **more},
               by="atlas-lead")
    return made


@pytest.mark.parametrize("name", [kind.name for kind in corrections.KINDS if kind.again])
def test_a_correction_of_a_kind_ruled_again_prints_a_command_rule_takes(rounds, comms, name):
    item = on_record(rounds, name)
    one = draft(CORRECT, item=item, text="not that")

    [receipt] = send([one], comms=comms, person=True)["receipts"]

    assert commands_in(comms.to("atlas-lead")[0]) == [receipt["command"]]
    assert run_unchanged(receipt["command"], "Not that, the other.", "not that") == 0
    assert newest_ruling()["supersedes"] == item


@pytest.mark.parametrize("name", [kind.name for kind in corrections.KINDS if not kind.again])
def test_a_correction_of_a_kind_ruled_once_gives_no_command_and_the_reason(rounds, comms,
                                                                          name):
    item = on_record(rounds, name)
    before = everything_logged(rounds)

    [receipt] = send([draft(CORRECT, item=item, text="not that")], comms=comms,
                     person=True)["receipts"]

    assert everything_logged(rounds) == before and "command" not in receipt
    assert receipt["reason"].startswith(f"{item} is {name}, which no second ruling replaces")
    assert ("record" in receipt) == (name == "a taking back")
    [message] = comms.to("atlas-lead")
    assert receipt["reason"] in message and commands_in(message) == []


def test_with_no_comms_words_keep_the_plain_form_and_a_taking_back_none(rounds):
    taken = ruling.rule(ROUND, item="revoke:C1", record=SAID, by="atlas-lead")

    words, correct = send([draft(WORDS, item="B1.M1", text="retry it"),
                           draft(CORRECT, item=taken.id, text="keep it")],
                          comms=None)["receipts"]

    assert words["state"] == correct["state"] == KEPT
    assert words["fix"] == (f"moxi rounds rule {ROUND} --text TEXT [--said SAID unless PTR "
                            "is comms:<digits>] --build-kind KIND --record PTR")
    assert correct["fix"] is None and "a taking back" in correct["reason"]


def test_a_refused_record_keeps_its_draft_out_of_the_message_and_the_rest_go_on(
        rounds, comms):
    send([draft(PICK, chose="a")], comms=comms)
    comms.sent.clear()
    again = draft(PICK, chose="b")
    then = draft(PARK, item="Q2")

    first, second = send([again, then], comms=comms)["receipts"]

    assert first["state"] == REFUSED and "already ruled" in first["reason"]
    assert "--supersedes" in first["fix"]
    assert second["state"] == RECORDED
    [message] = comms.to("atlas-lead")
    assert f"- {ROUND} Q2:" in message and f"- {ROUND} Q1:" not in message


def test_the_page_records_before_it_sends(rounds):
    seen = []

    class Watching(Comms):
        def send_as(self, module_name, name, to, text):
            seen.append(len(events_of(ROUND)))
            return super().send_as(module_name, name, to, text)

    before = len(events_of(ROUND))
    send([draft(PICK, chose="a"), draft(PARK, item="Q2")], comms=Watching())

    assert seen == [before + 2]


def test_a_held_lock_is_refused_as_the_round_being_busy(rounds, comms, holder,
                                                        monkeypatch):
    monkeypatch.setattr(pageacts, "WAIT_S", 0.2)
    holder(write.round_lock(PROJECT, "billing-export"))
    before = everything_logged(rounds)

    [receipt] = send([draft(PICK, chose="a")], comms=comms)["receipts"]

    assert receipt["state"] == REFUSED and receipt["busy"]
    assert "the round is busy" in receipt["reason"]
    assert everything_logged(rounds) == before
    assert comms.sent == []


def test_a_done_mark_that_closes_its_round_says_so(rounds, comms):
    name = "atlas/close-out"
    opening.open_round(name, description="close the books", by="builder-1", flow="fix",
                       lead="atlas-lead")
    path = log.round_log(folders.home(PROJECT).round_dir("close-out"))
    log.append(path, "stage.declared",
               {"id": "B1", "repo": PROJECT, "branch": "work-close", "after": []},
               by="atlas-lead")
    log.append(path, "build.commissioned",
               {"stage": "B1", "repo": PROJECT, "branch": "work-close", "base": "0" * 40,
                "target": "main", "builder": "builder-1", "build": "0123456789abcdef"},
               by="atlas-lead")
    log.append(path, "verdict.recorded",
               {"kind": "build", "verdict": "publishable", "pass": "full", "stage": "B1",
                "head": "1" * 40, "by": "critic",
                "decisions": [{"id": "M1", "text": "a choice", "weight": "minor",
                               "forecloses": False}]}, by="critic")
    log.append(path, "finish.done", {"stage": "B1", "tip": "1" * 40}, by="builder-1")
    # The lead's reject owes a fix, the one thing that holds the close.
    settling.settle(name, "B1.M1", "reject", record=SAID, by="atlas-lead")
    assert state.fold(log.read(path)).status != "closed"

    [receipt] = send([draft(DONE, name, "B1.M1")], comms=comms)["receipts"]

    assert receipt["state"] == RECORDED and receipt["closed"] is True
    assert state.fold(log.read(path)).status == "closed"
    assert "The round closed." in comms.to("atlas-lead")[0]


def test_a_holder_that_is_not_a_rounds_name_is_refused_and_read_nowhere(rounds, comms):
    [receipt] = send([draft(PICK, "atlas/../elsewhere/sub", chose="a")],
                     comms=comms)["receipts"]

    assert receipt["state"] == REFUSED and "is not a round's name" in receipt["reason"]
    assert comms.sent == []


# -- recipients ---------------------------------------------------------------------------

def test_a_batch_over_two_rounds_is_one_message_per_lead(rounds, comms):
    send([draft(PICK, chose="a"), draft(PICK, OTHER, chose="b"), draft(PARK, item="Q2"),
          draft(CORRECT, OTHER, item="C1", text="the year before too")], comms=comms)

    assert [to for _m, _n, to, _t in comms.sent] == [("atlas-lead",), ("tax-lead",)]
    assert f"- {ROUND} Q2:" in comms.to("atlas-lead")[0]
    assert "the year before too" in comms.to("tax-lead")[0]


def test_a_picked_agent_gets_the_batch_in_one_message(rounds, comms):
    answered = send([draft(PICK, chose="a"), draft(PICK, OTHER, chose="b")], comms=comms,
                    to="kestrel")

    [message] = comms.to("kestrel")
    assert ROUND in message and OTHER in message
    assert len(comms.sent) == 1
    assert {one["to"] for one in answered["receipts"]} == {"kestrel"}


LEADLESS_DRAFTS = [
    (PICK, "Q1", {"chose": "a"}), (PARK, "Q1", {}), (WORDS, "Q1", {"text": "weekly"}),
    (EXPLAIN, "Q1", {}),
]
#: A draft of every kind, for a round with no lead.
EVERY_LEADLESS_DRAFT = LEADLESS_DRAFTS + [
    (ACCEPT, "B1.M1", {}), (REJECT, "B1.M1", {}), (ON, "N1", {}), (OFF, "N1", {}),
    (DONE, "B1.W1", {"text": "done by hand"}), (UNPARK, "Q1", {}),
    (CORRECT, "C1", {"text": "monthly, not weekly"}), (ANSWERED_BY, "Q1", {"ruling": "C1"}),
]


def test_every_kind_is_tested_without_a_lead():
    assert {kind for kind, _item, _more in EVERY_LEADLESS_DRAFT} == set(pageacts.KINDS)


@pytest.mark.parametrize(("kind", "item", "more"),
                         [one for one in EVERY_LEADLESS_DRAFT if one[0] != WORDS])
def test_a_draft_of_a_round_with_no_lead_is_kept_and_writes_nothing(rounds, comms, kind,
                                                                     item, more):
    before = everything_logged(rounds)

    [receipt] = send([draft(kind, LEADLESS, item, **more)], comms=comms)["receipts"]

    assert receipt["state"] == KEPT
    assert receipt["reason"] == f"No lead for {LEADLESS}: pick an agent to send it to"
    assert everything_logged(rounds) == before
    assert comms.sent == []


@pytest.mark.parametrize(("kind", "item", "more"), LEADLESS_DRAFTS)
def test_the_same_draft_to_a_picked_agent_goes_as_any(rounds, comms, kind, item, more):
    one = draft(kind, LEADLESS, item, **more)

    [receipt] = send([one], comms=comms, to="kestrel")["receipts"]

    # Words on a question are marked answered by the page, and go to the one picked.
    assert receipt["state"] == (SENT if kind in (CORRECT, EXPLAIN) else RECORDED)
    assert len(by_act(LEADLESS, one.act)) == (kind != EXPLAIN)
    assert len(comms.to("kestrel")) == 1


def test_a_projects_question_goes_to_its_projects_lead(rounds, comms, write_config):
    from moxi import cli
    assert cli.main(["projects", "set", PROJECT, "--lead", "kestrel"]) == 0

    send([draft(PICK, PROJECT, "P1", chose="a"), draft(PICK, LEADLESS, chose="a")],
         comms=comms)

    [message] = comms.to("kestrel")
    assert "atlas P1" in message and f"{LEADLESS} Q1" in message


# -- with no comms ------------------------------------------------------------------------

def test_with_no_comms_the_page_records_its_kinds_with_or_without_a_lead(rounds):
    drafts = [draft(PICK, chose="a"), draft(PICK, LEADLESS, chose="b"),
              draft(PARK, LEADLESS, item="Q1"), draft(DONE, item="B1.W1")]

    answered = send(drafts, comms=None)

    assert [one["state"] for one in answered["receipts"]] == [RECORDED, RECORDED,
                                                              REFUSED, RECORDED]
    assert "already ruled" in answered["receipts"][2]["reason"]
    assert answered["messages"] == []
    assert all(len(by_act(one.holder, one.act)) == 1 for one in drafts[:2])


def test_with_no_comms_a_correction_is_kept_with_the_command_a_lead_runs(rounds):
    before = everything_logged(rounds)

    [receipt] = send([draft(CORRECT, item="C1", text="a TSV")], comms=None)["receipts"]

    assert receipt["state"] == KEPT
    # The page's tray shows this same command (`leadCommand` in tray.ts).
    assert receipt["fix"] == ("moxi rounds rule atlas/billing-export --text TEXT "
                              "[--said SAID unless PTR is comms:<digits>] --supersedes C1 "
                              "--record PTR")
    assert everything_logged(rounds) == before


# -- a message comms refuses --------------------------------------------------------------

def test_a_refused_message_leaves_records_not_told_and_words_as_drafts(rounds, comms):
    comms.refuse["atlas-lead"] = "the daemon is down"
    picked, words = draft(PICK, chose="a"), draft(CORRECT, item="C1", text="a TSV")

    first, second = send([picked, words], comms=comms)["receipts"]

    assert first["state"] == NOT_TOLD and "the daemon is down" in first["not_told"]
    assert len(by_act(ROUND, picked.act)) == 1
    assert second["state"] == REFUSED and "the daemon is down" in second["reason"]


def test_words_on_a_question_nobody_can_be_told_of_are_marked_all_the_same(rounds, comms):
    comms.refuse["atlas-lead"] = "the daemon is down"
    words = draft(WORDS, item="Q3", text="yes")

    [receipt] = send([words], comms=comms)["receipts"]

    assert receipt["state"] == RECORDED and receipt["to"] is None
    assert [one["type"] for one in by_act(ROUND, words.act)] == ["question.answered"]


def test_send_again_writes_nothing_and_sends_one_message_naming_each_by_id(rounds, comms):
    comms.refuse["atlas-lead"] = "the daemon is down"
    picked, parked = draft(PICK, chose="a"), draft(PARK, item="Q2")
    receipts = Receipts()
    send([picked, parked], comms=comms, receipts=receipts)
    del comms.refuse["atlas-lead"]
    before = everything_logged(rounds)

    again = [Draft(**{**one.__dict__, "tell": act()}) for one in (picked, parked)]
    answered = send(again, comms=comms, receipts=receipts)

    assert everything_logged(rounds) == before
    assert [one["state"] for one in answered["receipts"]] == [RECORDED, RECORDED]
    [message] = comms.to("atlas-lead")
    for one in answered["receipts"]:
        assert one["ruling"]["id"] in message and one["record"] in message


def test_send_again_of_a_draft_with_no_record_is_refused_as_not_on_record(rounds, comms):
    [receipt] = send([draft(PICK, chose="a", tell=act())], comms=comms)["receipts"]

    assert receipt["state"] == REFUSED and "not on record" in receipt["reason"]
    assert comms.sent == []


def test_send_again_refused_again_runs_again_on_its_next_try(rounds, comms):
    comms.refuse["atlas-lead"] = "the daemon is down"
    picked = draft(PICK, chose="a")
    receipts = Receipts()
    send([picked], comms=comms, receipts=receipts)
    again = Draft(**{**picked.__dict__, "tell": act()})
    assert send([again], comms=comms, receipts=receipts)["receipts"][0]["state"] == NOT_TOLD
    del comms.refuse["atlas-lead"]

    [receipt] = send([again], comms=comms, receipts=receipts)["receipts"]

    assert receipt["state"] == RECORDED and len(comms.sent) == 1


# -- a switch's on or off ----------------------------------------------------------------

def switched(round_dir) -> None:
    """The switch N1 of the kit's round, keyless and not answered."""
    log.append(log.round_log(round_dir), switches.RECORDED,
               {"id": "N1", "what": "a row in the export table", "how": "fill it in",
                "needs": "lead"}, by="atlas-lead")


@pytest.mark.parametrize("kind", [ON, OFF])
def test_on_and_off_are_recorded_as_the_switch_s_ruling_with_a_page_pointer(
        rounds, comms, kind):
    switched(rounds)
    one = draft(kind, item="N1")

    [receipt] = send([one], comms=comms)["receipts"]

    [event] = by_act(ROUND, one.act)
    assert (event["type"], event["rules"]) == ("ruling.recorded", f"N1={kind}")
    assert event["record"].startswith("page:rounds/") and event["actor"] == actors.default()
    assert receipt["state"] == RECORDED and receipt["ruling"]["id"] == event["id"]
    assert switches.find(folded(rounds), "N1").answer == kind
    [message] = comms.to("atlas-lead")
    assert f"- {ROUND} N1: {kind}, recorded as {event['id']}" in message


def test_an_on_posted_twice_runs_once_before_and_after_a_restart(rounds, comms):
    switched(rounds)
    receipts = Receipts()
    one = draft(ON, item="N1")
    first = send([one], comms=comms, receipts=receipts)["receipts"][0]
    before = everything_logged(rounds)

    [again] = send([one], comms=comms, receipts=receipts)["receipts"]
    receipts.clear()
    [restarted] = send([one], comms=comms, receipts=receipts)["receipts"]

    assert everything_logged(rounds) == before
    assert again == {**first, "repeat": True}
    assert restarted["state"] == RECORDED and restarted["again"]
    assert len(by_act(ROUND, one.act)) == 1


@pytest.mark.parametrize(("kind", "item", "says", "fix"), [
    (ON, "B1.M1", "on answers a switch (N<n>), and B1.M1 is none", "accept or reject"),
    (OFF, "Q1", "off answers a switch (N<n>), and Q1 is none", "pick an option"),
    (ACCEPT, "N1", "accept answers a decision, and N1 is a switch", "answer N1 on or off"),
    (REJECT, "N1", "reject answers a decision, and N1 is a switch", "answer N1 on or off"),
])
def test_on_or_off_on_no_switch_and_accept_or_reject_on_one_are_refused(
        rounds, comms, kind, item, says, fix):
    switched(rounds)
    before = everything_logged(rounds)

    [receipt] = send([draft(kind, item=item)], comms=comms)["receipts"]

    assert receipt["state"] == REFUSED and receipt["reason"] == says
    assert fix in receipt["fix"]
    assert everything_logged(rounds) == before


def test_a_second_answer_of_a_switch_is_refused_as_the_ruling_refuses_it(rounds, comms):
    switched(rounds)
    send([draft(ON, item="N1")], comms=comms)

    [receipt] = send([draft(OFF, item="N1")], comms=comms)["receipts"]

    assert receipt["state"] == REFUSED
    assert receipt["reason"].startswith("N1 is already answered, on, by ")
    assert "--supersedes" in receipt["fix"]


# -- an act posted twice runs once --------------------------------------------------------

def every_kind() -> list[Draft]:
    return [draft(PICK, chose="a"), draft(ACCEPT, item="B1.M1"),
            draft(DONE, item="B1.W1"), draft(PARK, item="Q2"),
            draft(WORDS, item="Q3", text="yes"), draft(CORRECT, item="C1", text="a TSV"),
            draft(EXPLAIN, item="Q3"), draft(PICK, OTHER, chose="a")]


def test_a_post_repeated_with_the_same_act_ids_is_answered_from_the_store(rounds, comms):
    receipts = Receipts()
    drafts = every_kind()
    first = send(drafts, comms=comms, receipts=receipts)
    before, sent = everything_logged(rounds), len(comms.sent)

    second = send(drafts, comms=comms, receipts=receipts)

    # Words on a question go in a message of their own, after the batch's.
    assert everything_logged(rounds) == before and len(comms.sent) == sent == 3
    assert second["messages"] == []
    assert [{**one, "repeat": True} for one in first["receipts"]] == second["receipts"]


def test_a_repeat_of_a_refused_draft_runs_again(rounds, comms):
    receipts = Receipts()
    comms.refuse["atlas-lead"] = "the daemon is down"
    explain = draft(EXPLAIN, item="Q3")
    assert send([explain], comms=comms, receipts=receipts)["receipts"][0]["state"] == REFUSED
    del comms.refuse["atlas-lead"]

    [receipt] = send([explain], comms=comms, receipts=receipts)["receipts"]

    assert receipt["state"] == SENT and len(comms.sent) == 1


def test_a_repeat_that_comes_while_the_first_runs_waits_for_it(rounds, comms):
    started, release = threading.Event(), threading.Event()

    class Slow(Comms):
        def send_as(self, module_name, name, to, text):
            started.set()
            release.wait(5)
            return super().send_as(module_name, name, to, text)

    slow = Slow()
    receipts = Receipts()
    one = draft(PICK, chose="a")
    answers = []
    first = threading.Thread(target=lambda: answers.append(
        send([one], comms=slow, receipts=receipts)))
    first.start()
    assert started.wait(5)
    second = threading.Thread(target=lambda: answers.append(
        send([one], comms=slow, receipts=receipts)))
    second.start()
    release.set()
    first.join(10)
    second.join(10)

    assert len(slow.sent) == 1 and len(by_act(ROUND, one.act)) == 1
    assert sorted(bool(one["receipts"][0].get("repeat")) for one in answers) == [False, True]


# -- after a restart ----------------------------------------------------------------------

@pytest.mark.parametrize(("kind", "item", "more"), [
    (PICK, "Q1", {"chose": "a"}), (DONE, "B1.W1", {}),
    (PARK, "Q2", {}), (ACCEPT, "B1.M1", {})])
def test_after_a_restart_a_recorded_act_reads_recorded_with_no_second_event(
        rounds, comms, kind, item, more):
    receipts = Receipts()
    one = draft(kind, item=item, **more)
    first = send([one], comms=comms, receipts=receipts)["receipts"][0]
    receipts.clear()
    before = everything_logged(rounds)

    [receipt] = send([one], comms=comms, receipts=receipts)["receipts"]

    assert everything_logged(rounds) == before
    assert receipt["state"] == RECORDED and receipt["again"]
    assert receipt["record"] == first["record"]
    assert len(comms.to("atlas-lead")) == 2


def test_after_a_restart_a_park_whose_question_was_reopened_is_not_parked_again(rounds,
                                                                                comms):
    receipts = Receipts()
    one = draft(PARK, item="Q2")
    send([one], comms=comms, receipts=receipts)
    marking.reopen(ROUND, "Q2", by="atlas-lead")
    receipts.clear()
    before = everything_logged(rounds)

    [receipt] = send([one], comms=comms, receipts=receipts)["receipts"]

    assert everything_logged(rounds) == before and receipt["state"] == RECORDED
    assert questions.find(folded(rounds), "Q2").state == questions.OPEN


def test_after_a_restart_a_pick_whose_ruling_was_taken_back_is_not_ruled_again(rounds,
                                                                               comms):
    receipts = Receipts()
    one = draft(PICK, chose="a")
    [first] = send([one], comms=comms, receipts=receipts)["receipts"]
    ruling.rule(ROUND, item=f"revoke:{first['ruling']['id']}", record=SAID, by="atlas-lead")
    receipts.clear()
    before = everything_logged(rounds)

    [receipt] = send([one], comms=comms, receipts=receipts)["receipts"]

    assert everything_logged(rounds) == before
    assert receipt["state"] == RECORDED and receipt["ruling"]["id"] == first["ruling"]["id"]


def test_after_a_restart_a_message_only_act_is_sent_again(rounds, comms):
    receipts = Receipts()
    one = draft(CORRECT, item="C1", text="a TSV")
    send([one], comms=comms, receipts=receipts)
    receipts.clear()

    [receipt] = send([one], comms=comms, receipts=receipts)["receipts"]

    assert receipt["state"] == SENT and len(comms.to("atlas-lead")) == 2


# -- unpark -------------------------------------------------------------------------------

def open_questions(project=PROJECT) -> list[tuple[str, str]]:
    found = dict(listing.waiting(project, read_git=False).found)
    return [(one.name, one.question.id) if hasattr(one, "question") else one
            for one in found.get("open", ())]


def test_unpark_takes_back_the_page_parking_and_the_question_waits_again(rounds, comms):
    receipts = Receipts()
    parked = draft(PARK, item="Q2")
    [park] = send([parked], comms=comms, receipts=receipts)["receipts"]
    assert questions.find(folded(rounds), "Q2").state == questions.PARKED
    waiting_before = str(open_questions())
    unpark = draft(UNPARK, item="Q2")

    [receipt] = send([unpark], comms=comms, receipts=receipts)["receipts"]

    [event] = by_act(ROUND, unpark.act)
    assert event["rules"] == f"revoke:{park['ruling']['id']}"
    assert pointers.page_act(event["record"]) == unpark.act
    assert receipt["state"] == RECORDED
    assert questions.find(folded(rounds), "Q2").state == questions.OPEN
    assert "Q2" in str(open_questions()) and waiting_before != str(open_questions())
    assert "unparked, open again" in comms.to("atlas-lead")[-1]


def test_unpark_finds_the_parking_that_stands_whoever_recorded_it(rounds, comms):
    ruling.rule(ROUND, item="park:Q3", record=SAID, by="atlas-lead")
    parking = folded(rounds).rulings[-1].id
    question = questions.find(folded(rounds), "Q3")
    assert corrections.put_by(question) == parking

    send([draft(UNPARK, item="Q3")], comms=comms)

    assert events_of(ROUND)[-1]["rules"] == f"revoke:{parking}"


def test_unpark_on_a_projects_question_takes_back_its_s_ruling(rounds, comms):
    send([draft(PARK, PROJECT, "P1")], comms=comms, to="kestrel")
    unpark = draft(UNPARK, PROJECT, "P1")

    send([unpark], comms=comms, to="kestrel")

    [event] = by_act(PROJECT, unpark.act)
    assert event["rules"].startswith("revoke:S")


def test_unpark_of_a_question_not_parked_is_refused(rounds, comms):
    [receipt] = send([draft(UNPARK, item="Q2")], comms=comms)["receipts"]

    assert receipt["state"] == REFUSED and "not parked by a ruling" in receipt["reason"]


def test_after_a_restart_an_unpark_is_not_recorded_twice(rounds, comms):
    receipts = Receipts()
    send([draft(PARK, item="Q2")], comms=comms, receipts=receipts)
    unpark = draft(UNPARK, item="Q2")
    send([unpark], comms=comms, receipts=receipts)
    receipts.clear()
    before = everything_logged(rounds)

    [receipt] = send([unpark], comms=comms, receipts=receipts)["receipts"]

    assert everything_logged(rounds) == before and receipt["state"] == RECORDED


# -- the post's body ----------------------------------------------------------------------

def test_a_posts_body_takes_on_and_off():
    one, two = act(), act()

    made = pageacts.drafts_of({"act": [one, two], "holder": [ROUND, ROUND],
                               "item": ["N1", "N2"], "kind": [ON, OFF]})

    assert made == [Draft(one, ROUND, "N1", ON), Draft(two, ROUND, "N2", OFF)]


def test_a_posts_body_is_read_as_parallel_lists():
    one, two = act(), act()

    made = pageacts.drafts_of({"act": [one, two], "holder": [ROUND, PROJECT],
                               "item": ["Q1", "P1"], "kind": [PICK, WORDS],
                               "chose": ["a", ""], "text": ["", "the reader's"]})

    assert made == [Draft(one, ROUND, "Q1", PICK, chose="a"),
                    Draft(two, PROJECT, "P1", WORDS, text="the reader's")]


@pytest.mark.parametrize(("body", "wrong"), [
    ({"act": ["short!"], "holder": [ROUND], "item": ["Q1"], "kind": [PICK]}, "act"),
    ({"act": [act()], "holder": [ROUND], "item": ["Q1"], "kind": ["shout"]}, "kind"),
    ({"act": [act()], "holder": [ROUND, ROUND], "item": ["Q1"], "kind": [PICK]}, "holder"),
])
def test_a_body_that_cant_be_read_names_the_key(body, wrong):
    with pytest.raises(ValueError, match=wrong):
        pageacts.drafts_of(body)


def test_the_answers_route_sends_through_the_servers_store(rounds, comms, monkeypatch):
    from moxi_rounds import pagehandlers

    monkeypatch.setattr(pagehandlers, "RECEIPTS", Receipts())
    monkeypatch.setattr(pagehandlers, "comms_api", lambda: comms)
    one = act()
    body = {"act": [one], "holder": [ROUND], "item": ["Q1"], "kind": [PICK],
            "chose": ["a"], "to": EACH}

    first = asyncio.run(pagehandlers.answers(SimpleNamespace(body=body)))
    second = asyncio.run(pagehandlers.answers(SimpleNamespace(body=body)))

    assert first["receipts"][0]["state"] == RECORDED
    assert second["receipts"][0]["repeat"] and len(comms.sent) == 1
    assert len(by_act(ROUND, one)) == 1
