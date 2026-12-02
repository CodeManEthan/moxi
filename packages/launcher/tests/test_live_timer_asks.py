"""Live: cache's timer asks the launcher's three subscriptions about two Claude sessions,
one the launch log holds and one it doesn't, and the launcher's job decides from its own
launch record alone. Marked `live`, deselected by a plain run, and run only with
`MOXI_TEST_LIVE=1` (`pytest -m live`).

No Claude runs. Two real child processes stand for the two sessions' Claude processes; a
stand-in `claude` in a folder of the test's own prints `agents --json` naming them; each
session's transcript is written so its cache's expiry falls where the test needs it. The
first session's launch row is written through the launcher's store, with keep-warm on and
`recycle_on_expiry = clear`; the second has none. Then the test moves both clocks through
the keep-warm window, the compact window and past the expiry, with the launcher's
`asks.quiet_lines` on, and once more with it off, and reads what each ask wrote: its
own output file, the timer's line for it and the watcher's log.

No turns endpoint claims the first session, since no Claude runs, so its asks find its
launch and end at the launch's claim (`unclaimed`, a fault, which writes at every ask)
before any cache read. The quiet ends a claimed launch reaches after the cache read (the
compact window's `warm` for a `clear` launch) are the unit tests' (`test_recycle`).

Every home the processes read (the Moxi home, the anchor, HOME and the XDG and Windows
folders, Claude's config folder) is a folder of the test's own; no `MOXI_<M>_...` locator
is set, so the watcher reads its config, cache's and sessions' through the Moxi home, as
a unit of the supervisor does.

Two tests run the same steps. One runs the watcher in the foreground, on every system.
The other installs cache's watcher as a unit of this system's supervisor in that home:
a launch agent under launchd, or a Task Scheduler task, when the run sets
`MOXI_TEST_REAL_SUPERVISOR=1`. A task's PATH is the user's stored PATH, so on Windows
the run also names, in `MOXI_TEST_CLAUDE_BIN`, a folder on it holding a copy of the
stand-in (`STAND_IN`). It is skipped on Linux, where a systemd user unit is read only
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

import pytest
from moxi_dev.testing import wait_for
from moxi_sessions.api import testing

from moxi_launcher import cachetimers, job

pytestmark = pytest.mark.live

WINDOWS = sys.platform == "win32"
#: The watcher's tick, in seconds, for the test's home.
TICK_S = 1
#: The lifetime the transcripts' requests name: they write the hour tier.
HOUR = 3600
#: How long one ask may take to be asked, run and reaped.
ASK_S = 90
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
#: The Moxi variables the fence hands down that the test's processes keep: the write
#: guard's real places, the run's pid and the opt-in to the real supervisor.
KEPT = ("MOXI_REAL_PLACES", "MOXI_TEST_RUN_PID", "MOXI_TEST_REAL_SUPERVISOR")
#: What the test sets up in the home, run by the home's own Python: the three settings,
#: the terminal record units take their PATH from, and the first session's launch row.
SETUP = r"""
import sys
from moxi import config, terminal
from moxi.paths import Layout
from moxi_launcher import store
session, cwd, projects, tick = sys.argv[1:5]
config.set_value("cache", "watch.tick_s", int(tick), by="live test")
config.set_value("sessions", "claude.projects", projects, by="live test")
config.set_value("launcher", "asks.quiet_lines", True, by="live test")
terminal.write()
conn = store.connect()
store.insert(conn, request_id="live-" + session[:8], by="live test", harness="claude",
             target="terminal", cwd=cwd,
             values={"keep_warm": "on", "recycle_on_expiry": "clear"}, argv=["claude"],
             env={}, posture="operator", session_id=session)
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
    launched: str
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
        for session in (self.launched, self.unlaunched):
            t = testing.ClaudeTranscript(self.projects, session_id=session, project="live",
                                         start=last - 1)
            t.user("hello")
            t.request(usage_block=testing.usage(cache_write=500,
                                                cache_write_1h=500)).text()
            t.write()
        return last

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
    home, bin_dir, work = root / "home", root / "bin", root / "work"
    for made_dir in (home, bin_dir, work):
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
    children = [subprocess.Popen([sys.executable, "-c", "import time; time.sleep(1800)"],
                                 stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                 stderr=subprocess.DEVNULL) for _ in range(2)]
    try:
        return _set_up(root, env, bin_dir, work, children)
    except BaseException:
        for child in children:
            child.kill()
        raise


def _set_up(root: Path, env: dict[str, str], bin_dir: Path, work: Path,
            children: list[subprocess.Popen]) -> Home:
    launched, unlaunched = str(uuid.uuid4()), str(uuid.uuid4())
    agents = root / "agents.json"
    agents.write_text(json.dumps([
        {"pid": child.pid, "cwd": str(work), "kind": "interactive", "startedAt": 1,
         "sessionId": session, "name": "live", "status": "idle"}
        for child, session in zip(children, (launched, unlaunched))]), encoding="utf-8")
    name, text = STAND_IN[os.name]
    fake = bin_dir / name
    fake.write_text(text, newline="")
    fake.chmod(0o755)
    projects = root / "claude" / "projects"
    projects.mkdir(parents=True)
    made = Home(root, env, projects, Path(), launched, unlaunched, children, Path())
    made.state = Path(made.py(SETUP, launched, str(work), str(projects),
                              str(TICK_S)).strip().splitlines()[-1])
    made.log = made.state / "logs" / "watch.log"
    return made


def asks_in(home: Home, since: float, subscriber: str) -> dict[str, dict]:
    """The reaped asks of `subscriber` asked at or after `since`, first per session."""
    found: dict[str, dict] = {}
    for line in home.timer_lines():
        if (line.get("subscriber") == subscriber and line.get("at", 0) >= since
                and line.get("ended") is not None):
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
    """Place both clocks in each window in turn and wait for its subscription's ask about
    both sessions to be reaped. Returns one row per ask."""
    home.py("from moxi import config; import sys; "
            "config.set_value('launcher', 'asks.quiet_lines', sys.argv[1] == 'on', "
            "by='live test')", "on" if quiet_lines else "off")
    rows = []
    for subscriber, after in windows:
        since = time.time()
        home.place(after)
        reaped = wait_for(lambda: (lambda got: got if len(got) == 2 else None)(
                              asks_in(home, since, subscriber)),
                          timeout=ASK_S, interval=0.5,
                          what=lambda: f"{subscriber}'s asks about both sessions; the "
                                       f"timer log ends {home.timer_lines()[-4:]}; the "
                                       f"watcher's log ends {home.watcher_log()[-1500:]}")
        for session, line in reaped.items():
            output = line.get("output")
            text = Path(output).read_text(encoding="utf-8", errors="replace") \
                if output and Path(output).exists() else None
            rows.append({"subscriber": subscriber, "session": session,
                         "launched": session == home.launched, "exit": line["exit"],
                         "file": output, "text": text,
                         "word": word_of(text) if text else None,
                         "wall_s": round(line["ended"] - line["at"], 2),
                         "child": line.get("child")})
    for row in rows:
        print(f"quiet_lines={'on' if quiet_lines else 'off'} {row['subscriber']} "
              f"{'launched' if row['launched'] else 'unlaunched'}: exit {row['exit']}, "
              f"file {row['file']}, said {row['text']!r}, reaped {row['wall_s']} s after "
              f"its ask")
    return rows


def check_first_pass(home: Home, rows: list[dict]) -> None:
    """With `asks.quiet_lines` on every ask writes its verdict line, read from its file and
    from the watcher's log with the subscriber and session before it."""
    log = home.watcher_log()
    for row in rows:
        assert row["text"] and row["text"].startswith(f"session {row['session']}: "), row
        assert f"{row['subscriber']} {row['session']}: session {row['session']}: " in log, \
            (row, log[-3000:])
        if row["launched"]:
            assert row["word"] not in ("not-launched", "off"), row
        else:
            assert row["word"] == "not-launched", row
            assert row["exit"] == 0, row


def check_second_pass(home: Home, rows: list[dict], before: str) -> None:
    """With it off, an ask about the unlaunched session and each quiet end about the
    launched one leave no file and nothing in the watcher's log; an act, a block's start
    or a fault about the launched one leaves its line."""
    log = home.watcher_log()[len(before):]
    for row in rows:
        quiet = row["exit"] == 0 and (row["word"] is None or row["word"] in job.QUIET_WORDS)
        if not row["launched"]:
            assert row["file"] is None and row["text"] is None, row
            assert row["exit"] == 0, row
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
    home = make_home(tmp_path)
    try:
        print(home.py(UNITS, "install"))
        print(home.py(UNITS, "status"))
        both_passes(home)
    finally:
        stop_children(home)
        print(home.py(UNITS, "remove"))
        print(home.py(UNITS, "status"))
