"""Home's tool boxes on the desk in a browser, through a real shell that starts the
launcher's real page server, with launches seeded in three tools' harnesses and queued
jobs: the desk's order from the count line down to the Launches section, a box per tool
with its count, its plan meters and its notes, a line per session that keeps to one line in
the wide box, to two in the narrow one and to three in a phone-wide window, thirty sessions
drawn whole with no scroll of their own, long names drawn whole, a launch that starts and
then runs with `New` on top, reads that fail and come back, nothing running, no tool found,
the names a screen reader hears, the launch box's where line clear of the count line, no
text cut off at any width nor beside the shell's side panels, and the page's pictures for
the render judge.

The shell holds `peer`, a module of the tests' own whose Home row reports what a test sends
it (figures and items that name a harness, which Home hands the boxes as each tool's facts)
and whose facts component about sessions reports what a test sends it. Each launch is a
slot launch whose process is this test's own; each test ends its launches and waits until
none runs.
"""

from __future__ import annotations

import json
import os
import re
import sys
import uuid

import pytest
from moxi import proc
from moxi_dev.testing import wait_for
from playwright.sync_api import expect

import launcher_page_kit as kit
from moxi_launcher import queue_store, store

WAIT_S = pytest.importorskip("moxi_ui.testing", reason="ui is not installed").WAIT_S
browser = pytest.importorskip("moxi_ui.testing.browser", reason="ui is not installed")

pytestmark = [pytest.mark.browser, pytest.mark.timeout(240, method="thread"),
              pytest.mark.skipif(sys.platform == "win32",
                                 reason="a launch's process is read through the process table")]

RUNNING = "/m/launcher/api/running"
QUEUE = "/m/launcher/api/queue"
LAUNCHES = "/m/launcher/api/launches"
#: The tool boxes' component, and the region it names.
TOOLS = "moxi-launcher-tools"
#: The desk's widths and a phone-wide window's.
WIDE, DESK, PHONE = ({"width": 1440, "height": 900}, {"width": 1280, "height": 800},
                     {"width": 390, "height": 844})
#: A time of day as a browser's locale writes it.
HOUR = r"\d{1,2}[:.]\d{2}(\s?[AaPp][Mm])?"


@pytest.fixture(scope="module")
def ui_shell_options(tmp_path_factory):
    return {"site": [str(kit.install_peer(tmp_path_factory.mktemp("peer-site")))]}


class Seeded:
    """The launches and queued jobs one test puts in a shell's logs, ended and removed
    when the test ends."""

    def __init__(self, shell):
        self.shell = shell
        self.ids: list[str] = []
        self.spawned: list[str] = []
        self.jobs: list[int] = []
        self.me = proc.identity(os.getpid())

    def run(self, harness: str = "claude", *, name: str | None = None, identity: str | None = None,
            model: str = "opus", values: dict | None = None, slot: int = 3) -> tuple[str, str]:
        """A running slot launch of `harness`; returns its request and session ids."""
        request_id = f"tools-{uuid.uuid4().hex[:8]}"
        session_id = str(uuid.uuid4())
        with kit.launch_log(self.shell) as conn:
            store.insert(conn, request_id=request_id, by="ann", harness=harness, target="slot",
                         cwd="/work/kestrel",
                         values={"harness": harness, "target": "slot", "cwd": "/work/kestrel",
                                 "model": model, "posture": "operator", "slot": str(slot),
                                 **({"name": name} if name else {}), **(values or {})},
                         argv=[harness], env={}, posture="operator", session_id=session_id,
                         slot=str(slot), project_key="kestrel", identity=identity)
            store.set_state(conn, request_id, "started", pid=self.me.pid, pid_started=self.me.started)
        self.ids.append(request_id)
        return request_id, session_id

    def spawning(self, harness: str = "claude", *, identity: str = "web-lead") -> str:
        """A launch of `harness` still spawning; returns its request id."""
        request_id = f"tools-{uuid.uuid4().hex[:8]}"
        with kit.launch_log(self.shell) as conn:
            store.insert(conn, request_id=request_id, by="ann", harness=harness, target="slot",
                         cwd="/work/kestrel-web",
                         values={"harness": harness, "target": "slot", "cwd": "/work/kestrel-web",
                                 "posture": "operator", "slot": "5"},
                         argv=[harness], env={}, posture="operator", slot="5", identity=identity,
                         session_id=str(uuid.uuid4()))
        self.ids.append(request_id)
        self.spawned.append(request_id)
        return request_id

    def started(self, request_id: str) -> None:
        """The spawning launch `request_id` started, its process this test's own."""
        with kit.launch_log(self.shell) as conn:
            store.set_state(conn, request_id, "started", pid=self.me.pid, pid_started=self.me.started)

    def job(self, *, work: str = "build", harness: str = "any", held: bool = False) -> int:
        """A queued job of `work` waiting to run on `harness` (`any`, one harness or a
        comma-joined list), held when `held`; returns its number."""
        job_id = f"tools-{uuid.uuid4().hex[:8]}"
        with kit.launch_log(self.shell) as conn:
            added = queue_store.add(conn, job_id=job_id, by="ann", work=work, harness=harness,
                                    chain=f"c-{job_id}", notify="lead", cwd="/work/kestrel",
                                    brief="A brief.", settings={"cwd": "/work/kestrel"})
            if held:
                queue_store.update(conn, added.seq, expect=("waiting",), state="held", reason="paused")
        self.jobs.append(added.seq)
        return added.seq

    def close(self) -> None:
        kit.end(self.shell, *self.ids)
        with kit.launch_log(self.shell) as conn:
            for request_id in self.spawned:
                store.set_state(conn, request_id, "failed", reason="test-ended", leaving=("spawning",))
            for seq in self.jobs:
                queue_store.update(conn, seq, state="removed")
        kit.published(self.shell, "running", lambda data: data["count"] == 0)


@pytest.fixture
def seeded(ui_shell):
    made = Seeded(ui_shell)
    try:
        yield made
    finally:
        made.close()


def _home(page):
    return page.locator("#moxi-panel > moxi-ui-page moxi-ui-home")


def _tools(page):
    return _home(page).locator(TOOLS)


def _box(page, harness: str):
    return _tools(page).locator(f"section.box[data-tool='{harness}']")


def _lines(page, harness: str):
    return _box(page, harness).locator("ul.lines > li")


def _count(shell, count: int) -> None:
    kit.published(shell, "running", lambda data: data["count"] == count)


def _row(page, detail: dict) -> None:
    """peer's Home row reports `detail` from now on."""
    page.evaluate("detail => window.dispatchEvent(new CustomEvent('peer-row', {detail}))", detail)


def _facts(page, facts: list[dict]) -> None:
    """peer's facts component reports `facts` to Home, which hands them to the boxes."""
    page.evaluate("facts => window.dispatchEvent(new CustomEvent('peer-facts', {detail: {facts}}))", facts)


def _open(page) -> None:
    """Open Home and wait for Sessions to show and finish its first read."""
    page.goto("/m/ui/")
    expect(_tools(page).locator("section[aria-label='Sessions']")).to_be_visible()
    expect(_tools(page).locator("[data-line='reading']")).to_have_count(0)


#: The rows of a session's line, by the tops of its cells that show.
_ROWS = """li => {
  const tops = [...li.children].filter((cell) => cell.getBoundingClientRect().height > 0)
    .map((cell) => Math.round(cell.getBoundingClientRect().top));
  return [...new Set(tops)].sort((a, b) => a - b).filter((top, at, all) => at === 0 || top - all[at - 1] > 4).length;
}"""


def _rows(page, harness: str) -> list[int]:
    return _lines(page, harness).evaluate_all(f"lines => lines.map({_ROWS})")


def _figures(page) -> dict:
    """The meters peer's row hands Claude Code and the note it hands Codex."""
    _row(page, {"parts": [{"text": "quiet"}], "needs": 40, "figures": [
        {"label": "Claude 5-hour", "value": 18, "max": 100, "harness": "claude", "harness_label": "Claude Code"},
        {"label": "Claude weekly", "value": 61, "max": 100, "harness": "claude", "harness_label": "Claude Code"},
        {"label": "running", "value": 9, "harness": "grok", "harness_label": "Grok Build"}],
        "items": [{"key": "codex-weekly", "title": "Codex weekly", "words": "limit near",
                   "detail": "resets Monday", "harness": "codex", "harness_label": "Codex"}]})


def _desk(seeded) -> dict:
    """Two Claude Code sessions, one Codex, one Grok Build, a job for Codex alone and three
    others: a check, a held build and a command."""
    made = {"plan": seeded.run("claude", name="20261201-1614-hd-draft"),
            "lead": seeded.run("claude", identity="fleet-lead", slot=4),
            "queue": seeded.run("codex", name="queue-lead", model="gpt-5.6-sol", slot=5),
            "clip": seeded.run("grok", name="page-clip", model="grok-4.2-code", slot=6)}
    made["alone"] = seeded.job(harness="codex")
    seeded.job(work="check")
    seeded.job(held=True)
    seeded.job(work="command", harness="command")
    _count(seeded.shell, 4)
    return made


# --- the desk's order and the boxes -------------------------------------------------------

def test_the_desk_reads_the_count_line_the_box_agents_projects_the_tools_and_launches(
        ui_shell, ui_contexts, seeded):
    _desk(seeded)
    page = ui_contexts(ui_shell, viewport=WIDE).pages[0]
    _open(page)
    _figures(page)
    home = _home(page)
    # Top to bottom: the title and the count line, the launch box, the sections in order.
    parts = ["moxi-ui-home-count", "section.spot.desk", "section[data-section='agents']",
             "section[data-section='tools']", "section[data-section='log']"]
    if home.locator("section[data-section='projects']").count():
        parts.insert(3, "section[data-section='projects']")
    tops = [home.locator(part).first.bounding_box()["y"] for part in parts]
    assert tops == sorted(tops), dict(zip(parts, tops))
    # No row draws a line on the desk.
    expect(home.locator(".entry .row:visible")).to_have_count(0)
    # The boxes: the most running first, then the harness order; one region each, named by
    # its heading.
    boxes = _tools(page).locator("section.box")
    expect(boxes).to_have_count(3)
    assert boxes.evaluate_all("boxes => boxes.map((box) => box.dataset.tool)") == ["claude", "codex", "grok"]
    for harness in ("claude", "codex", "grok"):
        box = _box(page, harness)
        running = int(box.locator("[data-line='sub']").inner_text().split()[0])
        expect(_lines(page, harness)).to_have_count(running)
    expect(page.get_by_role("region", name="Claude Code")).to_be_visible()
    expect(page.get_by_role("region", name="Sessions")).to_be_visible()
    # Claude Code's meters, their labels cut short; Grok Build's count is no meter.
    expect(_box(page, "claude").locator(".meter")).to_have_count(2)
    expect(_box(page, "claude").locator(".meter").first).to_contain_text("5-hour")
    expect(_box(page, "claude").locator(".meter").first.locator("b")).to_have_text("18%")
    expect(_box(page, "grok").locator(".meter")).to_have_count(0)
    # Codex's note, and its foot: the job only it can run.
    expect(_box(page, "codex").locator(".note")).to_have_text(re.compile(r"weekly\s*limit near, resets Monday"))
    expect(_box(page, "codex").locator("[data-line='foot']")).to_have_text(re.compile(r"^1 job waiting\. Next: build job \d+$"))
    expect(_box(page, "codex").locator("[data-line='foot'] a")).to_have_attribute(
        "href", "/m/ui/modules/launcher/components")
    # The other jobs, counted by their work; the count line's job words are the queue's.
    jobs = _tools(page).locator("[data-line='jobs'] button")
    expect(jobs).to_have_text("3 queued · 1 build · 1 check · 1 command · 1 held")
    expect(jobs).to_have_attribute("aria-expanded", "false")
    count = home.locator("moxi-ui-home-count")
    expect(count).to_contain_text("4 running")
    expect(count).to_contain_text("3 jobs waiting, 1 held")
    # Pressed, the jobs line lists them and links the whole queue.
    jobs.click()
    expect(jobs).to_have_attribute("aria-expanded", "true")
    expect(_tools(page).locator("#jobs-list li")).to_have_count(3)
    expect(_tools(page).get_by_role("link", name="The whole queue")).to_be_visible()
    # Launches stands last.
    expect(home.locator("section[data-section='log'] moxi-launcher-launches")).to_be_attached()


@pytest.mark.parametrize(("size", "left", "right"), [(WIDE, 1, 2), (PHONE, 3, 3)], ids=["1440", "390"])
def test_a_line_keeps_to_one_row_wide_two_in_the_narrow_box_and_three_phone_wide(
        ui_shell, ui_contexts, seeded, size, left, right):
    made = _desk(seeded)
    page = ui_contexts(ui_shell, viewport=size).pages[0]
    kit.close_home_left(page)
    _open(page)
    claim = f"claude/{made['plan'][1]}"
    _facts(page, [{"key": claim, "work": {"text": "billing export", "href": "/m/rounds/"},
                   "figures": [{"label": "context", "value": 44_000, "max": 200_000, "tick": 120_000}]},
                  {"key": f"codex/{made['queue'][1]}", "work": {"text": "queue lead", "href": "/m/rounds/"}}])
    plan = _box(page, "claude").locator(f"li[data-request='{made['plan'][0]}']")
    expect(plan.locator(".w a")).to_have_text("billing export")
    expect(plan.locator(".c")).to_have_text("22% full")
    lead = _box(page, "claude").locator(f"li[data-request='{made['lead'][0]}']")
    assert plan.evaluate(_ROWS) == left
    # A line with no work has no row for it.
    assert lead.evaluate(_ROWS) == (1 if left == 1 else 2)
    assert _rows(page, "codex") == [right], _rows(page, "codex")


#: Keeps in the page each read a launcher component makes through the shell's client: the
#: component's script and the route, read off the call's stack.
_KEEP_READS = r"""(() => {
  const real = window.fetch;
  window.__reads = [];
  window.fetch = function (...args) {
    const url = String(args[0] && args[0].url ? args[0].url : args[0]);
    const route = /\/m\/launcher\/(api\/[a-z-]+)/.exec(url);
    const script = /\/m\/launcher\/([a-z-]+)\.js/.exec(new Error().stack || "");
    if (route && script) window.__reads.push(`${script[1]} ${route[1]}`);
    return real.apply(this, args);
  };
})()"""


#: The components whose reads a desk load counts.
_COUNTED = ("tools", "launches", "agents", "queue-row", "running")


def test_thirty_sessions_draw_thirty_lines_with_no_scroll_of_their_own_and_the_same_reads(
        ui_shell, ui_contexts, seeded):
    def reads():
        page = ui_contexts(ui_shell, viewport=WIDE).pages[0]
        page.add_init_script(_KEEP_READS)
        _open(page)
        expect(_tools(page).locator("ul.lines > li").first).to_be_visible()
        page.wait_for_timeout(1500)
        counted: dict[str, int] = {}
        for read in page.evaluate("window.__reads"):
            # The components the desk's load reads for; the box's own reads are its own.
            if read.split()[0] in _COUNTED:
                counted[read] = counted.get(read, 0) + 1
        return counted, page

    seeded.run("claude", name="first")
    _count(ui_shell, 1)
    one, _ = reads()
    for n in range(29):
        seeded.run("claude", name=f"session-{n:02d}", slot=4 + n)
    _count(ui_shell, 30)
    thirty, page = reads()
    assert one == thirty, (one, thirty)
    by_script: dict[str, int] = {}
    for read, times in one.items():
        script = read.split()[0]
        by_script[script] = by_script.get(script, 0) + times
    # The tool boxes read three routes, the Launches section three, Agents one, the Queue
    # row one, and the Sessions row, the phone's alone, none.
    assert {key: by_script.get(key, 0) for key in _COUNTED} == {
        "tools": 3, "launches": 3, "agents": 1, "queue-row": 1, "running": 0}, one
    assert {read for read in one if read.startswith("tools ")} == {
        "tools api/running", "tools api/queue", "tools api/launches"}
    expect(_lines(page, "claude")).to_have_count(30)
    scrolls = _box(page, "claude").evaluate(
        "box => [box, ...box.querySelectorAll('*')].filter((el) => el.scrollHeight > el.clientHeight + 1"
        " && getComputedStyle(el).overflowY !== 'visible').length")
    assert scrolls == 0


def test_a_long_name_wraps_whole(ui_shell, ui_contexts, seeded):
    long = "x" * 120
    words = "a session name of very many words that keeps going well past what one line of the box holds"
    seeded.run("claude", name=long)
    seeded.run("claude", name=words, slot=4)
    _count(ui_shell, 2)
    for size in (WIDE, PHONE):
        page = ui_contexts(ui_shell, viewport=size).pages[0]
        _open(page)
        cells = _box(page, "claude").locator(".n")
        names = cells.locator("a")
        expect(names.filter(has_text=long)).to_have_text(long)
        expect(names.filter(has_text=words)).to_have_text(words)
        for cell in cells.all():
            measured = cell.evaluate(
                "el => ({scroll: el.scrollWidth, client: el.clientWidth,"
                " overflow: getComputedStyle(el).textOverflow,"
                " link: getComputedStyle(el.querySelector('a')).textOverflow})")
            assert (measured["client"] > 0 and measured["scroll"] <= measured["client"] + 1
                    and measured["overflow"] != "ellipsis" and measured["link"] != "ellipsis"), measured
        browser.check_clipped(page, widths=[size["width"]], toggle_band=False)


# --- a launch that starts and runs --------------------------------------------------------

def test_a_launch_made_here_starts_then_runs_new_on_top_until_its_name_is_pressed(
        ui_shell, ui_contexts, seeded):
    seeded.run("claude", name="older")
    _count(ui_shell, 1)
    page = ui_contexts(ui_shell, viewport=WIDE).pages[0]
    _open(page)
    request_id = seeded.spawning("claude")
    # The launch box tells the page the launch it made.
    page.evaluate("id => window.dispatchEvent(new CustomEvent('moxi-launcher-launched', {detail: {request_id: id}}))",
                  request_id)
    first = _lines(page, "claude").first
    expect(first).to_have_attribute("data-request", request_id)
    expect(first).to_have_attribute("data-state", "starting")
    expect(first.locator(".s")).to_have_text("starting")
    expect(first.locator(".t")).to_have_text("now")
    expect(_box(page, "claude").locator("[data-line='sub']")).to_have_text("1 running · 1 starting")
    seeded.started(request_id)
    _count(ui_shell, 2)
    expect(first).to_have_attribute("data-state", "running")
    expect(first).to_have_attribute("data-request", request_id)
    expect(first.locator(".new")).to_have_text("New")
    expect(_box(page, "claude").locator("[data-line='sub']")).to_have_text("2 running")
    # Pressing the name takes New away, and a reload doesn't bring it back.
    with page.expect_navigation():
        first.locator(".n a").click()
    _open(page)
    expect(_lines(page, "claude")).to_have_count(2)
    expect(_box(page, "claude").locator(".new")).to_have_count(0)


# --- reads that fail ----------------------------------------------------------------------

@pytest.mark.parametrize("route", [RUNNING, QUEUE, LAUNCHES])
def test_a_read_that_fails_says_so_in_its_place_and_the_next_good_read_mends_it(
        ui_shell, ui_contexts, seeded, route):
    _desk(seeded)
    spawning = seeded.spawning("codex")
    page = ui_contexts(ui_shell, viewport=WIDE).pages[0]
    failing = {"on": False}

    def answer(intercepted):
        if failing["on"]:
            intercepted.fulfill(status=500, body="no")
        else:
            intercepted.continue_()

    page.route(re.compile(re.escape(route) + r"(\?.*)?$"), answer)
    _open(page)
    expect(_lines(page, "codex")).to_have_count(2)
    failing["on"] = True
    page.evaluate("document.dispatchEvent(new Event('visibilitychange'))")
    count = _home(page).locator("moxi-ui-home-count")
    if route == RUNNING:
        said = _tools(page).locator("[data-line='failed']")
        expect(said).to_have_text(re.compile(f"^Can't read what runs now\\. Last read {HOUR}\\.$"))
        # The boxes last read stay, links and all.
        expect(_lines(page, "claude")).to_have_count(2)
        expect(count).to_contain_text("couldn't read Sessions")
    elif route == QUEUE:
        expect(_tools(page).locator("[data-line='queue-failed']")).to_have_text("Can't read the queue.")
        expect(_box(page, "codex").locator("[data-line='foot']")).to_have_count(0)
        expect(count).to_contain_text("couldn't read Sessions")
    else:
        # No starting lines, and nothing said.
        expect(_tools(page).locator(f"li[data-request='{spawning}']")).to_have_count(0)
        expect(_tools(page).locator("[data-line='failed'], [data-line='queue-failed']")).to_have_count(0)
    failing["on"] = False
    page.evaluate("document.dispatchEvent(new Event('visibilitychange'))")
    expect(_tools(page).locator("[data-line='failed'], [data-line='queue-failed']")).to_have_count(0)
    expect(_lines(page, "codex")).to_have_count(2)
    expect(count).not_to_contain_text("couldn't read Sessions")


def test_nothing_read_yet_says_so_and_a_first_read_that_fails_is_the_line_alone(ui_shell, ui_contexts):
    page = ui_contexts(ui_shell, viewport=WIDE).pages[0]
    page.route(re.compile(re.escape(RUNNING) + r"(\?.*)?$"), lambda intercepted: intercepted.fulfill(status=500, body="no"))
    page.goto("/m/ui/")
    said = _tools(page).locator("[data-line='failed']")
    expect(said).to_have_text("Can't read what runs now.")
    expect(_tools(page).locator("section.box")).to_have_count(0)


# --- nothing running, no tool --------------------------------------------------------------

def test_with_nothing_running_and_no_job_the_first_tool_found_says_nothing_running(ui_shell, ui_contexts):
    page = ui_contexts(ui_shell, viewport=WIDE).pages[0]
    _open(page)
    boxes = _tools(page).locator("section.box")
    expect(boxes).to_have_count(1)
    expect(boxes.locator("[data-line='sub']")).to_have_text("Nothing running")
    expect(boxes.locator("ul.lines")).to_have_count(0)
    expect(_tools(page).locator("[data-line='idle']")).to_contain_text("Nothing running on")
    expect(_tools(page).locator("[data-line='jobs']")).to_have_count(0)


@pytest.fixture(scope="module")
def bare_shell(ui_shells):
    """A shell whose PATH holds no harness's program."""
    from moxi.harnesses import built_in

    return ui_shells(without=list(dict.fromkeys(
        program for facts in built_in().values() for program in facts.programs)))


def test_with_no_tool_found_the_boxes_say_so(bare_shell, ui_contexts):
    page = ui_contexts(bare_shell, viewport=WIDE).pages[0]
    _open(page)
    empty = _tools(page).locator("moxi-ui-empty")
    expect(empty).to_have_attribute("line", "No tool found")
    expect(empty).to_have_attribute(
        "detail", "Install Claude Code, Codex or another tool Moxi can start, and it shows here.")
    expect(_tools(page).locator("section.box")).to_have_count(0)


# --- what a screen reader hears ------------------------------------------------------------

def test_a_screen_reader_hears_the_regions_the_limit_and_the_jobs_button(ui_shell, ui_contexts, seeded):
    made = _desk(seeded)
    page = ui_contexts(ui_shell, viewport=WIDE).pages[0]
    _open(page)
    _facts(page, [{"key": f"claude/{made['plan'][1]}",
                   "figures": [{"label": "context", "value": 130_000, "max": 200_000, "tick": 120_000}]}])
    past = _box(page, "claude").locator(".c.past")
    expect(past).to_have_attribute("title", "context past its limit")
    expect(past.locator(".vh")).to_have_text("context past its limit")
    expect(past).to_contain_text("65% full")
    snapshot = _tools(page).aria_snapshot()
    assert 'region "Sessions"' in snapshot
    for name in ("Claude Code", "Codex", "Grok Build"):
        assert f'region "{name}"' in snapshot, snapshot
    assert "context past its limit" in snapshot
    expect(_tools(page).get_by_role("button", name=re.compile("queued"))).to_have_attribute("aria-expanded", "false")


# --- the launch box's where line ------------------------------------------------------------

_GAP = """home => {
  const root = home.shadowRoot;
  const count = root.querySelector('moxi-ui-home-count');
  const prompt = root.querySelector('section.spot moxi-launcher-prompt');
  const where = prompt.shadowRoot.querySelector('.above');
  const above = count.getBoundingClientRect().bottom;
  const title = count.shadowRoot.querySelector('h1, .hd');
  return {gap: where.getBoundingClientRect().top - above, height: where.getBoundingClientRect().height,
          box: prompt.shadowRoot.querySelector('.box').getBoundingClientRect().top - where.getBoundingClientRect().bottom};
}"""


@pytest.mark.parametrize("width", [721, 1280, 1440, 1920])
def test_the_line_above_the_launch_box_clears_the_count_line_closed_and_open(
        ui_shell, ui_contexts, seeded, width):
    _desk(seeded)
    page = ui_contexts(ui_shell, viewport={"width": width, "height": 900}).pages[0]
    kit.open_home(page)
    home = _home(page)
    measured = home.evaluate(_GAP)
    assert measured["gap"] >= 12 and 19 <= measured["height"] <= 21 and 9 <= measured["box"] <= 11, measured
    # With the count line's list opened the line clears it too: peer's row needs the user,
    # and the count line's `1 needs you` opens the list of what does.
    page.evaluate("""() => window.dispatchEvent(new CustomEvent('peer-row', {detail: {
        parts: [{text: 'a peer line that needs you', heavy: true}], needs: 20,
        items: [{key: 'peer-one', title: 'peer one', needs: 20}]}}))""")
    opener = home.locator("moxi-ui-home-count").locator("button.needs")
    expect(opener).to_be_visible()
    opener.click()
    expect(opener).to_have_attribute("aria-expanded", "true")
    measured = home.evaluate(_GAP)
    assert measured["gap"] >= 12, measured


def test_the_box_stays_where_it_is_when_the_line_above_it_is_drawn(ui_shell, ui_contexts):
    page = ui_contexts(ui_shell, viewport=DESK).pages[0]
    piece = kit.open_home(page)
    line, box = piece.locator(".above"), piece.locator(".box")
    expect(line).to_be_visible()
    drawn = box.bounding_box()
    # As before the first read of the places: the box with no line above it.
    line.evaluate("el => { el.hidden = true; }")
    expect(line).to_be_hidden()
    assert box.bounding_box() == drawn


def test_on_a_phone_wide_page_the_line_above_the_box_stays_in_the_flow_as_it_was(
        ui_shell, ui_contexts, seeded):
    _desk(seeded)
    page = ui_contexts(ui_shell, viewport=PHONE).pages[0]
    piece = kit.open_home(page)
    # No top margin of the piece's own, and the line right over the box.
    assert piece.evaluate("el => getComputedStyle(el).marginTop") == "0px"
    line, box = piece.locator(".above").bounding_box(), piece.locator(".box").bounding_box()
    assert round(line["y"] + line["height"] + 10) == round(box["y"]), (line, box)


# --- nothing cut off ------------------------------------------------------------------------

#: A section on each of the shell's side panels, which no installed module sends.
_SIDE_SECTIONS = """() => window.dispatchEvent(new CustomEvent("moxi-panel-sections", {detail: {
  needs: 0,
  sections: [{side: "left", id: "tools-left", title: "Left side", icon: "time", order: 0},
             {side: "right", id: "tools-right", title: "Right side", icon: "start", order: 0}]
}}))"""


def test_the_desk_cuts_off_no_text_at_any_width(ui_shell, ui_contexts, seeded):
    made = _desk(seeded)
    seeded.run("claude", name="y" * 120, slot=9)
    seeded.run("codex", name="a codex session whose name is made of a great many short words", slot=10)
    _count(ui_shell, 6)
    page = ui_contexts(ui_shell, viewport=WIDE).pages[0]
    _open(page)
    _figures(page)
    _facts(page, [{"key": f"claude/{made['plan'][1]}",
                   "figures": [{"label": "context", "value": 130_000, "max": 200_000, "tick": 120_000}]}])
    _tools(page).locator("[data-line='jobs'] button").click()
    expect(_tools(page).locator("#jobs-list li")).to_have_count(3)
    browser.check_clipped(page)
    # At 1280 px with the shell's left side panel open, then with both open: the boxes stand
    # in one column, as the column is under 960 px.
    page.set_viewport_size(DESK)
    for left_open, right_open in ((True, False), (True, True)):
        page.evaluate("(item) => localStorage.setItem('moxi-ui-panels', item)", json.dumps(
            {"left": {"open": left_open, "width": 280}, "right": {"open": right_open, "width": 340}}))
        page.reload()
        expect(_tools(page).locator("section.box").first).to_be_visible()
        page.evaluate(_SIDE_SECTIONS)
        expect(page.locator("#moxi-side-left")).to_have_attribute("data-pose", "docked")
        if right_open:
            expect(page.locator("#moxi-side-right")).to_have_attribute("data-pose", "docked")
        wait_for(lambda: len(set(_tools(page).locator("section.box").evaluate_all(
            "boxes => boxes.map((box) => Math.round(box.getBoundingClientRect().left))"))) == 1,
            WAIT_S, what="the boxes in one column")
        # The shell with its side panels clips the page area down at the window's foot, and
        # the page scrolls inside it: a window tall enough for the whole page shows it all.
        browser.check_clipped(page, widths=[1280], height=2400, toggle_band=False)


# --- the render test ------------------------------------------------------------------------

@pytest.mark.render
def test_the_desk_with_three_boxes_its_states_meters_a_note_and_launches_renders_whole(
        ui_shell, ui_contexts, ui_render, seeded, tmp_path):
    made = _desk(seeded)
    named = seeded.run("claude", identity="ui-lead", slot=13)
    _count(ui_shell, 5)
    ended = f"tools-{uuid.uuid4().hex[:8]}"
    kit.seed(ui_shell, ended, session_id=str(uuid.uuid4()))
    starting = seeded.spawning("grok")
    fresh = seeded.spawning("claude", identity="docs-lead")
    shots: list[str] = []
    for scheme in ("light", "dark"):
        for size in (WIDE, DESK, PHONE):
            if scheme == "dark" and size is PHONE:
                continue
            page = ui_contexts(ui_shell, viewport=size, color_scheme=scheme).pages[0]

            page.add_init_script(f"localStorage.setItem('moxi-launcher-new', JSON.stringify({{'{fresh}': Date.now()}}))")
            _open(page)
            _figures(page)
            _facts(page, [
                {"key": f"claude/{made['plan'][1]}", "mark": "working", "words": "working",
                 "work": {"text": "billing export", "href": "/m/rounds/"},
                 "figures": [{"label": "context", "value": 130_000, "max": 200_000, "tick": 120_000}]},
                {"key": f"claude/{made['lead'][1]}", "mark": "idle", "words": "idle",
                 "since": "2026-12-24T15:00:00Z",
                 "figures": [{"label": "context", "value": 44_000, "max": 200_000, "tick": 120_000}]},
                {"key": "@ui-lead", "words": "waiting on you"}])
            expect(_tools(page).locator(f"li[data-request='{starting}'] .s")).to_have_text("starting")
            expect(_tools(page).locator(f"li[data-request='{named[0]}'] .s")).to_have_text("waiting on you")
            expect(_tools(page).locator(".c.past")).to_have_count(1)
            _tools(page).locator("[data-line='jobs'] button").click()
            launches = _home(page).locator("moxi-launcher-launches")
            expect(launches.locator(f"li[data-request='{ended}']")).to_be_visible()
            if scheme == "light" and size is WIDE:
                seeded.started(fresh)
                expect(_tools(page).locator(f"li[data-request='{fresh}'] .new")).to_have_text("New")
            page.wait_for_timeout(300)
            shot = tmp_path / f"desk-{size['width']}-{scheme}.png"
            page.screenshot(path=str(shot), full_page=True)
            shots.append(str(shot))
            if scheme == "light" and size is WIDE:
                # Home under an address of its own, beside the other pictures of Home.
                ui_render(page, module="ui", route="#tools", fixed_text=True)
            page.close()
    assert len(shots) == 5

