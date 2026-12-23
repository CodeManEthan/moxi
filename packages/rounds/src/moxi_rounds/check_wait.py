"""The alert of a run that has waited too long in the machine's check line.

A run that waits for a place of the check lock (`check_line.slot`, or a coordinated wait
that polls lanes) calls its `Alert` at each poll with its ticket. The first poll past
`check_lock.stall_notice_minutes` (`minutes`) after the wait began tells, once per wait:

- to whom: a check's round's lead (`lead_name`: the round's own, else its project's);
  a lander's `ci.local` run, whose ticket names no round, its project's director;
- what: the round and stage, how long it has waited, how many live tickets are ahead of
  it, what holds the lock's places now (each holder's round and stage, or the name of a
  command held by hand (`moxi rounds line --hold`), since when, and
  when its output was last written, or `may be hung` past `check_line.QUIET_S`), and,
  for a coordinated wait, each lane whose last poll could not reach it, with the reason
  the lane gave (`words`). It reads the line as the doctor's check lock row does,
  taking no lock;
- how: through comms' teller (`api.tell`) under the send-only name `rounds`, keyed
  `("check-wait", <repo>, <the wait's identity or ticket number>, <the ticket's since>)`,
  so it goes once even when the process dies after the send; with comms interface 6 it
  passes the heads-up subject `check of <round> <stage> waiting`, so a lead whose
  session is cold gets the heads-up name told. A send comms could not take is tried
  again every `RETRY_S` while the wait goes on.

The run's own output gets the same lines whether or not comms is installed, and what
became of the send. A wait that ends before the threshold tells nothing, and one that
ends after needs no clear line: the check's own result follows. Nothing the alert does
can end the wait: a read or a send that fails is said and passed over.
"""

from __future__ import annotations

import os
import time
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Any

from . import check_line, write
from .errors import UnfencedTest

#: The module and the send-only name the alert goes out under.
MODULE = "rounds"
SENDER = "rounds"
#: The first segment of the alert's teller key.
NOTICE = "check-wait"
#: How often a send comms couldn't take is tried again while the wait goes on, seconds.
RETRY_S = 60.0
#: The setting that holds the threshold, and its default in minutes.
SETTING = "check_lock.stall_notice_minutes"
DEFAULT_MINUTES = 120
#: Where the alert sends the reader.
READ_LINE = "Read the line: moxi doctor rounds"
#: Load comms when the alert is made (the default of `comms`).
LOAD = object()


def minutes(settings) -> int:
    """The machine's `check_lock.stall_notice_minutes`, its default where the settings
    hold no such key."""
    try:
        return int(settings[SETTING])
    except (KeyError, TypeError, ValueError):
        return DEFAULT_MINUTES


def comms_api() -> tuple[Any | None, int]:
    """comms' API and the interface it was loaded at: 6 (the heads-up) when it offers
    it, else 4 (the teller); `(None, 0)` when comms is not installed or offers neither."""
    from moxi import modules

    if not modules.available("comms"):
        return None, 0
    for interface in (6, 4):
        found = modules.load("comms", interface=interface)
        if found.ok:
            return found.api, interface
    return None, 0


def lead_name(round_name: object, settings=None, env=None) -> str | None:
    """The comms name of `round_name`'s lead (`leads.of`): the round's own, else its
    project's; None when none is recorded or the round can't be read."""
    from . import folders, leads
    from .errors import RoundsError

    try:
        project, slug = folders.split(str(round_name))
        home = folders.home(project, settings)
        view = write.look(write.Where(home.project, home.rounds_dir, slug), env=env)
    except RoundsError:
        return None
    lead = leads.of(view.state, home.lead)
    return None if lead is None else lead["name"]


def _output_age_s(record: Mapping, now_s: float) -> float | None:
    """Seconds since a holder's output was last written; None when there is none yet."""
    try:
        seen = os.stat(record["output"])
    except (KeyError, TypeError, OSError):
        return None
    return max(now_s - seen.st_mtime, 0.0) if seen.st_size > 0 else None


def _running(lock_path: Path, at_once: int, now_s: float) -> list[str]:
    """Each live holder of a place, in words: its round and stage, or a held command's
    name, since when, and its output's last write, or that it may be hung; nothing of the
    output for a held command, which names none."""
    from moxi import times

    out = []
    for k in check_line.places(lock_path, at_once):
        record = check_line.holder(check_line.slot_path(lock_path, k))
        if record is None:
            continue
        since = check_line.seconds(record.get("since"))
        words = check_line.run_name(record)
        if since is not None:
            words += f", since {times.clock(since)}"
        if check_line.quiet(record, now_s):
            words += ", may be hung"
        elif record.get("step") != check_line.HOLD_STEP:
            age_s = _output_age_s(record, now_s)
            words += (", no output yet" if age_s is None
                      else f", last output {times.duration(age_s)} ago")
        out.append(words)
    return out


def _ahead(lock_path: Path, ticket: Path) -> int:
    """How many live tickets stand ahead of `ticket` in a line it stands in too
    (`check_line.share_a_place`)."""
    line = sorted((one for one in check_line.tickets(lock_path) if not one.dead),
                  key=check_line.order)
    own_one = next((one for one in line if one.path == ticket), None)
    if own_one is None:
        return len(line)
    return sum(1 for one in line if check_line.order(one) < check_line.order(own_one)
               and check_line.share_a_place(one, own_one))


def words(fields: Mapping, waited_s: float, *, ahead: int, running: list[str],
          unreached: Mapping[str, str] | None = None, lander: bool = False) -> list[str]:
    """The alert's lines: who waits and for how long, the line ahead and what runs, each
    unreachable lane, and where to read the line."""
    from moxi import times

    waited = times.duration(waited_s)
    if lander:
        first = (f"The lander of {fields.get('repo')}: its ci.local run of batch "
                 f"{fields.get('stage')} has waited {waited} in this machine's check "
                 "line")
    else:
        first = (f"{fields.get(write.ROUND)} {fields.get('stage')}: its check has waited "
                 f"{waited} in this machine's check line")
    held = f"{len(running)} running ({'; '.join(running)})" if running else "none running"
    out = [f"{first}: {ahead} ahead, {held}."]
    if unreached:
        out.append("Lanes: " + "; ".join(
            f"{lane} doesn't answer: {reason.removeprefix(f'lane {lane}: ')}"
            for lane, reason in unreached.items()) + ".")
    out.append(READ_LINE)
    return out


def subject(fields: Mapping, *, lander: bool = False) -> str:
    """The heads-up's subject: what waits, with no counts or commands."""
    if lander:
        return f"lander check of {fields.get('repo')} waiting"
    return f"check of {fields.get(write.ROUND)} {fields.get('stage')} waiting"


class Alert:
    """The alert of one wait in the check line whose first place's lock file is
    `lock_path`: called at each poll with the run's ticket and, for a coordinated wait,
    each lane that could not be reached with its reason. It tells once `minutes` after
    its first call (`telling`). `recipient(fields)` gives the comms name to tell from the
    ticket's fields, None for nobody; `lander` says the wait is a lander's `ci.local`
    run. `comms` is comms' API (None for none) at `interface`, `LOAD` to load it at the
    first tell; `say` gets the run's own lines; `clock` gives the time now."""

    def __init__(self, lock_path: Path, *, at_once: int = 1,
                 minutes: int = DEFAULT_MINUTES,
                 recipient: Callable[[Mapping], str | None],
                 lander: bool = False, comms: Any = LOAD, interface: int = 6,
                 say: Callable[[str], None] | None = None,
                 clock: Callable[[], float] = time.time):
        self.lock_path, self.at_once, self.minutes = lock_path, at_once, minutes
        self.recipient, self.lander = recipient, lander
        self.comms, self.interface = comms, interface
        self.say = say or (lambda _line: None)
        self.clock = clock
        self.started: float | None = None
        self.key: tuple | None = None
        self.told = False
        self.retry_at: float | None = None

    def __call__(self, ticket: Path, unreached: Mapping[str, str] | None = None) -> None:
        now = self.clock()
        if self.started is None:
            self.started = now
        if self.told:
            self._retry(now)
            return
        if now - self.started < self.minutes * 60:
            return
        self.told = True
        try:
            self.telling(ticket, now, unreached)
        except UnfencedTest:
            raise
        except Exception as exc:  # noqa: BLE001  (an alert that fails never ends the wait)
            self.say(f"the check-line alert could not be made: {exc}")

    def telling(self, ticket: Path, now: float, unreached: Mapping[str, str] | None) -> None:
        """Read the line, say the alert's lines and tell them once."""
        found = check_line.ticket_at(ticket)
        fields = dict(found.fields) if found is not None else {}
        waited_s = now - self.started
        lines = words(fields, waited_s, ahead=_ahead(self.lock_path, ticket),
                      running=_running(self.lock_path, self.at_once, now),
                      unreached=unreached, lander=self.lander)
        for line in lines:
            self.say(line)
        identity = fields.get("wait") or (str(found.n) if found is not None
                                          else ticket.stem)
        self.key = (NOTICE, str(fields.get("repo") or "-"), str(identity),
                    str(fields.get("since") or "-"))
        to = self.recipient(fields)
        if not to:
            who = "director" if self.lander else "lead"
            self.say(f"no {who} is recorded, so nobody was told")
            return
        if self.comms is LOAD:
            self.comms, self.interface = comms_api()
        if self.comms is None:
            self.say(f"comms is not installed, so {to} was not told")
            return
        heads_up = ({"heads_up": subject(fields, lander=self.lander)}
                    if self.interface >= 6 else {})
        told = self.comms.tell(MODULE, SENDER, self.key, [to], "\n".join(lines),
                               **heads_up)
        self._said(told, to)

    def _retry(self, now: float) -> None:
        if self.retry_at is None or now < self.retry_at or self.comms in (None, LOAD):
            return
        # The next try is set before this one: a retry that writes nothing to the key
        # (another caller's try in flight, or the key already posted) waits its turn.
        self.retry_at = now + RETRY_S
        try:
            told = next((one for one in self.comms.retry_told(MODULE, prefix=self.key)
                         if one.key == self.key), None)
            if told is None:
                # Nothing was written to the key: read what became of it.
                # A send still trying is tried again in turn without a new line.
                told = next(iter(self.comms.told_records(MODULE, key=self.key)), None)
                if told is None or told.state == "trying":
                    return
            self._said(told, ", ".join(told.reached) or "its recipient")
        except UnfencedTest:
            raise
        except Exception as exc:  # noqa: BLE001  (a retry that fails is tried again)
            self.say(f"the check-line alert could not be tried again: {exc}")

    def _said(self, told, to: str) -> None:
        """Say what became of the alert's send, and when to try it again."""
        state = getattr(told, "state", None)
        if state == "trying":
            self.retry_at = self.clock() + RETRY_S
            self.say(f"comms could not take the alert to {to} yet ({told.why}); it is "
                     f"tried again every {RETRY_S:g} s while this run waits")
            return
        self.retry_at = None
        if state == "sent":
            self.say(f"told {to}")
        else:
            self.say(f"the alert to {to} was not sent: {state}: {getattr(told, 'why', '')}")


__all__ = ["MODULE", "SENDER", "NOTICE", "RETRY_S", "SETTING", "DEFAULT_MINUTES",
           "READ_LINE", "LOAD", "minutes", "comms_api", "lead_name", "words", "subject",
           "Alert"]
