"""A child session's report: its duty, its candidate and its check, its Stop, and the log.

A launcher that starts a session as a child of another, or for a caller, stamps it with
`MOXI_TURNS_REPORT` (`REPORT_ENV`), one JSON object (`Duty`): the child's name, its
target (`parent` or `caller`), the parent's session id (a `caller` target's is optional),
the first invocation's id (`invocations`), the grant id of its granted sender, the
report's format (`fields`, `references`, `checklist`), `tries`, the nothing-found text and
switch, whether it streams findings (`stream_findings`) and groups them by topic
(`group_by_topic`), what its time limit does (`at_limit`) and the sender whose steer its
stop awaits (`await_by`).
The child's endpoint then owes its target one report for that invocation, and is the one
place it is accepted:

- The agent sends it with `moxi turns report`, which hands the text to its own session's
  endpoint. The endpoint keeps it as the invocation's **candidate**, replacing an earlier
  one, and answers that it is held and checked when the agent stops (`HELD`; a Claude
  Code fork is also told to end with one word, `HELD_ONE_WORD`); nothing goes anywhere
  yet. The first candidate after a steer that carried a prompt the person typed (`steer`
  with `restart_limit`) is answered `HELD_AFTER_PROMPT` instead: search for it if that is
  not done, and send a new report. With no invocation open the command is refused
  `no-report-owed`.
- The candidate's check (`check`) starts at once, on the reporter's one check thread,
  outside every lock. Its verdict is kept with the candidate it was made for, with how
  long it took (`check_ms`). A newer candidate makes a running check's verdict stale: it
  is dropped when it lands, and the thread checks the newest candidate next. When a
  verdict lands, and when a newer candidate is held, the reporter calls the `wake` its
  endpoint gave it, so a Stop waiting on a verdict reads the current one at once.
- For a parent target the candidate is also written as the invocation's **held copy**
  (`held_copy`), before the hand-in answers, and rewritten with its verdict when that
  lands; a stale verdict writes nothing. A report a Stop accepts as it is at the time
  limit has its cut line written into the copy before it is posted. Only the first
  hold creates the copy; every later write replaces it only while it is there, so a
  copy the parent removed is never written again. One lock of the reporter's own orders
  every write of the copy. A write that fails is logged (`report.copy-failed`) and the
  hand-in still answers `HELD`.
- With `stream_findings` true, `moxi turns report --finding` posts one unchecked finding
  through the route's `finding` call. It changes no candidate, try or invocation state.
- With `group_by_topic` true as well, the child first names two or three topics
  (`--topics "A, B"`, posted as `Topics: A, B`); each finding then names one of them
  (`--topic A`) and is posted under the line `Topic A:`, and a finished topic gets one
  done line (`--topic A --done`, posted as `Topic A is done`). A finding before the
  topics, with no topic or an unnamed one, or on a done topic, a second done line and a
  second naming are refused, each naming the step it misses. `group_by_topic` is read
  only with `stream_findings` true.
- At each Stop of the main loop, before the `stop` listeners and the session's stop
  handler, the endpoint takes the candidate's verdict (`judge`), waiting for a running
  check within the Stop's own bound. While refusals are left (`tries`) a failing
  candidate refuses the stop with the reason, on a second try too. One that passes is
  announced to the parent's endpoint (`report.accepted`); on `in-flight` it is posted
  through the report route under the child's granted sender, and a post the route
  refuses is told to the parent as `undeliverable`; only then does the stop pass. A
  nothing-found answer with delivery off is told as `nothing-found`, and the last try's
  failure as `failed`, each answered before the stop passes.
- A check still running at the Stop's bound refuses it `CHECKING`, not counted when a
  seconds run limit is stamped and counted against `tries` when none is; the Stop that
  would end the invocation `failed` for spent tries ends it `unchecked` instead. Past
  the run limit's seconds a Stop no longer refuses for a running check: `as-is` accepts
  the candidate as it is, and `checked` ends the invocation `unchecked`.
- A **checklist** (`checklist`) names headings the report must answer, each a built-in
  item by its name (`BUILT_IN_ITEMS`) or `Heading: what to check`. Under each heading the
  report has one line per item, `- <item>: <mark>`, the mark one of `MARKS`, or the single
  line `- none`; the check refuses a candidate with a heading missing or a line unmarked.
- The endpoint decides the Stop and admits steers from other sessions under one lock.
  Every such steer taken in the turn the fork has not seen is quoted to it once, refusing
  the Stop without counting against `tries`: one taken after the candidate was kept, or
  not yet confirmed by the harness when it was, or, with no candidate, any not quoted yet.
  A quote that holds a prompt the person typed asks for the search too. Neither does once
  the run limit refuses the turn's tools, nor for a steer the harness did not take.
  A Stop let through marks the turn ending before the parent is told, and every later
  steer is refused `idle`, as is every steer from another session once the turn has run
  past its run limit's seconds (`run_limit`).
- `await_by` names a steer sender: the check refuses a held candidate that would
  otherwise pass, not counting, until the turn has taken a steer from it (`AWAITING`);
  with no candidate `NOT_SENT` answers first, and the check's own refusal of a
  candidate comes before `AWAITING` and counts against `tries` as any refusal of the
  check does (`at_limit`, below). The endpoint first waits for the
  steer, only while `AWAITING` would be the Stop's sole refusal (`waits_for_reply`): up
  to `report.await_wait_ms` past the Stop's own wait, on a harness that can steer, or
  within the Stop's own wait when that is 0. A steer the fork has not seen ends the
  wait at once. The wait ends at the run limit's seconds, after which the check runs
  without it.
- `at_limit` `as-is`: refusals before the run limit's seconds don't count against
  `tries`. Once the turn passes them, the endpoint steers `LIMIT_LINE` into it once, and
  the next Stop accepts the candidate as it is, headed by a line saying what it left
  unmarked (`cut_line`); with no candidate the Stop is refused once (`SEND_NOW`) and the
  next one ends the invocation `failed` (`NO_REPORT_BY_LIMIT`). With no seconds limit
  stamped, these refusals and the await's count against `tries` as any refusal does.
- A candidate its Stop never decided is settled without one: when the turn ends with
  the candidate held (`settle_held`, once its verdict is in) and when the endpoint ends
  (`gone`, at once). A candidate that would pass (its check passed or found nothing, no
  steer left unseen, the awaited steer taken or none awaited) is accepted as at a Stop;
  any other is told to the parent as `unchecked`, its reason naming what held it. An
  invocation the child's endpoint has neither announced nor ended when its endpoint ends,
  with no candidate, is told to the parent as `child-gone`.
- A child that lives with its parent takes each later brief as a turn of its own, handed
  in carrying that firing's invocation (`deliver` with `invocation`). The endpoint puts
  the duty line ahead of the brief, and when that turn starts the duty moves to the new
  invocation (`Reporter.move`), with a fresh candidate and tries; the earlier one has
  ended by then, or ends `failed` as the duty moves.

A child reporting to its **caller** keeps its invocation itself: nothing travels. At the
Stop an accepted report is written as the invocation's kept end, with its text, before the
stop passes; a nothing-found answer with delivery off and the last try's failure are
written as that end with no text, an `unchecked` end with the candidate headed by its
`unchecked_line`, and an invocation still open with no candidate when the endpoint ends as
`child-gone`. A caller's invocation keeps no held copy. The endpoint writes it through
the `keep` it gives the `Reporter`, into turns' kept ends (`kept.py`) under the
invocation's id, where the caller reads it with `turns.kept_report` and removes it with
`turns.ack`.

A **report route** carries an accepted report to its target. A module registers one in the
entry point group `moxi.turns.report_routes` (`ROUTES_GROUP`), named by the route
(`session`: to a parent session), whose target is an object with two calls:

- `claim(grant: str) -> str`: the credential for the grant, answered to its first claim
  only; raises when refused;
- `deliver(claim: str, invocation: str, text: str) -> str | None`: posts the report to the
  grant's recipient at once, carrying the invocation id; None when posted, else the
  refusal's reason. It may raise, which counts as a refusal.
- `finding(claim: str, invocation: str, text: str) -> str | None`: the same post marked as
  a finding. A route without this call takes reports but refuses findings.

A **reference kind** says which references in a report must point to something real. turns
ships `path` (a backticked token holding a `/` or `\\`, real when that file or folder
exists, relative to the child's directory); a module registers more in
`moxi.turns.reference_kinds` (`KINDS_GROUP`), named by the kind, whose target is an
object with `pattern` (a regular expression whose first group, or whole match, is the
reference) and `resolve(reference: str, cwd: str) -> bool`.

Every report's outcome is logged for the child session, and every end of an invocation
is appended to turns' `reports` store (`STATE/turns/reports.jsonl`) once, as one row with
the end (`outcome`), its reason, who sent it (`by`) and how long the check took
(`check_ms`, once one finished). The child writes `passed` after its post, `late`,
`parent-gone`, and an end it sent (`CHILD_ROW_ENDS`) once the parent's answer says it was
taken as sent, with the tries it took; for a caller it writes every end, `child-gone` and
`unchecked` included. The parent's endpoint writes every other end its invocations take
(`child-gone`, `unchecked`, `capped`, `no-word`, `superseded`, the flight bound's
`undeliverable`, a held copy's `passed` and the rest). `record` writes no second `passed`
row for an invocation. `moxi turns reports` lists a session's children's outcomes.
"""

from __future__ import annotations

import json
import logging
import os
import re
import threading
import time
from collections.abc import Callable, Iterable, Mapping
from dataclasses import asdict, dataclass, field, replace
from pathlib import Path
from typing import Any

from moxi import files
from moxi.paths import Layout

from . import held_copy, invocations

log = logging.getLogger("moxi.turns.report")

#: This process's threads queue here for the store's `passed` lock, which a process takes
#: once.
_passed_gate = threading.Lock()

MODULE = "turns"
#: The variable a launcher stamps a reporting child with.
REPORT_ENV = "MOXI_TURNS_REPORT"
ROUTES_GROUP = "moxi.turns.report_routes"
KINDS_GROUP = "moxi.turns.reference_kinds"
#: The route a session child reporting to its parent posts through.
SESSION_ROUTE = "session"
#: The targets this turns serves.
TARGETS = ("parent", "caller")
#: The answer to a candidate, and the refusal with no invocation open.
HELD = "report held: the check runs when you stop. Stop now."
#: The answer to a Claude Code fork's candidate (`Reporter.end_in_one_word`).
HELD_ONE_WORD = "report held: the check runs when you stop. End with one word."
#: The answers to the first candidate after a prompt the person typed was steered in: to
#: any child's, and to a Claude Code fork's.
HELD_AFTER_PROMPT = (
    "report held: the check runs when you stop. The person's next prompt reached you while "
    "you worked. If you have not searched for it, do that now and send a new report; else "
    "stop now.")
HELD_AFTER_PROMPT_ONE_WORD = HELD_AFTER_PROMPT.replace("stop now.", "end with one word.")
#: The answer after a finding was posted.
FINDING_SENT = "finding sent"
#: The fewest and most topics a child grouping findings by topic names.
TOPICS_MIN, TOPICS_MAX = 2, 3
#: The most a topic's name may hold, in characters.
TOPIC_NAME_MAX_CHARS = 80
#: The answers after the topics were named and after a topic's done line was posted.
TOPICS_NAMED = "topics named"
TOPIC_DONE = "topic done"
NO_REPORT_OWED = "no-report-owed"
#: The refusal of a stop with no candidate.
NOT_SENT = "no report sent: run moxi turns report"
#: What the refusal of a stop adds when the steers it quotes hold a prompt the person
#: typed: with a candidate held, and with none.
QUOTED_PROMPT = ("The person's next prompt is among these. If you have not searched for it, "
                 "do that now and send a new report; else stop again.")
QUOTED_PROMPT_NO_REPORT = ("The person's next prompt is among these. If you have not "
                           "searched for it, do that before you report.")
#: The outcomes the log records.
OUTCOMES = ("passed", "nothing-found", "failed", "undeliverable", "unchecked", "late",
            "parent-gone", "child-gone")
#: The store.
REPORTS_FILE = "reports.jsonl"
#: The lock file beside the store that a `passed` row's write takes, how long that write
#: waits for it in seconds, and how many of the store's last rows it reads for a `passed`
#: row of the same invocation.
PASSED_LOCK = "reports.passed.lock"
PASSED_LOCK_WAIT_S = 1.0
PASSED_TAIL = 500
#: Who an outcome row the child writes says ended the invocation.
BY_CHILD = "child"
#: The ends a child sends to its parent whose outcome row the child writes, once the
#: parent's answer says it took the end as sent; the parent writes the row of every
#: other end its table takes.
CHILD_ROW_ENDS = ("failed", "nothing-found", "undeliverable")
#: The most a candidate may hold, in characters.
TEXT_MAX = 200_000
#: The JSON-RPC code a parent's endpoint too old for a call answers it with.
METHOD_NOT_FOUND = -32601
#: The default refusals a stop may make before the report fails.
DEFAULT_TRIES = 3
#: The marks a checklist item line takes, case ignored.
MARKS = ("true", "false", "no record", "not applicable")
#: The checklist items turns ships, by the name a duty's `checklist` gives each.
BUILT_IN_ITEMS = {
    "assumptions": "Assumptions: each assumption the main agent's replies and asks make",
    "claims": "Claims: each claim the person's own prompts make about work, state or records",
}
#: What a stop does once the turn passes its run limit's seconds: check as before, or
#: accept the report as it is.
AT_LIMIT = ("checked", "as-is")
#: How often a wait for a verdict reads the state again, past the wakes it gets.
VERDICT_STEP_S = 0.5
#: The refusal of a stop while the candidate's check still runs.
CHECKING = "your report is still being checked; stop again"
#: The reasons an invocation ends `unchecked` at a Stop: past the run limit under
#: `checked`, and with its tries spent and no seconds limit.
CHECK_UNFINISHED_BY_LIMIT = "its check had not finished by the time limit"
CHECK_UNFINISHED = "its check had not finished"
#: Why a settled candidate had no Stop decision.
TURN_ENDED_FIRST = "its turn ended before its Stop answered"
SESSION_ENDED = "its session ended"
#: Why a held copy the parent placed had no Stop decision, past the child's own ends: its
#: invocation's life bound, or its prompt hold's cap, passed first.
LIFE_BOUND_PASSED = "its life bound passed"
HOLD_CAP_PASSED = "its hold's cap passed"
#: The reason an `unchecked` end the child sent ends `failed` when its held copy is gone.
COPY_MISSING = "its report was not settled and its held copy is missing"
#: The refusal of a stop while no steer from `await_by` has come.
AWAITING = ("the main agent's reply has not reached you yet; keep checking the record and "
            "stop again")
#: The line steered into the turn once it passes its run limit's seconds, under `as-is`.
LIMIT_LINE = ("[turns: the time limit is reached. Send your final report now with "
              "`moxi turns report`, then stop; it is accepted as it is.]")
#: The line added to a steer that starts the run limit's seconds again.
LIMIT_RESTARTED_LINE = "[turns: your time limit starts again now: you have {seconds} s.]"
#: The refusal of a stop with no candidate past the limit, under `as-is`, once.
SEND_NOW = ("the time limit is reached: send your final report now with `moxi turns "
            "report`, then stop; it is accepted as it is")
#: The reason an invocation ends `failed` with no candidate past the limit.
NO_REPORT_BY_LIMIT = "no report by the time limit"


class DutyError(ValueError):
    """A `MOXI_TURNS_REPORT` value turns cannot read."""


@dataclass(frozen=True)
class Duty:
    """What one reporting child owes, as its launcher stamped it."""

    child: str
    #: The parent's session id; None for a `caller` target launched with no parent.
    parent: str | None
    invocation: str
    target: str = "parent"
    grant: str | None = None
    fields: tuple[str, ...] = ()
    references: tuple[str, ...] = ()
    tries: int = DEFAULT_TRIES
    nothing_found: str = ""
    deliver_nothing_found: bool = False
    checklist: tuple[str, ...] = ()
    at_limit: str = "checked"
    await_by: str | None = None
    stream_findings: bool = False
    group_by_topic: bool = False

    @property
    def by_topic(self) -> bool:
        """Whether findings are grouped by topic: `group_by_topic` is read only with
        `stream_findings` on."""
        return self.stream_findings and self.group_by_topic

    def stamp(self) -> str:
        """The value of `MOXI_TURNS_REPORT` for this duty. `checklist`,
        `stream_findings`, `group_by_topic`, `at_limit` and `await_by` are left out at
        their defaults."""
        raw = asdict(self)
        raw["fields"], raw["references"] = list(self.fields), list(self.references)
        raw["checklist"] = list(self.checklist)
        for key, default in (("checklist", []), ("stream_findings", False),
                             ("group_by_topic", False), ("at_limit", "checked"),
                             ("await_by", None)):
            if raw[key] == default:
                del raw[key]
        return json.dumps(raw, separators=(",", ":"))


def read_duty(env: Mapping[str, str]) -> Duty | None:
    """The duty `env` stamps, or None when it stamps none. Raises `DutyError`."""
    raw = env.get(REPORT_ENV)
    if not raw:
        return None
    try:
        data = json.loads(raw)
    except ValueError as exc:
        raise DutyError(f"{REPORT_ENV} is not JSON: {exc}") from None
    if not isinstance(data, dict):
        raise DutyError(f"{REPORT_ENV} is a JSON object")

    def text(key: str, *, optional: bool = False) -> str | None:
        value = data.get(key)
        if value is None and optional:
            return None
        if not isinstance(value, str) or not value:
            raise DutyError(f"{REPORT_ENV}: {key} is a non-empty string")
        return value

    def names(key: str) -> tuple[str, ...]:
        value = data.get(key, [])
        if not isinstance(value, list) or not all(isinstance(v, str) and v for v in value):
            raise DutyError(f"{REPORT_ENV}: {key} is a list of names")
        return tuple(value)

    target = text("target")
    if target not in TARGETS:
        raise DutyError(f"{REPORT_ENV}: target {target!r} is not served; use "
                        + ", ".join(TARGETS))
    try:
        invocation = invocations.check_id(data.get("invocation"))
    except ValueError as exc:
        raise DutyError(f"{REPORT_ENV}: {exc}") from None
    tries = data.get("tries", DEFAULT_TRIES)
    if isinstance(tries, bool) or not isinstance(tries, int) or tries < 1:
        raise DutyError(f"{REPORT_ENV}: tries is a whole number of at least 1")
    nothing = data.get("nothing_found", "")
    deliver = data.get("deliver_nothing_found", False)
    if not isinstance(nothing, str) or not isinstance(deliver, bool):
        raise DutyError(f"{REPORT_ENV}: nothing_found is text and deliver_nothing_found "
                        "true or false")
    parent = text("parent", optional=target == "caller")
    checklist = names("checklist")
    for entry in checklist:
        try:
            checklist_item(entry)
        except ValueError as exc:
            raise DutyError(f"{REPORT_ENV}: {exc}") from None
    at_limit = data.get("at_limit", "checked")
    if at_limit not in AT_LIMIT:
        raise DutyError(f"{REPORT_ENV}: at_limit is one of " + ", ".join(AT_LIMIT))
    stream_findings = data.get("stream_findings", False)
    if not isinstance(stream_findings, bool):
        raise DutyError(f"{REPORT_ENV}: stream_findings is true or false")
    group_by_topic = data.get("group_by_topic", False)
    if not isinstance(group_by_topic, bool):
        raise DutyError(f"{REPORT_ENV}: group_by_topic is true or false")
    return Duty(child=text("child"), parent=parent, invocation=invocation,
                target=target, grant=text("grant", optional=True), fields=names("fields"),
                references=names("references"), tries=tries, nothing_found=nothing,
                deliver_nothing_found=deliver, checklist=checklist,
                stream_findings=stream_findings, group_by_topic=group_by_topic,
                at_limit=at_limit,
                await_by=text("await_by", optional=True))


def duty_line(duty: Duty) -> str:
    """The start line telling the agent its report duty: `duty_text` in turns' brackets."""
    return f"[turns: {duty_text(duty)}]"


def duty_text(duty: Duty) -> str:
    """The report duty's one text, without brackets; `duty_line` and a Claude Code fork's
    start note each carry it whole."""
    parts = [f"you are the child {duty.child!r}. Before you stop, run exactly "
             "`moxi turns report \"<text>\"`; this command is admitted even if another "
             "shell call was refused. Put the report in one double-quoted argument; an "
             "apostrophe needs no escape. Backslash-escape each backslash, dollar sign, "
             "backtick or double quote inside it. It answers that the report is held: the "
             "check runs when you stop, so stop without sending it again. A report that "
             "fails refuses your stop with the reason; fix it and send it again."]
    if duty.fields:
        parts.append("It must hold a line starting with each of: "
                     + ", ".join(f"`{f}:`" for f in duty.fields) + ".")
    if duty.references:
        parts.append("Its references of these kinds must point to something real: "
                     + ", ".join(duty.references) + ".")
    if duty.checklist:
        marks = ", ".join(MARKS[:-1]) + f" or {MARKS[-1]}"
        items = "; ".join(f"`{h}:` {w}" for h, w in map(checklist_item, duty.checklist))
        parts.append("It must hold a checklist: for each heading, a line `Heading:` and "
                     "under it one line per item, `- <item>: <mark>`, the mark one of "
                     f"{marks}. Mark an item not applicable when there is no logical way "
                     "to look into it, and write `- none` alone under a heading with no "
                     f"items. The headings: {items}.")
    if duty.stream_findings:
        parts.append("Send each finding as you get it with `moxi turns report --finding "
                     "\"<text>\"`; findings are sent at once and are not checked.")
    if duty.by_topic:
        parts.append("Group your findings by topic. First name your two or three topics "
                     "with `moxi turns report --topics \"A, B, C\"`. Then send each "
                     "finding under one of them with `moxi turns report --finding "
                     "\"<text>\" --topic \"A\"`, and when a topic is finished send its "
                     "one done line with `moxi turns report --topic \"A\" --done`; the "
                     "main agent may act on a topic once it is done. A finding before "
                     "the topics are named, with no topic or an unnamed one, or on a "
                     "done topic is refused.")
    if duty.await_by:
        parts.append("Your stop is refused until the main agent's reply has reached you.")
    if duty.at_limit == "as-is":
        parts.append("When your time limit is reached you are told to send your final "
                     "report at once; it is then accepted as it is.")
    if duty.nothing_found:
        parts.append(f"If you found nothing, report exactly {duty.nothing_found!r}.")
    return " ".join(parts)


def checklist_item(entry: str) -> tuple[str, str]:
    """A checklist entry's heading and what it asks: a built-in item by its name, or
    `Heading: what to check`. Raises `ValueError`."""
    heading, sep, what = BUILT_IN_ITEMS.get(entry, entry).partition(":")
    if not sep or not heading.strip() or not what.strip():
        raise ValueError(f"checklist entry {entry!r} is a built-in item ("
                         + ", ".join(BUILT_IN_ITEMS) + ") or 'Heading: what to check'")
    return heading.strip(), what.strip()


_MARKED = re.compile(r"^[-*]\s+.+?:\s*(?:" + "|".join(MARKS).replace(" ", r"\s+")
                     + r")(?:\s*$|\s*[-\u2013\u2014,;:.(])", re.IGNORECASE)


def checklist_unmarked(text: str, checklist: Iterable[str]) -> list[tuple[str, str]]:
    """Each heading of `checklist` that `text` leaves unanswered, with why, in order."""
    lines = text.splitlines()
    out = []
    for entry in checklist:
        heading, _ = checklist_item(entry)
        reason = _heading_unmarked(lines, heading)
        if reason is not None:
            out.append((heading, reason))
    return out


def _heading_unmarked(lines: list[str], heading: str) -> str | None:
    key = f"{heading.casefold()}:"
    start = next((i for i, line in enumerate(lines)
                  if line.strip().lstrip("#").strip().casefold().startswith(key)), None)
    if start is None:
        return f"missing checklist heading: {heading}:"
    items: list[str] = []
    for line in lines[start + 1:]:
        stripped = line.strip()
        if not stripped:
            if items:
                break
            continue
        if not stripped.startswith(("-", "*")):
            break
        items.append(stripped)
    if not items:
        return (f"checklist heading {heading}: has no item lines; write one "
                "`- <item>: <mark>` line per item, or `- none`")
    if len(items) == 1 and items[0][1:].strip().casefold() == "none":
        return None
    for item in items:
        if not _MARKED.match(item):
            return (f"checklist heading {heading}: unmarked line: {item} (put the "
                    "mark last on the line: `- <item>: <mark>`, the mark one of "
                    + ", ".join(MARKS) + ")")
    return None


# -- reference kinds ------------------------------------------------------------------


@dataclass(frozen=True)
class Kind:
    name: str
    pattern: re.Pattern
    resolve: Callable[[str, str], bool]


def _path_real(reference: str, cwd: str) -> bool:
    path = Path(reference)
    if not path.is_absolute():
        path = Path(cwd) / path
    try:
        return path.exists()
    except OSError:
        return False


#: turns' own kind: a backticked token holding a `/` or `\`.
PATH = Kind("path", re.compile(r"`([^`\s]*[/\\][^`\s]*)`"), _path_real)


def kinds(entries: Iterable | None = None) -> dict[str, Kind]:
    """`path` and every kind a module registers; one that cannot load is logged and
    left out. `entries`, each with `.name` and `.load()`, stand in for the group."""
    if entries is None:
        from moxi import modules

        entries = modules.extensions(KINDS_GROUP)
    found = {PATH.name: PATH}
    for ep in entries:
        if ep.name in found:
            log.warning("reference kind %r is registered twice; the first is kept", ep.name)
            continue
        try:
            obj = ep.load()
            found[ep.name] = Kind(ep.name, re.compile(obj.pattern), obj.resolve)
        except Exception as exc:
            log.warning("reference kind %r cannot load: %s", ep.name, exc)
    return found


def route(name: str = SESSION_ROUTE, entries: Iterable | None = None) -> Any | None:
    """The report route registered as `name`, or None (logged) when none loads."""
    if entries is None:
        from moxi import modules

        entries = modules.extensions(ROUTES_GROUP)
    chosen = [ep for ep in entries if ep.name == name]
    if len(chosen) != 1:
        log.info("report route %r: %d registered", name, len(chosen))
        return None
    try:
        return chosen[0].load()
    except Exception as exc:
        log.warning("report route %r cannot load: %s", name, exc)
        return None


# -- the check --------------------------------------------------------------------------


@dataclass(frozen=True)
class Verdict:
    """`passed`, `nothing-found` or `refused`, with the refusal's reason; `checking`
    while the candidate's check has not landed (`Reporter.judge`)."""

    verdict: str
    reason: str | None = None


def check(text: str | None, duty: Duty, cwd: str, known: Mapping[str, Kind]) -> Verdict:
    """The format check of a candidate."""
    if text is None or not text.strip():
        return Verdict("refused", NOT_SENT)
    if duty.nothing_found and text.strip() == duty.nothing_found.strip():
        return Verdict("nothing-found")
    lines = [line.strip() for line in text.splitlines()]
    for name in duty.fields:
        if not any(line.startswith(f"{name}:") for line in lines):
            return Verdict("refused", f"missing field: {name}")
    for name in duty.references:
        kind = known.get(name)
        if kind is None:
            return Verdict("refused", f"{name} reference kind is not installed")
        for match in kind.pattern.finditer(text):
            ref = match.group(1) if match.groups() else match.group(0)
            try:
                real = bool(kind.resolve(ref, cwd))
            except Exception as exc:
                log.info("reference kind %s failed on %r: %s", name, ref, exc)
                real = False
            if not real:
                return Verdict("refused", f"{name} reference not found: {ref}")
    for _heading, reason in checklist_unmarked(text, duty.checklist):
        return Verdict("refused", reason)
    return Verdict("passed")


def cut_line(text: str | None, duty: Duty, verdict: Verdict, *, awaited: bool) -> str | None:
    """The line that heads a report accepted as it is at the time limit: what it left
    unmarked, that its check had not finished, and that the awaited reply had not come.
    None when the report passes."""
    notes = []
    unmarked = [h for h, _ in checklist_unmarked(text or "", duty.checklist)]
    if unmarked:
        notes.append("unmarked: " + ", ".join(unmarked))
    elif verdict.verdict == "refused" and verdict.reason:
        notes.append(verdict.reason)
    if verdict.verdict == "checking":
        notes.append(CHECK_UNFINISHED)
    if duty.await_by and not awaited:
        notes.append("the main agent's reply had not reached it")
    if not notes:
        return None
    return "[turns: cut at the time limit and accepted as it is; " + "; ".join(notes) + "]"


def unchecked_line(child: str, reason: str | None) -> str:
    """The line that heads a report placed without its check settled."""
    return (f"[turns: unchecked: {child}'s report was placed without its check settled: "
            f"{reason or CHECK_UNFINISHED}]")


def verdict_text(verdict: str | None, reason: str | None) -> str:
    """What a candidate's check found, as an `unchecked` reason says it."""
    if verdict in ("passed", "nothing-found"):
        return "its check passed"
    if verdict == "refused":
        return f"its check refused it: {reason}" if reason else "its check refused it"
    return CHECK_UNFINISHED


# -- the log ------------------------------------------------------------------------------


def store_path(env: Mapping[str, str] | None = None) -> Path:
    return Layout(MODULE).state_dir(env) / REPORTS_FILE


def record(outcome: dict[str, Any], env: Mapping[str, str] | None = None) -> None:
    """Append one outcome to the store; a write that fails is logged.

    A `passed` row is written under the store's lock (`PASSED_LOCK`, shared by every
    process that writes the store), and not at all when one of the store's last
    `PASSED_TAIL` rows is a `passed` row for the same invocation: that is logged
    `report.passed-twice`, and the first row stays. A wait for the lock past
    `PASSED_LOCK_WAIT_S` writes the row as any other, logged. Every other row is appended
    with no lock and no read."""
    try:
        path = store_path(env)
        path.parent.mkdir(parents=True, exist_ok=True)
        if outcome.get("outcome") == "passed" and _record_passed(path, outcome):
            return
        files.append_record(path, outcome)
    except OSError as exc:
        log.warning("recording a report outcome failed: %s", exc)


def _record_passed(path: Path, outcome: dict[str, Any]) -> bool:
    """Write a `passed` row under the store's lock unless the invocation has one; whether
    it was settled here. False when the lock could not be taken in time (logged), so the
    caller writes it as any other row."""
    started = time.monotonic()
    if not _passed_gate.acquire(timeout=PASSED_LOCK_WAIT_S):
        log.warning("report.passed-unlocked invocation=%s: the store's lock was not free "
                    "in %g s; the row is written as it is", outcome.get("invocation"),
                    PASSED_LOCK_WAIT_S)
        return False
    try:
        left_s = max(0.0, PASSED_LOCK_WAIT_S - (time.monotonic() - started))
        try:
            with files.lock(path.with_name(PASSED_LOCK), timeout_s=left_s):
                invocation = outcome.get("invocation")
                if any(isinstance(row, dict) and row.get("outcome") == "passed"
                       and row.get("invocation") == invocation
                       for row in files.read_records(path, tail=PASSED_TAIL)):
                    log.info("report.passed-twice invocation=%s by=%s: a passed row is "
                             "recorded already; this one is not written", invocation,
                             outcome.get("by"))
                    return True
                files.append_record(path, outcome)
                return True
        except files.LockTimeout as exc:
            log.warning("report.passed-unlocked invocation=%s: %s; the row is written as "
                        "it is", outcome.get("invocation"), exc)
            return False
    finally:
        _passed_gate.release()


def outcomes(parent: str | None = None, *, env: Mapping[str, str] | None = None) \
        -> list[dict[str, Any]]:
    """The recorded outcomes, oldest first: of `parent`'s children, or all."""
    path = store_path(env)
    if not path.exists():
        return []
    return [r for r in files.read_records(path)
            if isinstance(r, dict) and (parent is None or r.get("parent") == parent)]


# -- the child's side -------------------------------------------------------------------


class NoReportOwed(Exception):
    """A candidate with no invocation open."""


@dataclass
class _State:
    candidate: str | None = None
    refusals: int = 0
    #: `open`, `announced` (its acceptance was sent) or `ended` (owes nothing more).
    state: str = "open"
    claim: str | None = None
    claim_tried: bool = False
    stops: int = 0
    lock: threading.Lock = field(default_factory=threading.Lock)
    #: Each steer from another session taken while the invocation is open, by delivery
    #: id: its sender and text, in the order taken.
    steers: dict[str, tuple[str | None, str]] = field(default_factory=dict)
    #: The steers the harness confirmed, and those the fork has seen: confirmed before
    #: the candidate was kept, or quoted in a refusal.
    confirmed: set[str] = field(default_factory=set)
    seen: set[str] = field(default_factory=set)
    #: The steers that carried a prompt the person typed, and those of them no candidate's
    #: answer has named yet. One the harness did not take leaves both.
    prompts: set[str] = field(default_factory=set)
    prompts_unanswered: set[str] = field(default_factory=set)
    #: A steer from `await_by` was taken.
    awaited: bool = False
    #: Past the limit with no candidate, the stop was refused once (`SEND_NOW`).
    asked_now: bool = False
    #: The topics named for this invocation, as named, and those with a done line.
    topics: tuple[str, ...] = ()
    done: set[str] = field(default_factory=set)
    #: The holds taken so far: the candidate's count, which its verdict carries.
    count: int = 0
    #: When the current candidate was held (`time.time()`).
    held_at: float = 0.0
    #: The invocation's end has been told or kept, its row written (`wait_settled`).
    finished: bool = False
    #: The current candidate's verdict and how long its check took, once it landed.
    verdict: Verdict | None = None
    #: A held copy was written for this invocation: later writes only replace it, so
    #: one the parent removed is never written again.
    copied: bool = False
    check_ms: int | None = None


class Reporter:
    """One reporting child's duty, kept by its endpoint.

    `parent()` returns a client `Session` on the parent's endpoint or None; `route` the
    report route or None; `kinds` the reference kinds. Tests pass their own. For a
    `caller` target `keep(end, reason, text)` writes the invocation's kept end, raising
    `OSError` when it can't; the endpoint gives it, and a target with no `keep` keeps
    nothing (logged). `wake()` is called, with none of the reporter's locks held, when a
    verdict lands and when a newer candidate is held: the endpoint wakes what waits on
    its condition."""

    def __init__(self, duty: Duty, *, cwd: str, session: Callable[[], str | None],
                 parent: Callable[[], Any] | None = None, route_obj: Any = "load",
                 known: Mapping[str, Kind] | None = None,
                 env: Mapping[str, str] | None = None,
                 keep: Callable[[str, str | None, str | None], None] | None = None,
                 limit_s: float = 0, wake: Callable[[], None] | None = None):
        self.duty = duty
        #: The turn's run limit in seconds, 0 for none: `await_by`'s wait ends there, and
        #: `at_limit` acts there.
        self.limit_s = limit_s
        self.cwd = cwd
        self._session = session
        self._parent = parent or self._find_parent
        self._keep = keep
        self._route = None if duty.target == "caller" else \
            route(SESSION_ROUTE) if route_obj == "load" else route_obj
        self._known = known if known is not None else kinds()
        self._env = env
        #: The environment the held copy's folder is read from, fixed now, so a copy's
        #: writes all reach one folder.
        self._copy_env = dict(os.environ) if env is None else env
        self._s = _State()
        #: A candidate's answer asks for a one-word close (`end_in_one_word`).
        self._one_word = False
        #: Serializes `move`, which the prompt and the turn's start may both ask.
        self._moving = threading.Lock()
        self._wake = wake
        #: Signalled under the state lock when a verdict lands, a candidate is held or
        #: the invocation is decided.
        self._state_cond = threading.Condition(self._s.lock)
        #: Orders every write of the held copy; taken by those writes and nothing else,
        #: before the state lock.
        self._copying = threading.Lock()
        #: The one check thread, while it runs, and the newest candidate it checks next.
        self._checks = threading.Condition(threading.Lock())
        self._check_thread: threading.Thread | None = None
        self._check_next: tuple[_State, int, str, Duty] | None = None

    @property
    def owes(self) -> bool:
        return self._s.state == "open"

    def report_held(self) -> bool:
        """Whether the report is still on its way to its target: a candidate held with
        the invocation open, or accepted and still posting (`announced`)."""
        with self._s.lock:
            return (self._s.state == "open" and self._s.candidate is not None) \
                or self._s.state == "announced"

    def end_in_one_word(self) -> None:
        """Answer each later candidate `HELD_ONE_WORD` (after a prompt,
        `HELD_AFTER_PROMPT_ONE_WORD`): this launch is a Claude Code fork, whose closing
        reply should be as short as it can be."""
        self._one_word = True

    def hold(self, text: str, *, can_search: bool = True) -> str:
        """Keep `text` as the open invocation's candidate, answering `HELD`, or
        `HELD_ONE_WORD` after `end_in_one_word`: written as the held copy first (for a
        parent target), then its check started on the check thread. The first candidate
        after a prompt the person typed (`steered_in`) is answered `HELD_AFTER_PROMPT`, or
        its one-word form, unless the run limit refuses the turn's tools (`can_search`
        False). Raises `NoReportOwed`."""
        if not isinstance(text, str) or not text.strip():
            raise ValueError("a report is non-empty text")
        if len(text) > TEXT_MAX:
            raise ValueError(f"a report is at most {TEXT_MAX} characters")
        with self._copying:
            with self._s.lock:
                if self._s.state != "open":
                    raise NoReportOwed(NO_REPORT_OWED)
                held = self._s
                held.count += 1
                count, duty = held.count, self.duty
                held.candidate, held.held_at = text, time.time()
                held.verdict, held.check_ms = None, None
                held.seen.update(held.confirmed)
                after_prompt = can_search and bool(held.prompts_unanswered)
                held.prompts_unanswered.clear()
                self._state_cond.notify_all()
            if duty.target == "parent":
                written = self._write_copy(held_copy.entry(
                    invocation=duty.invocation, child=duty.child, parent=duty.parent,
                    session=self._session(), count=count, text=text,
                    held_at=held.held_at,
                    deliver_nothing_found=duty.deliver_nothing_found),
                    create=not held.copied)
                if written:
                    held.copied = True
        log.info("report.candidate session=%s invocation=%s chars=%d count=%d",
                 self._session(), duty.invocation, len(text), count)
        self._start_check(held, count, text, duty)
        self._call_wake()
        if after_prompt:
            return HELD_AFTER_PROMPT_ONE_WORD if self._one_word else HELD_AFTER_PROMPT
        return HELD_ONE_WORD if self._one_word else HELD

    def finding(self, text: str, *, topic: str | None = None) -> str:
        """Post one unchecked finding while this invocation is open. It changes no
        candidate, refusal count or invocation state. With findings grouped by topic it
        names one of the named topics not yet done, and is posted under `Topic NAME:`.
        Raises `NoReportOwed` or `ValueError` when findings are not available."""
        if not isinstance(text, str) or not text.strip():
            raise ValueError("a finding is non-empty text")
        if len(text) > TEXT_MAX:
            raise ValueError(f"a finding is at most {TEXT_MAX} characters")
        self._streams()
        if topic is not None and not self.duty.by_topic:
            raise ValueError("this report duty does not group findings by topic; send "
                             "the finding without --topic")
        if self.duty.by_topic:
            with self._s.lock:
                self._owed()
                name = self._open_topic(topic)
            text = f"Topic {name}:\n{text}"
        else:
            with self._s.lock:
                self._owed()
        reason = self._post(text, finding=True)
        if reason is not None:
            raise ValueError(reason)
        log.info("report.finding session=%s invocation=%s chars=%d", self._session(),
                 self.duty.invocation, len(text))
        return FINDING_SENT

    def name_topics(self, names: str) -> str:
        """Name this invocation's two or three topics, from `names` separated by
        commas, and post them as one finding, `Topics: A, B`. Only once, and only with
        findings grouped by topic. Raises `NoReportOwed` or `ValueError`."""
        self._streams()
        if not self.duty.by_topic:
            raise ValueError("this report duty does not group findings by topic")
        if not isinstance(names, str):
            raise ValueError("topics are names separated by commas")
        named = [n.strip() for n in names.split(",")]
        if any(not n for n in named):
            raise ValueError("a topic's name is non-empty text; separate the names with "
                             "commas")
        for n in named:
            if len(n) > TOPIC_NAME_MAX_CHARS or any(not c.isprintable() for c in n):
                raise ValueError(f"a topic's name is one line of at most "
                                 f"{TOPIC_NAME_MAX_CHARS} characters: {n[:40]!r}")
        if len({n.casefold() for n in named}) != len(named):
            raise ValueError("each topic is named once: " + ", ".join(named))
        if not TOPICS_MIN <= len(named) <= TOPICS_MAX:
            raise ValueError(f"name two or three topics; you named {len(named)}")
        with self._s.lock:
            self._owed()
            if self._s.topics:
                raise ValueError("the topics are named already: "
                                 + ", ".join(self._s.topics))
            self._s.topics = tuple(named)
        reason = self._post("Topics: " + ", ".join(named), finding=True)
        if reason is not None:
            with self._s.lock:
                self._s.topics = ()
            raise ValueError(reason)
        log.info("report.topics session=%s invocation=%s count=%d", self._session(),
                 self.duty.invocation, len(named))
        return f"{TOPICS_NAMED}: " + ", ".join(named)

    def topic_done(self, topic: str) -> str:
        """Post the one done line of a named topic, `Topic NAME is done`. A second
        done line for it is refused. Raises `NoReportOwed` or `ValueError`."""
        self._streams()
        if not self.duty.by_topic:
            raise ValueError("this report duty does not group findings by topic")
        with self._s.lock:
            self._owed()
            name = self._open_topic(topic, done_line=True)
            self._s.done.add(name.casefold())
        reason = self._post(f"Topic {name} is done", finding=True)
        if reason is not None:
            with self._s.lock:
                self._s.done.discard(name.casefold())
            raise ValueError(reason)
        log.info("report.topic-done session=%s invocation=%s", self._session(),
                 self.duty.invocation)
        return f"{TOPIC_DONE}: {name}"

    def _streams(self) -> None:
        if not self.duty.stream_findings:
            raise ValueError("this report duty does not stream findings")

    def _owed(self) -> None:
        """Under the state lock: refuse when this invocation is no longer open."""
        if self._s.state != "open":
            raise NoReportOwed(NO_REPORT_OWED)

    def _open_topic(self, topic: str | None, *, done_line: bool = False) -> str:
        """Under the state lock: the named topic `topic` stands for, as named, when it
        is not done yet. Raises `ValueError` naming the step it misses."""
        topics = self._s.topics
        if not topics:
            raise ValueError("name your two or three topics first with `moxi turns "
                             "report --topics \"A, B, C\"`")
        if topic is None or not topic.strip():
            raise ValueError("a finding names its topic with --topic, one of: "
                             + ", ".join(topics))
        name = next((t for t in topics if t.casefold() == topic.strip().casefold()), None)
        if name is None:
            raise ValueError(f"{topic.strip()!r} is not one of your topics: "
                             + ", ".join(topics))
        if name.casefold() in self._s.done:
            raise ValueError(f"topic {name} has its done line already" if done_line
                             else f"topic {name} is done; a finding on it is refused")
        return name

    def move(self, invocation: str) -> None:
        """A later invocation's turn starts (a child that lives with its parent takes each
        later brief as a turn of its own): the duty moves to `invocation`, with a fresh
        candidate and tries. The grant's claim stays, since the grant is the launch's. An
        earlier invocation still open, whose turn ended with no report checked, ends
        `failed` first. Moving to the invocation owed now changes nothing."""
        invocations.check_id(invocation)
        with self._moving:
            with self._s.lock:
                if invocation == self.duty.invocation:
                    return
                left_open = self._s.state == "open"
            if left_open:
                self._end("failed", f"a later brief ({invocation}) started before a "
                          "report was checked")
            with self._s.lock:
                earlier = self.duty.invocation
                self.duty = replace(self.duty, invocation=invocation)
                self._s = _State(claim=self._s.claim, claim_tried=self._s.claim_tried,
                                 lock=self._s.lock)
                self._state_cond.notify_all()
        log.info("report.moved session=%s from=%s to=%s", self._session(), earlier,
                 invocation)

    def claim(self) -> str | None:
        """Claim the grant through the route, once; the credential, or None."""
        with self._s.lock:
            if self._s.claim_tried:
                return self._s.claim
            self._s.claim_tried = True
        if self.duty.grant is None or self._route is None:
            return None
        try:
            credential = self._route.claim(self.duty.grant)
        except Exception as exc:
            log.warning("report.claim session=%s grant=%s refused: %s", self._session(),
                        self.duty.grant, exc)
            return None
        with self._s.lock:
            self._s.claim = credential if isinstance(credential, str) else None
        return self._s.claim

    def steered_in(self, delivery_id: str, text: str, by: str | None, *,
                   from_person: bool = False) -> None:
        """A steer from another session was taken into the turn (the endpoint tells it
        under the lock that decides the Stop). Kept only while the invocation is open.
        `from_person`: its text is a prompt the person typed, so the next candidate's
        answer and a quote of it ask for a search."""
        with self._s.lock:
            if self._s.state != "open":
                return
            self._s.steers[delivery_id] = (by, text)
            if from_person:
                self._s.prompts.add(delivery_id)
                self._s.prompts_unanswered.add(delivery_id)
            if self.duty.await_by is not None and by == self.duty.await_by:
                self._s.awaited = True

    def prompt_not_taken(self, delivery_id: str) -> None:
        """The turn did not take the steer `delivery_id`: no answer or quote asks for a
        search on its account. It stays among the steers a Stop quotes."""
        with self._s.lock:
            self._s.prompts.discard(delivery_id)
            self._s.prompts_unanswered.discard(delivery_id)

    def confirmed(self, delivery_id: str) -> None:
        """The harness confirmed it took the steer `delivery_id`."""
        with self._s.lock:
            if delivery_id in self._s.steers:
                self._s.confirmed.add(delivery_id)

    def awaiting(self) -> bool:
        """Whether the stop still waits for a steer from `await_by`: only while a
        candidate is held, so a stop with no candidate is not held up."""
        with self._s.lock:
            return self._awaiting()

    def _awaiting(self) -> bool:
        return (self._s.state == "open" and self._s.candidate is not None
                and self.duty.await_by is not None and not self._s.awaited)

    def waits_for_reply(self, judged: tuple[str | None, Verdict] | None) -> bool:
        """Whether a Stop waits for the awaited steer: while `awaiting()` holds, the
        candidate `judge` judged would pass (`passed` or `nothing-found`), and every
        steer taken in the turn has been seen, so its only refusal would be `AWAITING`.
        A candidate the check refuses or is still checking, or a steer to quote, is
        answered at once."""
        if judged is None or judged[1].verdict in ("refused", "checking"):
            return False
        with self._s.lock:
            return self._awaiting() and all(i in self._s.seen for i in self._s.steers)

    def at_stop(self, *, past_limit: bool = False, wait_s: float = 10.0) -> str | None:
        """A Stop of the main loop decided here: the candidate's verdict, waited for up to
        `wait_s` seconds while its check runs, then `decide`. A refusal's reason holds the
        stop, None lets it through. Every end it decides is answered before it returns."""
        self.wait_verdict(wait_s)
        reason, act = self.decide(self.judge(), past_limit=past_limit)
        if act is not None:
            act()
        return reason

    def judge(self) -> tuple[str | None, Verdict] | None:
        """The kept verdict of the candidate held now, with its text: the check's
        verdict, or `checking` while it has not landed. With no candidate, `NOT_SENT`'s
        refusal; None when nothing is owed. It reads no file."""
        with self._s.lock:
            if self._s.state != "open":
                return None
            text = self._s.candidate
            if text is None:
                return None, Verdict("refused", NOT_SENT)
            return text, self._s.verdict or Verdict("checking")

    @staticmethod
    def checking(judged: tuple[str | None, Verdict] | None) -> bool:
        """Whether `judge`'s answer is a candidate whose check has not landed."""
        return judged is not None and judged[1].verdict == "checking"

    def wait_verdict(self, timeout_s: float | None = None) -> bool:
        """Wait until the current candidate's verdict is in, there is no candidate, or
        nothing is owed, at most `timeout_s` seconds (None: no bound). True when it is
        no longer checking."""
        deadline = None if timeout_s is None else time.monotonic() + timeout_s
        with self._state_cond:
            while (self._s.state == "open" and self._s.candidate is not None
                   and self._s.verdict is None):
                left = None if deadline is None else deadline - time.monotonic()
                if left is not None and left <= 0:
                    return False
                self._state_cond.wait(VERDICT_STEP_S if left is None
                                   else min(left, VERDICT_STEP_S))
            return True

    def decide(self, judged: tuple[str | None, Verdict] | None, *,
               past_limit: bool = False, can_search: bool = True) \
            -> tuple[str | None, Callable[[], None] | None]:
        """The Stop's decision from `judge`'s answer: a refusal's reason, or None and
        the act that answers the end it decided (None when it decided none). Quick and
        local, so the endpoint takes it under the lock it admits steers under; once it
        decides an end, `owes` is false and later steers are not kept. The act tells the
        parent, so it runs outside that lock.

        A candidate still `checking` refuses `CHECKING` before `AWAITING`; past the run
        limit's seconds `as-is` accepts it as it is and `checked` ends the invocation
        `unchecked`, as does the Stop that spends the last try on `CHECKING`.

        `can_search` False: the run limit refuses the turn's tools, so a quote asks for no
        search."""
        if judged is None:
            return None, None
        text, verdict = judged
        with self._s.lock:
            if self._s.state != "open":
                return None, None
            self._s.stops += 1
            has_candidate = text is not None and bool(text.strip())
            unseen = [i for i in self._s.steers if i not in self._s.seen]
            if unseen:
                self._s.seen.update(unseen)
                reason = self._quote(unseen, has_candidate=has_candidate,
                                     can_search=can_search and not past_limit)
                log.info("report.refused session=%s invocation=%s: %d steer(s) quoted",
                         self._session(), self.duty.invocation, len(unseen))
                return reason, None
            timed = self.limit_s > 0
            awaited = self.duty.await_by is None or self._s.awaited
            checking = verdict.verdict == "checking"
            if past_limit and timed and self.duty.at_limit == "as-is":
                if not has_candidate:
                    if not self._s.asked_now:
                        self._s.asked_now = True
                        return SEND_NOW, None
                    self._s.state = "ended"
                    return None, lambda: self._end("failed", NO_REPORT_BY_LIMIT)
                if verdict.verdict == "nothing-found" \
                        and not self.duty.deliver_nothing_found:
                    self._s.state = "ended"
                    return None, lambda: self._end("nothing-found", None)
                line = None if verdict.verdict == "nothing-found" else \
                    cut_line(text, self.duty, verdict, awaited=awaited)
                body = text if line is None else f"{line}\n{text}"
                self._s.state = "announced"
                return None, lambda: self._accept(body, cut=line)
            if checking and past_limit and timed and has_candidate:
                return None, self._unchecked_now(CHECK_UNFINISHED_BY_LIMIT, text)
            if checking:
                verdict = Verdict("refused", CHECKING)
            if (verdict.verdict != "refused" and not awaited and not past_limit
                    and has_candidate):
                if timed:
                    return AWAITING, None
                verdict = Verdict("refused", AWAITING)
            if verdict.verdict == "refused":
                counted = not (timed and (self.duty.at_limit == "as-is"
                                          or verdict.reason in (AWAITING, CHECKING)))
                if counted:
                    self._s.refusals += 1
                if not counted or self._s.refusals <= self.duty.tries:
                    log.info("report.refused session=%s invocation=%s try=%d: %s",
                             self._session(), self.duty.invocation, self._s.refusals,
                             verdict.reason)
                    return verdict.reason, None
                if checking:
                    return None, self._unchecked_now(CHECK_UNFINISHED, text)
                log.warning("report.failed session=%s invocation=%s: %s", self._session(),
                            self.duty.invocation, verdict.reason)
                self._s.state = "ended"
                return None, lambda: self._end("failed", verdict.reason)
            if verdict.verdict == "nothing-found" and not self.duty.deliver_nothing_found:
                self._s.state = "ended"
                return None, lambda: self._end("nothing-found", None)
            self._s.state = "announced"
            return None, lambda: self._accept(text or "")

    def _quote(self, unseen: list[str], *, has_candidate: bool, can_search: bool) -> str:
        """Under the state lock: the refusal quoting each steer the fork has not seen. One
        that quotes a prompt the person typed asks for its search when `can_search`."""
        head = ("these reached you after your report was kept; read them, and if they "
                "change it, send it again with `moxi turns report`; then stop again"
                if has_candidate else
                "these were steered into your turn; read them before you report")
        lines = []
        for delivery_id in unseen:
            by, text = self._s.steers[delivery_id]
            lines.append(f"- from {by}: {text}" if by else f"- {text}")
        if can_search and not self._s.prompts.isdisjoint(unseen):
            lines.append(QUOTED_PROMPT if has_candidate else QUOTED_PROMPT_NO_REPORT)
        return head + ":\n" + "\n".join(lines)

    def gone(self, reason: str | None) -> None:
        """The child's endpoint ends: a candidate held is settled at once, as `settle_held`
        settles it but without waiting for a running check; with none, an invocation
        neither announced nor ended is told to the parent, or kept for the caller, as
        `child-gone`."""
        with self._s.lock:
            if self._s.state != "open":
                return
            act = self._settled(SESSION_ENDED) if self._s.candidate is not None else None
            if act is None:
                self._s.state = "ended"
            self._state_cond.notify_all()
        if act is not None:
            act()
            return
        reason = reason or "the child session ended"
        if self.duty.target == "caller":
            self._kept("child-gone", reason, None)
            return
        self._tell("report.ended", "child-gone", reason)
        self._finish()

    def wait_settled(self, timeout_s: float) -> bool:
        """After `gone`: wait up to `timeout_s` for the settling of the invocation, this
        call's or one another thread already runs, to have told its end or kept it for
        the caller. True once it has, or when the duty has moved on."""
        deadline = time.monotonic() + timeout_s
        with self._state_cond:
            held = self._s
            while held is self._s and held.state != "open" and not held.finished:
                left = deadline - time.monotonic()
                if left <= 0:
                    return False
                self._state_cond.wait(left)
            return held is not self._s or held.finished

    def _finish(self) -> None:
        with self._s.lock:
            self._s.finished = True
            self._state_cond.notify_all()

    def has_candidate_open(self) -> bool:
        """Whether a candidate is held with the invocation still open: one a Stop has
        not decided."""
        with self._s.lock:
            return self._s.state == "open" and self._s.candidate is not None

    def settle_held(self, why: str, *, invocation: str) -> Callable[[], None] | None:
        """Decide once, as a Stop past every wait would, the candidate a turn's end left
        held with `invocation` open (call it once `wait_verdict` returns): the act that
        answers the end it decided, or None when nothing is left to decide there (it was
        decided meanwhile, or the duty moved on). A candidate that would pass is
        accepted; any other ends `unchecked`, its reason naming what held it and `why`.
        Quick and local, like `decide`; the act runs outside the endpoint's lock."""
        with self._s.lock:
            if (self._s.state != "open" or self._s.candidate is None
                    or self.duty.invocation != invocation):
                return None
            act = self._settled(why)
            self._state_cond.notify_all()
            return act

    def _settled(self, why: str) -> Callable[[], None]:
        """Under the state lock, with a candidate held and the invocation open: the
        settling's decision, its state set. Accepted when its verdict passed or found
        nothing, every steer taken was seen and the awaited steer was taken or none is
        awaited; otherwise `unchecked`."""
        held = self._s
        text = held.candidate or ""
        verdict = held.verdict
        unseen = [i for i in held.steers if i not in held.seen]
        awaited = self.duty.await_by is None or held.awaited
        if (verdict is not None and verdict.verdict in ("passed", "nothing-found")
                and not unseen and awaited):
            if verdict.verdict == "nothing-found" and not self.duty.deliver_nothing_found:
                held.state = "ended"
                return lambda: self._end("nothing-found", None)
            held.state = "announced"
            return lambda: self._accept(text)
        parts = [verdict_text(verdict.verdict if verdict else None,
                              verdict.reason if verdict else None)]
        if unseen:
            parts.append(f"it had not seen {len(unseen)} steer(s) taken into its turn")
        if not awaited:
            parts.append("the main agent's reply had not reached it")
        parts.append(why)
        return self._unchecked_now("; ".join(parts), text)

    def _unchecked_now(self, reason: str, text: str | None) -> Callable[[], None]:
        """Under the state lock: end the invocation `unchecked`; the act that tells it."""
        self._s.state = "ended"
        log.warning("report.unchecked session=%s invocation=%s: %s", self._session(),
                    self.duty.invocation, reason)
        return lambda: self._end("unchecked", reason, text=text)

    # -- inside -------------------------------------------------------------------------

    def _end(self, end: str, reason: str | None, *, text: str | None = None) -> None:
        """Tell the parent, or keep for the caller, the end `end`. An `unchecked` end
        keeps the caller its candidate `text`, headed by its `unchecked_line`; a parent
        finds it in the held copy."""
        with self._s.lock:
            self._s.state = "ended"
            self._state_cond.notify_all()
        if self.duty.target == "caller":
            kept_text = None if end != "unchecked" or text is None else \
                f"{unchecked_line(self.duty.child, reason)}\n{text}"
            self._kept(end, reason, kept_text)
            return
        self._send_end(end, reason)

    def _send_end(self, end: str, reason: str | None) -> None:
        """Tell the parent the end `end`. The child writes its row only when the parent's
        answer says it took `end` as sent and `end` is one of `CHILD_ROW_ENDS`, and
        `parent-gone` when no answer came; any other end is the parent's row."""
        answer = self._tell("report.ended", end, reason)
        if answer is None:
            self._record("parent-gone", reason)
        elif answer.get("taken") and answer.get("end") == end and end in CHILD_ROW_ENDS:
            self._record(end, reason)
        else:
            with self._s.lock:
                self._s.state = "ended"
            log.info("report.%s session=%s invocation=%s reason=%s: the parent answered "
                     "%s; its row is the parent's", end, self._session(),
                     self.duty.invocation, reason, answer)
            self._finish()

    def _kept(self, end: str, reason: str | None, text: str | None) -> None:
        """A caller's invocation ends here: its end, and an accepted report's text, are
        written as its kept end before the stop passes. A write that fails is logged
        loudly; the caller then reads no kept end."""
        if self._keep is None:
            log.error("report: no keeper for the caller's end %s of invocation %s",
                      end, self.duty.invocation)
        else:
            try:
                self._keep(end, reason, text)
            except OSError as exc:
                log.error("report: the caller's end %s of invocation %s was not kept: %s",
                          end, self.duty.invocation, exc)
        self._record(end, reason)

    def _accept(self, text: str, *, cut: str | None = None) -> None:
        """Announce the accepted `text` and post it. A report accepted as it is at the
        time limit (`cut`, its cut line) has the line written into its held copy first,
        so a copy the parent places for a post that fails carries it too."""
        with self._s.lock:
            self._s.state = "announced"
        if self.duty.target == "caller":
            self._kept("passed", None, text)
            return
        if cut is not None:
            with self._copying:
                try:
                    held_copy.update(self.duty.invocation, {"cut_line": cut},
                                     self._copy_env)
                except OSError as exc:
                    log.error("report.copy-failed session=%s invocation=%s: %s",
                              self._session(), self.duty.invocation, exc)
        answer = self._tell("report.accepted")
        if answer is None:
            self._record("parent-gone", "the parent's endpoint did not answer")
            return
        if answer.get("state") != invocations.IN_FLIGHT:
            log.info("report.late session=%s invocation=%s: the invocation is %s (%s)",
                     self._session(), self.duty.invocation, answer.get("state"),
                     answer.get("end"))
            self._record("late", f"the invocation had ended {answer.get('end')}")
            return
        reason = self._post(text)
        if reason is None:
            self._record("passed", None)
            return
        self._send_end("undeliverable", reason)

    def _start_check(self, held: _State, count: int, text: str, duty: Duty) -> None:
        """Hand the candidate to the check thread, starting it when none runs; a
        candidate it has not taken yet is replaced."""
        with self._checks:
            self._check_next = (held, count, text, duty)
            if self._check_thread is None:
                self._check_thread = threading.Thread(target=self._check_loop, daemon=True,
                                                      name="turns-report-check")
                self._check_thread.start()
            self._checks.notify()

    def _check_loop(self) -> None:
        """The check thread: check the newest candidate handed to it, outside every lock,
        until none is left. A check that never returns holds this thread alone."""
        while True:
            with self._checks:
                job = self._check_next
                if job is None:
                    self._check_thread = None
                    return
                self._check_next = None
            held, count, text, duty = job
            started = time.monotonic()
            try:
                verdict = check(text, duty, self.cwd, self._known)
            except Exception as exc:  # noqa: BLE001 - a check that fails refuses
                log.exception("report.check-failed session=%s invocation=%s",
                              self._session(), duty.invocation)
                verdict = Verdict("refused", f"the check failed: {exc}")
            self._land(held, count, duty, verdict,
                       int((time.monotonic() - started) * 1000))

    def _land(self, held: _State, count: int, duty: Duty, verdict: Verdict,
              check_ms: int) -> None:
        """A verdict for the candidate of `count`: written into the held copy, then kept,
        while that candidate is still the current one; else dropped as stale. The copy
        holds the verdict before a Stop can read it."""
        with self._copying:
            with self._s.lock:
                current = held is self._s and held.count == count
                still_open = held.state == "open"
                text, held_at = held.candidate or "", held.held_at
            if not current:
                log.info("report.verdict-stale session=%s invocation=%s count=%d",
                         self._session(), duty.invocation, count)
                return
            if duty.target == "parent" and still_open:
                self._write_copy(held_copy.entry(
                    invocation=duty.invocation, child=duty.child, parent=duty.parent,
                    session=self._session(), count=count, text=text,
                    held_at=held_at, deliver_nothing_found=duty.deliver_nothing_found,
                    verdict=verdict.verdict, reason=verdict.reason, check_ms=check_ms),
                    create=False)
            with self._s.lock:
                if held is not self._s:         # the duty moved on meanwhile
                    return
                held.verdict, held.check_ms = verdict, check_ms
                self._state_cond.notify_all()
        log.info("report.checked session=%s invocation=%s count=%d verdict=%s check_ms=%d",
                 self._session(), duty.invocation, count, verdict.verdict, check_ms)
        self._call_wake()

    def _write_copy(self, copy: dict[str, Any], *, create: bool) -> bool:
        """Under the copy lock: write the held copy, only over one that is there unless
        `create`; whether it was written. A write that fails is logged."""
        try:
            written = held_copy.write(copy, self._copy_env, create=create)
        except OSError as exc:
            log.error("report.copy-failed session=%s invocation=%s: %s", self._session(),
                      copy["invocation"], exc)
            return False
        if written is None:
            log.info("report.copy-gone session=%s invocation=%s: the parent removed the "
                     "held copy; it is not written again", self._session(),
                     copy["invocation"])
            return False
        return True

    def _call_wake(self) -> None:
        if self._wake is None:
            return
        try:
            self._wake()
        except Exception:  # noqa: BLE001 - a wake that fails never stops a report
            log.exception("report: waking the endpoint failed")

    def _post(self, text: str, *, finding: bool = False) -> str | None:
        """Post through the route; None when posted, else why not."""
        if self._route is None:
            return f"no report route {SESSION_ROUTE!r} is installed"
        credential = self.claim()
        if credential is None:
            return "no granted sender was claimed"
        post = getattr(self._route, "finding", None) if finding else \
            getattr(self._route, "deliver", None)
        if post is None:
            return (f"the report route {SESSION_ROUTE!r} takes no findings" if finding
                    else f"the report route {SESSION_ROUTE!r} takes no reports")
        try:
            refused = post(credential, self.duty.invocation, text)
        except Exception as exc:
            return f"the post failed: {exc}"
        return refused if isinstance(refused, str) and refused else None

    def _tell(self, method: str, end: str | None = None,
              reason: str | None = None) -> dict[str, Any] | None:
        """An acceptance or an end told to the parent's endpoint; its answer, or None
        (logged) when none came."""
        def call(parent):
            if method == "report.accepted":
                return parent.report_accepted(self.duty.invocation)
            return parent.report_ended(self.duty.invocation, end, reason, by=BY_CHILD)

        try:
            return self._ask_parent(f"{method} {end or ''}", call)
        except Exception as exc:
            log.info("report: %s to the parent failed: %s", method, exc)
            return None

    def parent_renews_life(self) -> bool | None:
        """Whether the parent's endpoint takes the word that this child's life bound
        counts again, asked with the call's check-only form, which changes nothing: False
        from an endpoint too old to have it, None (logged) when no answer came."""
        try:
            answer = self._ask_parent(
                "invocation.renew_life",
                lambda parent: parent.renew_life(self.duty.invocation, check_only=True))
        except Exception as exc:
            if getattr(exc, "code", None) == METHOD_NOT_FOUND:
                return False
            log.info("report: asking the parent about the life bound failed: %s", exc)
            return None
        return None if answer is None else True

    def renew_life(self, invocation: str) -> dict[str, Any] | None:
        """Tell the parent's endpoint that the time limit of `invocation`, this child's,
        started again, so its life bound counts again; its answer, or None (logged) when
        none came."""
        try:
            return self._ask_parent("invocation.renew_life",
                                    lambda parent: parent.renew_life(invocation))
        except Exception as exc:
            log.info("report: invocation.renew_life to the parent failed: %s", exc)
            return None

    def _ask_parent(self, what: str, call: Callable[[Any], dict[str, Any]]) \
            -> dict[str, Any] | None:
        """What `call` answers on a connection to the parent's endpoint, closed after it;
        None (logged) when the parent has none. Raises what `call` raises."""
        try:
            parent = self._parent()
        except Exception as exc:
            parent = None
            log.info("finding the parent session %s failed: %s", self.duty.parent, exc)
        if parent is None:
            log.info("report: the parent session %s has no endpoint; %s goes nowhere",
                     self.duty.parent, what)
            return None
        try:
            return call(parent)
        finally:
            close = getattr(parent, "close", None)
            if close is not None:
                close()

    def _find_parent(self):
        from .client import find

        return find(session_id=self.duty.parent)

    def _record(self, outcome: str, reason: str | None) -> None:
        with self._s.lock:
            self._s.state = "ended"
            tries, check_ms = self._s.stops, self._s.check_ms
        log.info("report.%s session=%s invocation=%s tries=%d reason=%s", outcome,
                 self._session(), self.duty.invocation, tries, reason)
        try:
            record({"at": time.time(), "parent": self.duty.parent, "child": self.duty.child,
                    "target": self.duty.target, "session": self._session(),
                    "invocation": self.duty.invocation, "outcome": outcome,
                    "tries": tries, "reason": reason, "by": BY_CHILD,
                    "check_ms": check_ms}, self._env)
        finally:
            self._finish()


__all__ = [
    # keep-sorted start
    "AT_LIMIT",
    "AWAITING",
    "BUILT_IN_ITEMS",
    "BY_CHILD",
    "CHECKING",
    "CHECK_UNFINISHED",
    "CHECK_UNFINISHED_BY_LIMIT",
    "CHILD_ROW_ENDS",
    "COPY_MISSING",
    "Duty",
    "DutyError",
    "FINDING_SENT",
    "HELD",
    "HELD_AFTER_PROMPT",
    "HELD_AFTER_PROMPT_ONE_WORD",
    "HELD_ONE_WORD",
    "HOLD_CAP_PASSED",
    "KINDS_GROUP",
    "Kind",
    "LIFE_BOUND_PASSED",
    "LIMIT_LINE",
    "LIMIT_RESTARTED_LINE",
    "MARKS",
    "NOT_SENT",
    "NO_REPORT_BY_LIMIT",
    "NO_REPORT_OWED",
    "NoReportOwed",
    "OUTCOMES",
    "PASSED_LOCK",
    "PASSED_LOCK_WAIT_S",
    "PASSED_TAIL",
    "PATH",
    "QUOTED_PROMPT",
    "QUOTED_PROMPT_NO_REPORT",
    "REPORT_ENV",
    "ROUTES_GROUP",
    "Reporter",
    "SEND_NOW",
    "SESSION_ENDED",
    "SESSION_ROUTE",
    "TARGETS",
    "TOPICS_MAX",
    "TOPICS_MIN",
    "TOPICS_NAMED",
    "TOPIC_DONE",
    "TOPIC_NAME_MAX_CHARS",
    "TURN_ENDED_FIRST",
    "VERDICT_STEP_S",
    "Verdict",
    "check",
    "checklist_item",
    "checklist_unmarked",
    "cut_line",
    "duty_line",
    "duty_text",
    "kinds",
    "outcomes",
    "read_duty",
    "record",
    "route",
    "store_path",
    "unchecked_line",
    "verdict_text",
    # keep-sorted end
]
