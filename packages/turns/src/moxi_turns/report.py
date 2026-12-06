"""A child session's report: its duty, its candidate, the check at its Stop, and the log.

A launcher that starts a session as a child of another, or for a caller, stamps it with
`MOXI_TURNS_REPORT` (`REPORT_ENV`), one JSON object (`Duty`): the child's name, its
target (`parent` or `caller`), the parent's session id (a `caller` target's is optional),
the first invocation's id (`invocations`), the grant id of its granted sender, the
report's format (`fields`, `references`), `tries`, and the nothing-found text and switch.
The child's endpoint then owes its target one report for that invocation, and is the one
place it is accepted:

- The agent sends it with `moxi turns report`, which hands the text to its own session's
  endpoint. The endpoint keeps it as the invocation's **candidate**, replacing an earlier
  one, and answers that it is held and checked when the agent stops (`HELD`; a Claude
  Code fork is also told to end with one word, `HELD_ONE_WORD`); nothing goes anywhere
  yet. With no invocation open the command is refused `no-report-owed`.
- At each Stop of the main loop, before the `stop` listeners and the session's stop
  handler, the endpoint checks the candidate (`check`). While refusals are left (`tries`)
  a failing candidate refuses the stop with the reason, on a second try too. One that
  passes is announced to the parent's endpoint (`report.accepted`); on `in-flight` it is
  posted through the report route under the child's granted sender, and a post the route
  refuses is told to the parent as `undeliverable`; only then does the stop pass. A
  nothing-found answer with delivery off is told as `nothing-found`, and the last try's
  failure as `failed`, each answered before the stop passes.
- An invocation the child's endpoint has neither announced nor ended when its endpoint
  ends is told to the parent as `child-gone`.
- A child that lives with its parent takes each later brief as a turn of its own, handed
  in carrying that firing's invocation (`deliver` with `invocation`). The endpoint puts
  the duty line ahead of the brief, and when that turn starts the duty moves to the new
  invocation (`Reporter.move`), with a fresh candidate and tries; the earlier one has
  ended by then, or ends `failed` as the duty moves.

A child reporting to its **caller** keeps its invocation itself: nothing travels. At the
Stop an accepted report is written as the invocation's kept end, with its text, before the
stop passes; a nothing-found answer with delivery off and the last try's failure are
written as that end with no text, and an invocation still open when the endpoint ends as
`child-gone`. The endpoint writes it through the `keep` it gives the `Reporter`, into
turns' kept ends (`kept.py`) under the invocation's id, where the caller reads it with
`turns.kept_report` and removes it with `turns.ack`.

A **report route** carries an accepted report to its target. A module registers one in the
entry point group `moxi.turns.report_routes` (`ROUTES_GROUP`), named by the route
(`session`: to a parent session), whose target is an object with two calls:

- `claim(grant: str) -> str`: the credential for the grant, answered to its first claim
  only; raises when refused;
- `deliver(claim: str, invocation: str, text: str) -> str | None`: posts the report to the
  grant's recipient at once, carrying the invocation id; None when posted, else the
  refusal's reason. It may raise, which counts as a refusal.

A **reference kind** says which references in a report must point to something real. turns
ships `path` (a backticked token holding a `/` or `\\`, real when that file or folder
exists, relative to the child's directory); a module registers more in
`moxi.turns.reference_kinds` (`KINDS_GROUP`), named by the kind, whose target is an
object with `pattern` (a regular expression whose first group, or whole match, is the
reference) and `resolve(reference: str, cwd: str) -> bool`.

Every report's outcome is logged for the child session and appended to turns' `reports`
store (`STATE/turns/reports.jsonl`): `passed`, `nothing-found`, `failed`,
`undeliverable`, `late`, `parent-gone` or, for a caller, `child-gone`, with the tries it
took. `moxi turns reports`
lists a session's children's outcomes.
"""

from __future__ import annotations

import json
import logging
import re
import threading
import time
from collections.abc import Callable, Iterable, Mapping
from dataclasses import asdict, dataclass, field, replace
from pathlib import Path
from typing import Any

from moxi import files
from moxi.paths import Layout

from . import invocations

log = logging.getLogger("moxi.turns.report")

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
NO_REPORT_OWED = "no-report-owed"
#: The refusal of a stop with no candidate.
NOT_SENT = "no report sent: run moxi turns report"
#: The outcomes the log records.
OUTCOMES = ("passed", "nothing-found", "failed", "undeliverable", "late", "parent-gone",
            "child-gone")
#: The store.
REPORTS_FILE = "reports.jsonl"
#: The most a candidate may hold, in characters.
TEXT_MAX = 200_000
#: The default refusals a stop may make before the report fails.
DEFAULT_TRIES = 3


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

    def stamp(self) -> str:
        """The value of `MOXI_TURNS_REPORT` for this duty."""
        raw = asdict(self)
        raw["fields"], raw["references"] = list(self.fields), list(self.references)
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
    return Duty(child=text("child"), parent=parent, invocation=invocation,
                target=target, grant=text("grant", optional=True), fields=names("fields"),
                references=names("references"), tries=tries, nothing_found=nothing,
                deliver_nothing_found=deliver)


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
    if duty.nothing_found:
        parts.append(f"If you found nothing, report exactly {duty.nothing_found!r}.")
    return " ".join(parts)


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
    """`passed`, `nothing-found` or `refused`, with the refusal's reason."""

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
    return Verdict("passed")


# -- the log ------------------------------------------------------------------------------


def store_path(env: Mapping[str, str] | None = None) -> Path:
    return Layout(MODULE).state_dir(env) / REPORTS_FILE


def record(outcome: dict[str, Any], env: Mapping[str, str] | None = None) -> None:
    """Append one outcome to the store; a write that fails is logged."""
    try:
        path = store_path(env)
        path.parent.mkdir(parents=True, exist_ok=True)
        files.append_record(path, outcome)
    except OSError as exc:
        log.warning("recording a report outcome failed: %s", exc)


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


class Reporter:
    """One reporting child's duty, kept by its endpoint.

    `parent()` returns a client `Session` on the parent's endpoint or None; `route` the
    report route or None; `kinds` the reference kinds. Tests pass their own. For a
    `caller` target `keep(end, reason, text)` writes the invocation's kept end, raising
    `OSError` when it can't; the endpoint gives it, and a target with no `keep` keeps
    nothing (logged)."""

    def __init__(self, duty: Duty, *, cwd: str, session: Callable[[], str | None],
                 parent: Callable[[], Any] | None = None, route_obj: Any = "load",
                 known: Mapping[str, Kind] | None = None,
                 env: Mapping[str, str] | None = None,
                 keep: Callable[[str, str | None, str | None], None] | None = None):
        self.duty = duty
        self.cwd = cwd
        self._session = session
        self._parent = parent or self._find_parent
        self._keep = keep
        self._route = None if duty.target == "caller" else \
            route(SESSION_ROUTE) if route_obj == "load" else route_obj
        self._known = known if known is not None else kinds()
        self._env = env
        self._s = _State()
        #: A candidate's answer asks for a one-word close (`end_in_one_word`).
        self._one_word = False
        #: Serializes `move`, which the prompt and the turn's start may both ask.
        self._moving = threading.Lock()

    @property
    def owes(self) -> bool:
        return self._s.state == "open"

    def end_in_one_word(self) -> None:
        """Answer each later candidate `HELD_ONE_WORD`: this launch is a Claude Code fork,
        whose closing reply should be as short as it can be."""
        self._one_word = True

    def hold(self, text: str) -> str:
        """Keep `text` as the open invocation's candidate, answering `HELD`, or
        `HELD_ONE_WORD` after `end_in_one_word`. Raises `NoReportOwed`."""
        if not isinstance(text, str) or not text.strip():
            raise ValueError("a report is non-empty text")
        if len(text) > TEXT_MAX:
            raise ValueError(f"a report is at most {TEXT_MAX} characters")
        with self._s.lock:
            if self._s.state != "open":
                raise NoReportOwed(NO_REPORT_OWED)
            self._s.candidate = text
        log.info("report.candidate session=%s invocation=%s chars=%d", self._session(),
                 self.duty.invocation, len(text))
        return HELD_ONE_WORD if self._one_word else HELD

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

    def at_stop(self) -> str | None:
        """The check at a Stop of the main loop: a refusal's reason holds the stop, None
        lets it through. Every end it decides is answered before it returns."""
        with self._s.lock:
            if self._s.state != "open":
                return None
            self._s.stops += 1
            text = self._s.candidate
        verdict = check(text, self.duty, self.cwd, self._known)
        if verdict.verdict == "refused":
            with self._s.lock:
                self._s.refusals += 1
                left = self._s.refusals <= self.duty.tries
            if left:
                log.info("report.refused session=%s invocation=%s try=%d: %s",
                         self._session(), self.duty.invocation, self._s.refusals,
                         verdict.reason)
                return verdict.reason
            log.warning("report.failed session=%s invocation=%s: %s", self._session(),
                        self.duty.invocation, verdict.reason)
            self._end("failed", verdict.reason)
            return None
        if verdict.verdict == "nothing-found" and not self.duty.deliver_nothing_found:
            self._end("nothing-found", None)
            return None
        self._accept(text or "")
        return None

    def gone(self, reason: str | None) -> None:
        """The child's endpoint ends: an invocation neither announced nor ended is told
        to the parent, or kept for the caller, as `child-gone`."""
        with self._s.lock:
            if self._s.state != "open":
                return
            self._s.state = "ended"
        reason = reason or "the child session ended"
        if self.duty.target == "caller":
            self._kept("child-gone", reason, None)
            return
        self._tell("report.ended", "child-gone", reason)

    # -- inside -------------------------------------------------------------------------

    def _end(self, end: str, reason: str | None) -> None:
        with self._s.lock:
            self._s.state = "ended"
        if self.duty.target == "caller":
            self._kept(end, reason, None)
            return
        answer = self._tell("report.ended", end, reason)
        self._record(end if answer is not None else "parent-gone", reason)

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

    def _accept(self, text: str) -> None:
        with self._s.lock:
            self._s.state = "announced"
        if self.duty.target == "caller":
            self._kept("passed", None, text)
            return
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
        self._tell("report.ended", "undeliverable", reason)
        self._record("undeliverable", reason)

    def _post(self, text: str) -> str | None:
        """Post through the route; None when posted, else why not."""
        if self._route is None:
            return f"no report route {SESSION_ROUTE!r} is installed"
        credential = self.claim()
        if credential is None:
            return "no granted sender was claimed"
        try:
            refused = self._route.deliver(credential, self.duty.invocation, text)
        except Exception as exc:
            return f"the post failed: {exc}"
        return refused if isinstance(refused, str) and refused else None

    def _tell(self, method: str, end: str | None = None,
              reason: str | None = None) -> dict[str, Any] | None:
        """A call to the parent's endpoint; its answer, or None (logged) when none came."""
        try:
            parent = self._parent()
        except Exception as exc:
            parent = None
            log.info("finding the parent session %s failed: %s", self.duty.parent, exc)
        if parent is None:
            log.info("report: the parent session %s has no endpoint; %s %s goes nowhere",
                     self.duty.parent, method, end or "")
            return None
        try:
            if method == "report.accepted":
                return parent.report_accepted(self.duty.invocation)
            return parent.report_ended(self.duty.invocation, end, reason, by="child")
        except Exception as exc:
            log.info("report: %s to the parent failed: %s", method, exc)
            return None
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
            tries = self._s.stops
        log.info("report.%s session=%s invocation=%s tries=%d reason=%s", outcome,
                 self._session(), self.duty.invocation, tries, reason)
        record({"at": time.time(), "parent": self.duty.parent, "child": self.duty.child,
                "target": self.duty.target, "session": self._session(),
                "invocation": self.duty.invocation, "outcome": outcome, "tries": tries,
                "reason": reason}, self._env)


__all__ = ["REPORT_ENV", "ROUTES_GROUP", "KINDS_GROUP", "SESSION_ROUTE", "TARGETS", "HELD",
           "HELD_ONE_WORD", "NO_REPORT_OWED", "NOT_SENT", "OUTCOMES", "Duty", "DutyError",
           "read_duty", "duty_line", "duty_text", "Kind", "PATH", "kinds", "route",
           "Verdict", "check", "store_path", "record", "outcomes", "NoReportOwed",
           "Reporter"]
