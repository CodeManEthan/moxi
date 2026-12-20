"""Grok's weekly limit, read off the `/usage` window of `grok dashboard`.

Grok shows its plan allowance only on its own screen. `read` runs `grok dashboard`
on the core's private terminal (`moxi.proc.run(..., terminal=True)`), types
`/usage`, reads the window's Usage limit tab, closes the window and quits Grok. The
shared runner (`moxi_usage.limit_commands`) calls it after its version check, through
the Grok row's `terminal` field.

- **The sign-in check.** `has_sign_in` says whether Grok has a sign-in here, from the
  presence of Grok's sign-in file or an API key variable alone; neither one's content is
  read. The runner asks it before it starts any Grok process, because a Grok with no
  sign-in opens the person's browser at its first start.
- **The service check.** Before the dashboard, `grok leader list` runs once as a
  captured command. The dashboard starts only when it exits 0 and its whole output,
  stripped, is exactly `NO_SERVICE`; output whose every line is a listed service
  (`PID 1234 (Reachable) -- SOCKET`) gives `GROK_SERVICE`, and anything else (a failure,
  the deadline, no output, other words) gives `SERVICE_UNKNOWN`. Its output is read in
  memory only.
- **The keys.** `Steps` types a key only into a state it can see: `/usage` into a bare
  input row, one `Tab` first when no "No agents yet" line shows within `SETTLE_S`
  seconds of the box (Grok draws the line after it), then `Enter` only while
  the box holds `/usage` and its one completion entry shows, `Esc` once the tab is read,
  and up to three `Ctrl+C`, one each 0.5 s, once the window is gone. A screen it doesn't
  know gets no key. A step after `ready` that waits `STEP_S` seconds, or a Grok that
  hasn't quit `STEP_S` seconds after the read, ends the run.
- **The tab.** `parse_tab` reads only between the usage window's own `│` borders, drops
  text in round or square brackets from every row, and gives a reading only on a full
  match; anything less is `NO_WEEKLY` or `UNREAD`, never a guessed number.

No text from Grok's screen is kept, logged or raised: only the percent and reset leave.
"""

from __future__ import annotations

import re
import subprocess
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from moxi import harnesses, proc

from .readings import GROK, Reading
from .windows import GROK_LIMIT, SEVEN_DAY

#: The source name of a screen reading.
SOURCE = "grok-screen"
#: Seconds the whole dashboard run may take.
SCREEN_TIMEOUT_S = 20.0
#: Seconds a step after `ready` may wait for its screen, and Grok may take to quit.
STEP_S = 5.0
#: Seconds the window may show before the tab is read as it stands.
TAB_S = 3.0
#: Seconds between two `Ctrl+C`.
QUIT_EVERY_S = 0.5
#: How long the box must stay bare with no "No agents yet" line before `Tab` is typed:
#: Grok draws the box a moment before that line.
SETTLE_S = 0.5
#: The most `Ctrl+C` typed.
QUIT_KEYS = 3
#: How many of the screen's last lines are looked at.
SCREEN_LINES = 40
#: Seconds `grok leader list` may take.
SERVICE_TIMEOUT_S = 5.0
#: The one answer of `grok leader list` that lets the dashboard start.
NO_SERVICE = "No background service processes found."
#: One service as `grok leader list` prints it; a stale one's pid and socket are `?`.
_SERVICE_LINE = re.compile(r"PID (?:\d+|\?) \([^()]+\) -- \S.*")
#: The file Grok keeps its sign-in in, in its own folder.
SIGN_IN_FILE = "auth.json"
#: The variables Grok reads an API key from.
KEY_VARIABLES = ("XAI_API_KEY", "GROK_CODE_XAI_API_KEY")
#: Seconds past a week a reset may lie and still be a weekly window's.
_WEEK_S = 7 * 86_400 + 3_600

NO_TERMINAL = "no-terminal"
GROK_SERVICE = "grok-service"
SERVICE_UNKNOWN = "service-unknown"
NOT_READY = "not-ready"
SCREEN_CHANGED = "screen-changed"
NO_WEEKLY = "no-weekly"
UNREAD = "unread"
EXITED = "exited"

#: The details `SCREEN_CHANGED` gives, by the step that waited.
NO_ENTRY = " (no /usage entry)"
NOT_BARE = " (dispatch box not empty after Tab)"
NO_WINDOW = " (no usage window)"

#: The note for a limit line the tab shows and the reader doesn't read.
OTHER_LIMIT = "Grok's usage screen shows a limit Moxi does not read yet"

_TAB = "\t"
_ENTER = "\r"
_ESC = "\x1b"
_CTRL_C = "\x03"
_USAGE = "/usage"

_MONTHS = {name: number for number, names in enumerate(
    (("jan", "january"), ("feb", "february"), ("mar", "march"), ("apr", "april"),
     ("may",), ("jun", "june"), ("jul", "july"), ("aug", "august"),
     ("sep", "sept", "september"), ("oct", "october"), ("nov", "november"),
     ("dec", "december")), start=1) for name in names}
_RESET = re.compile(
    r"(?:(?:Mon|Tue|Wed|Thu|Fri|Sat|Sun) +)?([A-Za-z]+) +(\d{1,2}),? +"
    r"(\d{1,2}):(\d{2})(?: ?([AaPp][Mm]))?")
_PERCENT = re.compile(r"(?<![\d.])(\d{1,4}(?:\.\d{1,2})?) ?%")
_BRACKETED = re.compile(r"\([^()]*\)|\[[^\[\]]*\]")
_MENU_ENTRY = re.compile(r"❯ /usage +View usage")


@dataclass(frozen=True, kw_only=True, slots=True)
class Tab:
    """What the Usage limit tab gave: `outcome` (`"ok"`, `NO_WEEKLY` or `UNREAD`), the
    percent and reset when ok, and whether another limit line showed."""

    outcome: str
    used_percent: float | None = None
    resets_at: float | None = None
    other_limit: bool = False


@dataclass(frozen=True, kw_only=True, slots=True)
class ScreenRead:
    """One screen read's answer: its `outcome`, the reading when `"ok"`, the
    `SCREEN_CHANGED` detail, and the notes for the row."""

    outcome: str
    reading: Reading | None = None
    detail: str = ""
    notes: tuple[str, ...] = ()


# --- the sign-in check ----------------------------------------------------------------

def has_sign_in(env: Mapping[str, str], cwd: Path) -> bool:
    """Whether a Grok started with `env` in `cwd` has a sign-in: an API key variable is
    set, or `SIGN_IN_FILE` is in Grok's own folder (`GROK_HOME`, else `.grok` under the
    home folder `env` places). Only that the file is there is asked; it is never opened.
    A sign-in that has run out still reads as one."""
    if any(env.get(name) for name in KEY_VARIABLES):
        return True
    try:
        own = harnesses.own_dir(GROK, env)
        return own is not None and (cwd / own / SIGN_IN_FILE).is_file()
    except (LookupError, OSError):
        return False


# --- the service check ----------------------------------------------------------------

def service_check(program: str, captured: Callable[[list[str], float], Any]) -> str | None:
    """None when `grok leader list` says plainly that no Grok background service runs;
    else `GROK_SERVICE` or `SERVICE_UNKNOWN`. `captured(argv, timeout_s)` runs it as the
    version check runs."""
    try:
        run = captured([program, "leader", "list"], SERVICE_TIMEOUT_S)
    except (subprocess.TimeoutExpired, OSError):
        return SERVICE_UNKNOWN
    if run.returncode != 0:
        return SERVICE_UNKNOWN
    text = (_text(run.stdout) + _text(run.stderr)).strip()
    if text == NO_SERVICE:
        return None
    listed = [line.strip() for line in text.splitlines() if line.strip()]
    if listed and all(_SERVICE_LINE.fullmatch(line) for line in listed):
        return GROK_SERVICE
    return SERVICE_UNKNOWN


def _text(data: Any) -> str:
    if data is None:
        return ""
    if isinstance(data, str):
        return data
    return bytes(data).decode("utf-8", errors="replace")


# --- the screen -----------------------------------------------------------------------

def _lines(text: str) -> list[str]:
    return text.split("\n")[-SCREEN_LINES:]


def _input_row(lines: list[str]) -> str | None:
    """The dispatch box's input row, stripped: the last line whose text between its
    first and last `│` starts with `❯`."""
    for line in reversed(lines):
        left, right = line.find("│"), line.rfind("│")
        if left < 0 or right <= left:
            continue
        inner = line[left + 1:right].strip()
        if inner.startswith("❯"):
            return inner
    return None


def _is_bare(row: str | None) -> bool:
    return row in ("❯", "❯ Dispatch a new agent")


def _menu_lines(lines: list[str]) -> list[str]:
    """The completion lines naming `/usage`, outside any `│` border."""
    return [line.strip() for line in lines
            if "│" not in line and re.match(r"(?:❯ +)?/usage\b", line.strip())]


def _has_window(lines: list[str]) -> bool:
    return any("Usage limit" in line for line in lines) and _has_footer(lines)


def _has_footer(lines: list[str]) -> bool:
    return any("Esc close" in line for line in lines)


def _no_agents(lines: list[str]) -> bool:
    return any("No agents yet" in line for line in lines)


def menu_ready(lines: list[str]) -> bool:
    """The box holds `/usage` and exactly one completion line shows, its `/usage` entry,
    with no `/usage manage` anywhere."""
    if _input_row(lines) != "❯ /usage" or any("/usage manage" in line for line in lines):
        return False
    found = _menu_lines(lines)
    return len(found) == 1 and _MENU_ENTRY.fullmatch(found[0]) is not None


# --- the tab --------------------------------------------------------------------------

def _window_rows(lines: list[str]) -> list[str] | None:
    tabs = [index for index, line in enumerate(lines) if "Usage limit" in line]
    if len(tabs) != 1:
        return None
    top = tabs[0]
    row = lines[top]
    at = row.index("Usage limit")
    left, right = row.rfind("│", 0, at), row.find("│", at)
    if left < 0 or right < 0:
        return None
    bottom = next((index for index in range(top, len(lines))
                   if "Esc close" in lines[index]), None)
    if bottom is None:
        return None
    rows = []
    for line in lines[top:bottom + 1]:
        if len(line) <= right or line[left] != "│" or line[right] != "│":
            return None
        rows.append(_unbracket(line[left + 1:right]).rstrip())
    return rows


def _unbracket(text: str) -> str:
    while True:
        cut = _BRACKETED.sub("", text)
        if cut == text:
            return cut
        text = cut


def parse_tab(text: str, *, now: float) -> Tab:
    """The Usage limit tab of the screen `text` at `now`: a reading only on a full
    match (module doc)."""
    rows = _window_rows(_lines(text))
    if rows is None:
        return Tab(outcome=UNREAD)
    other = any(row.strip().endswith("limit") and row.strip() != "Weekly limit"
                for row in rows[1:])
    weekly = [index for index, row in enumerate(rows) if "Weekly limit" in row]
    if not weekly:
        return Tab(outcome=NO_WEEKLY, other_limit=other)
    if len(weekly) > 1:
        return Tab(outcome=UNREAD, other_limit=other)
    start = weekly[0]
    end = next((index for index in range(start + 1, min(start + 5, len(rows)))
                if "Resets:" in rows[index]), None)
    if end is None:
        return Tab(outcome=UNREAD, other_limit=other)
    figures = _PERCENT.findall("\n".join(rows[start:end + 1]))
    if len(figures) != 1 or float(figures[0]) > 1000:
        return Tab(outcome=UNREAD, other_limit=other)
    resets_at = _reset(rows[end].split("Resets:", 1)[1].strip(), now=now)
    if resets_at is None:
        return Tab(outcome=UNREAD, other_limit=other)
    return Tab(outcome="ok", used_percent=float(figures[0]), resets_at=resets_at,
               other_limit=other)


def _reset(text: str, *, now: float) -> float | None:
    """The first local time `text` names at or after `now` less 60 s, this year or
    next, within a week and an hour; None for any other text."""
    found = _RESET.fullmatch(text)
    if found is None:
        return None
    month = _MONTHS.get(found.group(1).lower())
    day, hour, minute = int(found.group(2)), int(found.group(3)), int(found.group(4))
    half = found.group(5)
    if month is None or not 1 <= day <= 31 or minute > 59:
        return None
    if half is not None:
        if not 1 <= hour <= 12:
            return None
        hour = hour % 12 + (12 if half.lower() == "pm" else 0)
    elif hour > 23:
        return None
    year = time.localtime(now).tm_year  # noqa: MX7 -- reads Grok's local time, not shown
    for candidate in (year, year + 1):
        at = time.mktime((candidate, month, day, hour, minute, 0, 0, 0, -1))
        shown = time.localtime(at)  # noqa: MX7 -- checks the parsed date, not shown
        if (shown.tm_mon, shown.tm_mday) != (month, day):
            continue
        if at >= now - 60:
            return at if at - now <= _WEEK_S else None
    return None


# --- the steps ------------------------------------------------------------------------

class Steps:
    """The keys and the watch of one dashboard run (module doc). `clock` gives
    monotonic seconds; `started_at` is the wall time the run started, so a reading's
    time is `started_at` plus the seconds since."""

    def __init__(self, *, started_at: float, clock: Callable[[], float] = time.monotonic,
                 is_stopped: Callable[[], bool] = lambda: False):
        self._clock = clock
        self._origin = clock()
        self._started_at = started_at
        self._is_stopped = is_stopped
        self.step = "ready"
        self._since = self._origin
        self._bare_at: float | None = None
        self._window_at: float | None = None
        self._read_at: float | None = None
        self._quits: list[float] = []
        self._pending = ""
        self.tab: Tab | None = None
        self.read_at: float | None = None
        self.detail = ""
        self.typed: list[str] = []

    def _go(self, step: str, key: str, at: float) -> None:
        self.step, self._since, self._pending = step, at, key

    def watch(self, text: str) -> bool:
        """True to end the run now; picks the key `keys` types next."""
        if self._is_stopped():
            return True
        at = self._clock()
        lines = _lines(text)
        waited = at - self._since
        if self.step == "ready":
            if not _is_bare(_input_row(lines)) or _has_window(lines):
                self._bare_at = None
            elif _no_agents(lines):
                self._go("menu", _USAGE, at)
            elif self._bare_at is None:
                self._bare_at = at
            elif at - self._bare_at >= SETTLE_S:
                self._go("focus", _TAB, at)
        elif self.step == "focus":
            if (_is_bare(_input_row(lines)) and not _has_window(lines)
                    and not _menu_lines(lines)):
                self._go("menu", _USAGE, at)
            elif waited >= STEP_S:
                self.detail = NOT_BARE
                return True
        elif self.step == "menu":
            if menu_ready(lines):
                self._go("window", _ENTER, at)
            elif waited >= STEP_S:
                self.detail = NO_ENTRY
                return True
        elif self.step == "window":
            if _has_window(lines):
                if self._window_at is None:
                    self._window_at = at
                read_at = self._started_at + (at - self._origin)
                tab = parse_tab(text, now=read_at)
                if tab.outcome == "ok" or at - self._window_at >= TAB_S:
                    self.tab, self.read_at, self._read_at = tab, read_at, at
                    self._go("close", _ESC, at)
            elif waited >= STEP_S:
                self.detail = NO_WINDOW
                return True
        elif self.step == "close":
            if self._read_at is not None and at - self._read_at >= STEP_S:
                return True
            due = not self._quits or at - self._quits[-1] >= QUIT_EVERY_S
            if not _has_footer(lines) and len(self._quits) < QUIT_KEYS and due:
                self._quits.append(at)
                self._pending = _CTRL_C
        return False

    def keys(self, text: str) -> str | None:  # noqa: ARG002 - watch has read the screen
        """The key `watch` picked for this screen, once."""
        key, self._pending = self._pending, ""
        if key:
            self.typed.append(key)
        return key or None


def read(program: str, *, env: dict[str, str], cwd: Any, now: float,
         captured: Callable[[list[str], float], Any],
         on_start: Callable[[Any], None] | None = None,
         is_stopped: Callable[[], bool] = lambda: False,
         run: Callable[..., Any] | None = None,
         clock: Callable[[], float] | None = None) -> ScreenRead:
    """Run the service check, then `grok dashboard` with `Steps`, and give what the tab
    read. `run` stands in for `moxi.proc.run` in tests."""
    skipped = service_check(program, captured)
    if skipped is not None:
        return ScreenRead(outcome=skipped)
    if is_stopped():
        return ScreenRead(outcome="interrupted")
    steps = Steps(started_at=now, clock=time.monotonic if clock is None else clock,
                  is_stopped=is_stopped)
    runner = proc.run if run is None else run
    try:
        ended = runner([program, "dashboard"], terminal=True, timeout_s=SCREEN_TIMEOUT_S,
                       env=env, cwd=cwd, on_start=on_start, watch=steps.watch,
                       keys=steps.keys)
    except OSError:
        return ScreenRead(outcome="not-started")
    return _answer(steps, getattr(ended, "ended", ""))


def _answer(steps: Steps, ended: str) -> ScreenRead:
    tab = steps.tab
    if tab is not None:
        notes = (OTHER_LIMIT,) if tab.other_limit else ()
        if tab.outcome != "ok" or steps.read_at is None:
            return ScreenRead(outcome=tab.outcome, notes=notes)
        reading = Reading(harness=GROK, limit_id=GROK_LIMIT, window_minutes=SEVEN_DAY,
                          slot="weekly", used_percent=tab.used_percent,
                          resets_at=tab.resets_at, observed_at=steps.read_at,
                          source=SOURCE)
        return ScreenRead(outcome="ok", reading=reading, notes=notes)
    if steps.detail:
        return ScreenRead(outcome=SCREEN_CHANGED, detail=steps.detail)
    if ended == proc.ENDED_EXIT:
        return ScreenRead(outcome=EXITED)
    if steps.step == "ready":
        return ScreenRead(outcome=NOT_READY)
    return ScreenRead(outcome=SCREEN_CHANGED)


__all__ = [
    # keep-sorted start
    "EXITED",
    "GROK_SERVICE",
    "KEY_VARIABLES",
    "NOT_READY",
    "NO_SERVICE",
    "NO_TERMINAL",
    "NO_WEEKLY",
    "OTHER_LIMIT",
    "SCREEN_CHANGED",
    "SCREEN_TIMEOUT_S",
    "SERVICE_UNKNOWN",
    "SIGN_IN_FILE",
    "SOURCE",
    "STEP_S",
    "ScreenRead",
    "Steps",
    "Tab",
    "UNREAD",
    "has_sign_in",
    "menu_ready",
    "parse_tab",
    "read",
    "service_check",
    # keep-sorted end
]
