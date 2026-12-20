"""`moxi cloud triggers check`: the trigger ledger joined with the gate's admissions by
brief hash, and what that finds told once each.

The check reads the ledger (`moxi_cloud.ledger`), the gate's records (`admitted.jsonl`,
`refusals.jsonl`, `round_on.json`; `moxi_cloud.gate`) and cloud's settings for the data
repos and its own two keys. It reads no rounds: an admission holds the round's lead.

**The lines**, in this order (`KINDS`):

- `not-fed`: one line for each list page that did not feed the ledger, and one when no
  page fed it within `triggers_check.fresh_s`. The lines name the one-page limit, since
  the check may not see triggers below the newest page;
- `skipped-round`: a build whose brief hash no admission holds, with its name, repos,
  when and how it was made. A trigger is a build when it attaches a repo other than a
  data repo and its brief has no `Not a build:` line standing alone;
- `before-gate`: one line counting the builds with no admission made before the round
  half was first on (`round_on.json`), or the current count while it never was; a
  larger never-on count is a new line, so triggers already known before the gate don't
  each get a line;
- `not-a-build`: a trigger whose brief has a `Not a build:` line and no commission line,
  with that line;
- `admitted`: a trigger whose brief hash an admission holds, with its name, the stage
  and the session that sent it;
- `refusals`: per session, how many calls the gate refused since the last check.

**Who hears each.** `admitted` goes to the round's lead the admission names; every other
kind goes to the names in `triggers_check.tell`. With comms (interface `COMMS_INTERFACE`)
and someone to tell, a line goes through comms' teller under cloud's reserved name
`SENDER`, and each check first has the teller try again what it still holds for cloud
(`retry_told`). Without comms, or with no one to tell, the line is printed only.

**Once each.** A line's key starts with `KEY_HEAD` and its kind: then the trigger's id and
the first `HASH_CHARS` of its brief hash for a trigger's line, so a trigger given a new
brief is a new line; round_on.json's time, or `never-on` and the current count, for
`before-gate`; the session and where its first counted refusal stands in
`refusals.jsonl` (`<at>#<n>`, its time and its place among the refusals of that time) for
`refusals`; the segment `list` and that list's time for a page that did not feed; and the
segment `fresh` and the last feeding page's time (or `never`) for the freshness line.
The two `not-fed` keys stay distinct even when both list lines have the same time. The
check's record, `check.json` in the gate's records folder, holds each key shown (told or
printed), how far `refusals.jsonl` has been seen, and how far each session has been
counted. A line whose key is there is not shown again;
`--all` prints every line found, shown before or not. A tell that raises leaves its line
unshown, so the next check tries it again. One check runs at a time (`check.lock`).
"""

from __future__ import annotations

import json
import logging
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from datetime import datetime

from . import gate, ledger, triggers
from .settings import MODULE

log = logging.getLogger(__name__)

#: cloud's reserved comms name, which every tell goes under.
SENDER = "cloud"
#: The comms interface that offers the teller.
COMMS_INTERFACE = 4
#: The check's record, and its lock, in the gate's records folder.
RECORD = "check.json"
LOCK = "check.lock"
#: How long a check waits for another to end, in seconds.
LOCK_WAIT_S = 10.0
#: The first segment of every key the check tells under.
KEY_HEAD = "triggers"
#: How much of a brief hash a trigger line's key holds.
HASH_CHARS = 12
#: The line kinds, in the order the check gives them.
NOT_FED = "not-fed"
SKIPPED = "skipped-round"
BEFORE_GATE = "before-gate"
NOT_A_BUILD = "not-a-build"
ADMITTED = "admitted"
REFUSALS = "refusals"
KINDS = (NOT_FED, SKIPPED, BEFORE_GATE, NOT_A_BUILD, ADMITTED, REFUSALS)


@dataclass(frozen=True)
class Line:
    """One thing the check found: its kind, its teller key, its text and who hears it
    (none: printed only)."""

    kind: str
    key: tuple[str, ...]
    text: str
    to: tuple[str, ...] = ()


@dataclass(frozen=True)
class Found:
    """What the check found: every line, how far `refusals.jsonl` was seen, and how
    far each session was counted (`(at, n)`: the last refusal's time and its place
    among refusals at that time)."""

    lines: tuple[Line, ...]
    refusals_through: tuple[str, int] | None = None
    refusals_by_session: dict[str, tuple[str, int]] = field(default_factory=dict)


@dataclass
class Checked:
    """What a check did: every line found, the ones shown now, and those whose tell
    raised (with why)."""

    lines: tuple[Line, ...] = ()
    shown: list[Line] = field(default_factory=list)
    failed: list[tuple[Line, str]] = field(default_factory=list)


# -- finding the lines ---------------------------------------------------------------

def find(*, tell: tuple[str, ...], fresh_s: int, data: frozenset[str],
         refusals_after: tuple[str, int] | None = None,
         refusals_by_session: Mapping[str, tuple[str, int] | None] | None = None,
         env: Mapping[str, str] | None = None, now: float | None = None) -> Found:
    """Every line the check finds now (see the module's docs), reading the ledger and
    the gate's records. `tell` is who hears every kind but `admitted`; `data` the data
    repos; `refusals_after` the starting place for a session not in
    `refusals_by_session`."""
    from moxi import files

    now = time.time() if now is None else now
    found = ledger.read(env)
    records_dir = gate.state_dir(env)
    admitted: dict[str, dict] = {}
    for one in files.read_records(records_dir / gate.ADMITTED):
        if isinstance(one.get("brief_hash"), str):
            admitted[one["brief_hash"]] = one
    since = gate.round_on_since(env)
    lines: dict[str, list[Line]] = {kind: [] for kind in KINDS}
    lines[NOT_FED] += [_list_not_fed(at, tell) for at in found.not_fed_lists]
    last = _epoch(found.last_list)
    if last is None or now - last > fresh_s:
        lines[NOT_FED].append(_fresh_not_fed(found.last_list, fresh_s, tell))
    data_names = {repo.casefold() for repo in data}
    before = []
    for trigger in sorted(found.triggers.values(),
                          key=lambda one: (one.get("created_at") or "", one["id"])):
        kind = _kind(trigger, admitted, data_names)
        if kind == SKIPPED and _before(trigger.get("created_at"), since):
            before.append(trigger)
        elif kind == ADMITTED:
            lines[kind].append(_admitted(trigger, admitted[trigger["brief_hash"]]))
        elif kind is not None:
            lines[kind].append(_trigger_line(kind, trigger, tell))
    if before:
        lines[BEFORE_GATE].append(_before_gate(len(before), since, tell))
    counted, through, by_session = _refusals_by_session(
        files.read_records(records_dir / gate.REFUSALS), refusals_by_session or {},
        refusals_after)
    lines[REFUSALS] += [_refusal_line(session, ones, first, tell)
                        for session, ones, first in counted]
    return Found(tuple(line for kind in KINDS for line in lines[kind]),
                 through or refusals_after, by_session)


def _kind(trigger: Mapping, admitted: Mapping, data_names: set[str]) -> str | None:
    """The kind of a trigger's line, or None for a trigger the check says nothing of."""
    declared = [one for one in trigger.get("declared") or () if isinstance(one, str)]
    stands_alone = [one for one in declared if one.startswith(triggers.NOT_A_BUILD)]
    if stands_alone and len(stands_alone) == len(declared):
        return NOT_A_BUILD
    if trigger.get("brief_hash") in admitted:
        return ADMITTED
    if any(repo.casefold() not in data_names for repo in trigger.get("repos") or ()):
        return SKIPPED
    return None


def _before(created_at: object, since: str | None) -> bool:
    """True when a trigger made at `created_at` predates the round half's first time
    on, `since`, or the round half never was on. A trigger made at a time that doesn't
    read is not."""
    if since is None:
        return True
    made, gate_on = _epoch(created_at), _epoch(since)
    return made is not None and gate_on is not None and made < gate_on


def _refusals(records: list[dict], after: tuple[str, int] | None,
              ) -> tuple[list[tuple[str, list[dict], str]], tuple[str, int] | None]:
    """The refusals after `after`, by session in the order each first appears, each
    with where its first one stands (`<at>#<n>`: its time, and its place among the
    refusals of that time); and how far that counts: the last one's time and how many
    share it."""
    skip_at, skip_n = after if after else ("", 0)
    by_session: dict[str, list[dict]] = {}
    firsts: dict[str, str] = {}
    at_count: dict[str, int] = {}
    through: tuple[str, int] | None = None
    for one in records:
        at = one.get("at") if isinstance(one.get("at"), str) else ""
        at_count[at] = at_count.get(at, 0) + 1
        if after and (at < skip_at or (at == skip_at and at_count[at] <= skip_n)):
            continue
        session = one.get("session") if isinstance(one.get("session"), str) else "no session"
        by_session.setdefault(session, []).append(one)
        firsts.setdefault(session, f"{at or 'unknown'}#{at_count[at]}")  # noqa: MX7 -- a key segment, not shown
        through = (at, at_count[at])
    return ([(session, ones, firsts[session]) for session, ones in by_session.items()],
            through)


def _refusals_by_session(
        records: list[dict], after: Mapping[str, tuple[str, int] | None],
        default_after: tuple[str, int] | None,
        ) -> tuple[list[tuple[str, list[dict], str]], tuple[str, int] | None,
                   dict[str, tuple[str, int]]]:
    """The refusals after each session's cursor, plus the last position seen overall
    and for every session with new refusals."""
    by_session: dict[str, list[dict]] = {}
    firsts: dict[str, str] = {}
    at_count: dict[str, int] = {}
    through: tuple[str, int] | None = None
    session_through: dict[str, tuple[str, int]] = {}
    for one in records:
        at = one.get("at") if isinstance(one.get("at"), str) else ""
        at_count[at] = at_count.get(at, 0) + 1
        position = (at, at_count[at])
        through = position
        session = one.get("session") if isinstance(one.get("session"), str) \
            else "no session"
        cursor = after[session] if session in after else default_after
        if cursor and (at < cursor[0] or (at == cursor[0] and at_count[at] <= cursor[1])):
            continue
        by_session.setdefault(session, []).append(one)
        firsts.setdefault(session, f"{at or 'unknown'}#{at_count[at]}")  # noqa: MX7 -- a key segment, not shown
        session_through[session] = position
    counted = [(session, ones, firsts[session]) for session, ones in by_session.items()]
    return counted, through, session_through


# -- the texts -----------------------------------------------------------------------

def _named(trigger: Mapping) -> str:
    name = trigger.get("name")
    return f"{name} ({trigger['id']})" if name else trigger["id"]


def _repos(trigger: Mapping) -> str:
    repos = [one for one in trigger.get("repos") or () if isinstance(one, str)]
    return ", ".join(repos) if repos else "no repository"


def _moment(at: object) -> str:
    from moxi import times

    return times.moment(at) if isinstance(at, str) and _epoch(at) is not None \
        else "at a time the ledger doesn't hold"


def _trigger_key(kind: str, trigger: Mapping) -> tuple[str, ...]:
    hashed = trigger.get("brief_hash")
    return (KEY_HEAD, kind, trigger["id"],
            hashed[:HASH_CHARS] if isinstance(hashed, str) and hashed else "no-brief")


def _trigger_line(kind: str, trigger: Mapping, tell: tuple[str, ...]) -> Line:
    if kind == NOT_A_BUILD:
        said = next(one for one in trigger["declared"]
                    if one.startswith(triggers.NOT_A_BUILD))
        text = (f"not a build: the cloud trigger {_named(trigger)}, attaching "
                f"{_repos(trigger)}, says `{said}`.")
    else:
        via = trigger.get("created_via")
        text = (f"skipped round: the cloud trigger {_named(trigger)} attaches "
                f"{_repos(trigger)}, and no admission of the trigger gate holds its "
                f"brief. It was made {_moment(trigger.get('created_at'))}"
                + (f" via {via}" if isinstance(via, str) and via else "")
                + ". A cloud build starts only from a commissioned build of a round.")
    return Line(kind, _trigger_key(kind, trigger), text, tell)


def _admitted(trigger: Mapping, admission: Mapping) -> Line:
    lead = admission.get("lead")
    session = admission.get("session") or "a session the admission doesn't name"
    text = (f"admitted: the cloud trigger {_named(trigger)} was admitted on "
            f"{admission.get('round')} {admission.get('stage')} "
            f"{_moment(admission.get('at'))}, sent by session {session}; it attaches "
            f"{_repos(trigger)}.")
    return Line(ADMITTED, _trigger_key(ADMITTED, trigger), text,
                (lead,) if isinstance(lead, str) and lead else ())


def _before_gate(n: int, since: str | None, tell: tuple[str, ...]) -> Line:
    builds = "1 cloud build" if n == 1 else f"{n} cloud builds"
    if since is None:
        text = (f"skipped round: {builds} with no admission, and the trigger gate's "
                "round half has never judged a call; they are counted here, not told "
                "one by one.")
    else:
        text = (f"skipped round: {builds} with no admission were made before the "
                f"trigger gate's round half was first on, {_moment(since)}; they are "
                "counted here, not told one by one.")
    key = (KEY_HEAD, BEFORE_GATE, since) if since is not None \
        else (KEY_HEAD, BEFORE_GATE, "never-on", str(n))
    return Line(BEFORE_GATE, key, text, tell)


def _refusal_line(session: str, ones: list[dict], first: str,
                  tell: tuple[str, ...]) -> Line:
    n = len(ones)
    names = sorted({one["trigger"] for one in ones if isinstance(one.get("trigger"), str)})
    calls = "1 call" if n == 1 else f"{n} calls"
    text = (f"refusals: the trigger gate refused {calls} from session {session} since "
            f"the last check, the last {_moment(ones[-1].get('at'))}"
            + (f"; triggers named: {', '.join(names)}" if names else "") + ".")
    return Line(REFUSALS, (KEY_HEAD, REFUSALS, session, first), text, tell)


def _list_not_fed(at: str, tell: tuple[str, ...]) -> Line:
    text = (f"not fed: the RemoteTrigger list {_moment(at)} did not prove a continuous "
            "newest-first page back to a trigger an earlier page held. RemoteTrigger "
            "list returns only the newest page, so the ledger may have missed triggers "
            "below it. Run list more often; a page feeds the ledger when its oldest "
            "trigger was on an earlier newest-first page, or when it is the whole list.")
    return Line(NOT_FED, (KEY_HEAD, NOT_FED, "list", at), text, tell)


def _fresh_not_fed(last: str | None, fresh_s: int, tell: tuple[str, ...]) -> Line:
    from moxi import times

    span = f"since {_moment(last)}" if last else "ever"
    fresh = times.duration(fresh_s)
    text = (f"not fed: no RemoteTrigger list page has fed the trigger ledger {span} "
            f"(it counts as fresh for {fresh}). RemoteTrigger list returns only the "
            "newest page, so the ledger may have missed triggers below it. Run list "
            "more often in a Claude Code session with turns and cloud installed; a "
            "page feeds the ledger when its oldest trigger was on an earlier "
            "newest-first page, or when it is the whole list.")
    return Line(NOT_FED, (KEY_HEAD, NOT_FED, "fresh", last or "never"), text, tell)


def _epoch(at: object) -> float | None:
    if not isinstance(at, str) or not at:
        return None
    try:
        found = datetime.fromisoformat(at.replace("Z", "+00:00"))
    except ValueError:
        return None
    return found.timestamp() if found.tzinfo is not None else None


# -- the record ----------------------------------------------------------------------

def _read_record(
        env: Mapping[str, str] | None,
        ) -> tuple[set[tuple[str, ...]], tuple[str, int] | None,
                   dict[str, tuple[str, int] | None]]:
    try:
        held = json.loads((gate.state_dir(env) / RECORD).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return set(), None, {}
    if not isinstance(held, dict):
        return set(), None, {}
    shown = {tuple(key) for key in held.get("shown") or ()
             if isinstance(key, list) and all(isinstance(part, str) for part in key)}
    through = held.get("refusals_through")
    if not (isinstance(through, list) and len(through) == 2
            and isinstance(through[0], str) and isinstance(through[1], int)):
        through = None
    sessions = held.get("refusals_by_session")
    by_session: dict[str, tuple[str, int] | None] = {}
    if isinstance(sessions, dict):
        for session, position in sessions.items():
            if not isinstance(session, str):
                continue
            if position is None:
                by_session[session] = None
            elif (isinstance(position, list) and len(position) == 2
                  and isinstance(position[0], str) and isinstance(position[1], int)):
                by_session[session] = (position[0], position[1])
    return shown, (through[0], through[1]) if through else None, by_session


def _write_record(shown: set[tuple[str, ...]], through: tuple[str, int] | None,
                  by_session: Mapping[str, tuple[str, int] | None],
                  env: Mapping[str, str] | None) -> None:
    from moxi import files

    files.atomic_write(gate.state_dir(env) / RECORD, json.dumps(
        {"shown": sorted(list(key) for key in shown),
         "refusals_through": list(through) if through else None,
         "refusals_by_session": {
             session: list(position) if position else None
             for session, position in sorted(by_session.items())}}, indent=1) + "\n")


# -- the run -------------------------------------------------------------------------

def comms_api():
    """comms' teller (`tell`, `retry_told`), or None without it."""
    from moxi import modules

    if not modules.available("comms"):
        return None
    found = modules.load("comms", interface=COMMS_INTERFACE)
    api = found.api if found.ok else None
    if api is None or not all(callable(getattr(api, name, None))
                              for name in ("tell", "retry_told")):
        return None
    return api


def run(*, show_all: bool = False, say: Callable[[str], None] = print,
        env: Mapping[str, str] | None = None, now: float | None = None) -> Checked:
    """One check (see the module's docs): find the lines, show each not shown before
    (all of them with `show_all`), and keep the record. Raises
    `moxi.config.ConfigError` when cloud's settings don't read, and
    `moxi.files.LockTimeout` while another check runs."""
    from moxi import files

    from . import settings

    cloud = settings.read(env)
    data = gate.data_repos(env)
    records_dir = gate.state_dir(env)
    files.private_dir(records_dir)
    with files.lock(records_dir / LOCK, timeout_s=LOCK_WAIT_S):
        shown, default_after, after = _read_record(env)
        found = find(tell=cloud.check_tell, fresh_s=cloud.check_fresh_s, data=data,
                     refusals_after=default_after, refusals_by_session=after, env=env,
                     now=now)
        comms = comms_api()
        if comms is not None:
            try:
                comms.retry_told(MODULE, prefix=(KEY_HEAD,))
            except Exception as exc:  # noqa: BLE001 - a retry that breaks leaves the new lines to tell
                log.warning("cloud's trigger check could not retry its tells: %s", exc)
        done = Checked(found.lines)
        refusals_by_session = dict(after)
        for line in found.lines:
            session = line.key[2] if line.kind == REFUSALS else None
            if (session is not None and session not in refusals_by_session
                    and line.key in shown):
                shown.remove(line.key)
            new = line.key not in shown
            if not (new or show_all):
                continue
            if not new:
                say(line.text)
                continue
            why = _show(line, comms, say)
            if why is None:
                shown.add(line.key)
                done.shown.append(line)
                if session is not None:
                    refusals_by_session[session] = found.refusals_by_session[session]
            else:
                done.failed.append((line, why))
                if session is not None and session not in refusals_by_session:
                    refusals_by_session[session] = default_after
        _write_record(shown, found.refusals_through, refusals_by_session, env)
    if not done.shown and not done.failed and not show_all:
        before = len(found.lines)
        say("nothing new" + (f" ({before} line{'s' if before != 1 else ''} shown before; "
                             "--all prints them)" if before else ""))
    return done


def _show(line: Line, comms, say: Callable[[str], None]) -> str | None:
    """Print `line` and tell it to its names when comms is here; why the tell raised,
    or None."""
    say(line.text)
    if comms is None or not line.to:
        say(f"  printed only: {'comms is not installed' if comms is None else 'no one to tell'}")
        return None
    try:
        told = comms.tell(MODULE, SENDER, line.key, list(line.to), line.text)
    except Exception as exc:  # noqa: BLE001 - a tell that breaks is shown, and tried at the next check
        say(f"  not told: {type(exc).__name__}: {exc}")
        return f"{type(exc).__name__}: {exc}"
    for told_line in told.lines():
        say(f"  {told_line}")
    return None


__all__ = ["ADMITTED", "BEFORE_GATE", "COMMS_INTERFACE", "Checked", "Found", "HASH_CHARS",
           "KEY_HEAD", "KINDS", "LOCK", "LOCK_WAIT_S", "Line", "NOT_A_BUILD", "NOT_FED",
           "RECORD", "REFUSALS", "SENDER", "SKIPPED", "comms_api", "find", "run"]
