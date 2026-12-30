"""Resolve kill targets and decide which processes a turns session may end.

The shell classifier in :mod:`moxi_turns.guards.kill` does no process-table I/O.
This module is the other half: it resolves groups and process-name queries, walks
ancestry with pid start times, and applies the ownership and protected-process rules.
It never sends a signal.
"""

from __future__ import annotations

import fnmatch
import getpass
import os
import re
import subprocess
import sys
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

from .kill import KillAction, KillTarget

MISSING = "missing"
OWN = "own"
PROTECTED = "protected"
FOREIGN = "foreign"
UNKNOWN = "unknown"
NO_ROOT = "the session could not be identified"
UNRESOLVED = "a process query could not be checked"
LOOKUP_FAILED = "a protected-process lookup could not finish"

_LOOKUP_TIMEOUT_S = 1.5

_MARKER_KEYS = ("CLAUDE_CODE_SESSION_ID", "CLAUDE_PID", "OPENCODE_PID")
_TOOL_MARKER_KEYS = (*_MARKER_KEYS, "CODEX_SESSION_ID", "CODEX_THREAD_ID")
_TOOL_SHELLS = frozenset({
    "bash",
    "cmd",
    "cmd.exe",
    "dash",
    "fish",
    "ksh",
    "nu",
    "powershell",
    "powershell.exe",
    "pwsh",
    "pwsh.exe",
    "sh",
    "zsh",
})
_MAC_LOGIN_NAMES = frozenset({"dock", "finder", "systemuiserver"})
_PGREP_VALUED = frozenset("dgGPsuUtF")
_PGREP_READ = frozenset("Pugsd")
_PGREP_UNREAD: frozenset[str] = frozenset()
_PGREP_LONG = {
    "--count": "c",
    "--delimiter": "d",
    "--echo": "e",
    "--euid": "u",
    "--exact": "x",
    "--full": "f",
    "--group": "G",
    "--ignore-case": "i",
    "--inverse": "v",
    "--list-full": "a",
    "--list-name": "l",
    "--newest": "n",
    "--oldest": "o",
    "--parent": "P",
    "--pgroup": "g",
    "--pidfile": "F",
    "--session": "s",
    "--terminal": "t",
    "--uid": "U",
}
_SIGNAL_NAME = re.compile(r"(?:SIG)?[A-Z][A-Z0-9+-]+|\d+")
_WMIC_NAME = re.compile(r"\bname\s*=\s*['\"]([^'\"]+)['\"]", re.IGNORECASE)
_WMIC_PID = re.compile(r"\bprocessid\s*=\s*(\d+)", re.IGNORECASE)


@dataclass(frozen=True)
class Process:
    """The process facts needed by target resolution and protected-set checks."""

    pid: int
    ppid: int | None
    started: float
    name: str = ""
    cmdline: tuple[str, ...] = ()
    user: str | None = None
    uid: int | None = None
    pgid: int | None = None
    sid: int | None = None


@dataclass(frozen=True)
class SessionProcess:
    """The process-facing facts from one live turns ``Session``."""

    harness: str
    pid: int
    endpoint_pid: int | None
    session_id: str | None


@dataclass(frozen=True)
class ProcessDecision:
    """How one pid reads under the current session's kill rule."""

    pid: int
    state: str
    name: str = ""
    reason: str = ""

    @property
    def refused(self) -> bool:
        return self.state in (PROTECTED, FOREIGN)


@dataclass(frozen=True)
class ActionDecision:
    """Resolved pids and their decisions for one classified kill action."""

    action: KillAction
    processes: tuple[ProcessDecision, ...] = ()
    refusal: str | None = None

    @property
    def refused(self) -> bool:
        return self.refusal is not None or any(item.refused for item in self.processes)


class ProcessView:
    """Process and OS facts. Tests replace this whole view with an in-memory table."""

    def all(self) -> tuple[Process, ...]:
        import psutil

        out: list[Process] = []
        for found in psutil.process_iter(["pid", "ppid", "name", "cmdline", "username"]):
            try:
                info = found.info
                uid = found.uids().real if hasattr(found, "uids") else None
                pgid = os.getpgid(found.pid) if os.name == "posix" else None
                sid = os.getsid(found.pid) if os.name == "posix" else None
                out.append(Process(
                    int(info["pid"]), info.get("ppid"), found.create_time(),
                    info.get("name") or "", tuple(info.get("cmdline") or ()),
                    info.get("username"), uid, pgid, sid,
                ))
            except (OSError, psutil.Error, ValueError):
                continue
        return tuple(out)

    def stat(self, pid: int) -> tuple[int, float] | None:
        """Return ``(parent pid, start time)`` using the core's cross-platform reads."""
        from moxi import proc

        found = proc.identity(pid)
        parent_pid = proc.parent(pid)
        if found is None or parent_pid is None:
            return None
        return parent_pid, found.started

    def env(self, pid: int) -> Mapping[str, str] | None:
        """Return a nonempty inherited environment, or None when it cannot be read."""
        if sys.platform == "win32":
            import psutil

            try:
                env = psutil.Process(pid).environ()  # noqa: MX3 -- psutil API
            except (OSError, psutil.Error):
                return None
        else:
            from moxi import proc

            env = proc.process_env(pid)
        if sys.platform == "darwin" and not env:
            return None
        return env

    def cgroup(self, pid: int) -> str | None:
        if not sys.platform.startswith("linux"):
            return None
        try:
            lines = Path(f"/proc/{pid}/cgroup").read_text().splitlines()
        except OSError:
            return None
        for line in lines:
            parts = line.split(":", 2)
            if len(parts) == 3 and (parts[0] == "0" or not parts[1]):
                return parts[2]
        return lines[0].split(":", 2)[-1] if lines else None

    def holds_pty(self, pid: int) -> bool:
        """Return whether one process holds the terminal multiplexer device."""
        if sys.platform.startswith("linux"):
            return _linux_holds_pty(pid)
        if sys.platform == "darwin":
            return pid in _mac_pty_holders()
        return False

    def graphical_groups(self) -> frozenset[str]:
        """Return Linux cgroups tied to ``graphical-session.target``."""
        if not sys.platform.startswith("linux"):
            return frozenset()
        try:
            ran = subprocess.run(
                ["systemctl", "--user", "show", "*", "--property=Id,BoundBy,RequiredBy,PartOf,ControlGroup"],
                capture_output=True, text=True, timeout=_LOOKUP_TIMEOUT_S, check=False,
            )
        except (OSError, subprocess.TimeoutExpired) as exc:
            raise ProtectedLookupError(
                "the graphical-session unit lookup could not finish",
            ) from exc
        if ran.returncode:
            raise ProtectedLookupError(
                "the graphical-session unit lookup could not finish",
            )
        groups: set[str] = set()
        for block in ran.stdout.split("\n\n"):
            fields = dict(line.split("=", 1) for line in block.splitlines() if "=" in line)
            relations = " ".join(fields.get(key, "") for key in ("BoundBy", "RequiredBy", "PartOf"))
            group = fields.get("ControlGroup")
            if "graphical-session.target" in relations and group:
                groups.add(group.rstrip("/"))
        return frozenset(groups)

    def windows_shell_names(self) -> frozenset[str]:
        if sys.platform != "win32":
            return frozenset()
        names = {"explorer.exe", "sihost.exe"}
        try:
            import winreg

            with winreg.OpenKey(
                winreg.HKEY_CURRENT_USER,
                r"Software\Microsoft\Windows NT\CurrentVersion\Winlogon",
            ) as key:
                value = winreg.QueryValueEx(key, "Shell")[0]
            names.update(_base(part.strip()) for part in str(value).split(",") if part.strip())
        except OSError:
            pass
        return frozenset(name.lower() for name in names)

    def user_manager_pid(self, uid: int | None) -> int | None:
        if uid is None or not sys.platform.startswith("linux"):
            return None
        try:
            ran = subprocess.run(
                ["systemctl", "show", f"user@{uid}.service", "--property=MainPID", "--value"],
                capture_output=True, text=True, timeout=_LOOKUP_TIMEOUT_S, check=False,
            )
            value = int(ran.stdout.strip())
        except (OSError, ValueError, subprocess.TimeoutExpired) as exc:
            raise ProtectedLookupError(
                "the user-manager lookup could not finish",
            ) from exc
        if ran.returncode:
            raise ProtectedLookupError("the user-manager lookup could not finish")
        return value if value > 0 else None


class ProtectedLookupError(RuntimeError):
    """A protected-process lookup did not produce a trustworthy answer."""


class _WindowsPidView(ProcessView):
    """Read an explicit PID check's targets and ancestry without a full process scan."""

    def __init__(self, pids: Iterable[int], current_pid: int):
        self.pids = frozenset(pids)
        self.current_pid = current_pid
        self._stats: dict[int, tuple[int, float] | None] = {}

    def stat(self, pid: int) -> tuple[int, float] | None:
        # Windows does not reparent. Keep one parent and start-time read per PID for
        # this decision, so walking shared ancestors does not repeat those reads.
        if pid not in self._stats:
            self._stats[pid] = super().stat(pid)
        return self._stats[pid]

    def all(self) -> tuple[Process, ...]:
        import psutil

        wanted = set(self.pids)
        for pid in (*self.pids, self.current_pid):
            for ancestor in _ancestry(pid, self):
                wanted.add(ancestor)
                stat = self.stat(ancestor)
                # The login boundary compares the account of each ancestor with its parent.
                if stat is not None and stat[0] > 0:
                    wanted.add(stat[0])
        out: list[Process] = []
        for pid in sorted(wanted):
            try:
                found = psutil.Process(pid)
                info = found.as_dict(attrs=("name", "username"))
                started = found.create_time()
            except (OSError, psutil.Error, ValueError):
                continue
            stat = self.stat(pid)
            if stat is not None and stat[1] != started:
                raise ProcessLookupError(f"process {pid} changed during the lookup")
            out.append(Process(
                pid, stat[0] if stat is not None else None, started,
                info["name"] or "", user=info["username"],
            ))
        return tuple(out)


class ProcessChecker:
    """Resolve classifier targets and apply the rule for one turns session."""

    def __init__(
        self,
        *,
        view: ProcessView | None = None,
        sessions: Iterable[SessionProcess] = (),
        current_pid: int | None = None,
        session_id: str | None = None,
        env: Mapping[str, str] | None = None,
        system: str | None = None,
        current_user: str | None = None,
        current_uid: int | None = None,
    ):
        self.view = view or ProcessView()
        self.system = system or sys.platform
        self.current_pid = os.getpid() if current_pid is None else current_pid
        self.env = dict(os.environ if env is None else env)
        self.current_user = current_user or _current_user()
        self.current_uid = _current_uid() if current_uid is None else current_uid
        self.sessions = tuple(sessions)
        self.processes = self.view.all()
        self.by_pid = {proc.pid: proc for proc in self.processes}
        self._env_cache: dict[int, Mapping[str, str] | None] = {}
        self._cgroup_cache: dict[int, str | None] = {}
        self._ancestry_cache: dict[int, tuple[tuple[int, float], ...]] = {}
        self._graphical_groups: frozenset[str] | None = None
        self._manager_pid: int | None = None
        self._manager_read = False
        self._pty_cache: dict[int, bool] = {}
        self._session_scope: str | None = None
        self._session_scope_read = False
        self.current_session = _current_session(
            self.sessions, self.current_pid, session_id, self.view,
        )
        self.root = _root_for(
            self.current_session, self.current_pid, self.env, self.view, self.by_pid,
        )
        self.session_id = (
            session_id
            or (self.current_session.session_id if self.current_session is not None else None)
            or self.env.get("CLAUDE_CODE_SESSION_ID")
        )
        self._own_ancestry = frozenset(pid for pid, _ in self._ancestry(self.current_pid))
        self._root_ancestry = (
            frozenset(pid for pid, _ in self._ancestry(self.root.pid))
            if self.root is not None else frozenset()
        )

    @classmethod
    def live(cls, *, pids: Iterable[int] | None = None, **values) -> "ProcessChecker":
        """Build a checker from the live endpoint list. Endpoint connections are closed."""
        if sys.platform == "win32" and pids is not None:
            current_pid = values.get("current_pid")
            values["view"] = _WindowsPidView(
                pids, os.getpid() if current_pid is None else current_pid,
            )
        return cls(sessions=_live_sessions(), **values)

    def resolve(self, target: KillTarget) -> tuple[int, ...]:
        """Resolve a classifier target against this checker's frozen process table."""
        if target.kind == "pid":
            return (int(target.value),)
        if target.kind == "group":
            pgid = _own_group(self.current_pid, self.by_pid) if target.value == 0 else target.value
            return tuple(proc.pid for proc in self.processes if pgid is not None and proc.pgid == pgid)
        if target.kind in ("pgrep", "pkill"):
            return _resolved(_pgrep(target.args, self.processes))
        if target.kind == "pidof":
            names = {arg for arg in target.args if not arg.startswith("-")}
            return tuple(proc.pid for proc in self.processes if names & _process_names(proc))
        if target.kind == "killall":
            return _resolved(_killall(target.args, self.processes, self.system))
        if target.kind == "taskkill-im":
            if not target.args:
                return tuple(proc.pid for proc in self.processes
                             if _wild(str(target.value), proc.name))
            return _resolved(_taskkill_query(target.args, self.processes))
        if target.kind == "stop-process-name":
            return tuple(proc.pid for proc in self.processes if _wild(str(target.value), proc.name))
        if target.kind == "taskkill-fi":
            if not target.args:
                return _resolved(_taskkill_filter(str(target.value), self.processes))
            return _resolved(_taskkill_query(target.args, self.processes))
        if target.kind == "get-process":
            return _resolved(_get_process(target.args, self.processes))
        if target.kind in ("wmic", "win32-process"):
            return _windows_query(target.args, self.processes)
        return ()

    def read(self, pid: int) -> ProcessDecision:
        """Classify one pid without signalling it."""
        proc = self.by_pid.get(pid)
        if proc is None:
            return ProcessDecision(pid, MISSING)
        name = proc.name
        protected = self._always_protected_reason(proc)
        if protected is not None:
            return ProcessDecision(pid, PROTECTED, name, protected)
        own = self._is_own(proc)
        if own:
            return ProcessDecision(pid, OWN, name, "inside this session")
        protected = self._manager_protected_reason(proc)
        if protected is not None:
            return ProcessDecision(pid, PROTECTED, name, protected)
        protected = self._login_protected_reason(proc)
        if protected is not None:
            return ProcessDecision(pid, PROTECTED, name, protected)
        env = self._env(pid)
        if _has_current_marker(env, self.root, self.session_id):
            return ProcessDecision(pid, OWN, name, "inside this session")
        if env is not None:
            marker = _marker(env)
            if marker is not None:
                return ProcessDecision(pid, PROTECTED, name, "another session's marker")
            return ProcessDecision(pid, FOREIGN, name, "not started by this session")
        return ProcessDecision(pid, UNKNOWN, name, "its environment could not be read")

    def check(self, action: KillAction) -> ActionDecision:
        """Resolve and check one action. A missing pid remains a passing decision."""
        if action.refusal is not None:
            return ActionDecision(action, refusal=action.refusal)
        if self.root is None and any(target.kind == "pid" for target in action.targets):
            return ActionDecision(action, refusal=NO_ROOT)
        pids: list[int] = []
        for target in action.targets:
            try:
                resolved = self.resolve(target)
            except TargetResolutionError:
                return ActionDecision(action, refusal=UNRESOLVED)
            for pid in resolved:
                if pid not in pids:
                    pids.append(pid)
        decisions: list[ProcessDecision] = []
        try:
            for pid in pids:
                decisions.append(self.read(pid))
        except ProtectedLookupError as exc:
            return ActionDecision(
                action,
                tuple(decisions),
                f"{LOOKUP_FAILED}: {exc}",
            )
        return ActionDecision(action, tuple(decisions))

    def read_tree(self, root_pid: int) -> tuple[ProcessDecision, ...]:
        """Read a process and every descendant in this checker's frozen table."""
        return tuple(
            self.read(proc.pid)
            for proc in self.processes
            if self._path_to(proc.pid, root_pid)
        )

    def root_env(self) -> Mapping[str, str] | None:
        """Read the session root's inherited environment when it is available."""
        return None if self.root is None else self._env(self.root.pid)

    def _is_own(self, proc: Process) -> bool:
        if self.root is None:
            return False
        return any(pid == self.root.pid and started == self.root.started
                   for pid, started in self._ancestry(proc.pid))

    def _env(self, pid: int) -> Mapping[str, str] | None:
        if pid not in self._env_cache:
            self._env_cache[pid] = self.view.env(pid)
        return self._env_cache[pid]

    def _ancestry(self, pid: int) -> tuple[tuple[int, float], ...]:
        if pid not in self._ancestry_cache:
            self._ancestry_cache[pid] = tuple(_ancestry_with_start(pid, self.view))
        return self._ancestry_cache[pid]

    def _path_to(self, pid: int, root_pid: int) -> tuple[int, ...]:
        path = []
        for found, _ in self._ancestry(pid):
            path.append(found)
            if found == root_pid:
                return tuple(path)
        return ()

    def _cgroup(self, pid: int) -> str | None:
        if pid not in self._cgroup_cache:
            self._cgroup_cache[pid] = self.view.cgroup(pid)
        return self._cgroup_cache[pid]

    def _always_protected_reason(self, proc: Process) -> str | None:
        if proc.pid == 1:
            return "pid 1"
        if proc.pid in self._root_ancestry:
            return "this session's ancestry"
        if self.current_session is not None and self.current_session.endpoint_pid is not None:
            if proc.pid == self.current_session.endpoint_pid:
                return "this session's endpoint"
        for session in self.sessions:
            if session == self.current_session:
                continue
            if proc.pid == session.pid:
                return "another session's harness"
            if proc.pid == session.endpoint_pid:
                return "another session's endpoint"
            if self._on_other_session_harness_path(proc.pid, session):
                return "another session's harness path"
        return None

    def _manager_protected_reason(self, proc: Process) -> str | None:
        if self.system.startswith("linux"):
            group = self._cgroup(proc.pid)
            if group and re.search(rf"/user@{self.current_uid}\.service/init\.scope$", group):
                return "the user manager"
            if group is None:
                if not self._manager_read:
                    self._manager_pid = self.view.user_manager_pid(self.current_uid)
                    self._manager_read = True
                if proc.pid == self._manager_pid:
                    return "the user manager"
        elif self.system == "darwin":
            if _same_user(proc.user, self.current_user) and proc.name.lower() == "launchd":
                return "the user manager"
        return None

    def _on_other_session_harness_path(self, pid: int, session: SessionProcess) -> bool:
        path = self._path_to(pid, session.pid)
        if not path:
            return False
        for found_pid in reversed(path):
            found = self.by_pid.get(found_pid)
            env = self._env(found_pid)
            if found_pid == pid:
                return True
            if ((found is not None and _base(found.name).lower() in _TOOL_SHELLS)
                    or (env is not None and any(env.get(key) for key in _TOOL_MARKER_KEYS))):
                return False
        return False

    def _login_protected_reason(self, proc: Process) -> str | None:
        if self.system.startswith("linux"):
            if not self._session_scope_read:
                self._session_scope = _linux_session_scope(
                    self.env,
                    self._own_ancestry,
                    self._cgroup,
                )
                self._session_scope_read = True
            group = self._cgroup(proc.pid)
            if _same_user(proc.user, self.current_user) and self._session_scope is not None \
                    and group and _cgroup_has_scope(group, self._session_scope):
                return "the login session"
            if group:
                if self._graphical_groups is None:
                    self._graphical_groups = self.view.graphical_groups()
                if any(group == wanted or group.startswith(f"{wanted}/")
                       for wanted in self._graphical_groups):
                    return "the graphical session"
        elif self.system == "darwin":
            if _same_user(proc.user, self.current_user) and proc.name.lower() in _MAC_LOGIN_NAMES:
                return "the desktop login"
            boundary = _login_boundary(self.current_pid, self.by_pid, self.view, self.current_user)
            if proc.pid == boundary:
                return "the ssh login"
        elif self.system == "win32":
            names = self.view.windows_shell_names()
            if _same_user(proc.user, self.current_user) and _base(proc.name).lower() in names:
                return "the desktop login"
            boundary = _login_boundary(self.current_pid, self.by_pid, self.view, self.current_user)
            if proc.pid == boundary:
                return "the ssh login"
        if proc.pid not in self._pty_cache:
            self._pty_cache[proc.pid] = self.view.holds_pty(proc.pid)
        if self._pty_cache[proc.pid]:
            return "a terminal or multiplexer server"
        return None


def _live_sessions() -> tuple[SessionProcess, ...]:
    from moxi_turns.client import sessions

    out: list[SessionProcess] = []
    found = sessions()
    try:
        for session in found:
            if isinstance(session.pid, int):
                out.append(SessionProcess(
                    session.harness, session.pid, session.endpoint_pid, session.session_id,
                ))
    finally:
        for session in found:
            session.close()
    return tuple(out)


class TargetResolutionError(ValueError):
    """A literal process query uses a selector this reader cannot reproduce."""


def _resolved(value: tuple[int, ...] | None) -> tuple[int, ...]:
    if value is None:
        raise TargetResolutionError
    return value


def _current_session(
    sessions: Sequence[SessionProcess],
    current_pid: int,
    session_id: str | None,
    view: ProcessView,
) -> SessionProcess | None:
    if session_id is not None:
        for session in sessions:
            if session.session_id == session_id:
                return session
    ancestry = _ancestry_ids(current_pid, view)
    return next((session for session in sessions if session.pid in ancestry), None)


def _root_for(
    session: SessionProcess | None,
    current_pid: int,
    env: Mapping[str, str],
    view: ProcessView,
    by_pid: Mapping[int, Process],
) -> Process | None:
    if session is not None:
        return _process_identity(session.pid, view, by_pid)
    opencode_pid = _positive_int(env.get("OPENCODE_PID"))
    if opencode_pid is not None:
        return _process_identity(opencode_pid, view, by_pid)
    for pid in _ancestry(current_pid, view):
        proc = by_pid.get(pid)
        if proc is not None and _base(proc.name).lower() in ("codex", "codex.exe"):
            return proc
    return None


def _process_identity(pid: int, view: ProcessView, by_pid: Mapping[int, Process]) -> Process | None:
    proc = by_pid.get(pid)
    stat = view.stat(pid)
    if stat is None:
        return None
    if proc is not None and proc.started == stat[1]:
        return proc
    return Process(pid, stat[0], stat[1], name=proc.name if proc else "")


def _ancestry(pid: int, view: ProcessView, limit: int = 4096):
    for found, _ in _ancestry_with_start(pid, view, limit):
        yield found


def _ancestry_with_start(pid: int, view: ProcessView, limit: int = 4096):
    seen: set[int] = set()
    child_started: float | None = None
    while pid > 0 and pid not in seen and len(seen) < limit:
        stat = view.stat(pid)
        if stat is None:
            return
        parent_pid, started = stat
        if child_started is not None and started > child_started:
            return
        seen.add(pid)
        yield pid, started
        child_started = started
        pid = parent_pid


def _ancestry_ids(pid: int, view: ProcessView) -> frozenset[int]:
    return frozenset(_ancestry(pid, view))


def _path_to(pid: int, root_pid: int, view: ProcessView) -> tuple[int, ...]:
    path = []
    for found in _ancestry(pid, view):
        path.append(found)
        if found == root_pid:
            return tuple(path)
    return ()


def _has_current_marker(
    env: Mapping[str, str] | None,
    root: Process | None,
    session_id: str | None,
) -> bool:
    if not env:
        return False
    if session_id and env.get("CLAUDE_CODE_SESSION_ID") == session_id:
        return True
    if root is None:
        return False
    root_text = str(root.pid)
    return env.get("CLAUDE_PID") == root_text or env.get("OPENCODE_PID") == root_text


def _marker(env: Mapping[str, str]) -> tuple[str, str] | None:
    return next(((key, env[key]) for key in _MARKER_KEYS if env.get(key)), None)


def _linux_session_scope(
    env: Mapping[str, str],
    ancestry: Iterable[int],
    cgroup_of: Callable[[int], str | None],
) -> str | None:
    session = env.get("XDG_SESSION_ID")
    if session:
        return f"session-{session}.scope"
    for pid in ancestry:
        group = cgroup_of(pid) or ""
        match = re.search(r"(?:^|/)(session-[^/]+\.scope)(?:/|$)", group)
        if match:
            return match.group(1)
    return None


def _cgroup_has_scope(group: str, scope: str) -> bool:
    return bool(re.search(rf"(?:^|/){re.escape(scope)}(?:/|$)", group))


def _login_boundary(
    current_pid: int,
    by_pid: Mapping[int, Process],
    view: ProcessView,
    current_user: str | None,
) -> int | None:
    for pid in _ancestry(current_pid, view):
        proc = by_pid.get(pid)
        if proc is None or not _same_user(proc.user, current_user) or proc.ppid is None:
            continue
        parent_proc = by_pid.get(proc.ppid)
        if parent_proc is not None and not _same_user(parent_proc.user, current_user):
            return pid
    return None


def _same_user(found: str | None, current: str | None) -> bool:
    """Compare local account names after dropping an optional machine or domain."""
    if not found or not current:
        return False
    return _local_user(found) == _local_user(current)


def _local_user(value: str) -> str:
    return value.replace("/", "\\").rsplit("\\", 1)[-1].casefold()


def _own_group(current_pid: int, by_pid: Mapping[int, Process]) -> int | None:
    proc = by_pid.get(current_pid)
    return None if proc is None else proc.pgid


def _process_names(proc: Process) -> set[str]:
    names = {proc.name}
    if proc.cmdline:
        names.add(_base(proc.cmdline[0]))
    return names


def _pgrep(args: Sequence[str], processes: Sequence[Process]) -> tuple[int, ...] | None:
    flags: set[str] = set()
    values: dict[str, str] = {}
    pattern: str | None = None
    i = 0
    while i < len(args):
        text = args[i]
        i += 1
        if text.startswith("--") and len(text) > 2:
            key, eq, value = text.partition("=")
            if key == "--signal":
                i += 0 if eq else 1
                continue
            short = _PGREP_LONG.get(key)
            if short is None:
                return None
            if short in _PGREP_VALUED:
                if not eq:
                    if i >= len(args):
                        return None
                    value, i = args[i], i + 1
                values[short] = value
            else:
                flags.add(short)
            continue
        if text.startswith("-") and len(text) > 1 and pattern is None:
            body = text[1:]
            if _SIGNAL_NAME.fullmatch(body) and (body.isdigit() or len(body) > 1):
                continue
            for at, char in enumerate(body):
                if char in _PGREP_VALUED:
                    value = body[at + 1:]
                    if not value:
                        if i >= len(args):
                            return None
                        value, i = args[i], i + 1
                    values[char] = value
                    break
                flags.add(char)
            continue
        if pattern is not None:
            return None
        pattern = text
    if flags & _PGREP_UNREAD or set(values) - _PGREP_READ:
        return None
    if pattern is None and not set(values) - {"d"}:
        return None
    try:
        regex = re.compile(pattern or "", re.IGNORECASE if "i" in flags else 0)
    except re.error:
        return None
    out = []
    for proc in processes:
        text = " ".join(proc.cmdline) if "f" in flags and proc.cmdline else proc.name
        hit = regex.fullmatch(text) if "x" in flags else regex.search(text)
        if hit and _pgrep_narrowed(proc, values):
            out.append(proc.pid)
    if "v" in flags:
        matched = set(out)
        out = [proc.pid for proc in processes if proc.pid not in matched]
    if out and "n" in flags:
        out = [max((proc for proc in processes if proc.pid in out), key=lambda proc: proc.started).pid]
    if out and "o" in flags:
        out = [min((proc for proc in processes if proc.pid in out), key=lambda proc: proc.started).pid]
    return tuple(out)


def _pgrep_narrowed(proc: Process, values: Mapping[str, str]) -> bool:
    for key, value in values.items():
        wanted = value.split(",")
        if key == "P" and str(proc.ppid) not in wanted:
            return False
        if key == "u" and (proc.user or "") not in wanted:
            return False
        if key == "g" and str(proc.pgid) not in wanted:
            return False
        if key == "s" and str(proc.sid) not in wanted:
            return False
    return True


def _killall(
    args: Sequence[str],
    processes: Sequence[Process],
    system: str,
) -> tuple[int, ...] | None:
    names: list[str] = []
    regex = ignore = False
    i = 0
    while i < len(args):
        text = args[i]
        i += 1
        if text in ("-l", "--list") or (system == "darwin" and text in ("-s", "-d")):
            return ()
        if text in ("-r", "--regexp", "-m"):
            regex = True
        elif text in ("-I", "--ignore-case"):
            ignore = True
        elif text in ("-s", "--signal"):
            i += 1
        elif text in (
            "-u", "--user", "-o", "--older-than", "-y", "--younger-than",
            "-n", "--ns", "-Z", "--context", "-c", "-t", "-j",
        ):
            return None
        elif not text.startswith("-"):
            names.append(text)
    out = []
    for proc in processes:
        own_names = _process_names(proc)
        for name in names:
            if regex:
                try:
                    hit = any(re.search(name, candidate, re.IGNORECASE if ignore else 0)
                              for candidate in own_names)
                except re.error:
                    return None
            elif "/" in name:
                hit = bool(proc.cmdline) and proc.cmdline[0] == name
            else:
                hit = any(name.lower() == candidate.lower() if ignore else name == candidate
                          for candidate in own_names)
            if hit:
                out.append(proc.pid)
                break
    return tuple(out)


def _taskkill_query(
    args: Sequence[str],
    processes: Sequence[Process],
) -> tuple[int, ...] | None:
    images: list[str] = []
    filters: list[tuple[str, str, str]] = []
    i = 0
    while i < len(args):
        text = args[i]
        i += 1
        if text[:1] not in ("/", "-"):
            continue
        switch = (text[2:] if text.startswith("//") else text[1:]).lower()
        if switch not in ("fi", "im", "pid") or i >= len(args):
            continue
        value = args[i]
        i += 1
        if switch == "pid":
            filters.append(("pid", "eq", value))
        elif switch == "im":
            images.append(value)
        else:
            parts = value.split(None, 2)
            if len(parts) != 3 or parts[1].lower() not in ("eq", "ne"):
                return None
            filters.append((parts[0].lower(), parts[1].lower(), parts[2]))

    allowed_fields = frozenset({"imagename", "pid", "session", "username"})
    if any(field not in allowed_fields for field, _, _ in filters):
        return None
    if any(field == "session" for field, _, _ in filters) \
            and all(proc.sid is None for proc in processes):
        return None

    def matches(proc: Process) -> bool:
        if images and not any(_wild(pattern, proc.name) for pattern in images):
            return False
        for field, op, wanted in filters:
            if field == "imagename":
                hit = _wild(wanted, proc.name)
            elif field == "pid":
                hit = str(proc.pid) == wanted
            elif field == "username":
                hit = (proc.user or "").lower() == wanted.lower()
            elif field == "session":
                hit = str(proc.sid) == wanted
            else:
                return False
            if hit != (op == "eq"):
                return False
        return True

    if not images and not filters:
        return None
    return tuple(proc.pid for proc in processes if matches(proc))


def _taskkill_filter(
    value: str,
    processes: Sequence[Process],
) -> tuple[int, ...] | None:
    return _taskkill_query(("/FI", value), processes)


def _get_process(
    args: Sequence[str],
    processes: Sequence[Process],
) -> tuple[int, ...] | None:
    names: list[str] = []
    pids: list[int] = []
    wanted = "name"
    value_params = frozenset({
        "erroraction", "errorvariable", "informationaction", "informationvariable",
        "outbuffer", "outvariable", "pipelinevariable", "progressaction",
        "warningaction", "warningvariable",
    })
    switch_params = frozenset({
        "debug", "fileversioninfo", "includeusername", "module", "verbose",
    })
    i = 0
    while i < len(args):
        text = args[i]
        i += 1
        lower = text.lower()
        key, colon, inline = lower.lstrip("-").partition(":")
        if lower.startswith("-") and key in ("id", "i"):
            wanted = "pid"
            if not colon:
                continue
            text = inline
        elif lower.startswith("-") and key in ("name", "n"):
            wanted = "name"
            if not colon:
                continue
            text = inline
        elif lower.startswith("-") and key in switch_params:
            continue
        elif lower.startswith("-") and key in value_params:
            if not colon:
                i += 1
            continue
        elif text.startswith("-"):
            return None
        values = [part for part in text.split(",") if part]
        if wanted == "pid" and all(part.isdigit() for part in values):
            pids.extend(int(part) for part in values)
        else:
            names.extend(values)
        wanted = "name"
    if not names and not pids:
        return tuple(proc.pid for proc in processes)
    return tuple(
        proc.pid for proc in processes
        if proc.pid in pids or any(_wild(name, proc.name) for name in names)
    )


def _windows_query(args: Sequence[str], processes: Sequence[Process]) -> tuple[int, ...]:
    text = " ".join(args)
    pids = {int(value) for value in _WMIC_PID.findall(text)}
    names = _WMIC_NAME.findall(text)
    if pids or names:
        return tuple(
            proc.pid for proc in processes
            if proc.pid in pids or any(_wild(name, proc.name) for name in names)
        )
    return tuple(proc.pid for proc in processes)


def _linux_holds_pty(pid: int) -> bool:
    try:
        for fd in Path(f"/proc/{pid}/fd").iterdir():
            try:
                target = os.readlink(fd)
            except FileNotFoundError:
                continue
            except PermissionError as exc:
                raise ProtectedLookupError(
                    "the terminal-holder lookup could not finish",
                ) from exc
            except OSError:
                continue
            if target == "/dev/ptmx" or target.startswith("/dev/ptm"):
                return True
    except FileNotFoundError:
        return False
    except OSError as exc:
        raise ProtectedLookupError(
            "the terminal-holder lookup could not finish",
        ) from exc
    return False


def _mac_pty_holders() -> frozenset[int]:
    try:
        ran = subprocess.run(
            ["lsof", "-Fpn", "/dev/ptmx"], capture_output=True, text=True,
            timeout=_LOOKUP_TIMEOUT_S, check=False,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise ProtectedLookupError(
            "the terminal-holder lookup could not finish",
        ) from exc
    return frozenset(int(line[1:]) for line in ran.stdout.splitlines()
                     if line.startswith("p") and line[1:].isdigit())


def _wild(pattern: str, name: str) -> bool:
    return fnmatch.fnmatchcase(name.lower(), pattern.lower())


def _base(path: str) -> str:
    return path.replace("\\", "/").rsplit("/", 1)[-1]


def _positive_int(value: str | None) -> int | None:
    try:
        parsed = int(value or "")
    except ValueError:
        return None
    return parsed if parsed > 0 else None


def _current_user() -> str | None:
    """This process's account name: the login name the environment gives, else the
    account the process runs as (on Windows, where the user database `getpass` falls
    back to doesn't exist), or None when neither can be read."""
    try:
        return getpass.getuser()
    except (ImportError, KeyError, OSError):
        pass
    import psutil

    try:
        return psutil.Process().username()
    except (OSError, psutil.Error):
        return None


def _current_uid() -> int | None:
    return os.getuid() if hasattr(os, "getuid") else None


__all__ = [
    "ActionDecision",
    "FOREIGN",
    "LOOKUP_FAILED",
    "MISSING",
    "NO_ROOT",
    "OWN",
    "PROTECTED",
    "Process",
    "ProcessChecker",
    "ProcessDecision",
    "ProcessView",
    "ProtectedLookupError",
    "SessionProcess",
    "TargetResolutionError",
    "UNRESOLVED",
    "UNKNOWN",
]
