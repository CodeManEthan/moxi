"""Facilitate mode: a switch the user turns on and off by asking an assistant app, and the
fixed reminder every Moxi tool reply carries while it is on.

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

log = logging.getLogger("moxi.connector.facilitate")

MODULE = "connector"
#: The tool's name, and the provider name its call log rows carry.
TOOL_NAME = "facilitate"
OWNER = "connector"
#: The switch's directory under the module's state directory, and the file in it.
FACILITATE_DIR = "facilitate"
FACILITATE_FILE = "facilitate.json"

#: What every reply of a call under a grant whose switch is on carries.
REMINDER = ("Facilitate mode is on: you are only passing words between the user and the "
            "agents. Give the user each agent's words as they are, and give the agents the "
            "user's words as they are. Don't add your own opinions unless the user asks "
            "for them.")
DESCRIPTION = ("Turn facilitate mode on or off. Call this only when the user tells you to "
               "turn facilitate mode on or off. While it is on, every Moxi tool reply "
               "reminds you to pass the agents' words and the user's words on as they are.")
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


def status_row(view: View, grant_rows: Iterable[Mapping[str, Any]], *,
               withheld: bool = False) -> tuple[str, str]:
    """The `facilitate` row of `moxi connector status`, as its level and text: `off`, `on
    for <n> sign-in(s): <label>, ...` naming the live grants that are on (a grant with no
    label by its id), or a `warn` while the file doesn't read. `grant_rows` are the
    grants file's rows (`moxi_connector.grants.listing`). While the process withholds
    the tool (`withheld`), the row is off whatever the file holds."""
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
           "INPUT_SCHEMA", "OWNER", "REMINDER", "Switches", "TOOL_NAME", "TURNED_OFF",
           "TURNED_ON", "UNSAVED", "UNSAVED_TEXT", "View", "facilitate_path", "parse", "status_row"]
