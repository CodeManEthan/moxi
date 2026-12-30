"""Starting a profile's browser: the launch line, the supervisor and its handshake.

`open` (cli) checks an act, takes the profile's mutex, writes the `opening` record and
then starts one supervisor for the open: `python -m moxi_browsers.launch FOLDER`,
detached from the command (`moxi.proc.spawn(detached=True)`), so the browser outlives
the short command. The two talk through files in the open's own private folder under
browsers' state folder, `launch/<profile>/<generation>`:

1. The command writes `spec.json`: the places, the profile, the generation, the browser's
   argv and environment, the owner, the person's approval for a person's open (for one
   the person said yes to in an agent's request, the agent that asked, whom its lines
   name), and the readiness deadline.
2. The supervisor starts the browser as a child tied to its own life (`moxi.proc.tie`):
   an agent's on a separate display of the open's own (`display.start`, then its
   `start_child`), the person's on the person's own screen. It waits until the browser
   is ready, within `READY_S`: for an agent, a fresh `DevToolsActivePort` in the store,
   whose port is the endpoint, and then the watch of its pages attached (`watch.attach`);
   for the person, the store's own lock naming the browser. An agent's browser starts on
   a blank page, so no page of the address is asked for before the watch is on.
   A browser that ends first, as one that hands its page to a browser already holding
   the store does, fails, naming its exit code. It answers `ready.json`, which holds
   `ready` (browser, display, endpoint) or `failed` (why).
3. The command publishes the `live` record and its `open` audit line, then writes
   `commit`. A supervisor that sees no commit by the deadline, or sees its command end
   first, ends the browser and the display and exits: no browser runs that no record
   names. A command that dies after publishing leaves a `live` record whose processes
   are gone, which the next open recovers.

After the commit the supervisor loads an agent's address through its watch
(`Watch.go`), which judges it as every later page, removes the folder and watches,
every `WATCH_S`: the
browser ending, an agent's display going unhealthy or the agent's session process ending,
and each watch callback (`WATCHES`). On any of them it ends the browser and the display,
then takes the profile's mutex (`lock.MUTEX_TIMEOUT_S`) and, while the record still
names its generation, appends a `close` line and releases it. A mutex it can't take
leaves the record for the next open's recovery. On SIGTERM, which `close` and a
recovery send while they hold the mutex, it ends its children and exits without the
mutex.

Readiness of an agent's open (`agent_missing`): each of `READINESS` names a module of
this package and its kind. A module that isn't there, or whose `ready(places, session)`
answers a reason, is missing; the separate display must be available too
(`display.status`). Each later stage that supplies one adds its module, so nothing here
changes. A watch callback is a `WATCHES` module's `check(places, record)`, polled by
the supervisor, "" while the open may go on and the reason to close it otherwise.

The launch line (`browser_argv`) is the binary itself, never a driver's launcher, with
browsers' own switches only: the store and its one profile folder, a debugging port
the browser picks for an agent's open (none for the person's, which gives no endpoint),
no first-run or default-browser prompt, the automation feature off, for an agent's open
no proxy (`--no-proxy-server`, so its traffic takes no path the check of its network
can't name, the system's own proxy settings included; the person's keeps them), the
profile's password store on Linux, the profile's `extra_args`, then the URL for the
person's open and a blank page for an agent's (the supervisor loads its URL once the
watch is on).
`--enable-automation` is never passed. The browser's environment (`browser_env`) holds no proxy variable,
which would send its traffic past the check of its network; an agent's holds no display
variable of whoever ran the command either.

Pace (`pace_left`, `mark_open`): the time since an agent's last open of a profile, by
the system's monotonic clock, kept in `pace/<name>.json` with the boot it was read in.
No record, one that can't be read or one of another boot counts as an open now, so a
whole gap is waited for after a restart or a lost record.
"""

from __future__ import annotations

import contextlib
import importlib
import importlib.util
import json
import os
import shutil
import signal
import subprocess
import sys
import time
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

from moxi import files, proc

from . import display, stores, urls
from .places import Places
from .records import Approval, Display, OpenRecord, Owner, RecordError, proc_dict, proc_from

#: The readiness deadline of a launch, in seconds.
READY_S = 30.0
#: How often a supervisor looks at its open, in seconds.
WATCH_S = 0.25
#: How often the command and the supervisor read the handshake, in seconds.
POLL_S = 0.05
#: The longest pace wait `open` waits out; a longer one refuses.
PACE_WAIT_MAX_S = 60.0
LAUNCH_DIR = "launch"
PACE_DIR = "pace"
SPEC_FILE = "spec.json"
ANSWER_FILE = "ready.json"
COMMIT_FILE = "commit"
#: The file the browser writes its debugging port to, in its store.
DEVTOOLS_FILE = "DevToolsActivePort"
#: The variables that would send a browser's traffic another way; never passed on, in
#: any case.
PROXY_ENV = frozenset({"all_proxy", "ftp_proxy", "http_proxy", "https_proxy", "no_proxy"})
#: What an agent's open waits for, each kind with the module that supplies it.
READINESS = (
    ("guard", "moxi_browsers.guard"),
    ("network", "moxi_browsers.network"),
    ("watch", "moxi_browsers.watch"),
)
#: Why each kind is missing while its module isn't there: an install that lacks it.
NOT_BUILT = {
    "guard": "browsers' guard of an agent's session isn't in this install; reinstall "
             "moxi-browsers",
    "network": "the check of the network this computer is on isn't in this install; "
               "reinstall moxi-browsers",
    "watch": "the watch of an agent's pages isn't in this install; reinstall moxi-browsers",
}
#: The modules whose `check(places, record)` a supervisor polls.
WATCHES = ("moxi_browsers.network", "moxi_browsers.watch")
#: The page an agent's browser starts on, before its watch is attached.
BLANK = "about:blank"

_WINDOWS = sys.platform == "win32"


class LaunchFailed(Exception):
    """A browser that didn't start or wasn't ready; the text says why."""


@dataclass(frozen=True)
class Ready:
    """What a supervisor answered: its browser, its display and the endpoint."""

    supervisor: proc.ProcId
    browser: proc.ProcId
    display: Display | None
    endpoint: str


# -- the launch line -----------------------------------------------------------------------

def browser_argv(binary: str | os.PathLike, profile, url: str, *, agent: bool,
                 system: str | None = None) -> list[str]:
    """The browser's whole command line for an open of `profile` at `url`."""
    system = sys.platform if system is None else system
    argv = [str(binary), f"--user-data-dir={profile.store_dir}",
            f"--profile-directory={stores.REGISTERED_DIR}"]
    if agent:
        argv.append("--remote-debugging-port=0")
    argv += ["--no-first-run", "--no-default-browser-check",
             "--disable-blink-features=AutomationControlled"]
    if agent:
        argv.append("--no-proxy-server")
    if system.startswith("linux") and profile.password_store:
        argv.append(f"--password-store={profile.password_store}")
    argv += list(profile.extra_args)
    argv.append(BLANK if agent else url)
    return argv


def browser_env(base: Mapping[str, str], *, agent: bool) -> dict[str, str]:
    """`base` without a proxy variable, and for an agent without a display variable of
    whoever ran the command."""
    out = {key: value for key, value in base.items() if key.lower() not in PROXY_ENV}
    if agent:
        out = {key: value for key, value in out.items() if key not in display.AMBIENT_ENV}
    return out


def url_problem(url: str, profile, policy, *, person: bool) -> str:
    """Why `profile` may not open `url`, or "": an address that isn't http or https or
    can't be read in one way (`urls.read`), a host none of its sites covers, a page of
    the deny list (lifted for the person) or of the challenge list."""
    try:
        address = urls.read(url)
    except urls.AddressError as exc:
        return f"{url!r} can't be read in one way: {exc}; {urls.HOW}"
    if address is None:
        return f"{url!r} is no http or https address"
    host = address.host
    if not any(host == site or host.endswith("." + site) for site in profile.sites):
        return (f"{host} is none of profile {profile.name}'s sites "
                f"({', '.join(profile.sites)}); the person widens them in the config")
    if not person:
        found = urls.deny_match(url, policy.deny_urls)
        if found:
            return f"{url} is a page agents never open ({found})"
    found = urls.challenge_match(url, policy.challenge_urls)
    if found:
        return f"{url} is a challenge page ({found}), which the person deals with"
    return ""


# -- readiness of an agent's open ----------------------------------------------------------

def _optional(name: str):
    try:
        if importlib.util.find_spec(name) is None:
            return None
    except (ImportError, ValueError):
        return None
    return importlib.import_module(name)


def install_missing(places: Places) -> list[str]:
    """What this install lacks for any agent's open, asking no session, in `READINESS`
    order: `NOT_BUILT`'s words of a kind whose module isn't there, and each module's
    `ready(places, None)` past the guard's, whose answer needs a session."""
    out = []
    for kind, name in READINESS:
        ready = getattr(_optional(name), "ready", None)
        if ready is None:
            out.append(NOT_BUILT[kind])
            continue
        if kind == "guard":
            continue
        try:
            problem = ready(places, None)
        except Exception as exc:  # noqa: BLE001 - a failed check is a missing one
            problem = f"the {kind} check failed ({exc})"
        if problem:
            out.append(problem)
    return out


def agent_missing(places: Places, session) -> list[str]:
    """What an agent's open in `session` still waits for, in `READINESS` order, then
    the separate display; empty when it may open."""
    out = []
    for kind, name in READINESS:
        module = _optional(name)
        ready = getattr(module, "ready", None)
        if ready is None:
            out.append(NOT_BUILT[kind])
            continue
        try:
            problem = ready(places, session)
        except Exception as exc:  # noqa: BLE001 - a failed check is a missing one
            problem = f"the {kind} check failed ({exc})"
        if problem:
            out.append(problem)
    status = display.status(places)
    if not status.available:
        out.append(status.detail)
    return out


def _watches() -> list:
    found = []
    for name in WATCHES:
        check = getattr(_optional(name), "check", None)
        if check is not None:
            found.append(check)
    return found


# -- pace ----------------------------------------------------------------------------------

def _boot() -> str | float:
    """This boot's key: Linux's boot id, else the wall clock less the monotonic one."""
    try:
        with open("/proc/sys/kernel/random/boot_id", encoding="ascii") as fh:
            return fh.read().strip()
    except OSError:
        return time.time() - time.monotonic()


def _same_boot(one, other) -> bool:
    if isinstance(one, str) or isinstance(other, str):
        return one == other
    return abs(float(one) - float(other)) <= 120.0


def pace_path(places: Places, name: str) -> Path:
    return places.state_dir / PACE_DIR / f"{name}.json"


def pace_left(places: Places, name: str, gap_s: float) -> float:
    """The seconds still to wait before an agent's open of profile `name`; 0 for none.
    A record that is missing, unreadable or of another boot is written as an open now."""
    if gap_s <= 0:
        return 0.0
    boot, now = _boot(), time.monotonic()
    try:
        found = json.loads(files.windows_retry(
            lambda: pace_path(places, name).read_text(encoding="utf-8")))
        at = float(found["at"])
        if not _same_boot(found["boot"], boot) or at > now:
            raise ValueError("another boot")
    except (OSError, ValueError, KeyError, TypeError):
        mark_open(places, name)
        return float(gap_s)
    return max(0.0, at + gap_s - now)


def mark_open(places: Places, name: str) -> None:
    """Record an open of profile `name` now."""
    files.private_dir(pace_path(places, name).parent)
    files.atomic_write(pace_path(places, name),
                       json.dumps({"boot": _boot(), "at": time.monotonic()}))


# -- the command's side ----------------------------------------------------------------------

def launch_dir(places: Places, name: str, generation: str) -> Path:
    return places.state_dir / LAUNCH_DIR / name / generation


def clear_launches(places: Places, name: str) -> None:
    """Remove profile `name`'s launch folders, under its mutex once its open is
    recovered: no supervisor of it still reads one."""
    shutil.rmtree(places.state_dir / LAUNCH_DIR / name, ignore_errors=True)


def places_dict(places: Places) -> dict:
    return {"home": str(places.home), "config_file": str(places.config_file),
            "state_dir": str(places.state_dir), "data_dir": str(places.data_dir),
            "env": dict(places.env)}


def start_supervisor(places: Places, *, name: str, generation: str, argv: Sequence[str],
                     env: Mapping[str, str], owner: Owner, command: proc.ProcId,
                     approval: Approval | None = None, ready_s: float = READY_S,
                     url: str = "", asker=None) -> proc.ProcId:
    """Write the open's spec and start its supervisor; returns the supervisor. `url`
    is the address an agent's supervisor loads once its watch is on. `asker` is the
    `audit.Who` of the agent whose request the person's open was approved in, which the
    open's lines name. Raises `LaunchFailed`."""
    handshake_dir = launch_dir(places, name, generation)
    files.private_dir(handshake_dir)
    spec = {"places": places_dict(places), "profile": name, "generation": generation,
            "argv": list(argv), "env": dict(env), "owner": owner.to_dict(),
            "command": proc_dict(command), "ready_s": ready_s, "url": url,
            "approval": None if approval is None else approval.to_dict(),
            "asker": None if asker is None else {"by": asker.by, "session": asker.session,
                                                 "harness": asker.harness}}
    files.atomic_write(handshake_dir / SPEC_FILE, json.dumps(spec))
    try:
        pid = proc.spawn([sys.executable, "-P", "-m", "moxi_browsers.launch",
                          str(handshake_dir)], detached=True, output=_log_of(handshake_dir))
    except OSError as exc:
        raise LaunchFailed(f"the supervisor can't be started ({exc})") from None
    found = proc.identity(pid)
    if found is None:
        raise LaunchFailed(f"the supervisor, pid {pid}, ended at once{_log_tail(handshake_dir)}")
    return found


def await_ready(places: Places, name: str, generation: str, supervisor: proc.ProcId,
                ready_s: float = READY_S) -> Ready:
    """The supervisor's answer, waited for until its deadline and a cleanup bound past
    it. Raises `LaunchFailed`."""
    from .lock import CLEANUP_S

    handshake_dir = launch_dir(places, name, generation)
    deadline = time.monotonic() + ready_s + CLEANUP_S
    while True:
        answer = _read_answer(handshake_dir, deadline)
        if answer is not None:
            break
        if not proc.alive(supervisor):
            answer = _read_answer(handshake_dir, deadline)
            if answer is not None:
                break
            raise LaunchFailed(f"the supervisor ended before the browser was ready"
                               f"{_log_tail(handshake_dir)}")
        if time.monotonic() >= deadline:
            raise LaunchFailed(f"the browser wasn't ready within {ready_s:g} seconds")
        time.sleep(POLL_S)
    if "failed" in answer:
        raise LaunchFailed(str(answer["failed"]))
    try:
        ready = answer["ready"]
        browser = proc_from(ready["browser"], "browser")
        shown = ready["display"]
        return Ready(supervisor=supervisor, browser=browser,
                     display=None if shown is None else Display.from_dict(shown),
                     endpoint=str(ready["endpoint"]))
    except (KeyError, TypeError, RecordError) as exc:
        raise LaunchFailed(f"the supervisor's answer can't be read ({exc})") from None


def commit(places: Places, name: str, generation: str) -> None:
    """Tell the supervisor its open is published."""
    files.atomic_write(launch_dir(places, name, generation) / COMMIT_FILE, "commit\n")


def _log_of(handshake_dir: Path) -> Path:
    """The supervisor's log, beside its handshake folder rather than in it: on Windows a
    venv's launcher holds it open for the supervisor's whole life, and the folder must
    go at the commit. A log that can't go then goes with the profile's next open."""
    return handshake_dir.parent / f"{handshake_dir.name}.log"


def _read_answer(handshake_dir: Path, deadline: float | None = None) -> dict | None:
    """The supervisor's answer, or None while there is none. A read that Windows refuses
    while the supervisor puts the answer in place is tried again (`lock.read_text`), for
    no longer than `files.REPLACE_RETRY` and never past `deadline`, the open's own."""
    from .lock import read_text

    until = time.monotonic() + files.REPLACE_RETRY
    if deadline is not None:
        until = min(until, deadline)
    try:
        return json.loads(read_text(handshake_dir / ANSWER_FILE, until))
    except FileNotFoundError:
        return None
    except (OSError, ValueError):
        return {"failed": "the supervisor's answer can't be read"}


def _log_tail(handshake_dir: Path) -> str:
    try:
        lines = _log_of(handshake_dir).read_text(encoding="utf-8", errors="replace").split("\n")
    except OSError:
        return ""
    last = next((line.strip() for line in reversed(lines) if line.strip()), "")
    return f" ({last[:200]})" if last else ""


# -- the supervisor --------------------------------------------------------------------------

class _Ended(BaseException):
    """SIGTERM reached the supervisor."""


def _on_term(signum, frame) -> None:
    raise _Ended


class Supervisor:
    """One open's supervisor, run from its spec."""

    def __init__(self, spec: Mapping, handshake_dir: Path):
        self.handshake_dir = handshake_dir
        found = spec["places"]
        self.places = Places(home=Path(found["home"]), config_file=Path(found["config_file"]),
                             state_dir=Path(found["state_dir"]),
                             data_dir=Path(found["data_dir"]), env=dict(found["env"]))
        self.name = str(spec["profile"])
        self.generation = str(spec["generation"])
        self.argv = [str(word) for word in spec["argv"]]
        self.env = {str(k): str(v) for k, v in spec["env"].items()}
        self.owner = Owner.from_dict(spec["owner"])
        self.command = proc_from(spec["command"], "command")
        self.ready_s = float(spec["ready_s"])
        approval = spec.get("approval")
        self.approval = None if approval is None else Approval.from_dict(approval)
        asker = spec.get("asker")
        self.asker = ({str(k): str(v) for k, v in asker.items()}
                      if isinstance(asker, Mapping) else {})
        self.url = str(spec.get("url", ""))
        self.agent = self.owner.kind == "agent"
        self.store = Path(_store_of(self.argv))
        self.running = None
        self.child: display.Child | None = None
        self.watcher = None

    def run(self) -> int:
        deadline = time.monotonic() + self.ready_s
        try:
            self._start()
            endpoint = self._wait_ready(deadline)
            if self.agent:
                self._attach(endpoint, deadline)
        except LaunchFailed as exc:
            self._end()
            self._answer({"failed": str(exc)})
            return 1
        self._answer({"ready": {
            "browser": proc_dict(self.child.proc),
            "display": None if self.running is None else self.running.display.to_dict(),
            "endpoint": endpoint}})
        if not self._wait_commit(max(deadline, time.monotonic() + 5.0)):
            self._end()
            return 1
        if self.watcher is not None and self.url:
            self.watcher.go(self.url)
        shutil.rmtree(self.handshake_dir, ignore_errors=True)
        with contextlib.suppress(OSError):
            _log_of(self.handshake_dir).unlink()
        reason = self.watch()
        self._end()
        self.release(reason)
        return 0

    def _start(self) -> None:
        if self.agent:
            with contextlib.suppress(FileNotFoundError):
                (self.store / DEVTOOLS_FILE).unlink()
            try:
                self.running = display.start(self.places, self.generation)
            except display.Unavailable as exc:
                raise LaunchFailed(str(exc)) from None
            try:
                self.child = self.running.start_child(self.argv, env=self.env)
            except OSError as exc:
                raise LaunchFailed(f"the browser can't be started ({exc})") from None
            return
        options = {} if _WINDOWS else {"start_new_session": True}
        try:
            popen = proc.tie(self.argv, env=self.env, stdin=subprocess.DEVNULL,
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, **options)
        except OSError as exc:
            raise LaunchFailed(f"the browser can't be started ({exc})") from None
        self.child = display.Child(popen.pid, proc.identity(popen.pid), popen.lifeline,
                                   popen)

    def who(self):
        """Who the open's acts are by, for its audit lines and holds."""
        from . import audit

        if self.agent or self.approval is None:
            return audit.Who(by=self.owner.comms or audit.UNKNOWN, session=self.owner.session,
                             harness=self.owner.harness)
        if self.approval.kind == "request":
            return audit.Who(by=self.asker.get("by") or "agent",
                             session=self.asker.get("session", ""),
                             harness=self.asker.get("harness", ""), approval=self.approval)
        return audit.Who.person(self.approval)

    def _attach(self, endpoint: str, deadline: float) -> None:
        """Attach the watch of an agent's pages before the open is answered ready."""
        from . import watch

        try:
            self.watcher = watch.attach(
                self.places, name=self.name, generation=self.generation, who=self.who(),
                store=self.store, endpoint=endpoint,
                timeout_s=max(1.0, min(watch.ATTACH_S, deadline - time.monotonic())))
        except watch.WatchFailed as exc:
            raise LaunchFailed(f"the watch of its pages couldn't be attached ({exc})") \
                from None

    def _wait_ready(self, deadline: float) -> str:
        while True:
            code = self._exit_code()
            if code is not None:
                raise LaunchFailed(
                    f"the browser ended at once, exit code {code}: another browser may "
                    f"hold the store {self.store}, or the browser couldn't start")
            if self.running is not None:
                problem = self.running.healthy()
                if problem:
                    raise LaunchFailed(problem)
                port = _devtools_port(self.store)
                if port:
                    return f"http://127.0.0.1:{port}"
            elif _store_held(self.store, self.child):
                return ""
            if time.monotonic() >= deadline:
                raise LaunchFailed(f"the browser wasn't ready within {self.ready_s:g} "
                                   "seconds")
            time.sleep(POLL_S)

    def _exit_code(self) -> int | str | None:
        popen = self.child.popen
        if popen is not None:
            return popen.poll()
        return None if self.child.alive() else "unknown"

    def _wait_commit(self, deadline: float) -> bool:
        while True:
            if (self.handshake_dir / COMMIT_FILE).exists():
                return True
            if self.command is None or not proc.alive(self.command):
                return (self.handshake_dir / COMMIT_FILE).exists()
            if time.monotonic() >= deadline:
                return False
            time.sleep(POLL_S)

    def watch(self) -> str:
        """Wait until the open must end; returns why."""
        checks = _watches()
        record = None
        with contextlib.suppress(OSError, RecordError):
            from . import lock

            record = lock.read_open(self.places, self.name)
        while True:
            if self._exit_code() is not None:
                return "the browser ended"
            if self.running is not None:
                problem = self.running.healthy()
                if problem:
                    return problem
            if self.agent and not proc.alive(self.owner.session_proc):
                return "the session that opened it ended"
            for check in checks:
                try:
                    problem = check(self.places, record)
                except Exception as exc:  # noqa: BLE001 - a failed watch closes the open
                    problem = f"a watch failed ({exc})"
                if problem:
                    return problem
            time.sleep(WATCH_S)

    def release(self, reason: str) -> None:
        """Release this open's generation with a `close` line, under the mutex; a mutex
        that can't be taken leaves it for recovery."""
        from . import audit, lock

        who = self.who()
        with contextlib.suppress(lock.Busy, OSError, RecordError):
            with lock.profile_mutex(self.places, self.name):
                now = lock.read_open(self.places, self.name)
                if now is None or now.generation != self.generation:
                    return
                if now.display is not None:
                    display.clean(self.places, now.display)
                audit.append(self.places, audit.line(
                    "close", "done", who, profile=self.name,
                    detail={"generation": self.generation, "why": reason}))
                lock.release(self.places, self.name, self.generation)

    def _end(self) -> None:
        from .lock import CLEANUP_S

        if self.watcher is not None:
            with contextlib.suppress(Exception):
                self.watcher.close()
        if self.child is not None:
            with contextlib.suppress(OSError):
                self.child.end(grace_s=CLEANUP_S)
        if self.running is not None:
            with contextlib.suppress(OSError):
                self.running.close()

    def _answer(self, answer: dict) -> None:
        with contextlib.suppress(OSError):
            files.atomic_write(self.handshake_dir / ANSWER_FILE, json.dumps(answer))


def _store_of(argv: Sequence[str]) -> str:
    prefix = "--user-data-dir="
    return next(word[len(prefix):] for word in argv if word.startswith(prefix))


def _devtools_port(store: Path) -> int | None:
    try:
        first = (store / DEVTOOLS_FILE).read_text(encoding="utf-8").split("\n", 1)[0]
    except (OSError, UnicodeDecodeError):
        return None
    first = first.strip()
    return int(first) if first.isdigit() and 0 < int(first) < 65536 else None


def _store_held(store: Path, child: display.Child) -> bool:
    """Whether the store's own lock names the person's browser: on Windows the browser's
    `lockfile` is there, elsewhere `SingletonLock` names the browser or a process it
    started."""
    from .lock import SINGLETON_NAMES, WINDOWS_LOCKFILE

    if _WINDOWS:
        return (store / WINDOWS_LOCKFILE).exists()
    try:
        target = os.readlink(store / SINGLETON_NAMES[0])
    except OSError:
        return False
    pid_text = target.rpartition("-")[2]
    if not pid_text.isdigit():
        return False
    if child.proc is None:
        return False
    pids: set[int] = set()
    waiting = [child.proc]
    while waiting:
        one = waiting.pop()
        pids.add(one.pid)
        waiting.extend(proc.children(one) or [])
    return int(pid_text) in pids


# -- turns' session events -------------------------------------------------------------------

def _session_opens(places: Places, session_id: str) -> list[OpenRecord]:
    from . import lock

    root = places.state_dir / lock.LOCKS_DIR
    found = []
    for path in sorted(root.glob("*.json")) if root.is_dir() else []:
        try:
            record = lock.read_open(places, path.stem)
        except (OSError, RecordError):
            continue
        if (record is not None and record.owner.kind == "agent"
                and record.owner.session == session_id):
            found.append(record)
    return found


def close_browser(places: Places, record: OpenRecord, who, *, why: str = "") -> None:
    """End `record`'s browser, under its profile's mutex: end the recorded processes,
    clean its own display, then append a `close` line by `who` (an `audit.Who`), with
    `why` when given; None writes no line. The caller releases the record after. Raises
    `lock.Refused`, with nothing cleaned or written, when a process outlives the cleanup
    bound, and `lock.Busy` or `OSError` when the line can't be written."""
    from . import audit, lock

    ended = lock.end_recorded(record)
    if record.display is not None:
        display.clean(places, record.display)
    if who is None:
        return
    detail = {"generation": record.generation, "ended": ended}
    if why:
        detail["why"] = why
    audit.append(places, audit.line("close", "done", who, profile=record.profile,
                                    detail=detail))


def end_open(places: Places, record: OpenRecord, why: str) -> bool:
    """End `record`'s open and release it, under its mutex, while the record still holds
    its generation; whether it did. A mutex that can't be taken, or a process that
    outlives the cleanup bound, leaves it for the next open's recovery."""
    from . import audit, lock

    who = audit.Who(by=record.owner.comms or audit.UNKNOWN, session=record.owner.session,
                    harness=record.owner.harness)
    try:
        with lock.profile_mutex(places, record.profile):
            now = lock.read_open(places, record.profile)
            if now is None or now.generation != record.generation:
                return False
            close_browser(places, now, who, why=why)
            lock.release(places, record.profile, now.generation)
            return True
    except (lock.Busy, lock.Refused, OSError, RecordError):
        return False


def _event_places() -> Places | None:
    from .places import PlacesError, of_account

    try:
        return of_account()
    except PlacesError:
        return None


def on_gone(event) -> None:
    """turns' `gone`: end every open of the ending session."""
    places = _event_places()
    if places is None or not event.session_id:
        return
    for record in _session_opens(places, event.session_id):
        end_open(places, record, "the session ended")


def on_stop(event) -> None:
    """turns' `stop`: release an open of this session whose browser has ended, and
    remove display folders no open keeps whose display has ended. A healthy browser
    stays open; the Stop is never held."""
    from . import lock

    places = _event_places()
    if places is None or not event.session_id:
        return
    for record in _session_opens(places, event.session_id):
        if record.phase == "live" and (record.browser is None
                                       or not proc.alive(record.browser)):
            end_open(places, record, "its browser had ended")
        elif record.phase == "live":
            _stop_accounts(places, record)
    root = places.state_dir / lock.LOCKS_DIR
    keep = []
    for path in sorted(root.glob("*.json")) if root.is_dir() else []:
        with contextlib.suppress(OSError, RecordError):
            record = lock.read_open(places, path.stem)
            if record is not None:
                keep.append(record.generation)
    with contextlib.suppress(OSError):
        display.remove_abandoned(places, keep)


#: How long `stop` waits for a profile's mutex before it leaves the account check for
#: the next stop or open.
STOP_MUTEX_S = 0.5


def _stop_accounts(places: Places, record: OpenRecord) -> None:
    """`stop`'s account check of a healthy open: an account its pins don't name holds the
    profile and closes the browser. A mutex another holds, or pins or a config that
    can't be read, leave it for the next stop or open; it never waits longer."""
    from . import audit, holds, lock, settings, stores

    who = audit.Who(by=record.owner.comms or audit.UNKNOWN, session=record.owner.session,
                    harness=record.owner.harness)
    try:
        profile = settings.read_at(places).profile(record.profile)
        if profile is None:
            return
        with lock.profile_mutex(places, record.profile, timeout_s=STOP_MUTEX_S):
            change = stores.account_change(places, record.profile, profile.store_dir)
            if change:
                with contextlib.suppress(holds.NotLogged):
                    holds.hold(places, record.profile, change, who)
    except Exception:  # noqa: BLE001 - the Stop is never held; the next open checks again
        return
    if change:
        end_open(places, record, f"profile {record.profile} is held: {change}")


def main(argv: Sequence[str] | None = None) -> int:
    """The supervisor: `python -m moxi_browsers.launch FOLDER`."""
    words = list(sys.argv[1:] if argv is None else argv)
    if len(words) != 1:
        print("usage: python -m moxi_browsers.launch FOLDER", file=sys.stderr)
        return 2
    handshake_dir = Path(words[0])
    try:
        spec = json.loads((handshake_dir / SPEC_FILE).read_text(encoding="utf-8"))
        supervisor = Supervisor(spec, handshake_dir)
    except (OSError, ValueError, KeyError, TypeError, StopIteration) as exc:
        with contextlib.suppress(OSError):
            files.atomic_write(handshake_dir / ANSWER_FILE, json.dumps(
                {"failed": f"the open's spec can't be read ({exc})"}))
        return 1
    if not _WINDOWS:
        signal.signal(signal.SIGTERM, _on_term)
    try:
        return supervisor.run()
    except _Ended:
        supervisor._end()  # noqa: SLF001 - its own ending
        return 0


__all__ = [
    "BLANK",
    "LAUNCH_DIR",
    "LaunchFailed",
    "NOT_BUILT",
    "PACE_WAIT_MAX_S",
    "PROXY_ENV",
    "READINESS",
    "READY_S",
    "Ready",
    "Supervisor",
    "WATCHES",
    "agent_missing",
    "await_ready",
    "browser_argv",
    "browser_env",
    "clear_launches",
    "close_browser",
    "commit",
    "end_open",
    "install_missing",
    "launch_dir",
    "main",
    "mark_open",
    "on_gone",
    "on_stop",
    "pace_left",
    "start_supervisor",
    "url_problem",
]


if __name__ == "__main__":
    sys.exit(main())
