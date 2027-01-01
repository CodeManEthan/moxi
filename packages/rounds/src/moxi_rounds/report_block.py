"""The data block of a report: what a pass read, its verdict, and the findings, waiting
items, decisions and switches it declares.

`read(file)` gives the block as a `ReportBlock`, each entry with the line of the file it
came from, or raises `BadBlock` with every problem, each with its line and its fix.
`empty(kind)` is the empty block of one kind of report.

```toml
kind = "build"
verdict = "fold-first"
pass = "full"
by = "critic"
model = "opus"
stage = "B2"
head = "0123456789abcdef0123456789abcdef01234567"

[[finding]]
id = "L1"
severity = "major"
state = "open"
text = "the index is read before its lock is taken"

[[wait]]
id = "W1"
text = "check the page on a phone"

[[decision]]
id = "M1"
weight = "major"
forecloses = false
text = "a search is retried twice, where the design said once"

[[look]]
page = "http://127.0.0.1:8000/settings"
saw = "the new Save button is whole at 390 and 1280 wide, and nothing overlaps"

[[switch]]
id = "N1"
key = "rounds:notices.timer"
what = ""
how = "moxi config set rounds notices.timer true"
needs = "operator"

[done_when]
answer = "wait"
ran = "opened the page on a phone"
saw = "the phone was not at hand"
until = "the operator has the phone, tomorrow"
```

**The kinds**, and what each carries beside `kind`, `by` and `model`:

| Kind | Reads | Carries |
|---|---|---|
| `design` | a frozen version of the design, `design` | `verdict`, `pass`, findings |
| `build` | one build, `stage`, at the tip `head` | `verdict`, `pass`, `switches`, findings, waiting items, decisions, switches, looks, `[done_when]` |
| `step` | one build, `stage`, at `head`, for the step `step` | `verdict`, `pass`, findings; for `render`, waiting items too |
| `majors` | the builds in `stages` | decisions, each with its `stage` |
| `retro` | the round | the done-when answer |

A key that belongs to another kind is refused, and names the kind it belongs to.

**A design report** may say `exists = "searched"` at its top, its one word: the checker
searched the code once for what the design adds. A finding of a design report may name
in `missed` the existing feature the design's `[[exists]]` rows missed, one line, its
path with its line or the command, and is then `major`, in any state. Whether a report
of a full pass needs `exists` is the record's to say (`exists.report_unmet`).

**A render report** is a step report whose `step` is `render`: the judge's report on the
pictures of a build's pages. Each of its findings names the page it was seen on, `page`
(`<module>` or `<module>:<route>`), and may name its `picture`, the file of the
finding's picture in the set the report read. It may say `before = true` when the base
picture of the same key shows the defect too, with `base` naming that base picture's
file. It takes `[[wait]]` entries, which a report of any other step does not. `page`,
`picture`, `before` and `base` are keys of a render report's findings only. It may name
the set its judge read by the set's mark, `set` (16 hex digits, as `moxi rounds next`
gives it), a key of a render report only.

**A build report's looks** are the page look: one `[[look]]` for each page its
reviewer opened in a browser, the `page` it opened and what it `saw`, each one line.
Where the stage names pages, `page` is the stage's name of the page, word for word;
elsewhere it is the address or the file opened. Whether a report needs one is the
record's to say (`page_look`).

**A build report's switches** are what must be done after landing before the work runs
as built (`switches`): `switches = "listed"` with a `[[switch]]` row for each, or
`switches = "none"` with no row; it is never left blank. A row names its switch's `id`
(`N<n>`, one of the round's or one no switch of the round has), its `key`
(`MODULE:KEY`, empty for a keyless switch, whose `what` then says what it is), `how`
it is turned on, and who it `needs`: `lead`, `operator`, or `none` for a switch found
not to be one, with `what` saying why. A row may give the lead's `pick`, `on` or `off`,
its recommendation for the operator's answer; a row with none, as one written before
picks has none, reads as a switch whose pick is still to come. `read(file, reread=True)` reads a build report
written before the key was asked for, with no `switches`: every reader but a new
verdict reads it so (a reread of its record, a fix's or re-check's brief); a new
verdict still needs the key.

**The done-when answer** is a build or retro report's `[done_when]`: its `answer`, `yes`,
`no` or `wait`, what it `ran` or looked at and what it `saw`, a line each, and for a
`wait` the line `until`, when it can be answered. Whether the stage's or the round's
line asks for one needs the record (`done_when`); here, `until` is refused without a
`wait` and needed with one, and a `publishable` report's `no` is refused, a no being a
finding.

**Where a finding goes.** Each open finding of a build or step report, a render
report's included, carries `goes`, the checker's word for who takes it next: `fix`, a
code fix a fixer gets with nobody deciding it again; `design`, a change to the design;
`question`, a question for the operator; `later`, work left for after the build (never
on a `blocker` or a `major`, which would hold the build for ever). A `fixed` or
`no-action` finding takes none, and a design report's findings take none.
`read(file, reread=True)` reads a report written before the key was asked for: its
open findings read as `lead` (`LEAD`), untagged and the lead's, a word no report may
write.

**What is checked here** is what the block shows on its own: every key and its value,
that an id is used once among the findings, the waiting items, the decisions and the
switches (a majors report's decisions once for each stage), that `switches` and the
rows agree and a keyless row says what it is, that an open finding of a build or step
report says where it `goes` and no other finding does, and that a blocker or a major
does not go `later`, that a finding with `missed` is major, that a decision which
forecloses
something is major, that a `publishable` verdict lists no open blocker or major
finding, that a publishable build report lists no open note, that each decision of
a majors report is of a stage the report covers, that every finding of a render report
names its page, that a report of another step gives no finding a `page` or `before` and
lists no waiting item, and that a `fold-first` render report leaves a blocker or a major
open: under the render step's owed rule only an open finding owes a re-check after a
report, so a render report sent back with none would owe nothing.

**What is not** is all that needs the round's record: whether the version, the stage
or the head is one the round has, whether an id was used by an earlier report, whether
every open finding is listed, whether a decision was made lighter.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, replace
from pathlib import Path

from . import datablock, exists, questions
from . import settings
from .datablock import Entry, Found, Key, Table, count, flag, ident, idents, line, word
from .errors import BadArgument, BadBlock, Problem

#: What a refusal calls the block.
WHAT = "a report's data block"

#: The kinds of report.
DESIGN = "design"
BUILD = "build"
STEP = "step"
MAJORS = "majors"
RETRO = "retro"
KINDS = (DESIGN, BUILD, STEP, MAJORS, RETRO)

#: The two verdicts.
PUBLISHABLE = "publishable"
FOLD_FIRST = "fold-first"
VERDICTS = (PUBLISHABLE, FOLD_FIRST)

#: What a pass was: the first whole reading, a re-check of what changed since, or a
#: re-check of a build after its target moved.
FULL = "full"
RECHECK = "re-check"
DRIFT = "drift"

#: A finding's severities, heaviest first, and its states.
BLOCKER = "blocker"
MAJOR = "major"
MINOR = "minor"
NOTE = "note"
SEVERITIES = (BLOCKER, MAJOR, MINOR, NOTE)
OPEN = "open"
FIXED = "fixed"
NO_ACTION = "no-action"
STATES = (OPEN, FIXED, NO_ACTION)

#: A decision's weights.
WEIGHTS = (MAJOR, MINOR)

#: The ids of a finding, a waiting item, a decision and a switch, as a report writes
#: them.
FINDING_ID = re.compile(r"L[1-9][0-9]*")
WAIT_ID = re.compile(r"W[1-9][0-9]*")
DECISION_ID = re.compile(r"M[1-9][0-9]*")
SWITCH_ID = re.compile(r"N[1-9][0-9]*")
#: A switch's key as a report writes it: the module, `:`, and the key.
SWITCH_KEY = re.compile(r"([a-z][a-z0-9_-]*):([A-Za-z0-9_][A-Za-z0-9_.-]*)")

#: What a build report's `switches` says: rows follow, or the build has none.
LISTED = "listed"
NO_SWITCHES = "none"
SWITCHES = (LISTED, NO_SWITCHES)
#: Who a switch row says owes it; `none` finds it is no switch.
NEEDS = ("lead", "operator", "none")
#: The lead's pick a switch row may give.
PICKS = ("on", "off")

#: A commit as a report names it: its whole hash.
HEAD = re.compile(r"[0-9a-f]{40}")
#: A render set's mark as a report names it (`render_step.set_mark`).
SET_MARK = re.compile(r"[0-9a-f]{16}")

#: Where an open finding of a build or step report goes, and what an open finding that
#: says none reads as on a reread: the lead's.
FIX = "fix"
GOES_DESIGN = "design"
GOES_QUESTION = "question"
LATER = "later"
GOES = (FIX, GOES_DESIGN, GOES_QUESTION, LATER)
LEAD = "lead"

#: A user step's name.
STEP_NAME = re.compile(r"[a-z0-9-]+")

#: The step whose reports judge the pictures of a build's pages: their findings name a
#: page, and they take waiting items.
RENDER = "render"


@dataclass(frozen=True, kw_only=True)
class Finding(Entry):
    """Something a pass found: how heavy it is, and whether it is still open. A render
    report's finding names the `page` it was seen on and may name its `picture`, a
    file of the set the report read; `before` says the judge saw it in the base picture
    of the same key, which `base` names, a file of the set's base half; None and false
    on any other report's.
    `goes` is where an open finding of a build or step report goes, one of `GOES`, or
    `LEAD` for one a reread finds untagged; None for any other finding."""

    id: str
    severity: str
    state: str
    text: str
    page: str | None = None
    before: bool = False
    picture: str | None = None
    base: str | None = None
    goes: str | None = None
    #: A design report's finding of an existing feature the `[[exists]]` rows missed:
    #: its path with its line, or the command; None for any other finding.
    missed: str | None = None


@dataclass(frozen=True, kw_only=True)
class Wait(Entry):
    """Work that can't be done without the operator."""

    id: str
    text: str


@dataclass(frozen=True, kw_only=True)
class Decision(Entry):
    """A choice made in the building that the operator would notice. `stage` is the
    build it was made in, given in a majors report and None in a build's own."""

    id: str
    weight: str
    forecloses: bool
    text: str
    stage: str | None


@dataclass(frozen=True, kw_only=True)
class Look(Entry):
    """A page the reviewer of a build opened in a browser: the `page`, and what it
    `saw` there."""

    page: str
    saw: str


@dataclass(frozen=True, kw_only=True)
class Switch(Entry):
    """A switch a build report lists: its `id`, its `key` (None for a keyless one),
    `what` it is in words (None when the row leaves it empty), `how` it is turned on,
    who it `needs` and the lead's `pick` (None when the row gives none)."""

    id: str
    key: str | None
    what: str | None
    how: str
    needs: str
    pick: str | None = None


@dataclass(frozen=True, kw_only=True)
class DoneWhen(Entry):
    """A report's answer to a done-when line: `yes`, `no` or `wait`, what it `ran` and
    `saw`, and for a wait `until`, else None."""

    answer: str
    ran: str
    saw: str
    until: str | None = None


@dataclass(frozen=True, kw_only=True)
class ReportBlock(Entry):
    """A report's data block as read: the `file`, the SHA-256 of the file as read,
    and its keys. A key the report's kind does not carry is None, or empty for a list.
    `pass_` is the block's `pass`. `line` is the line the block opens on. `switches` is
    a build report's word, `listed` or `none` (None for another kind, and for a build
    report read for a reread that has none), and `switch_rows` its rows."""

    file: Path
    sha256: str
    kind: str
    by: str
    model: str
    verdict: str | None
    pass_: str | None
    design: int | None
    stage: str | None
    head: str | None
    step: str | None
    stages: tuple[str, ...]
    findings: tuple[Finding, ...]
    waits: tuple[Wait, ...]
    decisions: tuple[Decision, ...]
    switches: str | None = None
    switch_rows: tuple[Switch, ...] = ()
    #: A build report's looks at its pages, one for each page opened; empty for any
    #: other kind.
    looks: tuple[Look, ...] = ()
    #: A build or retro report's answer to a done-when line, None where it gives none.
    done_when: DoneWhen | None = None
    #: A render report's mark of the set its judge read; None where it gives none.
    set_mark: str | None = None
    #: A design report's word that the code was searched for what the design adds,
    #: `exists.SEARCHED`; None where it gives none.
    exists: str | None = None


# The schemas.

#: Where a render finding's own keys belong, for the refusal of one put elsewhere.
_RENDER_ONLY = {name: f"`{name}` is a key of a finding of a {RENDER} report only"
                for name in ("base", "before", "page", "picture")}

#: Where `goes` belongs, for the refusal of one in a design report.
_GOES_ONLY = {"goes": "`goes` is a key of a finding of a build or step report only"}

#: Where `missed` belongs, for the refusal of one in a build or step report.
_MISSED_ONLY = {"missed": "`missed` is a key of a finding of a design report only"}

FINDING = Table("finding", "one for each finding; none when the pass found nothing", (
    ident("id", FINDING_ID, "L<n>", "L<n>: a new one takes an id no earlier report used"),
    word("severity", SEVERITIES, "how heavy it is"),
    word("state", STATES, "open while it is not fixed at what the pass read"),
    line("text", "what is wrong, in one line"),
), elsewhere={**_RENDER_ONLY, **_GOES_ONLY})

#: Where an open finding of a build or step report goes.
_GOES = word("goes", GOES, "on an open finding only: who takes it next; later never on "
                           "a blocker or a major", required=False)

#: A build report's finding: the shared keys and where an open one goes.
BUILD_FINDING = Table("finding", FINDING.says, (*FINDING.keys, _GOES),
                      elsewhere={**_RENDER_ONLY, **_MISSED_ONLY})

#: A design report's finding: the shared keys and, for an existing feature the
#: `[[exists]]` rows missed, where it is.
DESIGN_FINDING = Table("finding", FINDING.says, (
    *FINDING.keys,
    Key("missed", exists.missed_problem, '"<path>:<line>" or "<command>"',
        "a major finding only: the path with its line, or the command, of an existing "
        "feature the [[exists]] rows missed", required=False),
), elsewhere=FINDING.elsewhere)


def _page(name: str, says: str) -> Key:
    """A key that holds a render page's name (`settings.page_problem`)."""
    return Key(name, settings.page_problem, f'"{settings.PAGE_FORM}"', says,
               required=False)


#: A step report's finding: a render report's names its page and may say the page had
#: it before the build.
STEP_FINDING = Table("finding", FINDING.says, (
    *FINDING.keys,
    _GOES,
    _page("page", f"a {RENDER} report's findings only, and each of them: the page it "
                  "was seen on, <module> or <module>:<route>"),
    flag("before", f"a {RENDER} report's findings only: true when the base picture of "
                   "the same key shows the defect too", required=False),
    line("picture", f"a {RENDER} report's findings only: the file of the finding's "
                    "picture in the set it read, as compare.json names it; needed with "
                    "before = true", required=False),
    line("base", f"a {RENDER} report's findings only, with before = true: the file of "
                 "the base picture compare.json gives for that picture's key",
         required=False),
), elsewhere=_MISSED_ONLY)

WAIT = Table("wait", "one for each piece of work that needs the operator; often none", (
    ident("id", WAIT_ID, "W<n>", "W<n>: an id no earlier report of the stage used"),
    line("text", "what waits for the operator, in one line"),
))

#: A done-when answer: the line is met, is not, or waits.
ANSWER_YES = "yes"
ANSWER_NO = "no"
ANSWER_WAIT = "wait"
ANSWERS = (ANSWER_YES, ANSWER_NO, ANSWER_WAIT)

DONE_WHEN = Table("done_when", "only where the stage's or the round's done-when line "
                               "asks the report to answer it (moxi rounds next says so); "
                               "else leave it out", (
    word("answer", ANSWERS, "the answer to the done-when line"),
    line("ran", "what was run or looked at, in one line"),
    line("saw", "what it showed, in one line"),
    line("until", "with a wait only: when it can be answered, in one line",
         required=False),
), many=False)

#: A step report's waiting items, which only a render report lists.
STEP_WAIT = Table("wait", f"a {RENDER} report only: one for each defect the page "
                          "already had before the build; often none", WAIT.keys)

_DECISION = (
    ident("id", DECISION_ID, "M<n>", "M<n>: a new one takes an id no earlier report of "
                                      "the stage used"),
    ident("stage", questions.STAGE, "B<n>", "the build it was made in"),
    word("weight", WEIGHTS, "major when the operator would rule on it"),
    flag("forecloses", "true when it rules out something the operator could have "
                       "had; then it is major"),
    line("text", "what was built, and what the operator ruled or the design said, in "
                 "one line"),
)

def _switch_key(value: object) -> str | None:
    if not isinstance(value, str):
        return f"is {datablock.shown(value)}, not text"
    if value and SWITCH_KEY.fullmatch(value) is None:
        return f"is {datablock.shown(value)}, which is not MODULE:KEY"
    return None


SWITCH = Table("switch", f"a build report only, one for each switch when switches = "
                         f'"{LISTED}"', (
    ident("id", SWITCH_ID, "N<n>", "N<n>: the round's switch it restates, or an id no "
                                   "switch of the round has"),
    Key("key", _switch_key, '"MODULE:KEY", or "" for a keyless switch',
        "the config key as moxi config MODULE show --json names it; empty for a "
        "keyless switch"),
    line("what", "what it is, for a keyless switch; why, with needs = none",
         required=False),
    line("how", "the command or step that turns it on, in one line"),
    word("needs", NEEDS, "lead when an agent can do it, operator when only the "
                         "operator can, none when it is not a switch"),
    word("pick", PICKS, "the lead's recommendation for the operator's answer; give it "
                        "for a new switch an agent can turn on", required=False),
))

LOOK = Table("look", "a build report only: one for each page the reviewer opened in a "
                     "browser; needed where moxi rounds next asks for the page look", (
    line("page", "the stage's name of the page where it names pages, else the address "
                 "or file opened, in one line"),
    line("saw", "what the page showed, in one line"),
))

DECISION = Table(
    "decision", "one for each choice the operator would notice; often none",
    tuple(key for key in _DECISION if key.name != "stage"),
    elsewhere={"stage": "a decision here is of the build the report read; only a "
                        "majors report gives each decision its stage"})
MAJORS_DECISION = Table("decision", "one for each choice the operator would notice; "
                                    "none says the builds have none", _DECISION)


def _keys(kind: str) -> tuple[Key, ...]:
    """The keys at the top of a report of `kind`, in the order the empty block has
    them."""
    passes = (FULL, RECHECK, DRIFT) if kind == BUILD else (FULL, RECHECK)
    keys = [word("kind", KINDS, "the kind of report this is", blank=f'"{kind}"')]
    if kind in (DESIGN, BUILD, STEP):
        keys += [word("verdict", VERDICTS, "publishable with no open blocker or major"),
                 word("pass", passes, "what this pass was")]
    if kind == STEP:
        keys.append(ident("step", STEP_NAME, "a step's name",
                          "the step of the flow this report is for"))
    keys += [line("by", "who wrote the report"), line("model", "the model that wrote it")]
    if kind == DESIGN:
        keys.append(count("design", "the frozen version of the design the pass read"))
        keys.append(word(exists.KEY, (exists.SEARCHED,), "the code was searched once for "
                         "what the design adds; a full pass over a version with [[exists]] "
                         "rows says so", required=False))
    if kind in (BUILD, STEP):
        keys += [ident("stage", questions.STAGE, "B<n>", "the one build the pass read"),
                 ident("head", HEAD, "a commit's whole hash, 40 hex digits",
                       "the tip the pass read: the commit's whole hash")]
    if kind == STEP:
        keys.append(ident("set", SET_MARK, "a set's mark, 16 hex digits",
                          f"a {RENDER} report only: the mark of the set the judge read, "
                          "as moxi rounds next gives it", required=False))
    if kind == BUILD:
        keys.append(word("switches", SWITCHES, "what must be done after landing, read "
                                               "from the code; blank is refused"))
    if kind == MAJORS:
        keys.append(idents("stages", questions.STAGE, "B<n>",
                           "the builds whose decisions this report declares",
                           required=True, fewest=1))
    return tuple(keys)


def _tables(kind: str) -> tuple[Table, ...]:
    return {DESIGN: (DESIGN_FINDING,), BUILD: (BUILD_FINDING, WAIT, DECISION, SWITCH, LOOK,
                                                DONE_WHEN),
            STEP: (STEP_FINDING, STEP_WAIT), MAJORS: (MAJORS_DECISION,),
            RETRO: (DONE_WHEN,)}[kind]


def _names(kind: str) -> list[str]:
    return [key.name for key in _keys(kind)] + [one.name for one in _tables(kind)]


def _elsewhere(kind: str) -> dict[str, str]:
    """For each key another kind of report has and this one does not, the kinds that
    have it, in words."""
    mine = _names(kind)
    theirs: dict[str, list[str]] = {}
    for other in KINDS:
        for name in _names(other):
            if name not in mine:
                theirs.setdefault(name, []).append(other)
    return {name: f"a {kind} report has none; it is a key of a "
                  f"{' or '.join(kinds)} report" for name, kinds in theirs.items()}


#: The schema of the top of a report's block, by kind. A prepared answer is no report
#: and has no row here.
SCHEMAS: dict[str, Table] = {
    kind: Table("", keys=_keys(kind), tables=_tables(kind), elsewhere=_elsewhere(kind))
    for kind in KINDS}


def empty(kind: str) -> str:
    """The empty block of a report of `kind`, one of `KINDS`: `kind` filled in, every
    other key with an empty value and its comment, and every table once. Raises
    `BadArgument` for a word that is no kind of report."""
    if kind not in SCHEMAS:
        raise BadArgument(f"{kind!r} is no kind of report",
                          f"name one of {', '.join(KINDS)}")
    return datablock.empty(SCHEMAS[kind])


# Reading.

def _schema(kind: str, *, reread: bool) -> Table:
    """The schema a block of `kind` is checked against; for a reread, a build report's
    `switches` may be missing, as a report written before it was asked for has none."""
    table = SCHEMAS[kind]
    if not reread or kind != BUILD:
        return table
    return replace(table, keys=tuple(
        replace(key, required=False) if key.name == "switches" else key
        for key in table.keys))


def read(file: Path | str, *, reread: bool = False) -> ReportBlock:
    """The data block of the report `file`; with `reread`, a build report with no
    `switches` is read too, with none.

    Raises `BadBlock` when the file has no one data block that is TOML, when the block
    does not say which kind of report it is, and when it does not fit that kind: the
    problems of its keys and values first, and once those are right the ones between
    its entries.
    """
    found = datablock.find(file, WHAT)
    data = found.data
    kind = data.get("kind")
    if not isinstance(kind, str) or kind not in SCHEMAS:
        says = _keys(DESIGN)[0]
        if "kind" not in data:
            problem = Problem(found.line, "the block has no `kind`: a report says "
                                          "which kind it is", f"add kind = {says.takes}")
        else:
            problem = Problem(found.line_of("kind"), f"`kind` {says.check(kind)}",
                              f"give kind = {says.takes}")
        raise BadBlock(found.file, WHAT, [problem])
    problems = (datablock.check(found, _schema(kind, reread=reread))
                or _between(found, kind) + _goes_problems(found, kind, reread=reread))
    if problems:
        raise BadBlock(found.file, WHAT, problems)
    return ReportBlock(
        file=found.file, sha256=found.sha256, kind=kind, by=data["by"],
        model=data["model"], verdict=data.get("verdict"), pass_=data.get("pass"),
        design=data.get("design"), stage=data.get("stage"), head=data.get("head"),
        step=data.get("step"), set_mark=data.get("set"),
        stages=tuple(data.get("stages", ())),
        findings=tuple(
            Finding(id=one["id"], severity=one["severity"], state=one["state"],
                    text=one["text"], page=one.get("page"),
                    before=one.get("before", False), picture=one.get("picture"),
                    base=one.get("base"), goes=_goes_of(kind, one),
                    missed=one.get("missed"),
                    **_placed(found, ("finding", number), one))
            for number, one in enumerate(data.get("finding", ()))),
        waits=tuple(
            Wait(id=one["id"], text=one["text"], **_placed(found, ("wait", number), one))
            for number, one in enumerate(data.get("wait", ()))),
        decisions=tuple(
            Decision(id=one["id"], weight=one["weight"], forecloses=one["forecloses"],
                     text=one["text"], stage=one.get("stage"),
                     **_placed(found, ("decision", number), one))
            for number, one in enumerate(data.get("decision", ()))),
        switches=data.get("switches"),
        switch_rows=tuple(
            Switch(id=one["id"], key=one["key"] or None, what=one.get("what") or None,
                   how=one["how"], needs=one["needs"], pick=one.get("pick") or None,
                   **_placed(found, ("switch", number), one))
            for number, one in enumerate(data.get("switch", ()))),
        looks=tuple(
            Look(page=one["page"], saw=one["saw"], **_placed(found, ("look", number), one))
            for number, one in enumerate(data.get("look", ()))),
        done_when=_done_when(found), exists=data.get(exists.KEY),
        **_placed(found, (), data))


def _done_when(found: Found) -> DoneWhen | None:
    one = found.data.get("done_when")
    if one is None:
        return None
    return DoneWhen(answer=one["answer"], ran=one["ran"], saw=one["saw"],
                    until=one.get("until") or None,
                    **_placed(found, ("done_when",), one))


def _goes_of(kind: str, one: dict) -> str | None:
    """Where an open finding of a build or step report goes: its `goes`, or `LEAD` where
    a reread finds none; None for any other finding."""
    if kind not in (BUILD, STEP) or one["state"] != OPEN:
        return None
    return one.get("goes") or LEAD


def _goes_problems(found: Found, kind: str, *, reread: bool) -> list[Problem]:
    """The problems of `goes` in a build or step report whose keys are right: an open
    finding that says none (but on a reread), a `later` on a blocker or a major, and a
    `goes` on a finding that is not open."""
    if kind not in (BUILD, STEP):
        return []
    words = ", ".join(GOES)
    problems: list[Problem] = []
    for number, one in enumerate(found.data.get("finding", ())):
        goes = one.get("goes")
        if one["state"] == OPEN and goes is None and not reread:
            problems.append(Problem(
                found.line_of("finding", number),
                f"the open finding {one['id']} says nowhere it goes",
                f"add goes = one of {words}: fix for a fixer, design for a change to "
                "the design, question for the operator, later for after the build"))
        elif one["state"] != OPEN and goes is not None:
            problems.append(Problem(
                found.line_of("finding", number, "goes"),
                f"the finding {one['id']} is {one['state']} and gives `goes`, which "
                "only an open finding has", "take goes out"))
        elif goes == LATER and one["severity"] in (BLOCKER, MAJOR):
            problems.append(Problem(
                found.line_of("finding", number, "goes"),
                f"the open {one['severity']} {one['id']} goes {LATER}: an open "
                f"{one['severity']} keeps the build from {PUBLISHABLE}, so one left for "
                "later would hold it for ever",
                f"give it goes = one of {FIX}, {GOES_DESIGN}, {GOES_QUESTION}, or lower "
                "its severity where it is minor"))
    return problems


def _placed(found: Found, at: tuple, entry: dict) -> dict:
    return {"line": found.line_of(*at), "lines": found.lines(at, entry)}


def _between(found: Found, kind: str) -> list[Problem]:
    """The problems between the entries of a block whose keys and values are right."""
    data = found.data
    problems: list[Problem] = []
    for name in ("finding", "wait", "decision", "switch"):
        problems += _twice(found, name, data.get(name, ()))
    if kind == BUILD:
        problems += _switch_rows(found)
    for number, decision in enumerate(data.get("decision", ())):
        at = ("decision", number)
        if decision["forecloses"] and decision["weight"] != MAJOR:
            problems.append(Problem(
                found.line_of(*at, "weight"),
                f"the decision {decision['id']} forecloses something and its weight is "
                f"{decision['weight']}: a decision that forecloses is major",
                f'give it weight = "{MAJOR}", or forecloses = false when it rules '
                "nothing out"))
        if kind == MAJORS and decision["stage"] not in data["stages"]:
            problems.append(Problem(
                found.line_of(*at, "stage"),
                f"the decision {decision['id']} is of the stage {decision['stage']}, "
                f"which `stages` does not name ({', '.join(data['stages'])})",
                f"add {decision['stage']} to stages, or give the decision the stage "
                "it was made in"))
    if kind == STEP:
        problems += _of_step(found)
    problems += _missed_problems(found)
    problems += _done_when_problems(found)
    if data.get("verdict") == PUBLISHABLE:
        for number, finding in enumerate(data.get("finding", ())):
            if finding["state"] == OPEN and finding["severity"] in (BLOCKER, MAJOR):
                problems.append(Problem(
                    found.line_of("finding", number),
                    f"the verdict is {PUBLISHABLE} and the finding {finding['id']} is "
                    f"an open {finding['severity']}: the two contradict each other",
                    f'give verdict = "{FOLD_FIRST}", or the finding the state it has '
                    "at what the pass read"))
            elif (kind == BUILD and finding["state"] == OPEN
                  and finding["severity"] == NOTE):
                problems.append(Problem(
                    found.line_of("finding", number),
                    f"the publishable build report leaves the note {finding['id']} "
                    "open",
                    "have the checker mark it no-action and give the reason in the "
                    "report, mark it fixed, or raise its severity"))
    return problems


def _missed_problems(found: Found) -> list[Problem]:
    """A finding that names what the `[[exists]]` rows `missed` and is not major, in
    whatever state."""
    return [Problem(found.line_of("finding", number, "severity"),
                    f"the finding {one['id']} names what the [[exists]] rows missed and "
                    f"is {one['severity']}: an existing feature the block missed is a "
                    f"{MAJOR} finding", f'give it severity = "{MAJOR}"')
            for number, one in enumerate(found.data.get("finding", ()))
            if "missed" in one and one["severity"] != MAJOR]


def _done_when_problems(found: Found) -> list[Problem]:
    """The problems of a `[done_when]` whose keys are right: a wait without `until`,
    `until` without a wait, and a `no` on a publishable report."""
    said = found.data.get("done_when")
    if said is None:
        return []
    at = ("done_when",)
    if said["answer"] == ANSWER_WAIT and not (said.get("until") or "").strip():
        return [Problem(found.line_of(*at, "answer"),
                        f'[done_when] answers "{ANSWER_WAIT}" and gives no `until`',
                        "add until = when it can be answered, in one line")]
    if said["answer"] != ANSWER_WAIT and "until" in said:
        return [Problem(found.line_of(*at, "until"),
                        f"[done_when] answers {said['answer']!r} and gives `until`, "
                        f"which only a {ANSWER_WAIT} has", "take until out")]
    if said["answer"] == ANSWER_NO and found.data.get("verdict") == PUBLISHABLE:
        return [Problem(found.line_of(*at, "answer"),
                        f'[done_when] answers "{ANSWER_NO}" and the verdict is '
                        f"{PUBLISHABLE}: a no is a finding",
                        f'give verdict = "{FOLD_FIRST}" with the finding, or the answer '
                        "the build earns")]
    return []


def _switch_rows(found: Found) -> list[Problem]:
    """The problems of a build report's switches: `none` with rows, `listed` with none,
    and a keyless row or a row of no switch that does not say what it is."""
    data = found.data
    rows = data.get("switch", ())
    said = data.get("switches")
    problems: list[Problem] = []
    if said == NO_SWITCHES and rows:
        problems.append(Problem(
            found.line_of("switches"),
            f'switches = "{NO_SWITCHES}" and the report lists {len(rows)} '
            "[[switch]] row" + ("" if len(rows) == 1 else "s"),
            f'give switches = "{LISTED}", or take the rows out'))
    elif said == LISTED and not rows:
        problems.append(Problem(
            found.line_of("switches"),
            f'switches = "{LISTED}" and the report lists no [[switch]] row',
            f'add a [[switch]] for each, or give switches = "{NO_SWITCHES}" when the '
            "build leaves nothing to do after landing"))
    for number, row in enumerate(rows):
        if (not row["key"] or row["needs"] == "none") and not (row.get("what") or ""):
            why = ("is keyless" if not row["key"] else "says needs = none")
            problems.append(Problem(
                found.line_of("switch", number),
                f"the switch {row['id']} {why} and its `what` is empty",
                "give what = one line: what the switch is, or why it is not a switch"))
    return problems


def _of_step(found: Found) -> list[Problem]:
    """The problems of a step report's block whose keys and values are right: a render
    report's finding with no page, and its `fold-first` verdict with no blocker or major
    open; a report of another step that gives a finding a render key or lists a waiting
    item."""
    data = found.data
    step = data["step"]
    listed = data.get("finding", ())
    problems: list[Problem] = []
    if step != RENDER:
        if "set" in data:
            problems.append(Problem(
                found.line_of("set"),
                f"the report is of the step {step} and gives `set`: `set` names the "
                f"set a {RENDER} report's judge read", "take set out of it"))
        for number, finding in enumerate(listed):
            for name in _RENDER_ONLY:
                if name in finding:
                    problems.append(Problem(
                        found.line_of("finding", number, name),
                        f"the finding {finding['id']} gives `{name}`, and this report "
                        f"is of the step {step}: {_RENDER_ONLY[name]}",
                        f"take {name} out of it"))
        for number, wait in enumerate(data.get("wait", ())):
            problems.append(Problem(
                found.line_of("wait", number),
                f"the waiting item {wait['id']} is listed by a report of the step "
                f"{step}: only a {RENDER} report of a step lists waiting items",
                "take it out; work that needs the operator goes in a report of the "
                "build"))
        return problems
    for number, finding in enumerate(listed):
        if "page" not in finding:
            problems.append(Problem(
                found.line_of("finding", number),
                f"the finding {finding['id']} of a {RENDER} report names no page: each "
                "names the page it was seen on",
                f'add page = "{settings.PAGE_FORM}", the page it was seen on'))
    weighty = [finding for finding in listed if finding["state"] == OPEN
               and finding["severity"] in (BLOCKER, MAJOR)]
    if data.get("verdict") == FOLD_FIRST and not weighty:
        problems.append(Problem(
            found.line_of("verdict"),
            f"the {RENDER} report is {FOLD_FIRST} and leaves no blocker or major open: "
            "a render report sent back owes its re-check through an open finding, and "
            "this one would owe none",
            f'give verdict = "{PUBLISHABLE}", or the finding that sends it back the '
            "severity and the state it has at what the pass read"))
    return problems


def _twice(found: Found, name: str, entries) -> list[Problem]:
    """A problem for each entry of the `[[name]]` list whose id an earlier one has. A
    decision that names its stage is told apart by the two together."""
    first: dict[tuple, int] = {}
    problems = []
    for number, one in enumerate(entries):
        key = (one.get("stage"), one["id"])
        if key in first:
            whose = f" of {one['stage']}" if one.get("stage") else ""
            problems.append(Problem(
                found.line_of(name, number, "id"),
                f"the id {one['id']}{whose} is used twice: a `[[{name}]]` on line "
                f"{found.line_of(name, first[key])} has it too",
                f"give each `[[{name}]]` an id of its own"))
        else:
            first[key] = number
    return problems


__all__ = ["WHAT", "DESIGN", "BUILD", "STEP", "MAJORS", "RETRO", "KINDS", "PUBLISHABLE",
           "FOLD_FIRST", "VERDICTS", "FULL", "RECHECK", "DRIFT", "BLOCKER", "MAJOR",
           "MINOR", "NOTE", "SEVERITIES", "OPEN", "FIXED", "NO_ACTION", "STATES",
           "WEIGHTS", "ANSWER_YES", "ANSWER_NO", "ANSWER_WAIT", "ANSWERS", "DONE_WHEN",
           "DoneWhen", "FINDING_ID", "WAIT_ID", "DECISION_ID", "SWITCH_ID", "SWITCH_KEY",
           "LISTED", "NO_SWITCHES", "SWITCHES", "NEEDS", "PICKS", "HEAD", "SET_MARK",
           "STEP_NAME", "RENDER", "FIX", "GOES_DESIGN", "GOES_QUESTION", "LATER", "GOES",
           "LEAD", "BUILD_FINDING", "DESIGN_FINDING",
           "Finding", "Wait", "Decision", "Look", "Switch", "ReportBlock", "FINDING",
           "STEP_FINDING", "WAIT", "STEP_WAIT", "DECISION", "LOOK", "SWITCH", "MAJORS_DECISION",
           "SCHEMAS", "empty", "read"]
