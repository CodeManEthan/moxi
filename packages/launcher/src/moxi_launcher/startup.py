"""Startup screens: the screens a harness shows before any hook can run, watched in every
slot launch and answered when their settings say so.

Claude Code can open on a screen of its own before the session starts: the folder-trust
screen, its question about an added directory, the development-channels screen, and the
bypass-permissions warning. Nothing inside the session can answer them. The launcher's startup list (`SCREENS`) holds each,
by harness, with the setting that lets the launcher answer it: `startup.trust_dialog`,
`startup.dev_channels_dialog` and `startup.bypass_warning`, all off by default. Three
more are on the list with no setting, since the launcher never answers them: Antigravity
CLI's folder-trust screen, Claude Code's first-run theme picker and welcome screen, drawn
in a config folder it has never run in, and its Claude-in-Chrome dialog, drawn once
onboarding is done until a person answers it. One more has no setting and is answered for
one folder alone: Claude Code's question about a directory passed with `--add-dir`, since
every launch passes its own scratch folder that way (`compose.common.with_launch_scratch`).
In a slot launch the watch reads every screen on the list, whatever the settings say, through
slots' screen calls, which recognise each screen by its content and press only the keys
it declares. In this terminal the person answers them; headless runs do not show them.
slots' exit dialog is not a startup screen and is never on the list.

**The rule: the launcher presses a key only on a screen it has just seen showing and whose
setting is on. A screen on the list whose setting is off, or that has no setting, ends
the watch at once, with nothing pressed: the launch fails `screen-not-answered` (a
relaunch is flagged instead; see `targets`), naming the setting that would answer it, or
what a person does to get past a screen with none.** A screen that never shows, or that
leaves on its own (a person attached and answered it) before the watch reads it, is not a
finding. The question about an added directory has a rule of its own, below.

The watch never stops the session. In a launch the run queue did not make it stays in its
slot for a person. A launch the queue made has failed its job by then, so `targets` ends its
session when the launch fails at a screen on the list, which frees the slot; the words here
say only what showed and what gets the next launch past it.

**The question about an added directory (`ADD_DIR_SCREEN`) is answered "Yes, add it" only
while the one directory it names is this launch's own scratch folder**, compared as a whole
path (`own_dirs`). That answer lets Claude Code load skills, commands and agents from the
directory, so a folder a person passed with `add_dir`, another launch's folder, or a name
that can't be read for sure ends the watch at once as `screen-not-answered`, with nothing
pressed. `listed` binds slots' screen to the folder, and slots checks the name again on
every read it presses a key on. Claude Code asks about each directory on a screen of its
own, in the order they were passed, and a launch passes its scratch folder last.

`watch` is the loop. After the slot's session starts, every `INTERVAL_S` until the session
is ready or `startup.wait_s` has passed (without turns it runs to the bound), it reads the
pane with `read_screen`, which sends nothing. When a screen whose setting is off shows, it
records a `startup-screen` event with the outcome `not-answered` and the rows slots read,
and ends `failed`, `screen-not-answered`. When a screen whose setting is on shows, it calls
`answer_screen` with what remains of the bound (at most `ANSWER_WAIT_S`), since that bound
covers the whole call, keys and settling included, and records the outcome as a
`startup-screen` event. Each event carries what the caller noted for its screen (the
folder and file the trust screen is about, the settings file the bypass answer makes
Claude Code write). slots' outcome words decide what follows:

- `gone`: the screen was answered and left; the loop goes on. So does `not-ended`, which
  slots gives only for a screen that must end its pane, and the pane is still there.
- `mismatch` whose `why` starts with the word `not-settled`: slots' settle bound ran out
  before the screen held still. It is recorded as `not-settled`, and one interval later
  the loop answers the screen again if it still shows, while the bound has time left. If
  the bound runs out this way, the watch ends at its bound and the ready wait decides.
- any other `mismatch`: slots could not answer the screen. The loop reads the pane once
  more. If that read still shows the same screen, the launch fails `screen-mismatch`, with
  slots' capture of the screen, and nothing more is sent to the session. If the screen has
  left (a person attached and answered it, or it went on its own), the loop goes on.
- `ended`, `ended-without-screen` or `no-pane`: the pane died or is gone, and the launch
  fails `exited`. So does a dead pane at any read, the read after a `mismatch` included,
  and a `mismatch` whose last read (`Answer.seen`) found the pane dead: a session that died
  after Enter on the screen exited, it did not show another screen.

No answer is started with less than `MIN_ANSWER_S` left. An answer may run up to 5 s past
the wait it is given (slots waits that long for a screen to leave after Enter), so the time
left is read from the clock after each one, and a watch may end up to 5 s past its bound. slots' `why` is words for a
person, recorded beside the outcome with the keys slots sent; its leading `not-settled` is
the one word the loop reads in it. Any slots error from a read or an answer (its server
not answering, slots failing, the slot gone from its registry) stops the watch, and the
ready wait decides.

No Codex screen is declared, so a Codex slot launch watches none. Its folder's trust is
settled on its own argv (`codex_trust`), so Codex's trust screen does not show.

The three settings are the launcher's install questions (`QUESTIONS` in its
announcement), which `moxi install launcher` asks under the core's rules once slots is
installed, since each `needs` slots.
"""

from __future__ import annotations

import logging
import os
import sqlite3
import time
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from . import store

log = logging.getLogger("moxi.launcher.startup")

#: How often the loop reads the pane, in seconds.
INTERVAL_S = 0.25
#: The most one `answer_screen` call may take, in seconds.
ANSWER_WAIT_S = 5.0
#: The least time left in the bound worth starting an answer with: slots needs two reads
#: half a second apart before it presses anything.
MIN_ANSWER_S = 1.0
#: The `events` kind of each screen the loop answered.
EVENT = "startup-screen"
#: slots' answers after which the loop goes on watching.
GO_ON = frozenset({"gone", "not-ended"})
#: slots' answer when it could not answer a screen in its bound.
MISMATCH = "mismatch"
#: The word a `mismatch`'s `why` starts with when slots' settle bound ran out: the screen
#: had not settled. It is also the outcome the loop records for that answer. slots' API
#: module does not export it, so the launcher keeps its own.
NOT_SETTLED = "not-settled"
#: slots' answers that mean the pane died or is gone.
PANE_ENDED = frozenset({"ended", "ended-without-screen", "no-pane"})
#: The reasons a launch fails with here.
EXITED = "exited"
SCREEN_MISMATCH = "screen-mismatch"
SCREEN_NOT_ANSWERED = "screen-not-answered"
#: The outcome recorded for a screen the loop saw and did not answer.
NOT_ANSWERED = "not-answered"

#: Claude Code's question about a directory passed with `--add-dir`, by slots' name.
ADD_DIR_SCREEN = "CLAUDE_ADD_DIR"

#: The launcher's startup list: by harness, each screen a session may draw before it
#: starts, with the setting that lets the launcher answer it (None: the launcher never
#: answers it, but for `ADD_DIR_SCREEN` about the launch's own scratch folder), by the name
#: slots declares the screen under.
SCREENS = {
    "antigravity": ((None, "AGY_TRUST_DIR"),),
    "claude": (("startup.trust_dialog", "CLAUDE_TRUST_DIR"),
               (None, ADD_DIR_SCREEN),
               ("startup.dev_channels_dialog", "CLAUDE_DEV_CHANNELS"),
               ("startup.bypass_warning", "CLAUDE_BYPASS_WARNING"),
               (None, "CLAUDE_THEME_PICKER"),
               (None, "CLAUDE_WELCOME"),
               (None, "CLAUDE_CHROME_DIALOG")),
}

#: The screens a harness can draw mid-run that only a person may answer, by harness,
#: by the name slots declares the screen under.
HELD = {
    "antigravity": ("AGY_QUOTA", "AGY_FILE_ACCESS", "AGY_CARD"),
}

#: The hint of Claude Code's two first-run screens.
FIRST_RUN_HINT = ("Claude Code's first-run setup is not done for this config folder: run "
                  "`claude` once in a terminal with the same `CLAUDE_CONFIG_DIR` and "
                  "finish it")

#: What agy's folder-trust screen showing says, and where to look.
AGY_TRUST_HINT = ("agy's folder-trust screen showed although the launch trusted this "
                  "folder for agy, so the installed agy did not take the launcher's "
                  "--settings word: run moxi doctor to check catalog.antigravity against "
                  "agy --help")

#: What gets a launch past Claude Code's question about a folder that isn't its own.
ADD_DIR_HINT = ("Claude Code doesn't ask about a folder it trusts: run `claude` once in that "
                "folder in a terminal and trust it there, or leave the folder out of the "
                "launch's add_dir")

#: What gets a slot launch past each screen, for the line of a launch held on it.
HINTS = {
    "AGY_FILE_ACCESS":
        "attach to the slot and answer it, or end the job with moxi launcher queue "
        "remove --end <job>",
    "AGY_TRUST_DIR":
        AGY_TRUST_HINT + ", then attach to the slot and answer it, or end the launch "
        "with moxi launcher exit-session",
    ADD_DIR_SCREEN:
        "attach to the slot and answer it. " + ADD_DIR_HINT,
    "CLAUDE_TRUST_DIR":
        "to let slot launches past it, run: moxi config set launcher startup.trust_dialog "
        "true",
    "CLAUDE_DEV_CHANNELS":
        "to let slot launches past it, run: moxi config set launcher "
        "startup.dev_channels_dialog true",
    "CLAUDE_BYPASS_WARNING":
        "to let slot launches past it, run: moxi config set launcher "
        "startup.bypass_warning true; or run one bypass launch in a terminal and accept "
        "the warning there. Either way Claude Code writes "
        "skipDangerousModePermissionPrompt into ~/.claude/settings.json, which turns the "
        "warning off for every later bypass session on this machine",
    "CLAUDE_THEME_PICKER": FIRST_RUN_HINT,
    "CLAUDE_WELCOME": FIRST_RUN_HINT,
    "CLAUDE_CHROME_DIALOG":
        "answer Claude Code's Claude-in-Chrome question once in a terminal session; it is "
        "not asked again",
}

#: The hints that differ for a launch the run queue made, whose session no person answers.
QUEUED_HINTS = {
    "AGY_TRUST_DIR": AGY_TRUST_HINT,
    ADD_DIR_SCREEN: ADD_DIR_HINT,
}


# -- the screens loop -------------------------------------------------------------------


@dataclass(frozen=True)
class Watched:
    """How the loop ended.

    `ended` is `ready` (the session said it is ready), `bound` (`startup.wait_s` passed),
    `stopped` (slots could not be read, or answered in a word the loop does not know; the
    ready wait decides), or `failed`, with `reason` (`exited`, `screen-mismatch` or
    `screen-not-answered`), `why`, slots' `capture` of a screen it could not answer, the
    `screen`'s name for the two screen reasons, and, for `screen-not-answered`, the `rows`
    of the read that saw it.
    `answered` lists each answer's screen and its outcome: slots' word, or
    `not-settled`."""

    ended: str
    reason: str | None = None
    why: str = ""
    capture: str | None = None
    answered: tuple[tuple[str, str], ...] = ()
    screen: str | None = None
    rows: tuple[str, ...] = ()

    @property
    def failed(self) -> bool:
        return self.ended == "failed"


@dataclass(frozen=True)
class Listed:
    """One screen on the startup list: slots' name for it and the `Screen` itself, the
    setting that lets the launcher answer it (None for a screen with none), and whether
    the launcher answers it: its setting is on, or it is `ADD_DIR_SCREEN`, bound to the
    launch's own scratch folder."""

    name: str
    screen: Any
    setting: str | None
    answer: bool


def own_dirs(scratch_dir: str | None) -> tuple[str, ...]:
    """The spellings of the launch's own scratch folder `scratch_dir` that Claude Code may
    show: the path as passed, and with the links above it resolved, which is how Claude
    Code shows it. The folder's own name is never resolved, so a link put in its place
    names another folder. Empty with no folder."""
    if not scratch_dir:
        return ()
    parent_dir, name = os.path.split(scratch_dir)
    return tuple(dict.fromkeys((scratch_dir,
                                os.path.join(os.path.realpath(parent_dir), name))))


def listed(harness: str, api: Any, current: Mapping[str, Any] | None = None,
           scratch_dir: str | None = None) -> list[Listed]:
    """The startup list of a slot launch of `harness`, as slots' API module declares each
    screen, by name, with whether the launcher answers it: its setting is on, or it is
    `ADD_DIR_SCREEN` and the launch has a scratch folder of its own (`scratch_dir`), which
    the screen is then bound to. Empty for Codex, which has no screen declared yet. Raises `moxi.config.ConfigError`
    when the settings can't be read."""
    found = []
    for key, name in SCREENS.get(harness, ()):
        try:
            screen = getattr(api, name)
        except AttributeError:
            if key is None:
                continue
            raise
        mine = own_dirs(scratch_dir) if name == ADD_DIR_SCREEN else ()
        if mine:
            found.append(Listed(name, screen.for_dir(*mine), key, answer=True))
            continue
        found.append(Listed(name, screen, key,
                            answer=key is not None and _setting(current, key)))
    return found


def held(harness: str, api: Any) -> list[Any]:
    """The held screens of `harness`, as slots' API module declares each, by name.
    Skips a name an older slots does not declare."""
    found = []
    for name in HELD.get(harness, ()):
        try:
            found.append(getattr(api, name))
        except AttributeError:
            continue
    return found


def watch(conn: sqlite3.Connection, request_id: str, slot: Any,
          screens: Sequence[Listed], *, api: Any,
          ready: Callable[[float], Any] | None = None, wait_s: float | None = None,
          notes: Mapping[str, Mapping[str, Any]] | None = None, queued: bool = False,
          interval: float = INTERVAL_S, clock: Callable[[], float] = time.monotonic,
          sleep: Callable[[float], None] = time.sleep) -> Watched:
    """Watch slot `slot` for the startup list's `screens` until the session is ready or
    `wait_s` (`startup.wait_s`) passes, answering each that shows whose setting is on, and
    ending at once on one whose setting is off.

    `ready(timeout)` asks whether the session is ready, waiting at most `timeout`: truthy
    when it is, falsy or raising (`TimeoutError`) when not. None (no turns) runs the loop
    to its bound. `notes` adds to each screen's events, by the screen's name. `queued`
    says the run queue made the launch, for the words of a screen not answered. Writes a
    `startup-screen` event per answer and per screen not answered; never writes the row's
    state, which the caller writes from what this returns."""
    if wait_s is None:
        from . import settings

        wait_s = float(settings.current()["startup.wait_s"])
    notes = notes or {}
    shown = [entry.screen for entry in screens]
    answered: list[tuple[str, str]] = []
    deadline = clock() + wait_s
    failures = api.SlotsError

    def done(ended: str, **more: Any) -> Watched:
        return Watched(ended, answered=tuple(answered), **more)

    while True:
        if deadline - clock() <= 0:
            return done("bound")
        try:
            seen = api.read_screen(slot, screens=shown)
        except failures as exc:  # slots unreadable: the ready wait decides
            return _stopped(conn, request_id, exc, done)
        if seen.dead:
            return done("failed", reason=EXITED, why=_exited(api, slot))
        entry = named(seen.screen, screens)
        if entry is not None and (not entry.answer or _names_another(seen)):
            rows = tuple(seen.rows or ())
            store.add_event(conn, EVENT, {"screen": entry.name, "outcome": NOT_ANSWERED,
                                          "setting": entry.setting, "rows": list(rows),
                                          **notes.get(entry.name, {})},
                            request_id=request_id)
            return done("failed", reason=SCREEN_NOT_ANSWERED,
                        why=held_words(entry, slot, queued=queued,
                                       seen_why=seen.why if entry.answer else ""),
                        screen=entry.name, rows=rows)
        if entry is not None:
            name, screen = entry.name, entry.screen
            left = deadline - clock()
            if left < MIN_ANSWER_S:
                return done("bound")
            wait = min(ANSWER_WAIT_S, left)
            # slots may take up to 5 s past `wait` on a screen that must leave after
            # Enter, so the loop never counts on the call ending within it: what remains
            # is read from the clock again after it. A watch can so run up to 5 s past
            # `startup.wait_s`, which is accepted.
            try:
                answer = api.answer_screen(slot, screen, wait_s=wait)
            except failures as exc:
                return _stopped(conn, request_id, exc, done)
            outcome, why = answer.outcome, answer.why or ""
            capture = str(answer.capture) if answer.capture else None
            unsettled = outcome == MISMATCH and _not_settled(why)
            recorded = NOT_SETTLED if unsettled else outcome
            answered.append((name, recorded))
            detail = {"screen": name, "outcome": recorded, "why": why, "wait": wait,
                      "capture": capture, "keys": list(answer.keys),
                      **notes.get(name, {})}
            if unsettled:
                detail["answer"] = outcome
            store.add_event(conn, EVENT, detail, request_id=request_id)
            if outcome in PANE_ENDED or (outcome == MISMATCH and _dead(answer.seen)):
                return done("failed", reason=EXITED, why=_exited(api, slot))
            if outcome in GO_ON:
                continue
            if outcome != MISMATCH:
                return _stopped(conn, request_id,
                                f"slots answered the {name} screen {outcome!r}", done)
            if not unsettled:
                # A failure only if the screen is still showing: read once more.
                try:
                    again = api.read_screen(slot, screens=shown)
                except failures as exc:
                    return _stopped(conn, request_id, exc, done)
                if again.dead:
                    return done("failed", reason=EXITED, why=_exited(api, slot))
                if getattr(named(again.screen, screens), "name", None) == name \
                        and not _names_another(again):
                    return done("failed", reason=SCREEN_MISMATCH,
                                why=f"the {name} screen showed and slots could not answer "
                                    "it" + (f": {why}" if why else ""),
                                capture=capture, screen=name)
            # Not settled yet, or the screen left after a mismatch or came to name another
            # directory: the loop reads again after one interval, and answers a screen that
            # shows while the bound has time.
        step = min(interval, max(deadline - clock(), 0))
        began = clock()
        if ready is not None:
            try:
                if ready(step):
                    return done("ready")
            except Exception:  # noqa: BLE001  (not ready yet, or turns can't say)
                pass
        spent = clock() - began
        if spent < step:
            sleep(step - spent)


def _not_settled(why: str) -> bool:
    """Whether slots' `why` starts with the word `not-settled`: its settle bound ran out."""
    if not why.startswith(NOT_SETTLED):
        return False
    rest = why[len(NOT_SETTLED):]
    return not rest or not (rest[0].isalnum() or rest[0] in "-_")


def _names_another(seen: Any) -> bool:
    """Whether slots' read shows a screen bound to the launch's own scratch folder that
    doesn't name exactly that folder."""
    return getattr(seen, "names_own", None) is False  # an older slots has no such field


def _dead(seen: Any) -> bool:
    """Whether slots' last read of the pane (`Answer.seen`) found it dead."""
    return seen is not None and bool(seen.dead)


def named(shown: Any, screens: Sequence[Listed]) -> Listed | None:
    """The screen on the list that slots' read matched, or None."""
    if shown is None:
        return None
    for entry in screens:
        if shown is entry.screen or shown == entry.screen:
            return entry
    return None


def held_words(entry: Listed, slot: Any, *, queued: bool = False,
               seen_why: str = "") -> str:
    """Why a launch held on `entry`'s screen did not go on: the screen, the setting that is
    off (or that the launcher never answers it), the slot the session waits in, and what
    gets a launch past it. For a launch the run queue made (`queued`) they name the slot
    the screen showed in and say nothing of the session, which is ended after they are
    stored. Such a launch may also fail at a screen whose setting is on, not answered by
    the end of its ready wait. `seen_why` is slots' why of a read that shows a screen the
    launcher answers for its own scratch folder naming another."""
    if queued and entry.answer and not seen_why:
        return (f"the {entry.name} screen still showed in slot {slot} when the ready wait "
                "ran out, and slots could not answer it in time (a longer startup.wait_s "
                "leaves more time to answer it)")
    if seen_why:
        hint = HINTS[entry.name]
        held = f"{seen_why} (this launch's own scratch folder)"
    elif entry.setting is None:
        hint = HINTS.get(entry.name, "a person answers it")
        held = "the launcher never answers it"
    else:
        hint = HINTS.get(entry.name, f"turn on {entry.setting}")
        held = f"{entry.setting} is off"
    if queued:
        hint = QUEUED_HINTS.get(entry.name, hint)
        return (f"the {entry.name} screen showed in slot {slot} and {held}, so the "
                f"launcher pressed nothing ({hint})")
    return (f"the {entry.name} screen showed and {held}, so the launcher pressed nothing; "
            f"the session waits in slot {slot} for a person ({hint})")


def _exited(api: Any, slot: Any) -> str:
    """Why the launch failed when its pane died: with the pane's exit status, when slots
    can show it."""
    try:
        found = api.show(slot)
    except api.SlotsError:
        found = None
    status = found.dead_status if found is not None else None
    if status is None:
        return "the session exited before it was ready"
    return f"the session exited before it was ready (pane status {status})"


def _stopped(conn, request_id: str, error: BaseException | str,
             done: Callable[..., Watched]) -> Watched:
    why = error if isinstance(error, str) else f"{type(error).__name__}: {error}".rstrip(": ")
    log.warning("startup screens of %s not watched further: %s", request_id, why)
    store.add_event(conn, EVENT, {"outcome": "stopped", "why": why},
                    request_id=request_id)
    return done("stopped", why=why)


def _setting(current: Mapping[str, Any] | None, key: str) -> bool:
    if current is None:
        from . import settings

        current = settings.current()
    return bool(current[key])


__all__ = ["ADD_DIR_HINT", "ADD_DIR_SCREEN", "AGY_TRUST_HINT", "ANSWER_WAIT_S", "EVENT", "EXITED", "FIRST_RUN_HINT", "GO_ON",
           "HELD", "HINTS", "INTERVAL_S", "Listed", "MIN_ANSWER_S", "MISMATCH",
           "NOT_ANSWERED", "NOT_SETTLED", "PANE_ENDED", "QUEUED_HINTS", "SCREENS",
           "SCREEN_MISMATCH", "SCREEN_NOT_ANSWERED", "Watched", "held", "held_words",
           "listed", "named", "own_dirs", "watch"]
