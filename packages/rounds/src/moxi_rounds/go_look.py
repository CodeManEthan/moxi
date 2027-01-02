"""Follow the design step of rounds whose go is on record."""

from __future__ import annotations

import hashlib
import sys
import time
from dataclasses import dataclass
from datetime import datetime, timedelta

from moxi import files, modules

from . import folders, going, index, landed, log, paths, queue_read, standing, telling, write
from . import settings as own
from . import state as states
from .errors import Locked, RoundsError, UnfencedTest

EVERY_S = 60
ACTOR = "go-look"
RING_LINE = "There is an update on work you asked to start. Check what is waiting in rounds."
NOW = frozenset({"live", "unchecked"})
HELD = frozenset({"held-cold", "waiting"})


def _say(text: str) -> None:
    print(text, file=sys.stderr)


def _recent(env, now_s: float) -> bool:
    """Whether the last look started less than `EVERY_S` ago, read without writing."""
    try:
        elapsed_s = now_s - float(
            (paths.state_dir(env) / "go-look.at").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return False
    return 0 <= elapsed_s < EVERY_S


def _follows(settings, env) -> bool:
    """Whether any round follows a go, read without making a folder or writing a file."""
    homes, _ = folders.homes(settings)
    for home in homes:
        for row in index.glance(home.project, home.rounds_dir, whole=lambda _: False, env=env):
            if row.status != states.OPEN:
                continue
            try:
                state = states.fold(log.read_round(log.round_log(row.log_dir)))
            except Locked:
                continue
            except (RoundsError, OSError, ValueError, KeyError):
                continue
            if standing.follows(state):
                return True
    return False


def look(*, settings=None, env=None, say=None, now_s: float | None = None) -> None:
    """Run at most once a minute, across all the callers that wake it. When no round
    follows a go, it makes no folder and writes no file."""
    say = say or _say
    try:
        settings = own.load() if settings is None else settings
        now_s = time.time() if now_s is None else now_s
        if _recent(env, now_s):
            return
        if not _follows(settings, env):
            return
        with files.lock(paths.locks_dir(env) / "go-look.lock", timeout_s=0):
            if _recent(env, now_s):
                return
            files.atomic_write(paths.state_dir(env) / "go-look.at", str(now_s))
            _pass(settings, env, say, log.stamp(now_s))
    except files.LockTimeout:
        return
    except UnfencedTest:
        raise
    except Exception as exc:  # noqa: BLE001 -- a wake-up must not fail its caller
        say(f"go: the look stopped ({type(exc).__name__}: {exc})")


def _pass(settings, env, say, now: str) -> None:
    homes, _ = folders.homes(settings)
    access = None
    for home in homes:
        for row in index.glance(home.project, home.rounds_dir, whole=lambda _: False, env=env):
            if row.status != states.OPEN:
                continue
            try:
                state = states.fold(log.read_round(log.round_log(row.log_dir)))
                if not standing.follows(state):
                    continue
                if access is None:
                    access = going.queue_access()
                read = queue_read.read(state.started["at"], launches=True)
                work = standing.work_of(state, row.name, row.log_dir, read, settings=settings,
                                        now=now, access=access)
                if _request(state, work, settings):
                    _ask(row, settings, env, now, access)
                else:
                    notice = _notice(state, row.name, work, settings, now)
                    if notice is not None:
                        _tell(row, state, notice, home.lead, settings, env, now, say)
            except Locked:
                continue
            except (RoundsError, OSError, ValueError, KeyError) as exc:
                say(f"{row.name}: the go could not be followed ({exc})")


def _request(state, work: standing.Work, settings) -> bool:
    return (work.kind == "unasked"
            or (work.kind in {"ended", "dead"}
                and standing.request_number(state) < settings["go.tries"]))


def _try_words(number: int) -> str:
    return "This is the second try." if number == 2 else f"This is try {number}."


def _ask(row, settings, env, now: str, access: going.Queue) -> None:
    where = write.Where(row.project, row.log_dir.parent, row.slug)

    def entries(view, _):
        state = view.state
        if not standing.follows(state):
            return None
        read = queue_read.read(state.started["at"], launches=True)
        work = standing.work_of(state, row.name, row.log_dir, read, settings=settings,
                                now=now, access=access)
        if not _request(state, work, settings):
            return None
        number = standing.request_number(state) + 1
        again = work.kind != "unasked"
        prior = going.last_try(state, going.DESIGN)
        previous = (f"{_try_words(number)} The previous try left this: {work.line}."
                    if again else None)
        brief = going.brief_for(state, row.name, row.log_dir, going.DESIGN,
                                fresh=again or bool(prior), register=view.project_state,
                                previous=previous)
        job = queue_read.field(work.job, "job_id") or prior.get("job")
        return [going.worker_mark(state, going.DESIGN, brief=brief),
                going.tried(going.DESIGN, "queue", number=number, job=job)]

    write.record(where, by=ACTOR, event=entries, wait_s=0, at=now, env=env)


@dataclass(frozen=True)
class Notice:
    what: str
    line: str


def _notice(state, name: str, work: standing.Work, settings, now: str) -> Notice | None:
    if work.kind == "started":
        return Notice("started", f"Started: {state.description}. A session is on it.")
    if work.kind in {"waiting", "running", "queued"}:
        since = work.since
        if since is None and work.kind == "running":
            since = going.launch_at(queue_read.field(work.job, "job_id"))
        if (since is None or datetime.fromisoformat(now) - datetime.fromisoformat(since)
                < timedelta(minutes=settings["go.look_minutes"])):
            return None
        return Notice("late", work.line)
    if work.kind == "unavailable":
        return Notice("late", work.line)
    if work.kind in {"dead", "ended", "held", "quiet"}:
        fix = "" if work.kind == "held" else f". Ask again: moxi rounds go {name}"
        return Notice("stuck", work.line + fix)
    return None


def _comms():
    found = modules.load("comms", interface=8)
    return found.api if found.ok else None


def _names(comms, state, lead: str | None) -> list[str]:
    go = state.started
    owner = comms.owner(go["session"]) if go.get("session") and not go.get("chat") else None
    return list(dict.fromkeys(name for name in (
        getattr(owner, "identity", None), state.lead, lead, comms.queue_owner()) if name))


def _delivery(told, name: str) -> str | None:
    for one in told.sends:
        if one.state not in {"would-send", "sent"}:
            continue
        if name in one.deliveries:
            return one.deliveries[name]
        if len(one.deliveries) == 1:
            return next(iter(one.deliveries.values()))
    return None


def _checked(comms, key: tuple[str, ...], name: str, line: str) -> str | None:
    result = comms.tell(telling.MODULE, telling.SENDER, (*key, "probe", name),
                        [name], line, dry_run=True)
    return _delivery(result, name)


def _lead_line(round_name: str, name: str, line: str) -> str:
    return f"{line} To take the lead: moxi rounds mark {round_name} --lead {name}"


def _primary(comms, key: tuple[str, ...], names: list[str], round_name: str,
             line: str) -> tuple[str | None, str]:
    held = None
    unread = not names
    for name in names:
        delivery = _checked(comms, key, name, _lead_line(round_name, name, line))
        if delivery in NOW:
            return name, "live"
        if delivery in HELD:
            held = held or name
        elif delivery != "unbound":
            unread = True
    if held is not None:
        return held, "held"
    return None, "unread" if unread else "unbound"


def _send(comms, key: tuple[str, ...], name: str, line: str) -> str | None:
    result = comms.tell(telling.MODULE, telling.SENDER, key, [name], line)
    return _delivery(result, name)


def _mail(comms, key, state, row, notice, lead, settings) -> tuple[list[str], str | None]:
    names = _names(comms, state, lead)
    line = f"{row.name}: {notice.line}"
    name, route = _primary(comms, key, names, row.name, line)
    reached = []
    reason = None
    if name is None:
        reason = ("its lead has no session" if route == "unbound"
                  else "comms could not confirm delivery")
    else:
        delivery = _send(comms, (*key, "primary"), name, _lead_line(row.name, name, line))
        if delivery in NOW | HELD:
            reached.append(name)
        if delivery not in NOW:
            reason = ("comms is holding the notice" if delivery in HELD
                      else "comms could not confirm delivery")
    if notice.what in {"started", "stuck"}:
        for copy in landed.names(settings, row.project):
            if copy == name or _checked(comms, key, copy, line) not in NOW | HELD:
                continue
            if _send(comms, (*key, "copy", copy), copy, line) in NOW | HELD:
                reached.append(copy)
    return reached, reason


def _chat(comms, identity: str) -> str:
    if not comms.chat_link(identity).linked:
        return "off"
    return comms.ring_chat(by=ACTOR, what=RING_LINE, identity=identity).state


def _notice_key(name: str, request: int, notice: Notice) -> tuple[str, ...]:
    digest = hashlib.sha256(notice.line.encode("utf-8")).hexdigest()
    return ("go", name, str(request), notice.what, digest)


def _tell(row, state, notice, lead, settings, env, now, say) -> None:
    """Deliver outside the round lock, then record the routes that reached someone."""
    request = standing.request_event(state)
    records = standing.notices(state)
    recipients = {name for entry in records
                  if entry["what"] == notice.what and entry.get("message") == notice.line
                  for name in entry.get("to") or ()}
    chat = state.started.get("chat") if notice.what != "started" else None
    address = f"chat:{chat}" if chat else None
    reached = []
    fallback = []
    comms = _comms()
    if comms is None:
        fallback.append("comms is not installed")
    else:
        if not recipients - {address}:
            try:
                reached, reason = _mail(comms, _notice_key(row.name, request, notice), state,
                                        row, notice, lead, settings)
                if reason:
                    fallback.append(reason)
            except UnfencedTest:
                raise
            except Exception as exc:  # noqa: BLE001 -- an unread comms leaves the notice visible
                say(f"{row.name}: the go notice could not be sent ({exc})")
                fallback.append("comms could not confirm delivery")
        if chat and address not in recipients:
            try:
                ring = _chat(comms, chat)
            except UnfencedTest:
                raise
            except Exception as exc:  # noqa: BLE001 -- a failed ring leaves the notice visible
                say(f"{row.name}: the chat could not be rung ({exc})")
                ring = "failed"
            if ring == "rung":
                reached.append(address)
            elif ring != "too-soon":
                fallback.append("the chat could not be reached")
    entries = []
    if reached:
        entries.append(write.Entry("go.told", {"what": notice.what, "to": reached,
                                               "message": notice.line}))
    if fallback and notice.what != "started":
        message = f"{notice.line.rstrip('.')}. {', and '.join(fallback)}."
        newest = next((one for one in reversed(records) if one["what"] == "stuck"
                       and one.get("to") == []), None)
        if newest is None or newest.get("message") != message:
            entries.append(write.Entry("go.told", {"what": "stuck", "to": [],
                                                   "message": message}))
    if entries:
        where = write.Where(row.project, row.log_dir.parent, row.slug)

        def current(view, _):
            if standing.follows(view.state) and standing.request_event(view.state) == request:
                return entries
            return None

        write.record(where, by=ACTOR, event=current, wait_s=0, at=now, env=env)
