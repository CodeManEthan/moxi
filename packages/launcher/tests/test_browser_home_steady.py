"""Home's rows keep their place while the desk fills in, through a real shell that starts the
launcher's real page server: with the answers of the sections above held back and let in one
after another, no launch's row is shown before its place is final; a section above that never
answers holds the launches back no longer than Home's limit; an address that names a launch
brings it into view once it is shown; and a press on `Resume` or on `Rename` counts though a
section above grew between press and release.

The tests of the fill hold the page's clock and move it themselves, so a slow machine never
reaches the limit by itself.
"""

from __future__ import annotations

import json
import re
import sys
import uuid
from datetime import UTC, datetime, timedelta

import pytest
from moxi_dev.testing import wait_for
from playwright.sync_api import expect

import launcher_page_kit as kit

pytest.importorskip("moxi_ui.testing.browser", reason="ui is not installed")

pytestmark = [pytest.mark.browser, pytest.mark.timeout(120, method="thread")]

WAIT_S = 30
#: How long Home holds a section back for the ones above it (`FILL_MS` in ui's home.ts).
LIMIT_MS = 1000
#: How long Agents waits for pins after the first read (`PINS_WAIT_MS` in agents.ts).
PINS_WAIT_MS = 500
#: What the sections above the launches read, top first. A module that isn't installed
#: draws no section and reads nothing.
AGENTS, PROJECTS = "/m/launcher/api/agents?", "/m/projects/api/projects"
RUNNING, QUEUE = "/m/launcher/api/running", "/m/launcher/api/queue"


class Held:
    """The page's reads of `paths`, each kept waiting until `let_in` answers it."""

    def __init__(self, page, *paths: str):
        self.waiting: dict[str, list] = {path: [] for path in paths}
        self.open: set[str] = set()
        for path in paths:
            page.route(lambda url, path=path: path in url, self._taker(path))

    def _taker(self, path: str):
        def take(route) -> None:
            if path in self.open:
                route.continue_()
            else:
                self.waiting[path].append(route)
        return take

    def let_in(self, path: str) -> None:
        self.open.add(path)
        for route in self.waiting[path]:
            route.continue_()
        self.waiting[path] = []


@pytest.fixture(scope="module")
def ui_shell_options() -> dict:
    """The shell's PATH holds no harness's program: "No tool found" is a taller section than
    the line it takes the place of, and the page's read and the topic it follows after it
    both say so, whatever this machine has installed."""
    from moxi.harnesses import built_in

    return {"without": list(dict.fromkeys(
        program for facts in built_in().values() for program in facts.programs))}


@pytest.fixture
def page(ui_shell, ui_contexts):
    page = ui_contexts(ui_shell).pages[0]
    # Tall enough that nothing scrolls, so a row's place is its place on the page.
    page.set_viewport_size({"width": 1440, "height": 1300})
    yield page
    page.unroute_all(behavior="ignoreErrors")


@pytest.fixture
def past(ui_shell) -> str:
    """An ended launch that can be resumed: its request id."""
    request_id = f"steady-{uuid.uuid4().hex[:8]}"
    kit.seed(ui_shell, request_id)
    return request_id


@pytest.fixture
def row(page, past):
    """`past`'s line in the Launches section."""
    return page.locator(f"moxi-launcher-launches li[data-request='{past}']")


def _hold_clock(page) -> None:
    """Stop the page's clock from the next document on; `_until` and `run_for` move it."""
    now = datetime.now(UTC)
    page.clock.install(time=now)
    page.clock.pause_at(now + timedelta(seconds=1))


def _until(page, done, what: str, *, advance_ms: int | None = None) -> None:
    """Run the page's timers 1 ms at a time while waiting, up to `advance_ms` if set."""
    def look() -> bool:
        nonlocal advance_ms
        page.clock.run_for(0 if advance_ms == 0 else 1)
        if advance_ms:
            advance_ms -= 1
        return done()
    wait_for(look, WAIT_S, what=what)


def _box_drawn(page) -> bool:
    return page.locator("moxi-launcher-prompt .chip").is_visible()


def test_no_launchs_row_moves_while_the_sections_above_it_fill_in(ui_shell, page, row):
    kit.seed(ui_shell, f"steady-{uuid.uuid4().hex[:8]}", identity="kestrel")  # an agent, for a tile
    held = Held(page, AGENTS, PROJECTS, RUNNING, QUEUE)
    _hold_clock(page)
    page.goto("/m/ui/")
    _until(page, lambda: _box_drawn(page) and row.count() == 1, "the box and the launches, drawn")
    tops: list[float] = []

    def seen() -> None:
        if row.is_visible():
            tops.append(row.bounding_box()["y"])

    drawn = {AGENTS: page.locator("moxi-launcher-agents .tile").first,
             PROJECTS: page.locator("moxi-projects-home-projects h2"),
             RUNNING: page.get_by_text("No tool found")}
    seen()
    for path in (AGENTS, PROJECTS, RUNNING, QUEUE):
        held.let_in(path)
        if path == PROJECTS and page.locator("moxi-projects-home-projects").count() == 0:
            continue
        if path in drawn:
            _until(page, lambda part=drawn[path]: part.count() > 0 and part.bounding_box() is not None,
                   f"what {path} brings, drawn")
        seen()
    _until(page, row.is_visible, "the launches, shown")
    for _ in range(20):
        page.clock.run_for(1)
        seen()
    assert len(set(tops)) == 1, tops


@pytest.mark.parametrize("wider_answers", [True, False], ids=["answer", "held"])
def test_launches_wait_for_the_agent_tiles_with_a_pinned_name(ui_shell, page, row, wider_answers):
    """The first read misses a pin. Launches waits for the tiles while the wider read is out."""
    pinned = f"pinned-{uuid.uuid4().hex[:8]}"
    kit.seed(ui_shell, f"steady-{pinned}", identity=pinned)
    session = kit.session(ui_shell)
    pin = {"kind": "agent", "key": pinned, "label": pinned}
    status, answer = session.post("/m/ui/api/pin", {"act": "add", **pin})
    assert status == 200, answer

    def first_read(route) -> None:
        answer = route.fetch()
        value = answer.json()
        value["agents"] = [agent for agent in value["agents"] if agent["name"] != pinned]
        value["more"] = 1
        route.fulfill(response=answer, body=json.dumps(value))

    wider = f"{AGENTS}limit=201"
    held = Held(page, wider)
    try:
        page.route(f"**{AGENTS}limit=200", first_read)
        _hold_clock(page)
        page.goto("/m/ui/")
        _until(
            page,
            lambda: held.waiting[wider] and _box_drawn(page) and row.count() == 1,
            "the pinned agent's wider read, the box and the launches",
            advance_ms=LIMIT_MS - PINS_WAIT_MS - 1,
        )
        expect(row).to_be_hidden(timeout=1_000)

        tile = page.locator(f"moxi-launcher-agents .tile[data-agent='{pinned}']")
        if wider_answers:
            held.let_in(wider)
            _until(page, tile.is_visible, "the pinned tile, shown")
            expect(page.locator("moxi-launcher-agents .tile").first).to_have_attribute("data-agent", pinned)
            _until(page, row.is_visible, "the launches, shown")
        else:
            # The first read has answered. Let Agents draw with the wider read still held
            # and Home's own limit still ahead.
            page.clock.run_for(PINS_WAIT_MS)
            expect(row).to_be_visible()
            expect(tile).to_have_count(0)
    finally:
        held.let_in(wider)
        session.post("/m/ui/api/pin", {"act": "remove", **pin})


def test_a_section_that_never_answers_holds_the_launches_back_no_longer_than_the_limit(page, row):
    Held(page, AGENTS)
    _hold_clock(page)
    page.goto("/m/ui/")
    _until(page, lambda: _box_drawn(page) and row.count() == 1, "the box and the launches, drawn")
    expect(row).to_be_hidden()
    page.clock.run_for(LIMIT_MS)
    expect(row).to_be_visible()
    expect(row.get_by_role("link", name="Resume")).to_be_visible()


def test_an_address_brings_its_launch_into_view_once_the_section_is_shown(page, past, row):
    page.set_viewport_size({"width": 1440, "height": 500})
    held = Held(page, RUNNING)
    _hold_clock(page)
    page.goto(f"/m/ui/#launch-{past}")
    _until(page, lambda: _box_drawn(page) and row.count() == 1, "the box and the launches, drawn")
    expect(row).to_be_hidden()
    held.let_in(RUNNING)
    _until(page, row.is_visible, "the launches, shown")
    page.clock.run_for(50)
    expect(row).to_have_attribute("data-open", "true")
    expect(row.locator("button.line")).to_be_focused()
    expect(row).to_be_in_viewport(ratio=1)


def _press_as_the_page_moves(page, control, held: Held, path: str) -> None:
    """Press `control`, let the answer of `path` in, and release once the control was pushed
    from under the mouse."""
    # Moves the mouse there once the control is shown and stands still.
    control.hover()
    before = control.bounding_box()
    page.mouse.down()
    held.let_in(path)
    wait_for(lambda: control.bounding_box()["y"] > before["y"] + before["height"], WAIT_S,
             what="the control, pushed from under the mouse")
    page.mouse.up()


def test_a_press_on_resume_counts_though_a_section_above_grew_before_the_release(page, row):
    held = Held(page, RUNNING)
    page.goto("/m/ui/")
    expect(page.locator("moxi-launcher-prompt .chip")).to_be_visible()
    _press_as_the_page_moves(page, row.get_by_role("link", name="Resume"), held, RUNNING)
    expect(page).to_have_url(re.compile(r"/m/ui/box/resume/[^/]+$"))


@pytest.mark.skipif(sys.platform == "win32", reason="a launch's process is read through the process table")
def test_a_press_on_rename_counts_though_a_section_above_grew_before_the_release(ui_shell, page):
    running = f"steady-{uuid.uuid4().hex[:8]}"
    kit.seed(ui_shell, running, live=True, identity="merlin")  # an agent too, for a tile
    try:
        held = Held(page, AGENTS)
        page.goto("/m/ui/")
        expect(page.locator("moxi-launcher-prompt .chip")).to_be_visible()
        line = page.locator(f"moxi-launcher-tools li[data-request='{running}']")
        line.hover()  # which shows its Rename
        _press_as_the_page_moves(page, line.locator("button.rename"), held, AGENTS)
        expect(line.locator("input.title-field")).to_be_focused()
    finally:
        kit.end(ui_shell, running)
