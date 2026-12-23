"""Facilitate mode: a switch the user turns on and off by asking an assistant app, and the
reminder every Moxi tool reply carries while it is on.

The switch is kept per grant, in one file of its own:

    STATE/connector/facilitate/facilitate.json     the directory 0700, the file 0600

    {"on": ["<grant id>", ...]}

the grants whose switch is on, sorted, no repeats. It holds grant ids only. A grant not in
the list, a missing file and an empty list are all off. A file that doesn't parse, or holds
anything but a list of grant-id strings, reads as all off: it is logged once per change of
the file, and the next switch call replaces it with that call's one entry.

`Switches.turn` changes one grant's entry: under the file's lock it reads the file again,
adds or removes the one id, drops the ids that name no live grant, and writes the whole
file atomically (`moxi.files.update`). `Switches.view` keeps the parsed file and reads it
again when its mtime, size or inode changes, as the grants store's reader does
(`moxi_connector.grants.Store.view`); its own process's write resets that stamp.

The connector serves the switch as its own tool, `facilitate` (`Facilitate.tool`), the way
it serves `startup`: no provider owns it. The connector can't check that the user asked
for the call; the tool's description is all that holds the app to the user's word. While
`tools.withheld` names `facilitate`, the switch reads as off for every grant: no reply
carries the reminder and the status row says off, and the file is kept as it is, so the
switch comes back as it was when the tool is served again.

The reminder's words are the setting `facilitate.reminder`, one text for every sign-in, read
at each reply (`Reminder.text`): its value scrubbed as every answer is
(`moxi_connector.scrub.scrub_text`), or the shipped `REMINDER` when that is empty or only
white space. A scrubbed value of more than `REMINDER_MAX_CHARS` characters is refused by the
config check (`moxi_connector.settings.check`); one written by hand gives the shipped text,
logged once per value. A setting that can't be read leaves the last text read.
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
import threading
from collections.abc import Callable, Collection, Iterable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .provider import Result, Tool
from .scrub import scrub_text

log = logging.getLogger("moxi.connector.facilitate")

MODULE = "connector"
#: The tool's name, and the provider name its call log rows carry.
TOOL_NAME = "facilitate"
OWNER = "connector"
#: The switch's directory under the module's state directory, and the file in it.
FACILITATE_DIR = "facilitate"
FACILITATE_FILE = "facilitate.json"

#: What every reply of a call under a grant whose switch is on carries, while the setting
#: `facilitate.reminder` gives no words of its own.
REMINDER = ("Facilitate mode is on: you are only passing words between the user and the "
            "agents. Give the user each agent's words as they are, and give the agents the "
            "user's words as they are. Don't add your own opinions unless the user asks "
            "for them.")
#: The setting whose words take the place of `REMINDER`, for every sign-in.
REMINDER_KEY = "facilitate.reminder"
#: The most characters the setting may hold, counted after the scrub. The text rides twice
#: on a reply, after the text and in the structured value.
REMINDER_MAX_CHARS = 800
DESCRIPTION = ("Turn facilitate mode on or off. Call this only when the user tells you to "
               "turn facilitate mode on or off. While it is on, you only carry words "
               "between the user and the agents, and every Moxi tool reply carries a "
               "reminder of how.")
ANNOTATIONS = {"readOnlyHint": False, "destructiveHint": False, "idempotentHint": True,
               "openWorldHint": False}
INPUT_SCHEMA = {"type": "object", "properties": {"on": {"type": "boolean"}},
                "required": ["on"], "additionalProperties": False}
TURNED_ON = "Facilitate mode is on."
TURNED_OFF = "Facilitate mode is off."
#: The refusal a switch call answers when the file can't be written, and its sentence.
UNSAVED = "facilitate-unsaved"
UNSAVED_TEXT = "Facilitate mode couldn't be saved, so it is unchanged."
#: The status row's text while the process withholds the tool.
WITHHELD_OFF = "off (tools.withheld withholds it; its file is kept as it is)"


def facilitate_path(env: Mapping[str, str] | None = None) -> Path:
    """`STATE/connector/facilitate/facilitate.json`."""
    from moxi.paths import Layout

    return Layout(MODULE).state_dir(env) / FACILITATE_DIR / FACILITATE_FILE


def parse(raw: bytes | None) -> frozenset[str]:
    """The file's bytes as the grant ids that are on; None (no file) is none. Raises
    `ValueError` for a file that isn't the switch file."""
    if raw is None:
        return frozenset()
    data = json.loads(raw)
    found = data.get("on") if isinstance(data, dict) else None
    if not isinstance(found, list) or not all(isinstance(g, str) and g for g in found):
        raise ValueError("the facilitate file doesn't hold a list of grant ids")
    return frozenset(found)


def dump(on: Collection[str]) -> bytes:
    return (json.dumps({"on": sorted(set(on))}, indent=1) + "\n").encode("utf-8")


@dataclass(frozen=True)
class View:
    """The file as last read: the grant ids that are on, and whether it read."""

    on: frozenset[str]
    readable: bool = True


class Switches:
    """The switch file, for the process and the command line alike."""

    def __init__(self, path: str | os.PathLike | None = None):
        self._path = Path(path) if path is not None else None
        self._lock = threading.Lock()
        self._view = View(frozenset())
        self._stamp: tuple[int, int, int] | None = None

    @property
    def path(self) -> Path:
        return self._path if self._path is not None else facilitate_path()

    def view(self) -> View:
        """The file as it is now, read again when its stamp changed since the last read.
        A file that doesn't read reads as all off, logged once per change of the file."""
        path = self.path
        try:
            st = os.stat(path)
            stamp = (st.st_mtime_ns, st.st_size, st.st_ino)
        except FileNotFoundError:
            stamp = (0, 0, 0)
        except OSError as exc:
            log.error("the facilitate file can't be read, so facilitate mode is off: %s",
                      exc)
            return View(frozenset(), readable=False)
        with self._lock:
            if stamp == self._stamp:
                return self._view
            try:
                found = View(parse(path.read_bytes()) if stamp != (0, 0, 0)
                             else frozenset())
            except FileNotFoundError:
                found = View(frozenset())
            except (OSError, ValueError) as exc:
                log.error("the facilitate file can't be read, so facilitate mode is off "
                          "for every sign-in: %s", exc)
                found = View(frozenset(), readable=False)
            self._view, self._stamp = found, stamp
            return found

    def is_on(self, grant_id: str | None) -> bool:
        """Whether the switch of grant `grant_id` is on. One stat while the file is as last
        read."""
        return grant_id is not None and grant_id in self.view().on

    def turn(self, grant_id: str, *, on: bool, live: Collection[str] | None = None) -> None:
        """Set grant `grant_id`'s switch under the file's lock, dropping each other id that
        `live` (the live grants' ids) doesn't name; None drops none. A file that doesn't
        read is replaced. Raises `OSError` when the file can't be written."""
        from moxi import files

        def apply(raw: bytes | None) -> bytes:
            try:
                ids = set(parse(raw))
            except ValueError:
                ids = set()
            ids.discard(grant_id)
            if live is not None:
                ids &= set(live)
            if on:
                ids.add(grant_id)
            return dump(ids)

        path = self.path
        files.private_dir(path.parent)
        files.update(path, apply)
        with self._lock:
            self._stamp = None


def own_reminder(value: object) -> str | None:
    """The setting `facilitate.reminder`'s value `value` as the scrubbed words a reply
    carries, or None when it gives none of its own: empty, only white space, or not a
    string."""
    if not isinstance(value, str):
        return None
    text = scrub_text(value)
    return text if text.strip() else None


def reminder_problem(value: object) -> str | None:
    """Why the setting's value `value` can't be used, or None when it can."""
    text = own_reminder(value)
    if text is None or len(text) <= REMINDER_MAX_CHARS:
        return None
    return (f"holds {len(text):,} characters after the scrub, more than "
            f"{REMINDER_MAX_CHARS:,}")


def reminder_text(value: object) -> str:
    """The words a reply carries for the setting's value `value`: its own scrubbed words,
    else `REMINDER`, which is also what a value too long gives."""
    text = own_reminder(value)
    if text is None or len(text) > REMINDER_MAX_CHARS:
        return REMINDER
    return text


def _read_nothing() -> object:
    return ""


class Reminder:
    """The reminder's words for the running process. `read` gives the setting's value now
    (the process's live config reader); the default reads no setting, so the words are
    `REMINDER`."""

    def __init__(self, read: Callable[[], object] = _read_nothing):
        self._read = read
        self._last: object = ""
        self._unread = False
        self._logged: object = None

    def text(self) -> str:
        """The words for the next reply, read now. Never raises: a read that fails leaves
        the last value read. A value too long gives `REMINDER`, logged once per value."""
        try:
            value = self._read()
        except Exception as exc:  # noqa: BLE001 - a reply never fails for its reminder
            if not self._unread:
                log.error("facilitate.reminder can't be read, so the last words read stay: "
                          "%s", exc)
                self._unread = True
            value = self._last
        else:
            self._unread = False
            self._last = value
        problem = reminder_problem(value)
        if problem is None:
            self._logged = None
        elif value != self._logged:
            self._logged = value
            log.warning("facilitate.reminder %s, so replies carry the shipped reminder",
                        problem)
        return reminder_text(value)


#: How a part's level ranks in the row: the row takes its parts' worst.
_RANKS = {"ok": 0, "off": 1, "warn": 2}


def _worst(levels: Iterable[str]) -> str:
    return max(levels, key=lambda level: _RANKS.get(level, len(_RANKS)))


def _switch_part(view: View, grant_rows: Iterable[Mapping[str, Any]], *,
                 withheld: bool) -> tuple[str, str]:
    if withheld:
        return "ok", WITHHELD_OFF
    if not view.readable:
        return "warn", ("the facilitate file doesn't read, so facilitate mode is off for "
                        "every sign-in until the next switch call replaces it")
    on = [row for row in grant_rows
          if row.get("state") == "live" and row.get("id") in view.on]
    if not on:
        return "ok", "off"
    names = ", ".join("".join(ch for ch in str(row.get("label") or row["id"])
                              if ch.isprintable()) for row in on)
    return "ok", f"on for {len(on)} sign-in{'' if len(on) == 1 else 's'}: {names}"


def _reminder_part(value: object) -> tuple[str, str] | None:
    text = own_reminder(value)
    if text is None:
        return None
    problem = reminder_problem(value)
    if problem is not None:
        return "warn", (f"facilitate.reminder {problem}, so replies carry the shipped "
                        "reminder")
    count = len(text)
    return "ok", f"the reminder is your own ({count} character{'' if count == 1 else 's'})"


def status_row(view: View, grant_rows: Iterable[Mapping[str, Any]], *,
               withheld: bool = False, reminder: object = "") -> tuple[str, str]:
    """The `facilitate` row of `moxi connector status`, as its level and text: its parts in
    order, joined by "; ", at the worst level of its parts.

    1. The switch: `off`, `on for <n> sign-in(s): <label>, ...` naming the live grants
       that are on (a grant with no label by its id), or a `warn` while the file doesn't
       read. `grant_rows` are the grants file's rows (`moxi_connector.grants.listing`).
       While the process withholds the tool (`withheld`), this part is off whatever the
       file holds.
    2. The reminder, while the setting's value `reminder` gives words of its own: `the
       reminder is your own (<n> characters)`, or a `warn` when it is too long and replies
       carry the shipped text. With no words of its own there is no second part.
    """
    parts = [_switch_part(view, grant_rows, withheld=withheld)]
    reminder_part = _reminder_part(reminder)
    if reminder_part is not None:
        parts.append(reminder_part)
    return _worst(level for level, _ in parts), "; ".join(text for _, text in parts)


def _no_live() -> Collection[str] | None:
    return None


class Facilitate:
    """The connector's own tool over the switch file. `live` gives the live grants' ids,
    or None when the process keeps no grants store (no id is dropped then)."""

    def __init__(self, switches: Switches | None = None, *,
                 live: Callable[[], Collection[str] | None] = _no_live):
        self.switches = switches if switches is not None else Switches()
        self.live = live

    @property
    def tool(self) -> Tool:
        return Tool(TOOL_NAME, DESCRIPTION, INPUT_SCHEMA, self.call, annotations=ANNOTATIONS)

    async def call(self, args: Mapping[str, Any], ctx) -> Result:
        on = bool(args["on"])
        grant_id = ctx.grant_id
        if grant_id is None:
            return Result.refused(UNSAVED, UNSAVED_TEXT)
        try:
            await asyncio.get_running_loop().run_in_executor(
                None, lambda: self.switches.turn(grant_id, on=on, live=self.live()))
        except (OSError, ValueError) as exc:
            log.error("facilitate mode couldn't be saved: %s", exc)
            return Result.refused(UNSAVED, UNSAVED_TEXT)
        return Result(TURNED_ON if on else TURNED_OFF)


__all__ = ["ANNOTATIONS", "DESCRIPTION", "FACILITATE_DIR", "FACILITATE_FILE", "Facilitate",
           "INPUT_SCHEMA", "OWNER", "REMINDER", "REMINDER_KEY", "REMINDER_MAX_CHARS",
           "Reminder", "Switches", "TOOL_NAME", "TURNED_OFF", "TURNED_ON", "UNSAVED",
           "UNSAVED_TEXT", "View", "facilitate_path", "own_reminder", "parse",
           "reminder_problem", "reminder_text", "status_row"]
