"""Home's tool boxes beside usage's real Usage row, in a browser, through real shells that
start the launcher's and usage's real page servers: on the desk Home hands the Claude Code
box what usage's row says of Claude's plan, its meters and its note, while the box's session
line says the session's own state.

In one shell a limit filling before its reset makes the Usage row need the user while the
one session running is ordinary: the box shows usage's note and the line says `running`. In
another the session waits on a subagent while its cache is warm and nothing keeps it warm,
and the limits are steady: the box shows the two meters and the line says when the session
goes cold. The tool boxes report no need of their own either way.

Each shell runs the fake turns in turns' place, as `test_browser_home_running.py` does,
and holds usage's plan readings under its own home. usage is an optional module of the
launcher, so the test skips where it isn't installed.
"""

from __future__ import annotations

import re
import subprocess
import sys
import uuid

import pytest
from moxi_dev.testing import wait_for
from playwright.sync_api import expect

import launcher_page_kit as kit

pytest.importorskip("moxi_cache.api", reason="cache is not installed")
pytest.importorskip("moxi_sessions.api", reason="sessions is not installed")
pytest.importorskip("moxi_usage.api", reason="usage is not installed")
WAIT_S = pytest.importorskip("moxi_ui.testing", reason="ui is not installed").WAIT_S

pytestmark = [pytest.mark.browser, pytest.mark.timeout(240, method="thread"),
              pytest.mark.skipif(not sys.platform.startswith("linux"),
                                 reason="a launch's process is read through the process "
                                        "table, and usage's row is checked on Linux")]

USAGE = "usage.row"
#: The tool boxes' component.
TOOLS = "moxi-launcher-tools"
#: Seconds within which a joiner pass reads a change in a session (`JOIN_EVERY` and a pass).
PASS_MS = 30_000

#: Claude's 5-hour window at 20, 35 and 48.6% over the last 50 minutes, resetting in three
#: hours, so it fills before it resets; its weekly window at 0%, read once.
FILLING = """
import time
from moxi_usage import readings
from moxi_usage.readings import Reading
now = time.time()
found = [
    Reading("claude", "plan", 300, "five_hour", used, now + 3 * 3600, now - ago, "session-usage", "s1")
    for used, ago in ((20.0, 3000), (35.0, 1500), (48.6, 240))
] + [Reading("claude", "plan", 10080, "seven_day", 0.0, now + 5 * 86400, now - 240, "session-usage", "s1")]
conn = readings.open_store()
try:
    readings.store(conn, found, now=now, days=7)
finally:
    conn.close()
"""

#: Each of Claude's main windows read once: no pace, so neither fills before its reset.
STEADY = """
import time
from moxi_usage import readings
from moxi_usage.readings import Reading
now = time.time()
found = [Reading("claude", "plan", 300, "five_hour", 30.0, now + 3 * 3600, now - 240, "session-usage", "s1"),
         Reading("claude", "plan", 10080, "seven_day", 60.0, now + 5 * 86400, now - 240, "session-usage", "s1")]
conn = readings.open_store()
try:
    readings.store(conn, found, now=now, days=7)
finally:
    conn.close()
"""

#: Keeps the last `needs` each row component reported to Home, by its element's name, in
#: `window.homeNeeds` (null for a report of nothing). Home stops the event at the row's
#: host, so it is heard on its way down, at the window.
NEEDS = """window.homeNeeds = {};
window.addEventListener("moxi-home-row", (event) => {
  const from = event.composedPath()[0];
  window.homeNeeds[from.localName] = event.detail === null ? null : (event.detail.needs ?? 0);
}, true);"""


class Shell:
    """A test shell with the fake turns in turns' place and `plan`'s readings stored under
    its home; the launches a test seeds in it are ended when it is done with them."""

    def __init__(self, ui_shells, root, plan: str):
        self.turns = kit.FakeTurns(root / "fake-turns")
        self.root = root
        self.shell = ui_shells(**self.turns.options())
        done = subprocess.run([sys.executable, "-c", plan], env=self.shell.env,
                              capture_output=True, text=True, timeout=120)
        assert done.returncode == 0, done.stdout + done.stderr
        self.ids: list[str] = []

    def seed(self, name: str, *, waits: bool = False) -> str:
        """A live launch named `name` whose agent answered a minute ago, waiting on one
        subagent with nothing keeping it warm when `waits`. Returns its request id."""
        request_id = f"{name}-{uuid.uuid4().hex[:8]}"
        config = self.root / request_id
        sid = kit.seed(self.shell, request_id, live=True, claimed=True, config_dir=config,
                       values={"name": name})
        kit.transcript(config, sid, ago_s=60)
        if waits:
            self.turns.script(sessions={sid: kit.waiting()})
        self.ids.append(request_id)
        return request_id

    def close(self) -> None:
        self.turns.script()
        kit.end(self.shell, *self.ids)
        kit.published(self.shell, "running", lambda data: data["count"] == 0)


@pytest.fixture
def shells(ui_shells, tmp_path_factory):
    """`shells(plan)`: a shell holding `plan`'s readings, with its launches ended at teardown."""
    made: list[Shell] = []

    def make(plan: str) -> Shell:
        made.append(Shell(ui_shells, tmp_path_factory.mktemp("shell"), plan))
        return made[-1]

    try:
        yield make
    finally:
        for shell in made:
            shell.close()


def _home(page):
    return page.locator("#moxi-panel > moxi-ui-page moxi-ui-home")


def _box(page):
    return _home(page).locator(f"{TOOLS} section.box[data-tool='claude']")


def _check_launchers(page, times) -> None:
    """No time in the tool boxes or the Launches section that the formatter didn't write
    under `times`."""
    for name in (TOOLS, "moxi-launcher-launches"):
        times.check(_home(page).locator(name))


def _expect_needs(page, want: dict[str, int]) -> None:
    """Each row component's last report to Home carries the `needs` in `want`."""
    def needs() -> dict:
        return page.evaluate("window.homeNeeds")

    wait_for(lambda: {name: needs().get(name) for name in want} == want, WAIT_S, interval=0.05,
             what=lambda: f"the needs {want}; seen {needs()}")


def _home_of(times, shell: Shell):
    """A signed-in page on the shell's Home that keeps what each row reports, in the time
    arrangement `times`."""
    context = times.context(shell.shell)
    context.add_init_script(NEEDS)
    page = context.pages[0]
    page.goto("/m/ui/")
    return page


def test_the_claude_box_shows_usages_note_and_meters_beside_its_sessions_own_state(
        shells, ui_times, ui_contexts):
    # A limit fills before its reset; the session running is ordinary. Usage's row needs
    # the user, and its note goes to Claude Code's box; the session's line says `running`.
    filling = shells(FILLING)
    request_id = filling.seed("planner")
    kit.published(filling.shell, "running", lambda data: any(
        entry["request_id"] == request_id and entry["activity"] and entry["waits"] is None
        for entry in data["sessions"]))
    page = _home_of(ui_times, filling)
    box = _box(page)
    expect(box.locator(".note")).to_contain_text(re.compile(r"5-hour.*fills "))
    line = box.locator(f"li[data-request='{request_id}']")
    expect(line.locator(".s")).to_have_text("running")
    expect(line.locator(".s.heavy")).to_have_count(0)
    _expect_needs(page, {"moxi-usage-row": 40, "moxi-launcher-tools": 0})
    expect(_home(page).locator(f".entry[data-row='{USAGE}'] .row:visible")).to_have_count(0)
    _check_launchers(page, ui_times)

    # The other way round: the limits are steady, and the session waits on a subagent
    # while its cache is warm and nothing keeps it warm. The box shows the two meters, and
    # the line says when the session goes cold.
    steady = shells(STEADY)
    request_id = steady.seed("reviewer", waits=True)
    data = kit.published(steady.shell, "running", lambda data: any(
        entry["request_id"] == request_id and entry["covered"] is False
        and entry["waits"] == {"kind": "subagents", "count": 1}
        and (entry.get("cache") or {}).get("until")
        for entry in data["sessions"]))
    [until] = [entry["cache"]["until"] for entry in data["sessions"] if entry["request_id"] == request_id]
    page = _home_of(ui_times, steady)
    box = _box(page)
    line = box.locator(f"li[data-request='{request_id}']")
    expect(line.locator(".s.heavy")).to_have_text(f"goes cold {kit.clock_text(until, ui_times)}",
                                                  timeout=PASS_MS)
    expect(line.locator(".s")).to_have_attribute("title", re.compile(r"^waiting on 1 subagent(, est\.)?$"))
    expect(box.locator(".meter")).to_have_count(2)
    expect(box.locator(".meter b")).to_have_text(["30%", "60%"])
    expect(box.locator(".note")).to_have_count(0)
    _expect_needs(page, {"moxi-usage-row": 0, "moxi-launcher-tools": 0})
    _check_launchers(page, ui_times)
