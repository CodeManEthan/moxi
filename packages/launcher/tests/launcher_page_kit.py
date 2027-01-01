"""What the launcher's browser tests share: a fake harness on the test shell's `PATH`, the
launch log the shell's page server reads, seeded as a launch would leave it, the shell's
push channel, a theme colour read, slots for a shell (the fake, scripted, or slots' own
server on the shell's socket), and the launcher's piece on Home.

A test shell keeps its files under a home of its own and hands its page servers only
`PATH` and the locale, so its launcher page server reads the launch log under that home
(`store.connect(env=shell.env)`), never the test's or the user's, and a launch it makes
finds its harness only on the `PATH` the shell was started with.
"""

from __future__ import annotations

import itertools
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import time
import uuid
import weakref
from collections.abc import Callable, Iterator, Sequence
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import pytest
from moxi import modules, proc
from moxi_dev.testing import console_script

from moxi_launcher import store

#: The shell's push channel carrying the launcher's three topics.
PUSH = "/m/ui/api/push?topics=launcher.launches,launcher.sessions,launcher.running"
#: The launch log read: the route alone, not a status path's read of it.
LAUNCHES = "/m/launcher/api/launches"
#: The harnesses the fake stands in for.
HARNESSES = ("claude", "codex")

FAKE = """
import json, os, sys, time
if sys.argv[1:2] == ["plugin"]:
    if sys.argv[2:] == ["list", "--json"]:
        print("[]", flush=True)
    sys.exit(0)
record = {{"argv": sys.argv, "cwd": os.getcwd()}}
pid = os.getpid()
with open(os.path.join({seen!r}, "%d.json" % pid), "w") as fh:
    json.dump(record, fh)
with open(os.path.join({seen!r}, "%d.done" % pid), "x"):
    pass
print("the fake harness ran", flush=True)
time.sleep({stay_s})
sys.exit(0)
"""
#: How long a fake that stays keeps running, at most, before it exits on its own.
STAY_S = 600


class Harness:
    """A fake `claude` and `codex` under `root/bin`. Each run records its argv and
    directory as `<pid>.json` under `root/seen` (a path written into the script, since a
    test shell hands its page servers no variable of the test's), closes the file, creates
    an empty `<pid>.done` mark beside it (never renaming the record), prints one line and
    exits 0: at once, or with `stay` after `STAY_S` or when killed, as a session in a real
    slot must keep running past the launcher's startup watch. `runs` lists `*.done` and
    reads only the record beside each mark.

    A `plugin` command is no session: it exits 0 at once, `stay` or not, and records
    nothing, so `runs` holds sessions alone. `plugin list --json`, which turns' setup reads
    before a session starts, prints an empty list. turns runs it in a session of its own,
    so one that stayed would outlive the test's shell."""

    def __init__(self, root: Path, *, stay: bool = False):
        self.bin = root / "bin"
        self.seen = root / "seen"
        self.bin.mkdir(parents=True, exist_ok=True)
        self.seen.mkdir(parents=True, exist_ok=True)
        for name in HARNESSES:
            console_script(self.bin, name, FAKE.format(seen=str(self.seen),
                                                       stay_s=STAY_S if stay else 0))

    def runs(self) -> list[dict]:
        """What each run recorded, in no set order."""
        return [json.loads(path.with_suffix(".json").read_text())
                for path in self.seen.glob("*.done")]


@contextmanager
def first_on_path(bin_dir: Path) -> Iterator[None]:
    """`directory` first on this process's `PATH` for the block, undone after it. A test
    shell started in it copies that `PATH` and hands it to its page servers and their
    jobs. Used from a module-scoped fixture, so nothing of it outlives the module on its
    worker."""
    with pytest.MonkeyPatch.context() as patch:
        patch.setenv("PATH", str(bin_dir), prepend=os.pathsep)
        yield


@contextmanager
def for_the_test(shell: Any) -> Iterator[Any]:
    """`shell`, stopped with its page servers when the block ends. `ui_shells` stops the
    shells it started only when the module ends, so a function-scoped fixture yields its
    shell from this block: a shell made for each test would otherwise stay up through the
    module's later tests, on every worker the module's tests reach."""
    try:
        yield shell
    finally:
        shell.stop()


# --- the launch log under the shell's home ------------------------------------------------


@contextmanager
def launch_log(shell: Any) -> Iterator[Any]:
    """The launch log the shell's launcher page server reads."""
    conn = store.connect(env=shell.env)
    try:
        yield conn
    finally:
        conn.close()


def seed(shell: Any, request_id: str, *, target: str = "slot", live: bool = False,
         session_id: str | None = None, cwd: str = "/work/page", by: str = "ann",
         config_dir: str | os.PathLike | None = None, claimed: bool = False,
         values: dict | None = None, posture: str = "operator", slot: str = "3",
         project_key: str | None = None, identity: str | None = None,
         resume_of: str | None = None, preset_kind: str | None = None,
         preset_name: str | None = None, harness: str = "claude") -> str:
    """A launch's row of `harness` (Claude's unless named) made by `by`, under `posture`,
    started; its process this
    test's own when `live`, else one that has ended. A slot launch runs in `slot`. With
    `config_dir` the row records it as the session's `CLAUDE_CONFIG_DIR`, where
    `transcript` writes. With `claimed` its claim names this test's own process as the
    turns endpoint, so `target.find` passes for a turns whose session gives this process's
    id as `endpoint_pid`. `values` are added to the row's values (`keep_warm`, ...). The
    row records `project_key` and `identity` when given, `resume_of`, the launch it
    resumes, which may hold the same `session_id`, and the preset it was made from
    (`preset_kind`, `preset_name`). The next launch seeded gets a later millisecond, the
    finest time a page reads: two in one would be drawn by their ids. Returns its session
    id."""
    sid = session_id or str(uuid.uuid4())
    base_env = None if config_dir is None else {"CLAUDE_CONFIG_DIR": str(config_dir)}
    me = proc.identity(os.getpid())
    slot = slot if target == "slot" else None
    # The values a resume replays: where the session ran, and how.
    values = {"harness": harness, "target": target, "cwd": cwd, "model": "opus",
              "posture": posture, **({"slot": slot} if slot else {}), **(values or {})}
    with launch_log(shell) as conn:
        store.insert(conn, request_id=request_id, by=by, harness=harness,
                     target=target, cwd=cwd, values=values, argv=["claude"], env={},
                     posture=posture, session_id=sid, slot=slot, base_env=base_env,
                     project_key=project_key, identity=identity, resume_of=resume_of,
                     preset_kind=preset_kind, preset_name=preset_name)
        # A start time no running process has, so an ended launch's process reads ended.
        store.set_state(conn, request_id, "started", pid=me.pid,
                        pid_started=me.started if live else 1.0)
        if claimed:
            conn.execute("UPDATE launches SET endpoint = ? WHERE request_id = ?",
                         (f"{me.pid}@{me.started:.6f}", request_id))
    time.sleep(0.002)
    return sid


def revive(shell: Any, request_id: str) -> None:
    """Marks the launch `request_id` started by this test's own process again, so it reads
    running: a row read as ended, whose process turns out alive."""
    me = proc.identity(os.getpid())
    with launch_log(shell) as conn:
        store.set_state(conn, request_id, "started", pid=me.pid, pid_started=me.started)


def transcript(config_dir: str | os.PathLike, session_id: str, *,
               asked: str = "Fix the login form.", answered: str = "The login form is fixed.",
               ago_s: float = 60.0, hour: bool = False, cwd: str = "/work/page") -> Any:
    """A Claude transcript of `session_id` under `config_dir`'s projects root, written
    with sessions' `ClaudeTranscript`, so cache and sessions read the launch `seed` made
    with that `config_dir`: one prompt, then a reply whose request was made `ago_s`
    seconds ago, writing the hour cache tier when `hour`, else writing none. Returns the
    transcript, to add lines to and `flush`."""
    testing = modules.load("sessions", interface=2).api.testing
    root = Path(config_dir) / "projects"
    written = testing.ClaudeTranscript(root, session_id=session_id, cwd=cwd,
                                       project=re.sub(r"[^A-Za-z0-9]", "-", cwd),
                                       start=time.time() - ago_s - 1.0)
    written.user(asked)
    written.assistant(answered, usage=testing.usage(cache_write=100 if hour else 0,
                                                    cache_write_1h=100 if hour else 0))
    written.write()
    return written


def learned(shell: Any, request_id: str, source: str = "clear") -> str:
    """A new session id `request_id`'s launch learns, as a clear or a compact gives one;
    returns it."""
    sid = str(uuid.uuid4())
    with launch_log(shell) as conn:
        assert store.learn_session(conn, request_id, sid, source)
    return sid


def failed_run(shell: Any, request_id: str, *, word: str = "relaunch-failed",
               detail: str = "the new session did not start") -> str:
    """A relaunch run on `request_id`'s launch that ended failed; returns its id."""
    me = proc.identity(os.getpid())
    with launch_log(shell) as conn:
        row = store.get(conn, request_id)
        run = store.insert_run(conn, kind="relaunch", mode="director", request_id=request_id,
                               session_id=row.session_id, by="launcher", state="acting",
                               job=f"proc:{me.pid}@{me.started:.6f}")
        store.end_run(conn, run.run_id, "relaunch-failed", word=word, detail=detail)
    return run.run_id


# --- the shell's push channel -------------------------------------------------------------

#: One signed-in session per shell for the reads a test makes without a browser: the
#: shell keeps at most 20 sign-ins, dropping the oldest, so a new one per read would soon
#: drop the browser's own.
_SESSIONS: weakref.WeakKeyDictionary[Any, Any] = weakref.WeakKeyDictionary()


def session(shell: Any) -> Any:
    """The shell's one signed-in session for reads without a browser."""
    found = _SESSIONS.get(shell)
    if found is None or found.get("/m/ui/api/modules")[0] != 200:
        found = _SESSIONS[shell] = shell.session()
    return found


def published(shell: Any, topic: str, check: Callable[[dict], bool]) -> dict:
    """Wait until the launcher's `topic`, as the shell's push channel hands it on, has a
    value that passes `check`, and return it. The shell keeps a topic's last value for the
    next subscriber, so after this a browser that subscribes gets no older value first."""
    with session(shell).stream(PUSH) as events:
        assert events.status == 200, f"the push channel answered {events.status}"
        name = f"launcher.{topic}"
        return events.until(lambda got, data: got == name and check(data))[1]


SPLIT_CLAIM = "claude/split-session"


def split_running(context: Any, row_script: str) -> None:
    """Give each Home reader its own running snapshot for a single resumed session."""
    context.add_init_script(script="""(() => {
      const rowScript = ROW_SCRIPT;
      const claim = CLAIM;
      const read = window.fetch;
      window.runningSnapshots = { row: "planner", facts: "planner" };
      window.fetch = (target, init) => {
        const url = new URL(target, location.href);
        if (url.pathname === "/m/ui/api/push" && rowScript === "tools") {
          const topics = url.searchParams.get("topics").split(",");
          // The snapshots come from separate route reads in this test.
          const others = topics.filter((topic) => topic !== "launcher.running");
          if (others.length !== topics.length) {
            if (others.length === 0) return Promise.resolve(new Response("", {
              headers: {"Content-Type": "text/event-stream"},
            }));
            url.search = `?topics=${others.join(",")}`;
            return read(url, init);
          }
        }
        if (url.pathname !== "/m/launcher/api/running") return read(target, init);
        const stack = new Error().stack;
        const from = stack.includes("/m/launcher/launch-names.js:") ? "facts"
          : stack.includes(`/m/launcher/${rowScript}.js:`) ? "row" : null;
        if (from === null) return read(target, init);
        const name = window.runningSnapshots[from];
        return Promise.resolve(Response.json({state: "up", sessions: [{
          name, has_recorded_name: true, request_id: name,
          harness: "claude", harness_name: "Claude Code", session_id: claim.split("/")[1],
          started_at: "2026-03-01T10:00:00Z", where: {folder: "kestrel"},
        }]}));
      };
    })()""".replace("ROW_SCRIPT", json.dumps(row_script)).replace("CLAIM", json.dumps(SPLIT_CLAIM)))


def expect_handed_name(component: Any, name: str) -> None:
    """Wait for Home to hand this name to the component and for its render to finish."""
    component.page.wait_for_function("([el, claim, name]) => el.facts?.[claim]?.name === name",
                                     arg=[component.element_handle(), SPLIT_CLAIM, name], timeout=5_000)
    component.evaluate("el => el.updateComplete")


def holding_launch(request_id: str) -> Callable[[dict], bool]:
    """A `launches` check: the newest page holds `request_id`'s row."""
    return lambda data: any(row["request_id"] == request_id for row in data["launches"])


def holding_session(session_id: str, **want: Any) -> Callable[[dict], bool]:
    """A `sessions` check: `session_id` is live, with each of `want`'s keys as given."""
    return lambda data: any(
        row["session_id"] == session_id and all(row.get(k) == v for k, v in want.items())
        for row in data["sessions"])


# --- colours ------------------------------------------------------------------------------


#: The colour a node shows, and the colour a theme token gives, read from a probe placed
#: beside the node so it inherits what the node does.
_COLOUR = """(node, token) => {
  const probe = document.createElement("span");
  probe.style.color = `var(--moxi-${token})`;
  node.after(probe);
  const want = getComputedStyle(probe).color;
  probe.remove();
  return {seen: getComputedStyle(node).color, want};
}"""


def assert_colour(locator: Any, token: str, timeout: float | None = None) -> None:
    """`locator`'s text shows in the theme token `token`'s colour within `timeout`
    seconds (the ui kit's `WAIT_S` when none is given), read again until it does, as a
    web-first assertion would."""
    from moxi_dev.testing import wait_for

    if timeout is None:
        timeout = pytest.importorskip("moxi_ui.testing", reason="ui is not installed").WAIT_S

    seen: list[dict] = []

    def matches() -> bool:
        seen.append(locator.evaluate(_COLOUR, token))
        return seen[-1]["seen"] == seen[-1]["want"]

    wait_for(matches, timeout, interval=0.05, what=lambda: f"the {token} colour; last seen {seen[-1:]}")


# --- slots for a shell --------------------------------------------------------------------

#: The launcher's tests folder: on a shell's `site`, its page servers can import the fakes.
TESTS = Path(__file__).resolve().parent


class FakeSlots:
    """The fake slots for one test shell: a directory holding the script the fake reads at
    each call and the calls it got. Start the shell with `options()`, so its launcher page
    server and the jobs it starts use the fake and never slots' own API."""

    def __init__(self, root: Path):
        self.dir = Path(root)
        self.dir.mkdir(parents=True, exist_ok=True)

    def options(self) -> dict[str, Any]:
        """The shell options that put the fake in slots' place."""
        return {"site": [str(TESTS)],
                "env": {"MOXI_LAUNCHER_SLOTS": "launcher_fake_slots",
                        "LAUNCHER_FAKE_SLOTS": str(self.dir)}}

    def script(self, **keys: Any) -> None:
        """Write the fake's script anew (see `launcher_fake_slots`), written whole and then
        moved into place, since the page server may read it at any moment."""
        tmp = self.dir / "script.json.tmp"
        tmp.write_text(json.dumps(keys))
        os.replace(tmp, self.dir / "script.json")

    def starts(self) -> list[dict]:
        """Every `start` the fake got so far, oldest first."""
        import launcher_fake_slots

        return launcher_fake_slots.calls(self.dir, "start")


def free(*numbers: int) -> dict[str, dict]:
    """A script's `slots` with each of `numbers` free to launch in."""
    return {str(number): {"state": "free", "launchable": True} for number in numbers}


#: The oldest tmux slots runs on.
TMUX_FLOOR = (3, 2)
#: What the shell's environment runs to set slots up and say where its socket is.
_SLOTS_SETUP = """
import sys
from moxi import config, paths
config.set_value("slots", "tmux", sys.argv[1], by="launcher browser test")
config.set_value("slots", "tmux_conf", sys.argv[2], by="launcher browser test")
print(paths.socket_path("slots", "tmux"))
"""


@contextmanager
def own_slots(shell: Any) -> Iterator[str]:
    """slots' server on `shell`'s own socket, started as the supervisor would start it
    (tmux's absolute path recorded, `tmux_conf` the null device), and stopped after with
    its tmux server. The shell's `MOXI_HOME` is under its own home and slots' socket
    follows it, so the default tmux server, and any other, is never reached. Yields the
    socket; skips the test where tmux on `PATH` is older than slots runs on."""
    from moxi import paths
    from moxi_dev.testing import wait_for

    found = shutil.which("tmux")
    said = subprocess.run([found, "-V"], capture_output=True, text=True, timeout=5).stdout
    version = re.search(r"(\d+)\.(\d+)", said)
    if version is None or tuple(map(int, version.groups())) < TMUX_FLOOR:
        pytest.skip(f"tmux on PATH is {said.strip()!r}, below 3.2")
    env = dict(shell.env)
    tmux = os.path.abspath(found)
    socket = subprocess.run([sys.executable, "-c", _SLOTS_SETUP, tmux, os.devnull], env=env,
                            capture_output=True, text=True, check=True,
                            timeout=30).stdout.strip()
    assert socket.startswith(env["MOXI_HOME"]) or "/moxi-" in socket, socket
    log_path = shell.home / "slots-server.log"
    with open(log_path, "wb") as fh:
        server = subprocess.Popen([str(paths.script("moxi-slots-server"))], env=env,
                                  stdin=subprocess.DEVNULL, stdout=fh,
                                  stderr=subprocess.STDOUT, start_new_session=True)
    try:
        wait_for(lambda: subprocess.run([tmux, "-S", socket, "display-message", "-p",
                                         "#{pid}"], capture_output=True, env=env,
                                        timeout=5).returncode == 0,
                 20, interval=0.2,
                 what=lambda: f"slots' own server; its log: "
                              f"{log_path.read_text(errors='replace')}")
        yield socket
    finally:
        subprocess.run([tmux, "-S", socket, "kill-server"], capture_output=True, env=env,
                       timeout=10)
        if server.poll() is None:
            try:
                os.killpg(server.pid, signal.SIGTERM)
            except OSError:
                pass
            try:
                server.wait(timeout=10)
            except subprocess.TimeoutExpired:
                os.killpg(server.pid, signal.SIGKILL)
                server.wait(timeout=10)


# --- the piece on Home --------------------------------------------------------------------

PLACES = "/m/launcher/api/places"


def actor(shell: Any) -> str:
    """Who the shell's launcher page server launches as. A launch row counts as a place
    only when its `actor` is this."""
    status, answer = session(shell).get(PLACES)
    assert status == 200 and answer["actor"], (status, answer)
    return answer["actor"]


def place(shell: Any, request_id: str, *, cwd: str, at: str,
          project_key: str | None = None) -> None:
    """A launch's row as the shell's own user would have left it in `cwd` at `at` (UTC,
    `YYYY-MM-DDTHH:MM:SS.ffffffZ`), in the project `project_key` when one is given: a place
    the line above Home's box offers."""
    who = actor(shell)
    with launch_log(shell) as conn:
        store.insert(conn, request_id=request_id, by=who, harness="codex",
                     target="terminal", cwd=cwd, project_key=project_key, values={},
                     argv=["codex"], env={}, posture="operator", at=at)


#: Before this, a launch is one a test made from a page; a place seeded to stay the newest
#: is dated after it.
AHEAD = "2090-01-01T00:00:00.000000Z"

_fresh = itertools.count(1)


def fresh_place(shell: Any) -> Path:
    """A folder under the shell's home that no launch has run in, seeded as the newest
    place, so Home opens there and fills nothing from a launch an earlier test made."""
    number = next(_fresh)
    place_dir = Path(shell.env["HOME"]) / "work" / f"fresh-{number}"
    place_dir.mkdir(parents=True, exist_ok=True)
    at = f"2099-01-01T{number // 3600:02d}:{number // 60 % 60:02d}:{number % 60:02d}.000000Z"
    place(shell, f"fresh-place-{number}", cwd=str(place_dir), at=at)
    return place_dir


def newest_launch(shell: Any) -> Any:
    """The newest row of the shell's launch log, places seeded ahead of the clock aside."""
    with launch_log(shell) as conn:
        return store.log(conn, limit=1, before=AHEAD)[0]


def launched(shell: Any, request_id: str) -> Any:
    """The row of the launch `request_id` in the shell's launch log."""
    with launch_log(shell) as conn:
        row = store.get(conn, request_id)
    assert row is not None, request_id
    return row


# --- times as a time arrangement shows them -------------------------------------------------


def _local(at: Any, times: Any) -> datetime:
    """`at` (a UTC stamp as the store writes it, epoch seconds or an aware datetime) in the
    zone of `times`, a `ui_times` arrangement."""
    if isinstance(at, str):
        at = datetime.fromisoformat(at.replace("Z", "+00:00"))
    elif isinstance(at, (int, float)):
        at = datetime.fromtimestamp(at, timezone.utc)
    return at.astimezone(ZoneInfo(times.zone))


def clock_text(at: Any, times: Any) -> str:
    """`at`'s time of day as ui's `clock` writes it under the arrangement `times`:
    `7:12 PM` under `12-hour`, `19:12` under `24-hour`, in its zone."""
    local = _local(at, times)
    if times.clock == "12-hour":
        return f"{local.hour % 12 or 12}:{local.minute:02d} {'AM' if local.hour < 12 else 'PM'}"
    return f"{local.hour:02d}:{local.minute:02d}"


def wait_for_day(zone: str | None = None) -> None:
    """Wait out a near midnight in the shell's zone, within the running test's bound."""
    days = pytest.importorskip("moxi_ui.testing.days", reason="ui is not installed")
    days.wait_out_midnight(zone=ZoneInfo(zone) if zone is not None else None)


def _month_day(local: datetime) -> str:
    months = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")
    return f"{months[local.month - 1]} {local.day}"


def near_text(at: Any, times: Any, page: Any, *, say_today: bool = False) -> str:
    """The exact words for `at` as ui's `near` writes them on the page's current day."""
    local = _local(at, times)
    now = _local(page.evaluate("Date.now() / 1000"), times)
    clock = clock_text(local, times)
    ahead = (local.date() - now.date()).days
    if ahead == 0:
        return f"today {clock}" if say_today else clock
    if 1 <= ahead <= 6:
        weekdays = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")
        return f"{weekdays[local.weekday()]} {_month_day(local)} {clock}"
    day = _month_day(local) if local.year == now.year else local.date().isoformat()
    return f"{day} {clock}"


def place_time_text(at: Any, times: Any, page: Any) -> str:
    """A launch's clock time on the page's current day, or its date on another day."""
    local = _local(at, times)
    now = _local(page.evaluate("Date.now() / 1000"), times)
    if local.date() == now.date():
        return clock_text(local, times)
    return _month_day(local) if local.year == now.year else local.date().isoformat()


def moment_text(at: Any, times: Any) -> str:
    """`at` in full as ui's `moment` writes it under `times`: `2026-11-08 7:12 PM`."""
    return f"{_local(at, times).date().isoformat()} {clock_text(at, times)}"


def moment_seconds_text(at: Any, times: Any) -> str:
    """`at` in full with seconds as ui's `moment` writes it: `2026-11-08 7:12:30 PM`."""
    local = _local(at, times)
    if times.clock == "12-hour":
        clock = f"{local.hour % 12 or 12}:{local.minute:02d}:{local.second:02d} " \
                f"{'AM' if local.hour < 12 else 'PM'}"
    else:
        clock = f"{local.hour:02d}:{local.minute:02d}:{local.second:02d}"
    return f"{local.date().isoformat()} {clock}"


def started_line(shell: Any, times: Any, lead: str) -> str:
    """The line under the box for the shell's newest launch under `times`: `lead`, then
    its time, as `Started in slot 2 · 7:12 PM`."""
    return f"{lead} · {clock_text(newest_launch(shell).created_at, times)}"


def name_stamps(times: Any) -> str:
    """A pattern for the `<date>-<time>` a launch name made about now carries in the zone
    of `times`, `20261108-1912`: the minute before this one, this one or the next, for a
    name made or read as the minute turns."""
    now = datetime.now(timezone.utc)
    return "(?:" + "|".join(f"{_local(now + timedelta(minutes=step), times):%Y%m%d-%H%M}"
                            for step in (-1, 0, 1)) + ")"


def day_stamps(times: Any) -> str:
    """A pattern for the `<date>` a launch name made about now carries in the zone of
    `times`, `20261108`, either side of a minute that turns the day."""
    now = datetime.now(timezone.utc)
    return "(?:" + "|".join(f"{_local(now + timedelta(minutes=step), times):%Y%m%d}"
                            for step in (-1, 0, 1)) + ")"


class PerArrangement:
    """What a module-scoped fixture makes once for each time arrangement: `each(times)` is
    `make(times.clock)`, made the first time a test in that arrangement asks and the same
    thing after. A module's tests then share a shell in each arrangement, as they shared
    one before they ran in two, and the arrangements never see each other's launches."""

    def __init__(self, make: Callable[[str], Any]):
        self._make = make
        self._made: dict[str, Any] = {}

    def __call__(self, times: Any) -> Any:
        return self.of(times.clock)

    def of(self, clock: str) -> Any:
        """The thing made for the arrangement whose root's clock is `clock`."""
        if clock not in self._made:
            self._made[clock] = self._make(clock)
        return self._made[clock]


def context_for(request: Any, shell: Any, ui_contexts: Callable[..., Any]) -> Any:
    """A browser context on `shell` for the test of `request`: in its time arrangement when
    it takes `ui_times`, as a test that draws a time does, so it runs in each; else one
    context as `ui_contexts` opens it, for a test that draws none and runs once."""
    if "ui_times" in request.fixturenames:
        return request.getfixturevalue("ui_times").context(shell)
    return ui_contexts(shell)


def home_prompt(page: Any) -> Any:
    """The launcher's piece in Home's main spot, on the shell's document in `page`."""
    return page.locator("#moxi-panel > moxi-ui-page moxi-ui-home .spot moxi-launcher-prompt")


#: The shell's read of the install choices left to review, made at each boot.
REVIEW = "/m/ui/api/settings/review"


def without_cloud(where: Any) -> None:
    """Answers the reads of `/api/targets` in `where`, a page or a browser context, with
    `cloud_offered` and `cloud_notes_offered` false, so the button's menu lists the same
    places whether cloud is installed and loads on this machine or not. The launcher's
    `ui_contexts` does this to every context it opens; a test that wants the Cloud row
    answers the read on its page, and a page's route is taken before its context's. The
    read goes on through ui's `fetch_read`, so a kept connection the shell closes as idle
    just as the read goes out on it does not fail the test."""
    fetch_read = pytest.importorskip("moxi_ui.testing.browser", reason="ui is not installed").fetch_read

    def targets(route: Any) -> None:
        answer = fetch_read(route)
        route.fulfill(response=answer, json={**answer.json(), "cloud_offered": False,
                                             "cloud_notes_offered": False})
    where.route("**/m/launcher/api/targets", targets)


def unroute_context(context: Any) -> None:
    """Drops every route on `context` and its open pages, ignoring errors from fetches
    still in flight when the context closes so none raise into teardown or the next test."""
    from playwright.sync_api import Error as PlaywrightError

    for page in list(context.pages):
        if not page.is_closed():
            try:
                page.unroute_all(behavior="ignoreErrors")
            except PlaywrightError:
                pass
    if not context.is_closed():
        try:
            context.unroute_all(behavior="ignoreErrors")
        except PlaywrightError:
            pass


@contextmanager
def without_cloud_contexts(open_context: Callable[..., Any]) -> Iterator[Callable[..., Any]]:
    """Wraps `open_context` so every context it opens answers `/api/targets` with
    `cloud_offered` false (`without_cloud`), and unroutes each context and its open pages
    before `open_context`'s teardown closes the context."""
    opened: list[Any] = []

    def open_wrapped(*args: Any, **kwargs: Any) -> Any:
        context = open_context(*args, **kwargs)
        without_cloud(context)
        opened.append(context)
        return context

    try:
        yield open_wrapped
    finally:
        for context in opened:
            unroute_context(context)


def close_home_left(page: Any) -> None:
    """Save the left side closed before Home opens."""
    page.add_init_script("""localStorage.setItem('moxi-ui-panels',
        JSON.stringify({left: {open: false, width: 280}}))""")


def open_home(page: Any) -> Any:
    """Home opened anew in `page`; returns the launcher's piece once its button can be
    pressed, so the places, the launch form and where a launch may run are all read, and
    once the shell's install-choices line is in its place, so nothing moves under a test
    after it starts: the line comes after the review's answer, which can come late."""
    with page.expect_response(lambda answer: answer.url.endswith(REVIEW)) as reviewed:
        page.goto("/m/ui/")
    count = reviewed.value.json().get("count") or 0
    page.locator("#moxi-review").wait_for(state="visible" if count else "hidden")
    piece = home_prompt(page)
    piece.locator(".go:not([disabled])").wait_for()
    return piece


def pick_in_box(piece: Any, seat: str | None = None, *, preset: str | None = None,
                name: str | None = None) -> None:
    """Picks an agent in the menu of the box's place button and waits for the menu to close:
    the seat preset `seat`, under its own name unless `name` gives another, or the project
    preset `preset` under the agent name `name`. The menu has one row per name, and one per
    preset under a name that several presets start, so either row is pressed. The name is
    typed in the menu's find field first: unsearched, the menu shows only its first few
    agents."""
    from playwright.sync_api import expect

    assert (seat is None) != (preset is None), "a seat or a project preset"
    who = name or seat
    assert who, "a project preset is picked under a name"
    kind, of = ("seat", seat) if seat is not None else ("project", preset)
    piece.locator(".where .face").click()
    menu = piece.locator('[data-menu="where"]')
    expect(menu).to_be_visible()
    menu.locator(".find").fill(who)
    menu.locator(f'.prow[data-place="agent:{who}"], .prow[data-place="agent:{who}:{kind}:{of}"]').click()
    expect(menu).to_have_count(0)


#: Whether the page, or the shell's panel, scrolls sideways.
SIDEWAYS = """() => [document.documentElement, document.querySelector('#moxi-panel')]
  .filter(Boolean).some((box) => box.scrollWidth > box.clientWidth + 1)"""
#: A control that is shown and can be pressed.
PRESSABLE = ("button:visible:not([disabled]), input:visible:not([disabled]), "
             "select:visible:not([disabled]), textarea:visible:not([disabled])")


def fits_narrow(page: Any, scope: Any, width: int = 390, *, covered: bool = False) -> None:
    """At `width`, the page doesn't scroll sideways, the clipped-text check passes, and every
    control in `scope` that is shown and on can be brought into view and pressed. `covered`:
    a sheet fills the page, so the check leaves the shell's band as it is, its button under
    the sheet, and reads a page tall enough to show the whole sheet: its frame hides what
    its body holds past the fold, which the check would count as cut."""
    check_clipped = pytest.importorskip("moxi_ui.testing.browser", reason="ui is not installed").check_clipped
    assert not page.evaluate(SIDEWAYS)
    controls = scope.locator(PRESSABLE).all()
    assert controls, "no control to press"
    for control in controls:
        control.scroll_into_view_if_needed()
        box = control.bounding_box()
        assert box is not None and box["x"] >= 0 and box["x"] + box["width"] <= width + 1, (control, box)
        control.click(trial=True)
    # Back at the top, so nothing the presses scrolled past is read as cut.
    scope.evaluate("(top) => [top, ...top.querySelectorAll('*')].forEach((box) => { box.scrollTop = 0; })")
    height = 900
    if covered:
        # What the sheet's scrolling boxes hold past their fold, on top of the window now.
        hidden = scope.evaluate("(top) => [top, ...top.querySelectorAll('*')]"
                                ".reduce((sum, box) => sum + Math.max(0, box.scrollHeight - box.clientHeight), 0)")
        height = page.viewport_size["height"] + hidden + 50
    check_clipped(page, widths=(width,), toggle_band=not covered, height=height)
    assert not page.evaluate(SIDEWAYS)


def expect_chip(chip: Any, words: str | re.Pattern[str]) -> None:
    """The box's harness and model chip `chip` reads `words` (its words and the `▾`), read
    again until it does. The chip's words are its text as the page renders it: the harness
    mark that leads the chip draws its letters in its own shadow root, so they are left out,
    as the mark is decorative there and the words already name the harness."""
    from playwright.sync_api import expect

    expect(chip).to_have_text(words, use_inner_text=True)


def hold_next_presets_read(page: Any) -> None:
    """Hold the page's next presets read until `release_presets_read`, and mark the turn after
    its answer is read."""
    page.evaluate("""
        () => {
          const fetchNow = window.fetch.bind(window);
          let release;
          const gate = new Promise(resolve => { release = resolve; });
          window.__releasePresetsRead = release;
          window.__presetsReadSettled = false;
          let held = false;
          window.fetch = async (input, init) => {
            const request = input instanceof Request ? input : new Request(input, init);
            if (!held && request.method === "GET"
                && new URL(request.url, location.href).pathname.endsWith("/m/launcher/api/presets")) {
              held = true;
              await gate;
              const answer = await fetchNow(input, init);
              return {
                status: answer.status,
                headers: answer.headers,
                text: async () => {
                  const body = await answer.text();
                  setTimeout(() => { window.__presetsReadSettled = true; }, 0);
                  return body;
                },
              };
            }
            return fetchNow(input, init);
          };
        }
    """)


def release_presets_read(page: Any) -> None:
    """Release the read `hold_next_presets_read` holds, and wait until its answer is taken."""
    page.evaluate("() => window.__releasePresetsRead()")
    page.wait_for_function("() => window.__presetsReadSettled === true")


# --- Home's Sessions row ------------------------------------------------------------------


class FakeTurns:
    """The fake turns for one test shell (`launcher_fake_turns`): a directory holding the
    script it reads at each call. Start the shell with `options()`, so its launcher page
    server finds each session the script lists, and no other, through the fake."""

    def __init__(self, root: Path):
        self.dir = Path(root)
        self.dir.mkdir(parents=True, exist_ok=True)

    def options(self) -> dict[str, Any]:
        """The shell options that put the fake in turns' place."""
        return {"site": [str(TESTS)],
                "env": {"MOXI_LAUNCHER_TURNS": "launcher_fake_turns",
                        "LAUNCHER_FAKE_TURNS": str(self.dir)}}

    def script(self, **keys: Any) -> None:
        """Write the fake's script anew, written whole and then moved into place."""
        tmp = self.dir / "script.json.tmp"
        tmp.write_text(json.dumps(keys))
        os.replace(tmp, self.dir / "script.json")


def waiting(*, subagents: int = 1, draft: bool = False) -> dict[str, Any]:
    """A fake turns session whose own turn is closed while `subagents` subagents run, its
    claim this test's own process, as `seed(.., claimed=True)` writes it."""
    return {"endpoint_pid": os.getpid(), "turn_number": 3, "draft": draft,
            "agents": [{"id": f"a{n}", "kind": "subagent", "state": "running", "final": False}
                       for n in range(1, subagents + 1)]}


def timed(shell: Any, session_id: str, *, ago_s: float = 60.0, ttl_s: int = 3600,
          asks: Sequence[str] | None = None) -> Path:
    """The cache watcher's clock record of `session_id` in the shell's runtime directory,
    as the watcher writes it while it times the session: warm, its last request `ago_s`
    seconds ago. Its `stale_after` outlasts any test, so it reads as fresh with no
    rewrite. With `asks` the record names those subscriptions as the ones the watcher's
    timer asks about the session; without it the record has no `asks` key, as a watcher
    that does not say writes it. Returns its path."""
    records = modules.load("cache", interface=1).api.records
    now = time.time()
    record = {"v": records.VERSION, "session": session_id, "harness": "claude",
              "pid": os.getpid(), "kind": "warm", "last_request": now - ago_s, "ttl": ttl_s,
              "read_at": now, "seen_at": now, "code": None, "warn_before": 900,
              "stale_after": 86400, **({} if asks is None else {records.ASKS: list(asks)})}
    assert records.valid(record), record
    path = records.record_dir(shell.env) / f"{session_id}.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(record))
    return path


def end(shell: Any, *request_ids: str) -> None:
    """Each launch's process reads ended from now on, so it no longer runs."""
    with launch_log(shell) as conn:
        for request_id in request_ids:
            store.set_facts(conn, request_id, pid_started=1.0)


#: What `left_out` writes: a finder, first on the import path, that finds none of the
#: named packages.
_LEFT_OUT = '''"""The launcher's page kit wrote this: in each process started with this directory on
its path, the packages named here can't be imported, so their modules read as not
installed."""

import sys

NAMES = frozenset({names!r})


class _LeftOut:
    def find_spec(self, name, path=None, target=None):
        if name.partition(".")[0] in NAMES:
            raise ModuleNotFoundError(f"{{name}} is left out", name=name)
        return None


sys.meta_path.insert(0, _LeftOut())
'''


def left_out(root: Path, *modules_: str) -> Path:
    """A directory that, put on a test shell's `site`, makes each module of `modules_`
    read as not installed in the shell and every page server it starts: its
    `sitecustomize.py` keeps their packages from being imported, so
    `moxi.modules.available` answers False for them. A shell's `leave_out` hides a module
    only from its own list; this hides it from the launcher page server's reads as well.
    Returns the directory."""
    root = Path(root)
    root.mkdir(parents=True, exist_ok=True)
    names = sorted(f"moxi_{name}" for name in modules_)
    (root / "sitecustomize.py").write_text(_LEFT_OUT.format(names=set(names)))
    return root


#: What `toy_site` writes: the `toy` harness shipped beside the real ones at start.
_TOY = '''"""The launcher's page kit wrote this: each process started with this directory and the
launcher's tests folder on its path ships the test harness `toy` (`launcher_plain_kit`),
its slot launches in a mode of their own, with a mode for the `acp` target; those two
modes' `links` add comms, and its rows pass their flags in them as in its first mode. turns' ACP profile, command and checks for `toy` are stood in
for, and the plain composer carries the comms rows on a `toy` target whose links name
comms."""

import launcher_plain_kit as kit
from moxi_launcher import catalog, presets
from moxi_launcher.compose import plain

COMMS_ROWS = frozenset({{"director", "identity", "scope"}})


class _Set:
    """`kit.install`'s one use of pytest's monkeypatch, for the life of the process."""

    def setattr(self, target, name, value):
        setattr(target, name, value)


def _not_carried(harness, name, target=None, _real=plain.not_carried):
    if (harness == kit.NAME and target is not None and name in COMMS_ROWS
            and "comms" in (catalog.linked(harness, target) or ())):
        return None
    return _real(harness, name, target)


def _acp_profile(harness, _real=presets.acp_profile):
    return object() if harness == kit.NAME else _real(harness)


def _acp_host(_real=presets.acp_host):
    return _real() or "acp-host"


def _acp_command(harness, env=None, _real=presets.acp_command):
    return ("acp-host",) if harness == kit.NAME else _real(harness, env)


def _posture_files(harness, cwd, env, _real=presets.check_posture_files):
    return None if harness == kit.NAME else _real(harness, cwd, env)


def _acp_guards(harness, cwd, env, _real=presets.check_acp_guards):
    return () if harness == kit.NAME else _real(harness, cwd, env)


_set = _Set()
_meta = kit.META
for _old, _new in {split!r}:
    _meta = _meta.replace(_old, _new, 1)
_set.setattr(kit, "META", _meta)
_set.setattr(kit, "ROWS", kit.ROWS.replace({modes!r}, {all_modes!r}))
kit.install(_set, meta={meta!r})
_set.setattr(presets, "acp_profile", _acp_profile)
_set.setattr(presets, "acp_host", _acp_host)
_set.setattr(presets, "acp_command", _acp_command)
_set.setattr(presets, "check_posture_files", _posture_files)
_set.setattr(presets, "check_acp_guards", _acp_guards)
_set.setattr(plain, "not_carried", _not_carried)
'''

#: The toy harness's mode for the `acp` target, whose `links` add comms.
TOY_ACP_MODE = ('[catalog.modes.acp]\nwords = "toy acp"\ntargets = ["acp"]\n'
                'links = ["slots", "projects", "comms"]\n'
                '[catalog.help.acp]\ncommand = ["toy", "acp", "--help"]\nmodes = ["acp"]\n')
#: What `toy_site` changes in the toy catalog: its terminal and slot mode becomes a mode for
#: the terminal and one for a slot whose `links` add comms, which its help covers too.
_TOY_SPLIT = (
    ('targets = ["terminal", "slot"]\nprompt = "argv"\n',
     'targets = ["terminal"]\nprompt = "argv"\n\n[catalog.modes.slotted]\nwords = "toy"\n'
     'args = []\ntargets = ["slot"]\nprompt = "argv"\nlinks = ["slots", "projects", "comms"]\n'),
    ('modes = ["interactive", "single"]\nothers', 'modes = ["interactive", "single", "slotted"]\nothers'),
)

#: The modes the toy's rows name, and what `toy_site` names in their place: every mode but
#: the headless one's own (`output_format` keeps naming it alone).
_TOY_MODES = 'modes = ["interactive", "single"]'
_TOY_ALL_MODES = 'modes = ["interactive", "single", "slotted", "acp"]'


def toy_site(root: Path) -> Path:
    """A directory that, put first on a test shell's `site` with the tests folder after it
    (`FakeSlots.options`), ships the plain test harness `toy` in the shell and every page
    server it starts: its `sitecustomize.py` installs it with a mode for the `acp` target
    (`TOY_ACP_MODE`) and its slot launches in a mode of their own, those two modes'
    `links` adding comms, so the comms rows are offered on `acp` and on a slot and not on
    the terminal or headless. turns' ACP profile, command and checks for it are stood in
    for, so the form names its `acp` mode and a preview there reads none of turns, and the
    plain composer carries the comms rows on those targets.
    Returns the directory."""
    root = Path(root)
    root.mkdir(parents=True, exist_ok=True)
    (root / "sitecustomize.py").write_text(
        _TOY.format(meta=TOY_ACP_MODE, split=_TOY_SPLIT, modes=_TOY_MODES,
                    all_modes=_TOY_ALL_MODES))
    return root


#: A module of the tests' own whose one Home row says `quiet` and needs nothing, ordered
#: above the Sessions row (tests/peer/moxi_peer).
PEER = TESTS / "peer" / "moxi_peer"


def install_peer(site: Path) -> Path:
    """Copy the `peer` module into `site` with its `.dist-info`, so a shell with `site`
    holds it as an installed module. Returns `site`."""
    site = Path(site)
    site.mkdir(parents=True, exist_ok=True)
    shutil.copytree(PEER, site / "moxi_peer", ignore=shutil.ignore_patterns("__pycache__"),
                    dirs_exist_ok=True)
    info = site / "moxi_peer-0.1.0.dist-info"
    info.mkdir(exist_ok=True)
    (info / "METADATA").write_text("Metadata-Version: 2.1\nName: moxi-peer\nVersion: 0.1.0\n")
    (info / "entry_points.txt").write_text("[moxi.modules]\npeer = moxi_peer.module\n")
    return site
