"""Shells for usage's browser tests: a real shell that starts usage's real page server, its
sessions written, its index built and its plan readings stored in the shell's own
environment, so they sit under the shell's home where its page servers read them. `run`
runs a command there; `seed_plain`, `build_index` and `seed_readings` are the three steps,
which a test file with sessions or readings of its own takes one at a time.

`seed_shell` writes the sessions it is given, each a Claude Code session in a folder under
the shell's home, the folders it is told are projects added as projects first; it builds
the index and stores the readings. `SESSIONS` and `READINGS` are what most of the tab tests
read:

* Seven sessions over 45 days in two projects (`proj-a`, `proj-b`) and a folder of no
  project (`scratch`). `fix the tests`, today in `proj-a`, is the dearest and has two
  subagents; one session of `proj-b` used a model with no price.
* Claude's week leads: its readings are the newest, rising over two days and fast in the
  last half hour, so it fills before it resets. Claude's 5-hour window has one reading, so
  no fill time. Codex's week rises fast in its last readings and fills before it resets;
  Codex's 5-hour window has one reading.

Times are counted back from the moment the seed runs, or from the time `seed_shell` is
given as `at` (a render test's shot clock), and a session meant to be today is
kept on today's local date with `today_at`, so the tests hold at any hour.

`put_clock` writes cache's clock record for a session, so Sessions draws its Cache and To
resume columns where cache is installed (`has_cache`). `cut_text` is what the clipped-text
check found cut on a tab, but what lies past the shown edge of a box that scrolls by design
(`SCROLL_BOXES`), and `sideways` how far a box scrolls sideways.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from pathlib import Path

from moxi import modules
from playwright.sync_api import expect

SONNET = "claude-sonnet-4-5"
HAIKU = "claude-haiku-4-5"
#: A model no price table holds.
UNPRICED = "acme-large-1"
PROJECTS = ("proj-a", "proj-b")


def session_id(n: int) -> str:
    return f"0190d000-0000-7000-8000-{n:012d}"


DEAREST = session_id(1)
SECOND = session_id(2)
#: The tab tests' sessions: `hours_ago` from the moment, `today` kept on today's date,
#: `agents` the subagents' models, `title` the name the session was given.
SESSIONS = [
    {"session": DEAREST, "folder": "proj-a", "model": SONNET, "requests": 6, "output": 4000,
     "hours_ago": 0.4, "today": True, "title": "fix the tests", "agents": [HAIKU, SONNET]},
    {"session": SECOND, "folder": "proj-a", "model": SONNET, "requests": 3, "output": 2000,
     "hours_ago": 0.2, "today": True, "title": "tidy the notes", "agents": []},
    {"session": session_id(3), "folder": "proj-b", "model": HAIKU, "requests": 3, "output": 1500,
     "hours_ago": 50, "today": False, "title": None, "agents": []},
    {"session": session_id(4), "folder": "proj-b", "model": UNPRICED, "requests": 2, "output": 1500,
     "hours_ago": 30, "today": False, "title": None, "agents": []},
    {"session": session_id(5), "folder": "proj-b", "model": SONNET, "requests": 2, "output": 1000,
     "hours_ago": 24 * 9, "today": False, "title": None, "agents": []},
    {"session": session_id(6), "folder": "scratch", "model": SONNET, "requests": 1, "output": 800,
     "hours_ago": 24 * 20, "today": False, "title": None, "agents": []},
    {"session": session_id(7), "folder": "proj-a", "model": SONNET, "requests": 1, "output": 800,
     "hours_ago": 24 * 45, "today": False, "title": None, "agents": []},
]

#: Writes the sessions of the JSON list in argv[1] under the harness roots of the
#: environment it runs in, each in its folder under argv[2], their times counted back from
#: argv[3] (seconds since the epoch) or, when it is empty, from the moment it runs; today's
#: in the zone argv[4] names, else the local one.
SEED = """
import json, sys, time
from pathlib import Path
from moxi_sessions import api as sessions
T = sessions.testing
now = float(sys.argv[3]) if sys.argv[3] else time.time()
specs = json.loads(sys.argv[1])
zone = sys.argv[4] if len(sys.argv) > 4 else None
today = {"zone": zone} if zone is not None else {}
oldest_today_s = max([s["hours_ago"] for s in specs if s["today"]] or [0]) * 3600
for spec in specs:
    cwd = sys.argv[2] + "/" + spec["folder"]
    age_s = spec["hours_ago"] * 3600
    start = T.today_at(age_s, oldest_s=oldest_today_s, now=now, **today) if spec["today"] else now - age_s
    t = T.ClaudeTranscript(Path(sessions.root("claude")), session_id=spec["session"],
                           project=cwd.replace("/", "-"), cwd=cwd, start=start, step=20.0)
    if spec["title"]:
        t.title(spec["title"])
    tag = spec["session"][-3:]
    for m in range(spec["requests"]):
        t.user("Fix the failing test.")
        t.assistant("Done.", usage=T.usage(input_tokens=200, cache_read=20000 + 5000 * m,
                                           output=spec["output"]),
                    request_id=f"req_{tag}{m}", model=spec["model"])
    for k, model in enumerate(spec["agents"]):
        agent = t.subagent(f"a0190d00000000{tag}{k}", description=f"Look into part {k}")
        for m in range(2):
            agent.user("Look into it.")
            agent.assistant("Done.", usage=T.usage(input_tokens=100, cache_read=8000, output=900),
                            request_id=f"req_{tag}a{k}{m}", model=model)
    t.write()
"""

#: Stores plan readings where the environment it runs in keeps them (see the module doc),
#: their times counted from argv[1] (seconds since the epoch) when it is given, else from
#: the moment it runs.
READINGS = """
import sys, time
from moxi_usage import readings
from moxi_usage.readings import Reading
now = float(sys.argv[1]) if len(sys.argv) > 1 else time.time()
week_reset = now + 3 * 86400
found = [
    Reading("claude", "plan", 10080, "seven_day", used, week_reset, now - ago, "session-usage", "s1")
    for used, ago in ((20.0, 2 * 86400), (30.0, 86400), (40.0, 6 * 3600), (50.0, 1500), (55.0, 900), (60.0, 60))
] + [
    Reading("claude", "plan", 300, "five_hour", 30.0, now + 3 * 3600, now - 300, "session-usage", "s1"),
    Reading("codex", "codex", 300, "primary", 12.0, now + 4 * 3600, now - 600, "rollout", "thread-1"),
] + [
    Reading("codex", "codex", 10080, "secondary", used, now + 2 * 86400, now - ago, "rollout", "thread-1")
    for used, ago in ((40.0, 1500), (48.0, 1000), (56.0, 500))
]
conn = readings.open_store()
try:
    readings.store(conn, found, now=now, days=7)
finally:
    conn.close()
"""


#: Writes plain Claude transcripts under the harness root of the environment it runs in:
#: each entry of the JSON list in argv[1] (`session`, `project`, `hours_ago`) is one session
#: of three requests of the model in argv[2], in `/work/<project>`.
PLAIN_SEED = """
import json, sys, time
from pathlib import Path
from moxi_sessions import api as sessions
T = sessions.testing
now = time.time()
for spec in json.loads(sys.argv[1]):
    t = T.ClaudeTranscript(Path(sessions.root("claude")), session_id=spec["session"],
                           project="-work-" + spec["project"],
                           cwd="/work/" + spec["project"],
                           start=now - spec["hours_ago"] * 3600)
    for m in range(3):
        t.user("Fix the failing test.")
        t.assistant("Done.", usage=T.usage(input_tokens=200, output=1000 + m * 500),
                    request_id=f"req_{spec['session'][-2:]}{m}", model=sys.argv[2])
    t.write()
"""


def run(shell, *argv: str) -> str:
    """Runs `argv` in `shell`'s environment; its output, or an AssertionError with both
    streams when it fails."""
    done = subprocess.run(list(argv), env=shell.env, capture_output=True, text=True, timeout=120)
    if done.returncode != 0:
        raise AssertionError(f"{argv} failed ({done.returncode}):\n{done.stdout}{done.stderr}")
    return done.stdout


def seed_plain(shell, *sessions: dict, model: str = SONNET) -> None:
    """Writes `sessions` as `PLAIN_SEED` does, each of `model`."""
    run(shell, sys.executable, "-c", PLAIN_SEED, json.dumps(list(sessions)), model)


def build_index(shell) -> None:
    run(shell, sys.executable, "-m", "moxi", "usage", "index")


def seed_readings(shell, script: str, *, at: float | None = None) -> None:
    """Runs `script`, one that stores plan readings, such as `READINGS`, with `at` as its
    first argument when given."""
    run(shell, sys.executable, "-c", script, *([] if at is None else [str(at)]))


def seed_shell(ui_shells, sessions: list[dict], *, projects: tuple[str, ...] = PROJECTS,
               readings: bool = True, zone: str | None = None, at: float | None = None,
               **options):
    """A shell of its own with `sessions` written and indexed, `projects` added first
    (none on a shell that leaves projects out) and, with `readings`, `READINGS` stored.
    Sessions meant to be today use `zone`, or the seed process's local zone when None.
    The sessions' and readings' times count back from `at`, else from the moment each
    seed runs."""
    shell = ui_shells(**options)
    work_dir = Path(shell.env["HOME"]) / "work"
    for name in {spec["folder"] for spec in sessions} | set(projects):
        (work_dir / name).mkdir(parents=True, exist_ok=True)
    for key in projects:
        done = shell.moxi("projects", "add", key, "--root", str(work_dir / key))
        assert done.returncode == 0, done.stdout + done.stderr
    seed_args = [sys.executable, "-c", SEED, json.dumps(sessions), str(work_dir),
                 "" if at is None else str(at)]
    if zone is not None:
        seed_args.append(zone)
    run(shell, *seed_args)
    build_index(shell)
    if readings:
        seed_readings(shell, READINGS, at=at)
    return shell


def has_cache() -> bool:
    return any(found.name == "cache" for found in modules.scan())


def put_clock(shell, session: str, *, cold: bool) -> None:
    """Writes cache's clock record for a Claude session as cache's watcher does: cold since
    an hour ago, or warm for most of an hour more."""
    now = time.time()
    last = now - 7200 if cold else now - 60
    record = {"v": 1, "session": session, "harness": "claude", "pid": 4242,
              "kind": "cold" if cold else "warm", "last_request": last, "ttl": 3600,
              "read_at": now, "seen_at": now, "code": None, "warn_before": 900,
              "stale_after": 3600}
    records_dir = shell.runtime_dir("cache") / "clock"
    records_dir.mkdir(parents=True, exist_ok=True)
    tmp = records_dir / f"{session}.tmp"
    tmp.write_text(json.dumps(record))
    os.replace(tmp, records_dir / f"{session}.json")


def open_tab(page, route: str = ""):
    """usage's page at `route`, once its strip is drawn; the page's element."""
    page.goto(f"/m/usage/{route}")
    panel = page.locator("#moxi-panel > moxi-usage-page")
    expect(panel.get_by_role("tablist", name="Usage views")).to_be_visible()
    return panel


def view_of(panel):
    return panel.locator("[data-part=view]")


#: The boxes of usage's page that scroll sideways by design when what they hold is wider
#: than they are, as at 390 px: the tab strip (ui's tabs) and a box of the page's own that
#: scrolls (`.scroll`, as a table's). What lies past their shown edge is scrolled to, not cut.
SCROLL_BOXES = ("the scroll box moxi-usage-page > moxi-ui-tabs > div.list",
                "the scroll box moxi-usage-page > div.scroll")


def cut_text(read: list[dict]) -> list[str]:
    """What `read_clipped` found cut in `read`, a line `at <width> px, <band>: <what>` each,
    but what lies past the shown edge of one of `SCROLL_BOXES`."""
    return [f"at {one['width']} px, {one['band']}: {found}" for one in read for found in one["found"]
            if not any(box in found for box in SCROLL_BOXES)]


def sideways(box) -> dict:
    """How wide what `box` (a locator) holds is, `scroll`, and how wide it shows, `client`."""
    return box.evaluate("(node) => ({scroll: node.scrollWidth, client: node.clientWidth})")
