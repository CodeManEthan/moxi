"""Switches: what must be done after landing before the work runs as built.

A switch is a config key set away from its default, a unit installed, a table row
filled in, a command run on a machine. Each is one record of the round, `N<n>`, with
the key it sets as `moxi config <module> show --json` names it (`rounds:notices.timer`)
or, with no key, a line saying what it is (`what`); the step that turns it on (`how`);
who owes it (`needs`: `lead` when an agent can do it, `operator` when only the operator
can); and the stage it lands with, or none.

**Where a record comes from.** `record(...)` appends one `switch.recorded` event, at
any time while the round is open. It refuses a second switch with a key an open switch
already names, and names that one. `restate(...)` appends one `switch.changed`
event: a stage attached later, or `how` or `needs` said again. A build report's
`[[switch]]` rows are read from its verdict's event, as waiting items are: a row whose
id is a switch's restates it and attaches its stage when it had none; a row with a new
id whose key an open switch names, as the log stands at the report's line, restates
that switch, by the same test `record` refuses a second one with; any other new id is a
new switch of the report's stage. A row with `needs = "none"` restates a switch as not a
switch, with `what` saying why.

**A `how` a report changed.** A row's `how` is the switch's `how` from then on. A row
whose `how` differs from the one on record by more than white space is a change of it
(`HowChange`): `hows_changed` gives those a verdict's event made, each with the text it
replaced, and the switch keeps the earlier text in sight (`Switch.replaced`) until a
`switch.changed` event states `how` again. That earlier text is the `how` the verb gave
last (`record` or `restate`), or, for a switch no verb gave a `how`, the first one on
record; the report named is the last one that changed it.

**The lead's pick.** A switch may carry the lead's recommendation, `on` or `off`
(`pick`): `record` and `restate` take it, and a report's row may give it. A pick is
no answer: it turns nothing on, closes nothing, and changes neither who owes the step
nor an answer that stands; `obligation` reads no pick. The typed command
(`require_pick`) refuses a new switch an agent can turn on (`needs = "lead"`) with no
pick while no answer stands for it; an install step, a switch found not to be one and a
step only the operator does need none. A switch recorded with no pick, or a report row
written before picks, reads as a switch whose pick is still to come (`pick_pending`).

**The operator's answer.** A ruling `N<n>=on` or `N<n>=off` answers a switch, at any
time. `on` pre-approves it; `off` keeps it off. When a mark reads the key answered `off`
where the ruling said `on`, it records `off` as the later answer in a `switch.answered`
event. The core still reads answers from older interactive installs. The newest answer
that stands is the switch's.

**States.** A switch is `not a switch` (a row found it is none), `left` (its stage left
the plan), `done` (a mark found it on, and no `off` stands), `off` (the operator's `off`
stands and it is not on), or `open`. An open switch's step turns it on, or, when an
`off` came after it was turned on, turns it off again under the same id. An `off` for a
key that is an install choice stays open until the core reads it answered `off`. A mark
names `moxi config answer MODULE KEY off` when the core still needs an answer. A verb
reads from the core whether a declared key is an install choice (`install`). Until then
an `off` for a keyed switch stays open for the mark to read the core. An `off` closes
the step at once for a keyless switch or a key the core found is no install choice.
If a mark found the switch on, the step stays open to turn it off again.

**Due.** A switch with a stage is due once that stage is finished. One with no stage is
due once the round has at least one finished stage and no stage of its plan unfinished.
A due switch that is open is a switch-on step. The round's close waits for every open
switch, due or not.

**An install step.** Rounds records one at finish when a landing changes a path a
source of the finishing environment names: a keyless switch, `kind` `install`, `needs`
`director`, with the same id, states, due rule and close hold. `record`, a report row
and `moxi rounds switch` do not record that kind. `moxi rounds installed` marks one
done when this environment's finished record carries its landing, and so does
`mark ... --done`. `--record` marks one not read, for a landing installed elsewhere.

**An ended round.** A closed or dropped round still takes an answer and a mark for
a switch of its landed work (`takes_settling`, `of_landed_work`): an install step, an
open switch whose stage has a landing on record, or an open switch with no stage that
is due once the round has one. Neither reopens the round or admits another switch. A
switch whose stage never landed, or that left the plan, takes neither there.

**Marks.** `mark(...)` closes a step with one `switch.marked` event. A keyed switch is
read on the machine the mark runs on (`read_key`): a key that reads other than its
shipped default is on, and the event records the value and the host. When the read
can't show it, the mark takes a pointer to where it was turned on, and the event says
it was not read. A keyless switch is marked with a pointer, as a waiting item is. An
install step is read from this environment's source record (`install_steps.carry`):
the mark is refused while that record does not carry the landing, and the refusal
names the record's commit.

**Lines.** A switch due when `record` writes it, or given a stage that has landed by
`restate`, sends a Still off line to the `landed_to` names; a mark that closes the last
open step of a landed stage, or of the switches with no stage once they are due, sends
an On line (`landed` makes and sends both). `owed_by` says who owes an open step as
those lines and the lists of what waits on the operator name it.

**The core.** `Core` holds the two reads of the core: `read`, a key's value, default
and install mark from `moxi config <module> show --json`, and `timers`, the timers
`moxi.units.switched_timers` says the key switches. A key that switches a timer is the
operator's to turn on, whatever `needs` says, and `needs = "lead"` is refused for it.
The fold reads neither: what is open, due and closed comes from the log alone.
"""

from __future__ import annotations

import contextlib
import contextvars
import functools
import json
import re
import sys
import threading
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, replace
from typing import Any

from . import at_once, kept_rows
from . import corrections, ending, folders, places, pointers, questions, telling, walks, write
from . import settings as own
from . import stages as planned
from . import state as states
from .errors import BadArgument, NoLog, NoRound, UnfencedTest, Unmet

#: The events of a switch: recorded, said again, marked, and answered at the install.
RECORDED = "switch.recorded"
CHANGED = "switch.changed"
MARKED = "switch.marked"
ANSWERED = "switch.answered"

#: A switch's id, and the item of a ruling that answers one.
ID = re.compile(r"N([1-9][0-9]*)")
ITEM = re.compile(r"(N[1-9][0-9]*)=([a-z]+)")
#: A switch's key: the module, `:`, and the key as `show --json` names it.
KEY = re.compile(r"([a-z][a-z0-9_-]*):([A-Za-z0-9_][A-Za-z0-9_.-]*)")
#: A stage's id.
STAGE = questions.STAGE

#: Who owes a switch, and the value of a row that finds one is not a switch.
#: `director` is an install step rounds records at finish. It is not a choice
#: `record`, a report row or `moxi rounds switch` accepts.
LEAD = "lead"
OPERATOR = "operator"
NONE = "none"
NEEDS = (LEAD, OPERATOR)
INSTALL = "install"
DIRECTOR = "director"

#: The two answers, and the way a step turns.
ON = "on"
OFF = "off"
ANSWERS = (ON, OFF)

#: A switch's states.
OPEN = "open"
DONE = "done"
RULED_OFF = "off"
NOT_SWITCH = "not a switch"
LEFT = "left"

#: Who owes a turn-on step that waits on the operator's answer (`owed_by`).
ANSWER_OWED = "answer"
MARK_OWED = "mark"
STEP_OWED = "step"

#: What a ruling of a switch applies to: no stage.
BLOCKS = "none"

#: How long the read of a module's settings may take, in seconds.
READ_S = 60.0


@dataclass(frozen=True)
class Switch:
    """One switch of a round as the log leaves it: its `id`, `key` (`MODULE:KEY`, None
    for a keyless one), `what` it is in words, `how` it is turned on, who it `needs`,
    its `stage` (None for none), who recorded it (`by`), when (`at`), the line that
    recorded it (`raised`) and the report whose row did (`report`). `install` says a
    verb read its key as an install question (True), read it declared and none
    (False), or found it declared in no read yet (None). `answer` is the operator's
    answer that stands (`on` or `off`), with the ruling's id or `install` (`answered_by`) and its
    line (`answered_n`). `turned` is which way the newest mark found it, with that
    mark's fields (`mark`). `left` says its stage left the plan. `kind` is `install`
    for an install step rounds records at finish, with the `landing`, the build's
    `repo`, and the finishing environment's `prefix` and `host`. None on every other
    switch. `replaced` is the change of its `how` a report made that stands, with the
    earlier text (`HowChange.before`), None when no report changed it or `how` was
    stated again since. `pick` is the lead's recommendation, `on` or `off`, None while
    none is on record."""

    id: str
    key: str | None
    what: str | None
    how: str | None
    needs: str
    stage: str | None
    by: str | None
    at: str | None
    raised: int
    report: str | None = None
    install: bool | None = None
    answer: str | None = None
    answered_by: str | None = None
    answered_n: int | None = None
    turned: str | None = None
    mark: Mapping | None = None
    left: bool = False
    kind: str | None = None
    landing: str | None = None
    repo: str | None = None
    prefix: str | None = None
    host: str | None = None
    replaced: HowChange | None = None
    pick: str | None = None

    @property
    def module(self) -> str | None:
        return None if self.key is None else self.key.partition(":")[0]

    @property
    def name(self) -> str | None:
        """The key's name in its module, None for a keyless switch."""
        return None if self.key is None else self.key.partition(":")[2]

    @property
    def state(self) -> str:
        if self.needs == NONE:
            return NOT_SWITCH
        if self.left and self.kind != INSTALL:
            # An install step stays owed for work that landed: its stage leaving the
            # plan takes back none of it.
            return LEFT
        if self.answer == OFF:
            # An `off` answered at the install is the core's record already; one
            # ruled for a key that is, or may be, an install question is written
            # there before it closes.
            if self.turned == ON or (self.turned is None and self.key is not None
                                     and self.install is not False
                                     and self.answered_by != "install"):
                return OPEN
            return RULED_OFF
        return DONE if self.turned == ON else OPEN

    @property
    def is_open(self) -> bool:
        return self.state == OPEN

    @property
    def step(self) -> str | None:
        """Which way its open step turns it, `on` or `off`; None once closed."""
        if not self.is_open:
            return None
        return OFF if self.answer == OFF else ON

    @property
    def pick_pending(self) -> bool:
        """Whether the switch waits on the operator's answer with no pick of the lead's
        on record: open, no answer standing, and neither an install step nor a step
        only the operator does."""
        return (self.is_open and self.answer is None and self.pick is None
                and self.kind != INSTALL and self.needs == LEAD)

    def line(self) -> str:
        """The switch in a few words: its key, or what it is."""
        return self.key if self.key is not None else str(self.what)

    def data(self) -> dict:
        shown = {"id": self.id, "key": self.key, "what": self.what, "how": self.how,
                 "needs": self.needs, "stage": self.stage, "by": self.by, "at": self.at,
                 "report": self.report, "install": self.install, "answer": self.answer,
                 "answered_by": self.answered_by, "turned": self.turned,
                 "state": self.state, "step": self.step, "pick": self.pick,
                 "mark": None if self.mark is None else dict(self.mark)}
        if self.kind is not None:
            shown.update(kind=self.kind, landing=self.landing, repo=self.repo,
                         prefix=self.prefix, host=self.host)
        return shown


@dataclass(frozen=True)
class HowChange:
    """A report's row that changed a switch's `how`: the switch's `id`, the text it
    held `before`, the text the row gave (`now`), the `report` and the line of its
    verdict's event (`n`)."""

    id: str
    before: str
    now: str
    report: str | None
    n: int

    def data(self) -> dict:
        return {"before": self.before, "now": self.now, "report": self.report,
                "n": self.n}


def from_body(switch_id: str, body: Mapping) -> Switch:
    """The switch an index `body` describes, with every field that determines its
    open state carried through. Older bodies that lack those fields keep their log
    defaults."""
    key = body.get("key")
    what = body.get("what")
    how = body.get("how")
    answer = body.get("answer")
    turned = body.get("turned")
    install = body.get("install")
    kind = body.get("kind")
    is_install = kind == INSTALL
    needs = body.get("needs")
    pick = body.get("pick")
    return Switch(
        id=switch_id,
        key=key if isinstance(key, str) else None,
        what=what if isinstance(what, str) else None,
        how=how if isinstance(how, str) else None,
        needs=(DIRECTOR if is_install and needs == DIRECTOR
               else needs if needs in NEEDS else LEAD),
        stage=body.get("stage") if isinstance(body.get("stage"), str) else None,
        by=body.get("by") if isinstance(body.get("by"), str) else None,
        at=body.get("at") if isinstance(body.get("at"), str) else None,
        raised=0,
        install=install if isinstance(install, bool) else None,
        answer=answer if answer in ANSWERS else None,
        answered_by=(body.get("answered_by")
                     if isinstance(body.get("answered_by"), str) else None),
        turned=turned if turned in ANSWERS else None,
        kind=INSTALL if is_install else None,
        landing=body.get("landing") if is_install and isinstance(
            body.get("landing"), str) else None,
        repo=body.get("repo") if is_install and isinstance(body.get("repo"), str) else None,
        prefix=body.get("prefix") if is_install and isinstance(
            body.get("prefix"), str) else None,
        host=body.get("host") if is_install and isinstance(body.get("host"), str) else None,
        pick=pick if pick in ANSWERS else None,
    )


# -- the fold ----------------------------------------------------------------------------

def _rows(event: Mapping) -> list[dict]:
    listed = event.get("switches")
    return [one for one in listed if isinstance(one, dict)
            and isinstance(one.get("id"), str)] if isinstance(listed, list) else []


def _said(value) -> str | None:
    return value if isinstance(value, str) and value.strip() else None


def _pick(value) -> str | None:
    """The pick an event or a row carries, `on` or `off`; None for none or another
    value."""
    return value if value in ANSWERS else None


def _install_of(event: Mapping) -> dict:
    """The install-step fields of a `switch.recorded` event, or nothing when it is
    another kind of switch. A value other than `install` is ignored."""
    if event.get("kind") != INSTALL:
        return {}
    return {"kind": INSTALL, "landing": _said(event.get("landing")),
            "repo": _said(event.get("repo")), "prefix": _said(event.get("prefix")),
            "host": _said(event.get("host"))}


def _install(*, was: bool | None, read) -> bool | None:
    """What is known of a key as an install question once a read said `read`: a read
    that found it one is kept, and one that found it declared and none is kept over no
    read."""
    if was is True or read is True:
        return True
    return False if was is False or read is False else None


def _install_read(reading: Reading | None) -> dict:
    """The `install` field an event carries for `reading`: True for an install
    question, False for a key declared and none, nothing for a read that found no
    key."""
    if reading is None or not reading.declared:
        return {}
    return {"install": reading.is_question}


def _open_for_key(switches, key: str | None) -> Switch | None:
    """The open switch among `switches` that names `key`, or None: the one switch a key
    may have open, which both `record` and a report's row go by."""
    return next((one for one in switches
                 if key is not None and one.key == key and one.is_open), None)


def _restated(was: Switch, row: Mapping, stage: str | None) -> Switch:
    """`was` as a report's row says it again: its `how`, `what` and `needs` where the
    row gives them, and the report's stage where it had none."""
    return replace(was, how=_said(row.get("how")) or was.how,
                   what=_said(row.get("what")) or was.what,
                   needs=row.get("needs") if row.get("needs") in (*NEEDS, NONE)
                   else was.needs,
                   stage=was.stage or stage, pick=_pick(row.get("pick")) or was.pick)


def _same_words(one: str | None, other: str | None) -> bool:
    """Whether two texts say the same once white space is set aside."""
    return (one or "").split() == (other or "").split()


def of_round(state: states.State) -> tuple[Switch, ...]:
    """Every switch of the round `state` is of, in the order recorded, as the verbs,
    the reports' rows, the answers and the marks leave each."""
    return _fold(state)[0]


def hows_changed(state: states.State, n: int) -> tuple[HowChange, ...]:
    """The changes of a switch's `how` the verdict's event at line `n` made, in the
    order of its rows: each with the text the switch held just before that row."""
    return tuple(one for one in _fold(state)[1] if one.n == n)


def _fold(state: states.State) -> tuple[tuple[Switch, ...], tuple[HowChange, ...]]:
    """The switches of the round, as `of_round` gives them, and every change of a
    switch's `how` a report's row made, in the order of the log: worked out in one pass
    and kept beside the state while it holds that history (`walks.kept`)."""
    return walks.kept(state, "switches", _folded)


def _folded(state: states.State) -> tuple[tuple[Switch, ...], tuple[HowChange, ...]]:
    """What `_fold` gives, read from the history."""
    found: dict[str, Switch] = {}
    #: Of each switch, the `how` a verb gave last, or the first one on record.
    said: dict[str, str] = {}
    changes: list[HowChange] = []
    answers: list[tuple[int, str, str, str]] = []
    lines = {event.get("id"): event.get("n", 0) for event in state.history
             if event.get("type") == "ruling.recorded"}
    ruled = sorted(
        (lines.get(ruling.id, 0), matched.group(1), matched.group(2), str(ruling.id))
        for ruling in corrections.live(state.rulings)
        for matched in (ITEM.fullmatch(ruling.rules or ""),)
        if matched is not None and matched.group(2) in ANSWERS)
    out = questions.left_stages(state)
    applied = 0

    def answered(at: int, switch_id: str, chose: str, by: str) -> None:
        if switch_id in found:
            found[switch_id] = replace(found[switch_id], answer=chose, answered_by=by,
                                       answered_n=at)

    def shown(one: Switch) -> Switch:
        return replace(one, left=one.stage is not None and one.stage in out)

    def restated(was: Switch, row: Mapping, stage: str | None, event: Mapping) -> None:
        now = _restated(was, row, stage)
        given = _said(row.get("how"))
        if given is not None and was.how is not None and not _same_words(given,
                                                                           was.how):
            changes.append(HowChange(id=was.id, before=was.how, now=given,
                                     report=event.get("report"), n=event.get("n", 0)))
        if now.how is not None:
            said.setdefault(was.id, now.how)
        before = said.get(was.id)
        if given is not None and before is not None and not _same_words(now.how,
                                                                           before):
            now = replace(now, replaced=HowChange(
                id=was.id, before=before, now=now.how, report=event.get("report"),
                n=event.get("n", 0)))
        elif given is not None:
            now = replace(now, replaced=None)
        found[was.id] = now

    for event in states.with_rereads(state):
        kind = event.get("type")
        # The rulings given before this line answer their switches first, so a row
        # reads the switches as the log stands at its line.
        while applied < len(ruled) and ruled[applied][0] < event.get("n", 0):
            answered(*ruled[applied])
            applied += 1
        if kind == RECORDED and isinstance(event.get("id"), str):
            if event["id"] not in found and _said(event.get("how")) is not None:
                said[event["id"]] = event["how"]
            found.setdefault(event["id"], Switch(
                id=event["id"], key=_said(event.get("key")),
                what=_said(event.get("what")), how=_said(event.get("how")),
                needs=str(event.get("needs") or LEAD), stage=_said(event.get("stage")),
                by=event.get("actor"), at=event.get("at"), raised=event.get("n", 0),
                install=_install(was=None, read=event.get("install")),
                pick=_pick(event.get("pick")), **_install_of(event)))
        elif kind == CHANGED and event.get("id") in found:
            was = found[event["id"]]
            stated = _said(event.get("how"))
            if stated is not None:
                said[event["id"]] = stated
            found[event["id"]] = replace(
                was, stage=_said(event.get("stage")) or was.stage,
                how=stated or was.how,
                needs=event.get("needs") if event.get("needs") in NEEDS else was.needs,
                install=_install(was=was.install, read=event.get("install")),
                replaced=None if stated is not None else was.replaced,
                pick=_pick(event.get("pick")) or was.pick)
        elif kind == MARKED and event.get("id") in found:
            was = found[event["id"]]
            if event.get("turn") in ANSWERS:
                found[event["id"]] = replace(
                    was, turned=event["turn"], mark={**event},
                    install=_install(was=was.install, read=event.get("install")))
        elif kind == ANSWERED and event.get("id") in found:
            if event.get("chose") in ANSWERS:
                answers.append((event.get("n", 0), event["id"], event["chose"],
                                "install"))
                found[event["id"]] = replace(found[event["id"]], install=True)
                answered(event.get("n", 0), event["id"], event["chose"], "install")
        elif kind == "verdict.recorded":
            stage = _said(event.get("stage"))
            for row in _rows(event):
                key = _said(row.get("key"))
                if row["id"] in found:
                    restated(found[row["id"]], row, stage, event)
                    continue
                same = _open_for_key(map(shown, found.values()), key)
                if same is not None:
                    restated(same, row, stage, event)
                    continue
                if _said(row.get("how")) is not None:
                    said[row["id"]] = row["how"]
                found[row["id"]] = Switch(
                    id=row["id"], key=key, what=_said(row.get("what")),
                    how=_said(row.get("how")),
                    needs=row.get("needs") if row.get("needs") in (*NEEDS, NONE)
                    else LEAD, stage=stage, by=event.get("by"), at=event.get("at"),
                    raised=event.get("n", 0), report=event.get("report"),
                    pick=_pick(row.get("pick")))
    # The newest answer that stands is each switch's, one given before its switch
    # was on record included.
    for at, switch_id, chose, answered_by in sorted([*answers, *ruled]):
        answered(at, switch_id, chose, answered_by)
    return tuple(shown(one) for one in found.values()), tuple(changes)


def find(state: states.State, switch_id: str) -> Switch | None:
    """The switch of the round with that id, or None."""
    return next((one for one in of_round(state) if one.id == switch_id), None)


def open_of(state: states.State) -> tuple[Switch, ...]:
    """The open switches of the round, due or not, in the order recorded: what the
    round's close waits for."""
    return tuple(one for one in of_round(state) if one.is_open)


def is_due(state: states.State, one: Switch) -> bool:
    """Whether `one` is due: its stage is finished, or, with no stage, the round has a
    finished stage and none of its plan unfinished."""
    finished = questions.finished_stages(state)
    if one.stage is not None:
        return one.stage in finished
    plan = [stage.id for stage in planned.in_plan(state)]
    return bool(plan) and all(stage in finished for stage in plan)


def steps_of(state: states.State, stage: str | None = None) -> tuple[Switch, ...]:
    """The switch-on steps of the round, the open switches that are due, in the order
    recorded; of one stage when `stage` names it."""
    return tuple(one for one in open_of(state) if is_due(state, one)
                 and (stage is None or one.stage == stage))


def of_stage(state: states.State, stage: str) -> tuple[Switch, ...]:
    """The switches that land with `stage`, in the order recorded."""
    return tuple(one for one in of_round(state) if one.stage == stage)


def next_id(state: states.State) -> str:
    """The id the next switch recorded takes: one past every id a switch or a
    report's row used."""
    used = [int(matched.group(1)) for matched in
            (ID.fullmatch(str(one.id)) for one in of_round(state)) if matched]
    for event in states.with_rereads(state):
        if event.get("type") == "verdict.recorded":
            used += [int(matched.group(1)) for matched in
                     (ID.fullmatch(row["id"]) for row in _rows(event)) if matched]
    return f"N{max(used, default=0) + 1}"


def item(rules: str | None) -> str | None:
    """The switch a ruling whose item is `rules` answers, or None for another ruling."""
    matched = ITEM.fullmatch(rules or "")
    return None if matched is None else matched.group(1)


# -- the core ----------------------------------------------------------------------------

@dataclass(frozen=True)
class Reading:
    """What the core reads of a key on this machine: whether the installed module
    declares it, its `value`, shipped `default` and `source`, its `install` mark
    (`{question, answered, suggested}`, None when it is no install question), and
    `problem`, why it could not be read."""

    declared: bool
    value: object = None
    default: object = None
    source: str | None = None
    install: Mapping | None = None
    problem: str | None = None

    @property
    def reads_on(self) -> bool:
        """It reads a value other than its shipped default."""
        return self.declared and self.value != self.default

    @property
    def reads_off(self) -> bool:
        return self.declared and self.value == self.default

    @property
    def is_question(self) -> bool:
        return self.declared and self.install is not None

    @property
    def answered(self) -> bool:
        return self.is_question and bool(self.install.get("answered"))


def parse_show(text: str, name: str) -> Reading:
    """The reading of the key `name` from `moxi config <module> show --json`'s output:
    a key of the list, or the entry `TABLE.ENTRY` of a switch table."""
    try:
        listed = json.loads(text)
    except ValueError:
        return Reading(declared=False, problem="show --json printed no JSON")
    if isinstance(listed, dict):
        return Reading(declared=False, problem=str(listed.get("error")))
    if not isinstance(listed, list):
        return Reading(declared=False, problem="show --json printed no list")
    keys = {one.get("name"): one for one in listed if isinstance(one, dict)}
    one = keys.get(name)
    if one is not None:
        return Reading(declared=True, value=one.get("value"),
                       default=one.get("default"), source=one.get("source"),
                       install=one.get("install"))
    table, _dot, entry = name.rpartition(".")
    for row in (keys.get(table) or {}).get("entries") or ():
        if isinstance(row, dict) and row.get("name") == entry:
            return Reading(declared=True, value=bool(row.get("value")), default=False,
                           source=row.get("source"), install=row.get("install"))
    return Reading(declared=False, problem=f"the installed module declares no {name}")


#: One listing's show text, by module, in the context that opened it and the threads
#: it hands its context to (`at_once.each`); None outside one. `_shows_lock` guards
#: the writes of those threads.
_SHOWS: contextvars.ContextVar[dict[str, str] | None] = contextvars.ContextVar(
    "moxi_rounds_module_shows", default=None)
_shows_lock = threading.Lock()


@contextlib.contextmanager
def one_show_per_module():
    """While this is open, `module_show` runs `moxi config <module> show --json` once
    per module and reuses that text for every later key of the module. A listing
    inside another keeps the outer one's text."""
    token = _SHOWS.set({})
    try:
        yield
    finally:
        _SHOWS.reset(token)


def read_shows(modules: Iterable[str]) -> None:
    """Inside `one_show_per_module`, run the show of each module of `modules` not read
    yet, at most `at_once.AT_MOST` at a time, each in a thread of its own, so each later
    key of those modules reads its text from there. Outside one, nothing runs. A refusal
    of the test fence in one of the threads is raised here."""
    cached = _SHOWS.get()
    if cached is None:
        return
    wanted = [module for module in dict.fromkeys(modules) if module not in cached]
    outcomes = at_once.each([functools.partial(_show_module, module) for module in wanted])
    for module, outcome in zip(wanted, outcomes, strict=True):
        text = outcome.get()
        with _shows_lock:
            cached.setdefault(module, text)


def _show_module(module: str) -> str:
    """The text of `moxi config <module> show --json`. A run that fails gives a JSON
    error, which `parse_show` reads as a key that shows nothing."""
    from moxi import proc

    argv = [sys.executable, "-P", "-m", "moxi", "config", module, "show", "--json"]
    try:
        ran = proc.run(argv, timeout_s=READ_S)
    except UnfencedTest:
        raise
    except Exception as exc:  # noqa: BLE001 -- any failure is a read that shows nothing
        return json.dumps({"error": f"{' '.join(argv[3:])}: {exc}"})
    return ran.stdout.decode("utf-8", "replace") if isinstance(ran.stdout, bytes) \
        else str(ran.stdout or "")


def module_show(module: str) -> str:
    """The text of one `moxi config <module> show --json`. Inside
    `one_show_per_module`, the first call for a module runs it and every later call
    reuses that text; outside, every call runs it. Inside `kept_rows.recording()` the
    text is recorded (`kept_rows.MODULE`)."""
    cached = _SHOWS.get()
    if cached is None:
        found = _show_module(module)
    else:
        found = cached.get(module)
        if found is None:
            found = _show_module(module)
            with _shows_lock:
                found = cached.setdefault(module, found)
    kept_rows.record(kept_rows.MODULE, module, found)
    return found


def read_key(module: str, name: str) -> Reading:
    """Read the key `name` of `module` on this machine, as `moxi config <module> show
    --json` prints it. Reads only. Inside `one_show_per_module`, one show covers every
    key of that module."""
    return parse_show(module_show(module), name)


def fenced_timers(module: str, name: str) -> list[str]:
    """The timers the core says the key `name` of `module` switches, which it refuses
    an agent turning on; none when the core can't say. Inside `kept_rows.recording()`
    the answer is recorded (`kept_rows.TIMERS`)."""
    from moxi import units

    try:
        found = list(units.switched_timers(module, name))
    except UnfencedTest:
        raise
    except Exception:  # noqa: BLE001 -- a module the core can't read names no timer
        found = []
    kept_rows.record(kept_rows.TIMERS, (module, name), found)
    return found


@dataclass(frozen=True)
class Core:
    """The reads of the core a verb or a reader makes: `read(module, key)` gives a
    `Reading`, `timers(module, key)` the timers the key switches."""

    read: Callable[[str, str], Reading]
    timers: Callable[[str, str], list[str]]


#: The reads every caller makes unless it passes its own.
CORE = Core(read=read_key, timers=fenced_timers)


def _core(core: Core | None) -> Core:
    return CORE if core is None else core


@dataclass(frozen=True)
class Obligation:
    """Who owes an open switch and what remains: an `answer`, its `step`, or the
    `mark` of an install question the core already reads answered off; and `how` that
    step is done (`step_how`), None for a mark."""

    by: str
    what: str
    how: str | None = None


def is_fenced(one: Switch, core: Core | None = None) -> bool:
    """Whether the core keeps `one`'s key for the operator: it switches a timer."""
    return one.key is not None and bool(_core(core).timers(one.module, one.name))


def answer_of(one: Switch, reading: Reading | None) -> str | None:
    """The operator's answer for `one`: an answer the core reads for its install
    question, else the one on record."""
    if reading is not None and reading.answered:
        return ON if reading.reads_on else OFF
    return one.answer


def owner(one: Switch, *, fenced: bool, reading: Reading | None = None) -> str | None:
    """Who owes `one`'s open step, `operator`, `lead` or `director`; None once it is
    closed. An install step rounds records is the director's. A
    turn-on step is the operator's for a key the core keeps for the operator
    (`fenced`), for `needs = "operator"`, and while no answer stands; the lead's once
    an answer stands, an `on` to turn it on and an `off` (on record or read from the
    core) to mark. A turn-off step is the lead's unless only the operator can do it."""
    if one.step is None:
        return None
    if one.needs == DIRECTOR:
        return DIRECTOR
    if one.needs == OPERATOR:
        return OPERATOR
    if one.step == OFF:
        return LEAD
    if fenced or answer_of(one, reading) is None:
        return OPERATOR
    return LEAD


def asks(one: Switch, reading: Reading | None = None) -> bool:
    """Whether `one` waits on the operator's answer: it is open and no answer stands,
    on record or read answered from the core."""
    return one.is_open and answer_of(one, reading) is None


def reading_of(one: Switch, core: Core | None = None) -> Reading | None:
    """What the core reads of `one`'s key on this machine; None for a keyless one."""
    return None if one.key is None else _core(core).read(one.module, one.name)


def operator_owned(one: Switch, core: Core | None = None) -> bool:
    """Whether `one`'s open step is the operator's whatever the core reads of its key:
    it needs the operator, or it turns on a key the core keeps for the operator. Reads
    only the fence, never the key."""
    if one.step is None:
        return False
    return one.needs == OPERATOR or (one.step == ON and is_fenced(one, core))


def step_how(one: Switch, reading: Reading | None = None) -> str | None:
    """How `one`'s open step is done, given what the core reads of its key (`reading`,
    None when it was not read): its own `how` for a turn-on step; for a turn-off step
    of a key, `moxi config answer MODULE KEY off` for an install question and
    `moxi config unset MODULE KEY` for a key that is none; None for a keyless turn-off
    step, a key whose kind no read or event has shown, a closed switch, and an off the
    core reads answered, which is left only to mark."""
    if one.step is None:
        return None
    if reading is not None and reading.answered and answer_of(one, reading) == OFF:
        return None
    if one.step == ON:
        return one.how
    if one.key is None:
        return None
    declared = reading is not None and reading.declared
    if (reading.is_question if declared else one.install is True):
        return f"moxi config answer {one.module} {one.name} {OFF}"
    if (declared and not reading.is_question) or (not declared and one.install is False):
        return f"moxi config unset {one.module} {one.name}"
    return None


_UNREAD = object()


def obligation(one: Switch, core: Core | None = None, *, due: bool = True,
               reading: Reading | None | object = _UNREAD) -> Obligation | None:
    """Who owes `one` and what they owe. This is the one actionable-state derivation
    every surface uses: a keyed switch reads the core first, whose answered install
    question wins over an answer on record; otherwise the log's answer, `turned` and
    `install` fields decide its step. Before it is due only an unanswered switch asks
    for the operator's answer. A due switch the core reads answered off needs only its
    mark and carries no `how`; a turn-off step carries the turn-off `how` of
    `step_how`, or none. `reading` is what the core read of its key, when the caller
    has read it already (None: not read)."""
    if one.step is None:
        return None
    if reading is _UNREAD:
        reading = reading_of(one, core)
    how = step_how(one, reading)
    if not due:
        if one.needs == DIRECTOR:
            return None
        return (Obligation(OPERATOR, ANSWER_OWED, how)
                if asks(one, reading) else None)
    fenced = (one.step == ON and one.needs != OPERATOR and is_fenced(one, core))
    who = owner(one, fenced=fenced, reading=reading)
    if who is None:
        return None
    if (reading is not None and reading.answered
            and answer_of(one, reading) == OFF):
        return Obligation(who, MARK_OWED)
    if who == OPERATOR and asks(one, reading) and one.needs != OPERATOR and not fenced:
        return Obligation(who, ANSWER_OWED, how)
    return Obligation(who, STEP_OWED, how)


def owed_by(one: Switch, core: Core | None = None) -> str | None:
    """Who owes `one`'s open step, as the lines that name it say: `owner`'s answer, with
    `ANSWER_OWED` for a turn-on step of the operator's only because it waits on the
    operator's answer (an agent could turn it on, and no answer stands, on record or
    read from the core); None once it is closed. A lead key the core reads answered
    `off` is the lead's to mark. Reads the core only as far as it must: the fence for a
    turn-on step not the operator's by `needs`, then the key for an answer when none is
    on record."""
    found = obligation(one, core)
    if found is None:
        return None
    return ANSWER_OWED if found.what == ANSWER_OWED else found.by


def how_line(name: str, switch_id: str, how: str, *, shell: str | None = None) -> str:
    """The command that states a switch's `how` as `how`, each word quoted for the
    shell of the platform (`fix_step.quoted`; `shell` as `sys.platform` names it)."""
    from .fix_step import quoted

    return (f"moxi rounds switch {quoted(name, shell=shell)} "
            f"{quoted(switch_id, shell=shell)} --how {quoted(how, shell=shell)}")


def pick_said(one: Switch | Mapping) -> str:
    """The lead's pick in words, for a switch or a switch's body: `the lead's pick: on`,
    or, with none on record, that it is still pending."""
    pick = one.get("pick") if isinstance(one, Mapping) else one.pick
    return (f"the lead's pick: {pick}" if pick in ANSWERS
            else "the lead's pick: still pending")


def mark_line(name: str, switch_id: str) -> str:
    """The command that marks a switch's step done."""
    return f"moxi rounds mark {name} {switch_id} --done [--record PTR]"


def rule_line(name: str, switch_id: str) -> str:
    """The command that records the operator's answer for a switch."""
    return f"moxi rounds rule {name} {switch_id}={ON}|{OFF} --record PTR"


# -- recording ---------------------------------------------------------------------------

@dataclass(frozen=True)
class Written:
    """A switch after a verb: the round's `name`, the switch as the log now gives it,
    and the `event` written, None when nothing was (`found`). `due` says the switch is
    due now. `failed` pairs each after-append callback that raised with what it
    raised."""

    name: str
    switch: Switch
    event: dict | None
    found: bool = False
    failed: tuple = ()
    due: bool = False


def _written(name: str, written, switch_id: str, **more) -> Written:
    """The `Written` of a verb's write: the switch and whether it is due, as the log
    now gives them."""
    state = states.fold(written.round_events)
    one = find(state, switch_id)
    return Written(name=name, switch=one, failed=written.failed,
                   due=one is not None and is_due(state, one), **more)


def _line(flag: str, value: str | None) -> str | None:
    if value is None:
        return None
    if not value.strip() or "\n" in value:
        raise BadArgument(f"{flag} is one line that says something",
                          f"give {flag} as one line")
    return value.strip()


def _pick_given(pick: str | None) -> None:
    if pick is not None and pick not in ANSWERS:
        raise BadArgument(f"--pick {pick!r} is neither {ON} nor {OFF}",
                          f"give --pick {ON} or --pick {OFF}: what the lead recommends")


def _typed_again(name: str, *, key: str | None, what: str | None, how: str,
                 needs: str, stage: str | None) -> str:
    """The typed command that records this switch, with `--pick` added."""
    from .fix_step import quoted

    said = f"--key {quoted(key)}" if key is not None else f"--what {quoted(what)}"
    staged = "" if stage is None else f" --stage {stage}"
    return (f"moxi rounds switch {quoted(name)} {said} --how {quoted(how)} "
            f"--needs {needs}{staged} --pick {ON}|{OFF}")


def _where(target: str, settings) -> tuple[str, str, object]:
    project, slug = folders.split(target)
    settings = own.load() if settings is None else settings
    home = folders.home(project, settings)
    return f"{home.project}/{slug}", slug, home


def _in_plan(name: str, stage: str | None):
    def gate(view):
        if stage is None or planned.state_of(view.state, stage) == planned.PLANNED:
            return None
        return Unmet(f"{name} has no stage {stage} in its plan",
                     f"moxi rounds show {name}")
    return gate


def _not_fenced(key: str | None, needs: str | None, timers: list[str], again: str):
    def gate(view):
        if needs != LEAD or not timers:
            return None
        return Unmet(f"{key} switches the timer {', '.join(timers)}, which only the "
                     "operator turns on", again.replace(f"--needs {LEAD}",
                                                        f"--needs {OPERATOR}"))
    return gate


def install_entry(state: states.State, *, stage: str, landing: str, repo: str,
                  prefix: str, host: str, what: str, how: str,
                  manual: bool = False, name: str = "") -> write.Entry | None:
    """The `switch.recorded` entry for an install step of `stage` at `landing`, or None
    when the round already holds one for that stage and landing, open or closed. The
    caller appends it. Rounds records this kind itself: the entry's `needs` is
    `director`. A `manual` step, for a project deployed outside managed sources, names
    no environment and is closed only by a mark with a pointer; its `how` ends with that
    mark on the round `name`."""
    same = next((one for one in of_round(state)
                 if one.kind == INSTALL and one.stage == stage and one.landing == landing),
                None)
    if same is not None:
        return None
    switch_id = next_id(state)
    fields = {"id": switch_id, "what": what, "how": how, "needs": DIRECTOR,
              "stage": stage, "kind": INSTALL, "landing": landing, "repo": repo,
              "prefix": prefix, "host": host}
    if manual:
        del fields["prefix"], fields["host"]
        fields.update(manual=True,
                      how=f"{how}, then moxi rounds mark {name} {switch_id} --done "
                          "--record PTR, PTR naming the installation and showing it "
                          f"carries {landing[:12]}")
    return write.Entry(RECORDED, fields)


def of_landed_work(state: states.State, one: Switch) -> bool:
    """Whether `one` is a switch of the round's landed work: an install step; one whose
    stage has a landing on record (`finished.landed_stages`); or one with no stage that
    is due (`is_due`) once the round has a landing."""
    if one.kind == INSTALL:
        return True
    from . import finished

    landed = finished.landed_stages(state)
    if one.stage is not None:
        return one.stage in landed
    return bool(landed) and is_due(state, one)


def takes_settling(name: str, switch_id: str, what: str):
    """The gate that the round `name` takes `what`, a mark or an answer, for its switch
    `switch_id`: the round takes new work; or the switch is an install step, which a
    dropped or closed round still owes; or it is an open switch of the round's landed
    work (`of_landed_work`). Settling one there reopens nothing and admits nothing
    else: every other switch, and every new one, is refused there as before."""
    work = ending.takes_new_work(name, what)

    def gate(view):
        one = find(view.state, switch_id)
        if one is not None and (one.kind == INSTALL or (
                one.is_open and of_landed_work(view.state, one))):
            return None
        return work(view)
    return gate


def _answered_ahead(state: states.State, switch_id: str) -> bool:
    """Whether a ruling that stands answers `switch_id` already, given before the
    switch is on record."""
    return any(item(ruling.rules) == switch_id
               for ruling in corrections.live(state.rulings))


def _picked(pick: str | None, needs: str, switch_id, again: str):
    """The gate of the typed command: a new switch an agent can turn on carries the
    lead's pick unless an answer stands for it already. `switch_id(view)` is the id it
    takes."""
    def gate(view):
        if pick is not None or needs != LEAD or _answered_ahead(view.state,
                                                                  switch_id(view)):
            return None
        return Unmet("a new switch an agent can turn on carries the lead's pick, on or "
                     "off: what the lead recommends the operator answers", again)
    return gate


def record(target: str, *, how: str, needs: str, by: str, key: str | None = None,
           what: str | None = None, stage: str | None = None, pick: str | None = None,
           require_pick: bool = False, settings=None,
           core: Core | None = None, comms: Any = telling.LOAD,
           wait_s: float = write.WAIT_S, at: str | None = None) -> Written:
    """Record a switch of the round `target`: `key` (`MODULE:KEY`) or `what`, `how` it
    is turned on, who it `needs`, the `stage` it lands with and the lead's `pick`, `on`
    or `off`. A switch due at once (its stage landed already) sends its Still off line
    (`landed.tell_still_off`).

    Raises `BadArgument` for a value that can't be used, `NoRound` for a round never
    opened, and `Refused` when the round has ended, the stage is not in its plan, an
    open switch names the key already, `needs` is `lead` for a key the core keeps
    for the operator, or, with `require_pick` (the typed command), a switch with
    `needs` `lead` has no pick and no answer stands for it. A refusal leaves the log as
    it was."""
    if (key is None) == (what is None):
        raise BadArgument("a switch is a config key or, with no key, a line saying "
                          "what it is", "give --key MODULE:KEY or --what TEXT")
    if key is not None and KEY.fullmatch(key) is None:
        raise BadArgument(f"{key!r} is not a key", "give it as MODULE:KEY, the key as "
                          "moxi config MODULE show --json names it")
    if needs not in NEEDS:
        raise BadArgument(f"--needs {needs!r} is neither {LEAD} nor {OPERATOR}",
                          f"give --needs {LEAD} when an agent can do it, {OPERATOR} "
                          "when only the operator can")
    if stage is not None and STAGE.fullmatch(stage) is None:
        raise BadArgument(f"{stage!r} is not a stage", "give it as B<n>")
    _pick_given(pick)
    how, what = _line("--how", how), _line("--what", what)
    settings = own.load() if settings is None else settings
    name, slug, home = _where(target, settings)
    module, _colon, key_name = (key or "").partition(":")
    timers = _core(core).timers(module, key_name) if key is not None else []
    reading = _core(core).read(module, key_name) if key is not None else None
    again = (f"moxi rounds switch {name} "
             f"{'--key ' + key if key else '--what TEXT'} --how TEXT --needs {needs}")
    typed = _typed_again(name, key=key, what=what, how=how, needs=needs, stage=stage)

    def one_per_key(view):
        same = _open_for_key(of_round(view.state), key)
        if same is None:
            return None
        return Unmet(f"{same.id} is an open switch of {name} for {key} already",
                     f"moxi rounds switch {name} {same.id} --how TEXT")

    def recorded(view, result):
        fields = {"id": next_id(view.state), "how": how, "needs": needs}
        for field, value in (("key", key), ("what", what), ("stage", stage),
                             ("pick", pick)):
            if value is not None:
                fields[field] = value
        return write.Entry(RECORDED, {**fields, **_install_read(reading)})

    try:
        written = write.record(
            write.Where(home.project, home.rounds_dir, slug), by=by,
            gates=[ending.takes_new_work(name, "a switch"), _in_plan(name, stage),
                   one_per_key, _not_fenced(key, needs, timers, again),
                   *([_picked(pick, needs, lambda view: next_id(view.state), typed)]
                     if require_pick else [])],
            event=recorded, wait_s=wait_s, at=at)
    except NoLog:
        raise NoRound(name) from None
    event = written.events[0]
    done = _written(name, written, event["id"], event=event)
    if done.due:
        _tell_still_off(name, written, done.switch, settings=settings, core=core,
                        comms=comms)
    return done


def restate(target: str, switch_id: str, *, by: str, how: str | None = None,
            needs: str | None = None, stage: str | None = None, pick: str | None = None,
            settings=None, core: Core | None = None, comms: Any = telling.LOAD,
            wait_s: float = write.WAIT_S, at: str | None = None) -> Written:
    """Say a switch of the round `target` again: attach its `stage`, or restate `how`,
    `needs` or the lead's `pick`. Refused as `record` refuses, and for a switch the round does not
    hold. A stage attached that has landed already sends the switch's Still off line,
    once for that stage."""
    if ID.fullmatch(switch_id or "") is None:
        raise BadArgument(f"{switch_id!r} is not a switch's id", "give it as N<n>")
    if how is None and needs is None and stage is None and pick is None:
        raise BadArgument("nothing to say again",
                          "give --stage B<n>, --how TEXT, --needs lead|operator or "
                          "--pick on|off")
    _pick_given(pick)
    if needs is not None and needs not in NEEDS:
        raise BadArgument(f"--needs {needs!r} is neither {LEAD} nor {OPERATOR}",
                          f"give --needs {LEAD} or {OPERATOR}")
    if stage is not None and STAGE.fullmatch(stage) is None:
        raise BadArgument(f"{stage!r} is not a stage", "give it as B<n>")
    how = _line("--how", how)
    settings = own.load() if settings is None else settings
    name, slug, home = _where(target, settings)
    again = f"moxi rounds switch {name} {switch_id} --needs {needs}"
    timers: list[str] = []
    reading: list[Reading | None] = [None]

    def held(view):
        one = find(view.state, switch_id)
        if one is None:
            return Unmet(f"{name} holds no switch {switch_id}",
                         f"moxi rounds show {name}")
        return None

    try:
        before = write.look(write.Where(home.project, home.rounds_dir, slug),
                            wait_s=wait_s).state
    except NoLog:
        raise NoRound(name) from None
    was = find(before, switch_id)
    if was is not None and was.key is not None:
        timers = _core(core).timers(was.module, was.name)
        reading[0] = _core(core).read(was.module, was.name)

    def changed(view, result):
        fields: dict = {"id": switch_id}
        for field, value in (("stage", stage), ("how", how), ("needs", needs),
                             ("pick", pick)):
            if value is not None:
                fields[field] = value
        return write.Entry(CHANGED, {**fields, **_install_read(reading[0])})

    try:
        written = write.record(
            write.Where(home.project, home.rounds_dir, slug), by=by,
            gates=[ending.takes_new_work(name, "a switch"), held, _in_plan(name, stage),
                   _not_fenced(None if was is None else was.key, needs, timers, again)],
            event=changed, wait_s=wait_s, at=at)
    except NoLog:
        raise NoRound(name) from None
    done = _written(name, written, switch_id, event=written.events[0])
    if stage is not None and done.due:
        _tell_still_off(name, written, done.switch, settings=settings, core=core,
                        comms=comms)
    return done


# -- marking a step done -----------------------------------------------------------------

def marked_entry(one: Switch, reading: Reading | None, *, record: str | None,
                 host: str, name: str, carry=None) -> write.Entry | Unmet | None:
    """What marking `one`'s step done writes, given what the core read of its key on
    `host` (`reading`, None for a keyless switch) and the pointer `record`: the event,
    what is unmet, or None when the switch is closed already and nothing is written.
    The `off` of a key that may be an install question is its step: a read that finds
    the question unanswered is refused with the `moxi config answer` that writes it.
    An install step with no pointer is marked when `carry` (`install_steps.carry`)
    says this environment carries its landing, the event's value the source commit
    and `read` true, and refused with `carry.why` while it does not. A pointer marks
    an install step not read."""
    again = f"moxi rounds mark {name} {one.id} --done --record PTR"
    if one.state in (DONE, RULED_OFF):
        return None
    if not one.is_open:
        return Unmet(f"{one.id} is {one.state}, so it has no step to mark",
                     f"moxi rounds show {name}")
    step = one.step
    fields: dict = {"id": one.id, "state": DONE, "turn": step}
    if record is not None:
        unmet = pointers.unmet(record, again, names="where it was turned " + step)
        if unmet is not None:
            return unmet
        fields["record"] = record
    if reading is not None and reading.is_question:
        fields["install"] = True
        if not reading.answered:
            return Unmet(f"the core reads {one.key} as an install question not yet "
                         "answered here",
                         f"moxi config answer {one.module} {one.name} {step}")
        value = {"value": reading.value, "host": host, "read": True}
        if step == ON and not reading.reads_on:
            # The operator's recorded off closes the step as an off.
            return write.Entry(ANSWERED, {"id": one.id, "chose": OFF,
                                          "value": reading.value, "host": host})
        if step == OFF and not reading.reads_off:
            return Unmet(f"{one.key} reads {reading.value!r} here, answered on",
                         f"moxi config answer {one.module} {one.name} {OFF}")
        return write.Entry(MARKED, {**fields, **value})
    if reading is not None and (reading.reads_on if step == ON else reading.reads_off):
        return write.Entry(MARKED, {**fields, "value": reading.value, "host": host,
                                    "read": True})
    if one.kind == INSTALL and record is None:
        if (carry is not None and carry.carried and isinstance(carry.commit, str)
                and carry.commit):
            return write.Entry(MARKED, {**fields, "value": carry.commit, "host": host,
                                        "read": True})
        why = (carry.why if carry is not None and carry.why
               else f"{one.id} was not read against this environment's source record")
        return Unmet(f"{why}; a landing installed elsewhere is marked with a pointer, "
                     f"and PTR below is one token: {pointers.SHAPES}",
                     f"moxi rounds mark {name} {one.id} --done --record PTR")
    if record is None:
        said = (f"{one.key} reads its default here" if reading is not None
                and reading.declared and step == ON
                else f"{one.key} reads {reading.value!r} here"
                if reading is not None and reading.declared
                else reading.problem if reading is not None
                else f"{one.id} has no key to read")
        return Unmet(f"{said}; a step the read can't show is marked with a pointer to "
                     f"where it was turned {step}; PTR below is one token: "
                     f"{pointers.SHAPES}", again)
    return write.Entry(MARKED, {**fields, "read": False, "host": host})


def mark(target: str, switch_id: str, *, by: str, record: str | None = None,
         settings=None, core: Core | None = None, comms: Any = telling.LOAD,
         wait_s: float = write.WAIT_S, at: str | None = None,
         carry=None, send_on: bool = True) -> Written:
    """Mark the step of the switch `switch_id` of the round `target` done, reading its
    key on this machine (`marked_entry` says what is written). A mark that closes the
    last open step of a landed stage sends its On line (`landed.tell_on`).

    An install step with no pointer is read with `install_steps.carry` unless `carry`
    is that read already. Raises `BadArgument` for an id that can't be one, `NoRound`
    for a round never opened, and `Refused` when the round has ended (an install step,
    or an open switch of its landed work, excepted), it holds no
    such switch, the switch has no step, or the step can't be shown done. A switch
    closed already is returned with `found` set, and nothing is written."""
    if ID.fullmatch(switch_id or "") is None:
        raise BadArgument(f"{switch_id!r} is not a switch's id", "give it as N<n>")
    settings = own.load() if settings is None else settings
    name, slug, home = _where(target, settings)
    try:
        before = write.look(write.Where(home.project, home.rounds_dir, slug),
                            wait_s=wait_s).state
    except NoLog:
        raise NoRound(name) from None
    was = find(before, switch_id)
    reading = None
    if was is not None and was.key is not None:
        reading = _core(core).read(was.module, was.name)
    if carry is None and record is None and was is not None and was.kind == INSTALL:
        from . import install_steps
        carry = install_steps.carry(was)
    if was is not None and was.kind == INSTALL:
        # Closing an install step may leave the round ready: the project's first use
        # of finished lines is taken first, so the round is not filed with those that
        # were ready before it.
        from . import finished
        finished.first_use_by_act(home, slug, by=by, state=before)
    host = places.host()

    def entry(view):
        one = find(view.state, switch_id)
        if one is None:
            return Unmet(f"{name} holds no switch {switch_id}",
                         f"moxi rounds show {name}")
        return marked_entry(one, reading, record=record, host=host, name=name,
                            carry=carry)

    def can_be_marked(view):
        made = entry(view)
        return made if isinstance(made, Unmet) else None

    def marked(view, result):
        made = entry(view)
        return made if isinstance(made, write.Entry) else None

    try:
        written = write.record(
            write.Where(home.project, home.rounds_dir, slug), by=by,
            gates=[takes_settling(name, switch_id, "a mark"), can_be_marked],
            event=marked, wait_s=wait_s, at=at)
    except NoLog:
        raise NoRound(name) from None
    if not written.events:
        return _written(name, written, switch_id, event=None, found=True)
    done = _written(name, written, switch_id, event=written.events[0])
    if send_on:
        _tell_on(name, written, done.switch, settings=settings, comms=comms)
    return done


# -- the lines it sends ------------------------------------------------------------------

def _tell_still_off(name: str, written, one: Switch | None, *, settings,
                    core: Core | None, comms: Any) -> None:
    """Send the Still off line of `one`, due as the write left the log; what was
    written stands whatever happens here."""
    from . import landed

    if one is None:
        return
    after = states.fold(written.round_events)
    landed.tell_still_off(name, one, to=landed.names_of(after, one.stage, settings),
                          core=core, comms=comms)


def _tell_on(name: str, written, one: Switch | None, *, settings, comms: Any) -> None:
    """Send the On line the mark `written` owes, when it closed the last open step of
    `one`'s stage; what was written stands whatever happens here."""
    from . import landed

    if one is None:
        return
    after = states.fold(written.round_events)
    landed.tell_on(name, after, one, int(written.events[0].get("n") or 0),
                   to=landed.names_of(after, one.stage, settings), comms=comms)


__all__ = [
    "ANSWERED",
    "ANSWER_OWED",
    "ANSWERS",
    "answer_of",
    "asks",
    "BLOCKS",
    "CHANGED",
    "CORE",
    "Core",
    "DIRECTOR",
    "DONE",
    "fenced_timers",
    "find",
    "how_line",
    "HowChange",
    "hows_changed",
    "ID",
    "INSTALL",
    "install_entry",
    "is_due",
    "is_fenced",
    "ITEM",
    "item",
    "KEY",
    "LEAD",
    "LEFT",
    "MARKED",
    "MARK_OWED",
    "mark",
    "marked_entry",
    "mark_line",
    "module_show",
    "NEEDS",
    "next_id",
    "NONE",
    "NOT_SWITCH",
    "OFF",
    "ON",
    "one_show_per_module",
    "OPEN",
    "OPERATOR",
    "operator_owned",
    "Obligation",
    "obligation",
    "of_landed_work",
    "of_round",
    "of_stage",
    "open_of",
    "owed_by",
    "owner",
    "parse_show",
    "pick_said",
    "READ_S",
    "Reading",
    "reading_of",
    "read_key",
    "read_shows",
    "RECORDED",
    "record",
    "restate",
    "RULED_OFF",
    "rule_line",
    "STAGE",
    "STEP_OWED",
    "step_how",
    "steps_of",
    "Switch",
    "takes_settling",
    "Written",
]
