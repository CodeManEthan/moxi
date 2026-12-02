"""Live: cache's timer asks the launcher's three subscriptions about three Claude
sessions, two the launch log holds and one it doesn't, and the launcher's job decides from
its own launch record alone. Marked `live`, deselected by a plain run, and run only with
`MOXI_TEST_LIVE=1` (`pytest -m live`).

No Claude runs. Three real child processes stand for the sessions' Claude processes; a
stand-in `claude` in a folder of the test's own prints `agents --json` naming them; each
session's transcript is written so its cache's expiry falls where the test needs it. The
first two sessions' launch rows are written through the launcher's store, each with
keep-warm on and `recycle_on_expiry = clear`; the third has none. Then the test moves
the clocks through the keep-warm window, the compact window and past the expiry, with the
launcher's `asks.quiet_lines` on, and once more with it off, and reads what each ask
wrote: its own output file, the timer's line for it and the watcher's log.

The second session's launch is claimed, its claim naming the session's own child, and
turns is the launcher's fake (`launcher_fake_turns`) on the launcher's turns seam, which
finds that session live with a turn open. So its asks go past the claim to their reads
and end quietly: the compact cross-ask at the cache read (`warm`, since a `clear` launch
does not compact), and the keep-warm and expiry asks at the open turn (`busy`). The first
session's launch is never claimed, so its asks end at the claim (`unclaimed`, a fault,
which writes at every ask) before any cache read.

Every home the processes read (the Moxi home, the anchor, HOME and the XDG and Windows
folders, Claude's config folder) is a folder of the test's own; no `MOXI_<M>_...` locator
is set, so the watcher reads its config, cache's and sessions' through the Moxi home, as
a unit of the supervisor does.

Two tests run the same steps. One runs the watcher in the foreground, on every system.
The other installs cache's watcher as a unit of this system's supervisor in that home:
a launch agent under launchd, or a Task Scheduler task, when the run sets
`MOXI_TEST_REAL_SUPERVISOR=1`. A task's PATH is the user's stored PATH, so on Windows
the run also names, in `MOXI_TEST_CLAUDE_BIN`, a folder on it holding a copy of the
stand-in (`STAND_IN`). A unit runs with only its home and PATH, so the run also gives the
supervisor's Python processes the turns seam: `MOXI_LAUNCHER_TURNS` naming the fake,
this tests folder on their import path, and `LAUNCHER_FAKE_TURNS` naming the folder
`turns` two folders above their Moxi home, where the test writes the fake's script, and
says so with `MOXI_TEST_TURNS_SEAM=1`.
It is skipped on Linux, where a systemd user unit is read only
from the account's own config folder, which the test fence keeps out, and where cache is
installed editable, since units are written only for an installed package.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import time
import uuid
from dataclasses import dataclass
from pathlib import Path

import launcher_fake_turns as fake_turns
import pytest
from moxi import modules
from moxi_dev.testing import wait_for

from moxi_launcher import cachetimers, job

pytestmark = pytest.mark.live
pytest.importorskip("moxi_sessions.api", reason="sessions is not installed")

WINDOWS = sys.platform == "win32"
#: The watcher's tick, in seconds, for the test's home.
TICK_S = 1
#: The lifetime the transcripts' requests name: they write the hour tier.
HOUR = 3600
#: How long one ask may take to be asked, run and reaped.
ASK_S = 90
#: How far an ask's clock may read from the newest request the test placed.
PLACED_S = 1
#: The three subscriptions by name, and where in each one's window the clock is placed:
#: seconds after the cache's expiry, so the keep-warm and compact windows are negative.
KEEP_WARM, COMPACT = cachetimers.KEEP_WARM, cachetimers.COMPACT_BEFORE_EXPIRY
EXPIRY = "launcher.recycle-on-expiry"
FIRST_PASS = ((KEEP_WARM, -600), (COMPACT, -200), (EXPIRY, 10))
SECOND_PASS = ((KEEP_WARM, -500), (COMPACT, -150), (EXPIRY, 20))
#: Where in the environment a home lives, for each process the test starts.
DROPPED = ("CLAUDE_CONFIG_DIR", "CODEX_HOME", "OPENCODE_CONFIG_DIR", "GROK_HOME",
           "XDG_CONFIG_HOME", "XDG_DATA_HOME", "XDG_STATE_HOME", "XDG_CACHE_HOME",
           "XDG_RUNTIME_DIR")
#: The stand-in `claude` by system, its file name and its text: it prints the list in
#: `agents.json` two folders above the Moxi home its caller runs in, so one copy serves
#: every run, and a unit, which is given only `MOXI_HOME`, finds the test's list.
STAND_IN = {
    "nt": ("claude.cmd", '@echo off\r\ntype "%MOXI_HOME%\\..\\..\\agents.json"\r\n'),
    "posix": ("claude", '#!/bin/sh\n[ "$1 $2" = "agents --json" ] || exit 9\n'
                        'cat "$MOXI_HOME/../../agents.json"\n'),
}
#: A folder holding a copy of the stand-in, from the environment pytest started with (the
#: fence empties a test's own): on Windows a task's PATH is the user's stored one, so the
#: supervisor test needs the stand-in in a folder on it.
CLAUDE_BIN = os.environ.get("MOXI_TEST_CLAUDE_BIN")
#: Whether the run gave the supervisor's processes the turns seam, from the environment
#: pytest started with: the fake turns, scripted from the folder `turns` two folders above
#: their Moxi home, as the stand-in `claude` finds its list.
TURNS_SEAM = os.environ.get("MOXI_TEST_TURNS_SEAM") == "1"
#: This tests folder, which holds the fake turns the seam names.
TESTS = Path(__file__).resolve().parent
#: The Moxi variables the fence hands down that the test's processes keep: the write
#: guard's real places, the run's pid and the opt-in to the real supervisor.
KEPT = ("MOXI_REAL_PLACES", "MOXI_TEST_RUN_PID", "MOXI_TEST_REAL_SUPERVISOR")
#: What the test sets up in the home, run by the home's own Python: the three settings,
#: the terminal record units take their PATH from, and the first session's launch row.
SETUP = r"""
import sys
from moxi import config, proc, terminal
from moxi.paths import Layout
from moxi_launcher import store
unclaimed, claimed, claimed_pid, cwd, projects, tick = sys.argv[1:7]
config.set_value("cache", "watch.tick_s", int(tick), by="live test")
config.set_value("sessions", "claude.projects", projects, by="live test")
config.set_value("launcher", "asks.quiet_lines", True, by="live test")
terminal.write()
conn = store.connect()
for session in (unclaimed, claimed):
    store.insert(conn, request_id="live-" + session[:8], by="live test", harness="claude",
                 target="terminal", cwd=cwd,
                 values={"keep_warm": "on", "recycle_on_expiry": "clear"},
                 argv=["claude"], env={}, posture="operator", session_id=session)
endpoint = proc.identity(int(claimed_pid))
assert store.claim(conn, "live-" + claimed[:8], harness="claude", session_id=claimed,
                   endpoint=f"{endpoint.pid}@{endpoint.started:.6f}") is not None
conn.close()
print(Layout("cache").state_dir())
"""


def _venv_script(name: str) -> str:
    """A console script installed beside this interpreter."""
    found = shutil.which(name, path=str(Path(sys.executable).parent))
    assert found, f"{name} is not installed beside {sys.executable}"
    return found


@dataclass
class Home:
    """The test's home: its environment, its folders and the two sessions."""

    root: Path
    env: dict[str, str]
    projects: Path
    state: Path
    unclaimed: str
    claimed: str
    unlaunched: str
    children: list[subprocess.Popen]
    log: Path

    def py(self, code: str, *args: str) -> str:
        done = subprocess.run([sys.executable, "-c", code, *args], env=self.env,
                              capture_output=True, text=True, timeout=120)
        assert done.returncode == 0, done.stdout + done.stderr
        return done.stdout

    def place(self, after_expiry: float) -> float:
        """Write both transcripts so each cache expires `after_expiry` seconds before now
        (after it, when negative); return the newest request's time."""
        last = time.time() - HOUR - after_expiry
        testing = modules.load("sessions", interface=2).api.testing
        for session in self.sessions:
            t = testing.ClaudeTranscript(self.projects, session_id=session, project="live",
                                         start=last - 1)
            t.user("hello")
            t.request(usage_block=testing.usage(cache_write=500,
                                                cache_write_1h=500)).text()
            t.write()
        return last

    @property
    def sessions(self) -> tuple[str, str, str]:
        return self.unclaimed, self.claimed, self.unlaunched

    def role(self, session: str) -> str:
        """The session's part: `unclaimed` (launched, never claimed), `claimed` (launched
        and claimed, live through the fake turns) or `unlaunched`."""
        return {self.unclaimed: "unclaimed", self.claimed: "claimed"}.get(session,
                                                                         "unlaunched")

    def timer_lines(self) -> list[dict]:
        path = self.state / "timer.jsonl"
        if not path.exists():
            return []
        return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()
                if line.strip()]

    def watcher_log(self) -> str:
        return self.log.read_text(encoding="utf-8", errors="replace") if self.log.exists() \
            else ""


def make_home(tmp_path: Path) -> Home:
    root = tmp_path / "live"
    home, bin_dir, work, turns_dir = root / "home", root / "bin", root / "work", root / "turns"
    for made_dir in (home, bin_dir, work, turns_dir):
        made_dir.mkdir(parents=True)
    env = {name: value for name, value in os.environ.items()
           if name not in DROPPED and not (name.startswith("MOXI_") and name not in KEPT)}
    env.update(HOME=str(home), MOXI_HOME=str(home / "moxi"),
               MOXI_ANCHOR_HOME=str(root / "anchor"),
               CLAUDE_CONFIG_DIR=str(root / "claude"),
               XDG_CONFIG_HOME=str(home / ".config"), XDG_DATA_HOME=str(home / ".local/share"),
               XDG_STATE_HOME=str(home / ".local/state"), XDG_CACHE_HOME=str(home / ".cache"),
               PYTHON_KEYRING_BACKEND="keyring.backends.null.Keyring")
    if WINDOWS:
        env.update(USERPROFILE=str(home), APPDATA=str(home / "AppData" / "Roaming"),
                   LOCALAPPDATA=str(home / "AppData" / "Local"))
    env["PATH"] = os.pathsep.join([str(bin_dir), str(Path(sys.executable).parent),
                                   env.get("PATH", "")])
    env.update({fake_turns.SEAM: fake_turns.__name__, fake_turns.DIR: str(turns_dir),
                "PYTHONPATH": os.pathsep.join(filter(None, [str(TESTS),
                                                            env.get("PYTHONPATH")]))})
    children = [subprocess.Popen([sys.executable, "-c", "import time; time.sleep(1800)"],
                                 stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                 stderr=subprocess.DEVNULL) for _ in range(3)]
    try:
        return _set_up(root, env, bin_dir, work, turns_dir, children)
    except BaseException:
        for child in children:
            child.kill()
        raise


def _set_up(root: Path, env: dict[str, str], bin_dir: Path, work: Path, turns_dir: Path,
            children: list[subprocess.Popen]) -> Home:
    unclaimed, claimed, unlaunched = (str(uuid.uuid4()) for _ in range(3))
    agents = root / "agents.json"
    agents.write_text(json.dumps([
        {"pid": child.pid, "cwd": str(work), "kind": "interactive", "startedAt": 1,
         "sessionId": session, "name": "live", "status": "idle"}
        for child, session in zip(children, (unclaimed, claimed, unlaunched))]),
        encoding="utf-8")
    claimed_pid = children[1].pid
    (turns_dir / "script.json").write_text(json.dumps({"sessions": {claimed: {
        "pid": claimed_pid, "endpoint_pid": claimed_pid, "turn_open": True,
        "turn_number": 1}}}), encoding="utf-8")
    name, text = STAND_IN[os.name]
    fake = bin_dir / name
    fake.write_text(text, newline="")
    fake.chmod(0o755)
    projects = root / "claude" / "projects"
    projects.mkdir(parents=True)
    made = Home(root, env, projects, Path(), unclaimed, claimed, unlaunched, children,
                Path())
    made.state = Path(made.py(SETUP, unclaimed, claimed, str(claimed_pid), str(work),
                              str(projects), str(TICK_S)).strip().splitlines()[-1])
    made.log = made.state / "logs" / "watch.log"
    return made


def asks_in(home: Home, since: float, placed: float, subscriber: str) -> dict[str, dict]:
    """The reaped asks of `subscriber` about the clocks `Home.place` placed at `since`
    with their newest request at `placed`, first per session: asked no earlier than a
    tick before `since`, since a tick that started just before the clocks were placed
    reads them and its asks carry the tick's start, and about a clock that read `placed`,
    since an earlier window's ask may fall inside that tick."""
    found: dict[str, dict] = {}
    for line in home.timer_lines():
        if (line.get("subscriber") == subscriber and line.get("ended") is not None
                and line.get("at", 0) >= since - TICK_S
                and abs((line.get("last_request") or 0) - placed) <= PLACED_S):
            found.setdefault(line["session"], line)
    return found


def word_of(text: str) -> str | None:
    """The word of a verdict line `session <id>: <outcome> (<word>)[: detail]`, or its
    outcome when the line has no word."""
    _, _, said = text.partition(": ")
    said = said.strip()
    if "(" in said and ")" in said:
        return said[said.index("(") + 1:said.index(")")]
    return said.split(":")[0].strip() or None


def run_pass(home: Home, windows, *, quiet_lines: bool) -> list[dict]:
    """Place the clocks in each window in turn and wait for its subscription's ask about
    every session to be reaped. Returns one row per ask."""
    home.py("from moxi import config; import sys; "
            "config.set_value('launcher', 'asks.quiet_lines', sys.argv[1] == 'on', "
            "by='live test')", "on" if quiet_lines else "off")
    rows = []
    for subscriber, after in windows:
        since = time.time()
        placed = home.place(after)
        reaped = wait_for(lambda: (lambda got: got if len(got) == len(home.sessions)
                                   else None)(asks_in(home, since, placed, subscriber)),
                          timeout=ASK_S, interval=0.5,
                          what=lambda: f"{subscriber}'s asks about every session; the "
                                       f"timer log ends {home.timer_lines()[-4:]}; the "
                                       f"watcher's log ends {home.watcher_log()[-1500:]}")
        for session, line in reaped.items():
            output = line.get("output")
            text = Path(output).read_text(encoding="utf-8", errors="replace") \
                if output and Path(output).exists() else None
            rows.append({"subscriber": subscriber, "session": session,
                         "role": home.role(session), "exit": line["exit"],
                         "file": output, "text": text,
                         "word": word_of(text) if text else None,
                         "wall_s": round(line["ended"] - line["at"], 2),
                         "child": line.get("child")})
    for row in rows:
        print(f"quiet_lines={'on' if quiet_lines else 'off'} {row['subscriber']} "
              f"{row['role']}: exit {row['exit']}, "
              f"file {row['file']}, said {row['text']!r}, reaped {row['wall_s']} s after "
              f"its ask")
    return rows


def check_first_pass(home: Home, rows: list[dict]) -> None:
    """With `asks.quiet_lines` on every ask writes its verdict line, read from its file and
    from the watcher's log with the subscriber and session before it. The claimed
    session's compact cross-ask ends quietly at its cache read (`warm`), and its other
    asks at the open turn (`busy`)."""
    log = home.watcher_log()
    for row in rows:
        assert row["text"] and row["text"].startswith(f"session {row['session']}: "), row
        assert f"{row['subscriber']} {row['session']}: session {row['session']}: " in log, \
            (row, log[-3000:])
        if row["role"] == "unlaunched":
            assert row["word"] == "not-launched", row
            assert row["exit"] == 0, row
        else:
            assert row["word"] not in ("not-launched", "off"), row
        if row["role"] == "claimed":
            assert row["exit"] == 0, row
            assert row["word"] == ("warm" if row["subscriber"] == COMPACT else "busy"), row


def check_second_pass(home: Home, rows: list[dict], before: str) -> None:
    """With it off, an ask about the unlaunched session and each quiet end about a
    launched one (every ask about the claimed one) leave no file and nothing in the
    watcher's log; an act, a block's start or a fault about a launched one (every ask
    about the unclaimed one) leaves its line."""
    log = home.watcher_log()[len(before):]
    for row in rows:
        quiet = row["exit"] == 0 and (row["word"] is None or row["word"] in job.QUIET_WORDS)
        if row["role"] == "unlaunched":
            assert row["file"] is None and row["text"] is None, row
            assert row["exit"] == 0, row
            assert row["session"] not in log, log
        elif row["role"] == "claimed":
            assert row["exit"] == 0 and row["file"] is None and row["text"] is None, row
            assert row["session"] not in log, log
        elif quiet:
            assert row["file"] is None, row
        else:
            assert row["text"], row
            assert f"{row['subscriber']} {row['session']}: " in log, (row, log[-3000:])


def timed_starts(home: Home) -> None:
    """The cost record: how long a bare start of this Python takes here, and one ask about
    the unlaunched session, run directly, wall time measured around the process."""
    for label, argv in (("python -c pass", [sys.executable, "-c", "pass"]),
                        ("moxi-launcher-job keep-warm <unlaunched>",
                         [_venv_script(cachetimers.JOB), "keep-warm", home.unlaunched]),
                        ("moxi-launcher-job expiry <unlaunched>",
                         [_venv_script(cachetimers.JOB), "expiry", home.unlaunched])):
        took = []
        for _ in range(3):
            began = time.perf_counter()
            done = subprocess.run(argv, env=home.env, capture_output=True, timeout=120)
            took.append(time.perf_counter() - began)
            assert done.returncode == 0, done
        print(f"wall time, {label}: " + ", ".join(f"{t:.3f} s" for t in took))


def stop_children(home: Home) -> None:
    for child in home.children:
        child.kill()
        child.wait(timeout=30)


def both_passes(home: Home) -> None:
    first = run_pass(home, FIRST_PASS, quiet_lines=True)
    check_first_pass(home, first)
    before = home.watcher_log()
    second = run_pass(home, SECOND_PASS, quiet_lines=False)
    check_second_pass(home, second, before)
    timed_starts(home)


def test_the_launch_record_chooses_with_the_watcher_in_the_foreground(tmp_path):
    """The watcher runs as `moxi-cache-watch` in the foreground, its output to a file the
    test reads as the watcher's log."""
    home = make_home(tmp_path)
    home.log = home.root / "watcher.log"
    with home.log.open("wb") as log_fh:
        watcher = subprocess.Popen([_venv_script("moxi-cache-watch")], env=home.env,
                                   stdout=log_fh, stderr=subprocess.STDOUT)
    try:
        both_passes(home)
    finally:
        watcher.terminate()
        watcher.wait(timeout=60)
        stop_children(home)


UNITS = r"""
import sys
from moxi import units
act = sys.argv[1]
if act == "install":
    for done in units.apply(units.plan("cache")):
        print(done)
elif act == "status":
    for state in units.status(["cache"]):
        print(state)
else:
    units.remove("cache")
"""


def test_the_launch_record_chooses_with_the_watcher_under_the_supervisor(tmp_path):
    """cache's watcher installed as a unit of this system's supervisor in the test's home;
    its log is the unit's own log file. The unit is removed at the end."""
    if os.environ.get("MOXI_TEST_REAL_SUPERVISOR") != "1":
        pytest.skip("drives the real supervisor: run with MOXI_TEST_REAL_SUPERVISOR=1")
    if sys.platform == "linux":
        pytest.skip("a systemd user unit is read only from the account's own config "
                    "folder, which the test fence keeps out")
    from importlib import metadata

    direct = metadata.distribution("moxi-cache").read_text("direct_url.json") or "{}"
    if json.loads(direct).get("dir_info", {}).get("editable"):
        pytest.skip("moxi-cache is installed editable; units are written only for an "
                    "installed package")
    if WINDOWS and not CLAUDE_BIN:
        pytest.skip("a task's PATH is the user's stored PATH: name a folder on it that "
                    "holds the stand-in claude in MOXI_TEST_CLAUDE_BIN")
    if not TURNS_SEAM:
        pytest.skip("a unit runs with only its home and PATH: give the supervisor's "
                    "processes the turns seam, then set MOXI_TEST_TURNS_SEAM=1")
    home = make_home(tmp_path)
    try:
        print(home.py(UNITS, "install"))
        print(home.py(UNITS, "status"))
        both_passes(home)
    finally:
        stop_children(home)
        print(home.py(UNITS, "remove"))
        print(home.py(UNITS, "status"))
