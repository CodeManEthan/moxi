"""Resolve service-manager and multiplexer stops without ending a process.

The shell classifier describes stop targets.  This module reads only what those targets
would end, then applies the process checker's protected set.  Tests replace ``StopView``
with tables; none of the decision code sends a signal or asks a manager to change state.
"""

from __future__ import annotations

import fnmatch
import os
import plistlib
import re
import subprocess
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

from .kill import KillAction, KillTarget, RUNTIME_STOP
from .kill_process import (
    OWN,
    PROTECTED,
    ProcessChecker,
    ProcessDecision,
    ProtectedLookupError,
)

LOOKUP_FAILED = "the guard could not check what the stop reaches"
REACHES_PROTECTED = "the stop reaches the login or another agent"

_LOOKUP_TIMEOUT_S = 1.5

_SYSTEMD_RELATIONS = (
    "BoundBy",
    "ConsistsOf",
    "PropagatesStopTo",
    "RequiredBy",
    "RequisiteOf",
)
_GRAPHICAL_RELATIONS = ("BoundBy", "PartOf", "RequiredBy")
_TMUX_FORMAT = "\t".join((
    "#{pid}",
    "#{session_id}",
    "#{session_name}",
    "#{session_activity}",
    "#{window_id}",
    "#{window_index}",
    "#{window_name}",
    "#{window_activity}",
    "#{pane_id}",
    "#{pane_pid}",
    "#{pane_active}",
))


class StopLookupError(RuntimeError):
    """A stop lookup ran but did not produce a trustworthy answer."""


class StopTargetError(RuntimeError):
    """A run-time default named a target that the lookup could not resolve."""


@dataclass(frozen=True)
class UnitInfo:
    """The systemd facts needed to follow one unit's stop closure."""

    name: str
    control_group: str = ""
    stops_with: tuple[str, ...] = ()
    graphical: bool = False


@dataclass(frozen=True)
class TmuxPane:
    """One pane and the target names tmux accepts for it."""

    session_id: str
    session_name: str
    window_id: str
    window_index: str
    window_name: str
    pane_id: str
    pid: int
    session_activity: int = 0
    window_activity: int = 0
    active: bool = False


@dataclass(frozen=True)
class TmuxState:
    """One tmux server and the panes it currently owns."""

    server_pid: int | None
    panes: tuple[TmuxPane, ...]


@dataclass(frozen=True)
class ScreenSession:
    """One GNU screen session and its server process."""

    name: str
    pid: int


@dataclass(frozen=True)
class StopDecision:
    """The processes a stop reaches and any reason it must be refused."""

    action: KillAction
    processes: tuple[ProcessDecision, ...] = ()
    refusal: str | None = None

    @property
    def refused(self) -> bool:
        return self.refusal is not None or any(
            proc.state == PROTECTED for proc in self.processes
        )


class StopView:
    """Read-only service-manager facts. Tests replace each lookup with table data."""

    def systemd_units(self, pattern: str) -> tuple[str, ...]:
        """Resolve one systemd unit glob, returning none when systemd is absent."""
        ran = self._run((
            "systemctl", "--user", "list-units", "--all", "--plain", "--no-legend",
            "--no-pager", pattern,
        ))
        if ran is None:
            return ()
        if ran.returncode:
            if _not_found(ran.stderr):
                return ()
            raise StopLookupError("the systemd unit lookup could not finish")
        return tuple(
            line.split(None, 1)[0]
            for line in ran.stdout.splitlines()
            if line.split(None, 1)
        )

    def systemd_unit(self, name: str) -> UnitInfo | None:
        """Read one unit's relations and cgroup, or none for an unknown unit."""
        properties = ",".join((
            "Id", "ControlGroup", "LoadState", *_SYSTEMD_RELATIONS, "PartOf",
        ))
        ran = self._run((
            "systemctl", "--user", "show", name, f"--property={properties}",
            "--no-pager",
        ))
        if ran is None:
            return None
        if ran.returncode:
            if _not_found(ran.stderr):
                return None
            raise StopLookupError("the systemd unit lookup could not finish")
        fields = _fields(ran.stdout)
        unit = fields.get("Id") or name
        if fields.get("LoadState") == "not-found":
            return None
        stops_with = tuple(
            related
            for key in _SYSTEMD_RELATIONS
            for related in fields.get(key, "").split()
        )
        graphical = any(
            "graphical-session.target" in fields.get(key, "").split()
            for key in _GRAPHICAL_RELATIONS
        )
        return UnitInfo(unit, fields.get("ControlGroup", ""), stops_with, graphical)

    def tmux(self, socket_kind: str, socket: str) -> TmuxState | None:
        """Read one tmux server and all of its panes."""
        argv = ["tmux"]
        if socket_kind and socket:
            argv.extend((socket_kind, socket))
        argv.extend(("list-panes", "-a", "-F", _TMUX_FORMAT))
        ran = self._run(tuple(argv))
        if ran is None:
            return None
        if ran.returncode:
            if _not_found(ran.stderr) or "no server running" in ran.stderr.lower() \
                    or "failed to connect" in ran.stderr.lower():
                return None
            raise StopLookupError("the tmux lookup could not finish")
        panes: list[TmuxPane] = []
        server_pid: int | None = None
        for line in ran.stdout.splitlines():
            fields = line.split("\t")
            if len(fields) != 11:
                raise StopLookupError("the tmux lookup returned an unreadable pane row")
            try:
                server_pid = int(fields[0])
                panes.append(TmuxPane(
                    fields[1], fields[2], fields[4], fields[5], fields[6], fields[8],
                    int(fields[9]), int(fields[3] or 0), int(fields[7] or 0),
                    active=fields[10] == "1",
                ))
            except ValueError as exc:
                raise StopLookupError("the tmux lookup returned an unreadable pid or time") from exc
        return TmuxState(server_pid, tuple(panes))

    def screen(self) -> tuple[ScreenSession, ...]:
        """List GNU screen sessions, returning none when screen is absent."""
        ran = self._run(("screen", "-ls"))
        if ran is None:
            return ()
        if ran.returncode and "no sockets found" not in ran.stdout.lower() \
                and "no sockets found" not in ran.stderr.lower():
            raise StopLookupError("the screen lookup could not finish")
        sessions: list[ScreenSession] = []
        for line in ran.stdout.splitlines():
            match = re.search(r"\b(\d+\.\S+)\s+\(", line)
            if match:
                sessions.append(ScreenSession(match.group(1), int(match.group(1).split(".", 1)[0])))
        return tuple(sessions)

    def launchd_pid(self, target: str, verb: str) -> int | None:
        """Read a launchd job pid, or none when the job is absent or idle."""
        label = _launchd_label(target, verb)
        if label is None:
            return None
        ran = self._run(("launchctl", "print", label))
        if ran is None:
            return None
        if ran.returncode:
            if _not_found(ran.stderr):
                return None
            raise StopLookupError("the launchd job lookup could not finish")
        match = re.search(r"^\s*pid\s*=\s*(\d+)\s*$", ran.stdout, re.MULTILINE)
        return int(match.group(1)) if match else None

    def _run(self, argv: tuple[str, ...]) -> subprocess.CompletedProcess[str] | None:
        try:
            return subprocess.run(
                argv, capture_output=True, text=True, timeout=_LOOKUP_TIMEOUT_S, check=False,
            )
        except FileNotFoundError:
            return None
        except (OSError, subprocess.TimeoutExpired) as exc:
            lookup = {
                "launchctl": "launchd job",
                "screen": "screen",
                "systemctl": "systemd unit",
                "tmux": "tmux",
            }.get(argv[0], argv[0])
            raise StopLookupError(f"the {lookup} lookup could not finish") from exc


class StopChecker:
    """Resolve stop actions and refuse only those reaching protected processes."""

    def __init__(self, processes: ProcessChecker, *, view: StopView | None = None):
        self.processes = processes
        self.view = view or StopView()

    def check(self, action: KillAction) -> StopDecision:
        """Resolve one classified stop against one frozen process view."""
        if action.refusal is not None:
            return StopDecision(action, refusal=action.refusal)
        decisions: list[ProcessDecision] = []
        try:
            for target in action.targets:
                if target.kind == "stop-systemd":
                    found, refusal = self._systemd(target)
                elif target.kind == "stop-tmux":
                    found, refusal = self._tmux(target)
                elif target.kind == "stop-screen":
                    found, refusal = self._screen(target)
                elif target.kind == "stop-launchd":
                    found, refusal = self._launchd(target)
                else:
                    continue
                _append_unique(decisions, found)
                if refusal is not None:
                    return StopDecision(action, tuple(decisions), refusal)
        except (ProtectedLookupError, StopLookupError) as exc:
            detail = str(exc)
            refusal = LOOKUP_FAILED if not detail else f"{LOOKUP_FAILED}: {detail}"
            return StopDecision(action, tuple(decisions), refusal)
        except StopTargetError:
            return StopDecision(action, tuple(decisions), RUNTIME_STOP)
        refusal = REACHES_PROTECTED if any(
            proc.state == PROTECTED for proc in decisions
        ) else None
        return StopDecision(action, tuple(decisions), refusal)

    def _systemd(
        self,
        target: KillTarget,
    ) -> tuple[tuple[ProcessDecision, ...], str | None]:
        pattern = str(target.value)
        verb = target.args[0]
        names = self.view.systemd_units(pattern) if _has_glob(pattern) else (pattern,)
        queue = list(names)
        seen: set[str] = set()
        decisions: list[ProcessDecision] = []
        while queue:
            name = queue.pop(0)
            if name in seen:
                continue
            seen.add(name)
            unit = self.view.systemd_unit(name)
            if unit is None:
                continue
            if verb != "kill":
                queue.extend(related for related in unit.stops_with if related not in seen)
            unit_decisions = self._unit_processes(unit)
            _append_unique(decisions, unit_decisions)
            if unit.graphical:
                return tuple(decisions), REACHES_PROTECTED
            if fnmatch.fnmatchcase(unit.name, "moxi-*.scope") and any(
                    proc.state != OWN for proc in unit_decisions):
                return tuple(decisions), REACHES_PROTECTED
        return tuple(decisions), None

    def _unit_processes(self, unit: UnitInfo) -> tuple[ProcessDecision, ...]:
        group = unit.control_group.rstrip("/")
        if not group:
            return ()
        return tuple(
            self.processes.read(proc.pid)
            for proc in self.processes.processes
            if (found := self.processes.view.cgroup(proc.pid)) is not None
            and (found == group or found.startswith(f"{group}/"))
        )

    def _tmux(
        self,
        target: KillTarget,
    ) -> tuple[tuple[ProcessDecision, ...], str | None]:
        verb, socket_kind, socket, all_text = target.args
        root_env = self.processes.root_env()
        if not socket and root_env and root_env.get("TMUX"):
            socket_kind, socket = "-S", root_env["TMUX"].split(",", 1)[0]
        state = self.view.tmux(socket_kind, socket)
        if state is None:
            return (), None
        selected = _tmux_selected(
            state.panes, verb, str(target.value or ""), root_env,
        )
        affected = _tmux_affected(
            state.panes, selected, verb, all_others=all_text == "all",
        )
        decisions = self._trees(pane.pid for pane in affected)
        destructive = verb.startswith("kill-")
        remaining = {pane.pane_id for pane in state.panes} - {
            pane.pane_id for pane in affected
        }
        if state.server_pid is not None and (verb == "kill-server" or destructive and not remaining):
            _append_unique(decisions, self.processes.read_tree(state.server_pid))
        return tuple(decisions), None

    def _screen(
        self,
        target: KillTarget,
    ) -> tuple[tuple[ProcessDecision, ...], str | None]:
        sessions = self.view.screen()
        named = str(target.value or "")
        root_env = self.processes.root_env()
        defaulted = not named
        if not named and root_env:
            named = root_env.get("STY", "")
        if named:
            selected = [session for session in sessions if _screen_matches(session.name, named)]
            if defaulted and not selected and sessions:
                raise StopTargetError
        elif len(sessions) == 1:
            selected = list(sessions)
        else:
            selected = []
        return tuple(self._trees(session.pid for session in selected)), None

    def _launchd(
        self,
        target: KillTarget,
    ) -> tuple[tuple[ProcessDecision, ...], str | None]:
        pid = self.view.launchd_pid(str(target.value), target.args[0])
        return (() if pid is None else tuple(self.processes.read_tree(pid))), None

    def _trees(self, roots: Iterable[int]) -> list[ProcessDecision]:
        decisions: list[ProcessDecision] = []
        for root_pid in roots:
            _append_unique(decisions, self.processes.read_tree(root_pid))
        return decisions


def _tmux_selected(
    panes: Sequence[TmuxPane],
    verb: str,
    target: str,
    root_env: Mapping[str, str] | None,
) -> tuple[TmuxPane, ...]:
    defaulted = not target
    env = root_env if hasattr(root_env, "get") else {}
    if not target and env.get("TMUX_PANE"):
        target = env.get("TMUX_PANE", "")
    if not target and env.get("TMUX"):
        target = env.get("TMUX", "").rsplit(",", 1)[-1]
    if not target and panes:
        recent = max(panes, key=lambda pane: (pane.session_activity, pane.window_activity))
        target = recent.session_id
    if verb == "kill-server":
        return tuple(panes)
    scope = "session" if verb.endswith("session") else "window" if verb.endswith("window") else "pane"
    selected = tuple(pane for pane in panes if _tmux_matches(pane, target, scope))
    if scope == "pane" and selected and not target.startswith("%"):
        selected = (_active(selected),)
    elif scope == "window" and selected:
        window = _active(selected).window_id
        selected = tuple(pane for pane in selected if pane.window_id == window)
    elif scope == "session" and selected:
        session = _active(selected).session_id
        selected = tuple(pane for pane in selected if pane.session_id == session)
    if defaulted and not selected and panes:
        raise StopTargetError
    return selected


def _tmux_affected(
    panes: Sequence[TmuxPane],
    selected: Sequence[TmuxPane],
    verb: str,
    *,
    all_others: bool,
) -> tuple[TmuxPane, ...]:
    if verb == "kill-server":
        return tuple(panes)
    if not selected:
        return ()
    chosen = selected[0]
    if not all_others:
        return tuple(selected)
    if verb == "kill-session":
        return tuple(pane for pane in panes if pane.session_id != chosen.session_id)
    if verb == "kill-window":
        return tuple(pane for pane in panes
                     if pane.session_id == chosen.session_id and pane.window_id != chosen.window_id)
    if verb == "kill-pane":
        return tuple(pane for pane in panes
                     if pane.window_id == chosen.window_id and pane.pane_id != chosen.pane_id)
    return tuple(selected)


def _tmux_matches(pane: TmuxPane, target: str, scope: str) -> bool:
    if not target:
        return False
    if target.startswith("%"):
        return pane.pane_id == target
    if target.startswith("@"):
        return pane.window_id == target
    if target.startswith("$"):
        return pane.session_id == target
    session_text, colon, rest = target.partition(":")
    if not colon:
        session_ids = (pane.session_id, pane.session_id.removeprefix("$"))
        if scope == "session":
            return session_text in (*session_ids, pane.session_name)
        if scope == "window":
            return session_text in (
                pane.window_id, pane.window_id.removeprefix("@"), pane.window_index,
                pane.window_name, *session_ids, pane.session_name,
            )
        return session_text in (
            pane.pane_id, pane.pane_id.removeprefix("%"), pane.window_id,
            pane.window_id.removeprefix("@"), pane.window_index, pane.window_name,
            *session_ids, pane.session_name,
        )
    if session_text and session_text not in (
            pane.session_id, pane.session_id.removeprefix("$"), pane.session_name):
        return False
    window_text, dot, pane_text = rest.partition(".")
    if window_text and window_text not in (pane.window_id, pane.window_index, pane.window_name):
        return False
    return not dot or not pane_text or pane_text == pane.pane_id.removeprefix("%") \
        or pane_text == pane.pane_id


def _active(panes: Sequence[TmuxPane]) -> TmuxPane:
    return max(panes, key=lambda pane: (
        pane.active, pane.window_activity, pane.session_activity, pane.pane_id,
    ))


def _screen_matches(name: str, target: str) -> bool:
    return name == target or name.split(".", 1)[-1] == target


def _launchd_label(target: str, verb: str) -> str | None:
    if verb == "unload" or target.endswith(".plist"):
        path = Path(target).expanduser()
        try:
            with path.open("rb") as fh:
                value = plistlib.load(fh)
        except (OSError, plistlib.InvalidFileException):
            return None
        label = value.get("Label") if isinstance(value, dict) else None
        if not isinstance(label, str):
            return None
        return f"gui/{os.getuid()}/{label}" if label else None
    if "/" in target:
        return target
    return f"gui/{os.getuid()}/{target}"


def _append_unique(
    out: list[ProcessDecision],
    values: Iterable[ProcessDecision],
) -> None:
    seen = {proc.pid for proc in out}
    for proc in values:
        if proc.pid not in seen:
            out.append(proc)
            seen.add(proc.pid)


def _fields(text: str) -> dict[str, str]:
    return dict(line.split("=", 1) for line in text.splitlines() if "=" in line)


def _has_glob(text: str) -> bool:
    return any(char in text for char in "*?[")


def _not_found(text: str) -> bool:
    lower = text.lower()
    return any(phrase in lower for phrase in (
        "could not find", "could not be found", "no such process", "not found",
        "unknown unit",
    ))


__all__ = [
    "LOOKUP_FAILED",
    "REACHES_PROTECTED",
    "ScreenSession",
    "StopChecker",
    "StopDecision",
    "StopLookupError",
    "StopTargetError",
    "StopView",
    "TmuxPane",
    "TmuxState",
    "UnitInfo",
]
