"""A session that asks its person something, in Home's tool boxes and the Agents row, in a
browser, through a real shell that starts the launcher's real page server: the fact turns
gives an ACP session with an open request (`words` `waiting on you`, `since` and `yours`)
draws its line's words heavy with the amber diamond, ranked with the words under
`@<name>` and before a session that waits on a subagent, and its agent's tile takes the
same words and mark; once the request is answered both read as before. The render test
draws a box and the Agents row with one session that asks, one under `@<name>`, one
waiting and one working, at each width and theme the render kit takes.

The shell runs the fake turns in turns' place, which lists the waiting session as waiting
on a subagent, and holds `peer`, a module of the tests' own whose facts component about
sessions reports what a test sends it, as turns' own facts component does. Each launch
is a slot launch whose process is this test's own; each test ends its launches and waits
until none runs.
"""

from __future__ import annotations

import json
import sys
import uuid

import pytest
from playwright.sync_api import Page, expect

import launcher_page_kit as kit

pytest.importorskip("moxi_ui.testing.browser", reason="ui is not installed")

pytestmark = [pytest.mark.browser, pytest.mark.timeout(240, method="thread"),
              pytest.mark.skipif(sys.platform == "win32",
                                 reason="a launch's process is read through the process table")]

DESK = {"width": 1280, "height": 800}
#: The words turns gives a session with an open request.
ASKS = "waiting on you"


@pytest.fixture(scope="module")
def turns(tmp_path_factory):
    return kit.FakeTurns(tmp_path_factory.mktemp("fake-turns"))


@pytest.fixture(scope="module")
def ui_shell_options(turns, tmp_path_factory):
    peer = kit.install_peer(tmp_path_factory.mktemp("peer-site"))
    options = turns.options()
    return {**options, "site": [*options["site"], str(peer)]}


class Launches:
    """The launches one test seeds, ended when the test ends."""

    def __init__(self, shell, turns):
        self.shell, self.turns = shell, turns
        self.ids: list[str] = []
        self.waiting: dict[str, dict] = {}

    def seed(self, identity: str, *, waits: bool = False, session_id: str | None = None) -> str:
        """A live launch started by the name `identity`, waiting on a subagent when
        `waits`; returns its session id."""
        request_id = f"{identity}-{uuid.uuid4().hex[:8]}"
        sid = kit.seed(self.shell, request_id, live=True, claimed=True, identity=identity,
                       session_id=session_id, values={"name": identity})
        if waits:
            self.waiting[sid] = kit.waiting()
            self.turns.script(sessions=self.waiting)
        self.ids.append(request_id)
        return sid

    def close(self) -> None:
        self.turns.script()
        kit.end(self.shell, *self.ids)
        kit.published(self.shell, "running", lambda data: data["count"] == 0)


@pytest.fixture
def launches(ui_shell, turns):
    seeded = Launches(ui_shell, turns)
    try:
        yield seeded
    finally:
        seeded.close()


def _home(page):
    return page.locator("#moxi-panel > moxi-ui-page moxi-ui-home")


def _tools(page):
    return _home(page).locator("moxi-launcher-tools")


def _tile(page, name: str):
    return _home(page).locator(f"[data-section=agents] moxi-launcher-agents .tile[data-agent='{name}']")


def _facts(page, facts: list[dict]) -> None:
    """peer's facts component reports `facts` to Home, which hands them to the boxes and
    the Agents row."""
    # An event sent before the component's script has loaded is heard by nobody.
    expect(_home(page).locator("moxi-peer-facts:defined")).to_be_attached()
    page.evaluate("facts => window.dispatchEvent(new CustomEvent('peer-facts', {detail: {facts}}))", facts)


def _open(page) -> None:
    page.goto("/m/ui/")
    expect(_tools(page).locator("section[aria-label='Sessions']")).to_be_attached()
    expect(_tools(page).locator("[data-line='reading']")).to_have_count(0)


def _order(page) -> list[str]:
    return _tools(page).locator("section.box[data-tool='claude'] ul.lines > li").evaluate_all(
        "lines => lines.map((li) => li.dataset.request.split('-')[0])")


def _state(page, name: str):
    return _tools(page).locator(f"li[data-request^='{name}-'] .s")


def _asked(sid: str) -> dict:
    """turns' fact for an ACP session `sid` with an open request."""
    return {"key": f"claude/{sid}", "mark": "working", "words": ASKS,
            "since": "2026-12-24T15:58:00Z", "yours": True}


def test_an_ask_shows_in_its_box_and_on_its_agent_and_leaves_both_when_answered(
        ui_shell, ui_contexts, launches):
    asker = launches.seed("asker")
    launches.seed("helper", waits=True)
    kit.published(ui_shell, "running", lambda data: data["count"] == 2)
    page = ui_contexts(ui_shell, viewport=DESK).pages[0]
    _open(page)
    expect(_state(page, "helper")).to_have_text("waiting")
    expect(_tile(page, "asker").locator("[data-state]")).to_have_text("running")

    _facts(page, [_asked(asker)])
    line = _state(page, "asker")
    expect(line).to_have_text(ASKS)
    expect(line).to_have_class("s heavy")
    expect(line.locator("moxi-ui-mark")).to_have_attribute("state", "yours")
    assert _order(page) == ["asker", "helper"]
    tile = _tile(page, "asker").locator("[data-state]")
    expect(tile).to_have_text(ASKS)
    expect(tile.locator("moxi-ui-mark")).to_have_attribute("state", "yours")

    # Answered: turns' fact keeps its mark and no words.
    _facts(page, [{"key": f"claude/{asker}", "mark": "working", "words": "working"}])
    expect(line).to_have_text("working")
    expect(line).to_have_class("s")
    expect(line.locator("moxi-ui-mark")).to_have_attribute("state", "running")
    assert _order(page) == ["helper", "asker"]
    expect(tile).to_have_text("working")
    expect(tile.locator("moxi-ui-mark")).to_have_attribute("state", "owed")


@pytest.fixture(scope="module")
def render_shell(ui_shells, tmp_path_factory):
    """Serve the peer component with initial facts for every capture page."""
    turns = kit.FakeTurns(tmp_path_factory.mktemp("render-turns"))
    peer_dir = kit.install_peer(tmp_path_factory.mktemp("render-peer"))
    asker = str(uuid.uuid4())
    worker = str(uuid.uuid4())
    facts = [_asked(asker), {"key": "@lead", "words": ASKS},
             {"key": f"claude/{worker}", "mark": "working", "words": "working"}]
    script = peer_dir / "moxi_peer" / "web" / "facts.js"
    source = script.read_text(encoding="utf-8")
    initial_report = f"this.#report({json.dumps({'facts': facts})});"
    script.write_text(source.replace("this.#report(null);", initial_report), encoding="utf-8")
    options = turns.options()
    shell = ui_shells(**{**options, "site": [*options["site"], str(peer_dir)]})
    seeded = Launches(shell, turns)
    try:
        seeded.seed("lead")
        seeded.seed("helper", waits=True)
        seeded.seed("worker", session_id=worker)
        # The newest launch puts its tile first in the row at every width.
        seeded.seed("asker", session_id=asker)
        kit.published(shell, "running", lambda data: data["count"] == 4)
        yield shell
    finally:
        seeded.close()


def _assert_rendered_home(page) -> None:
    line = _state(page, "asker")
    expect(line).to_be_visible()
    expect(line).to_have_text(ASKS)
    expect(line).to_have_class("s heavy")
    expect(line.locator("moxi-ui-mark")).to_have_attribute("state", "yours")
    tile = _tile(page, "asker").locator("[data-state]")
    expect(tile).to_be_visible()
    expect(tile).to_have_text(ASKS)
    expect(tile.locator("moxi-ui-mark")).to_have_attribute("state", "yours")
    expect(_state(page, "lead")).to_have_text(ASKS)
    expect(_state(page, "helper")).to_have_text("waiting")
    expect(_state(page, "worker")).to_have_text("working")
    assert _order(page)[2:] == ["helper", "worker"]


@pytest.mark.render
def test_a_box_and_the_agents_row_with_an_ask_a_name_a_wait_and_work_render_whole(
        render_shell, ui_contexts, ui_render, monkeypatch):
    page = ui_contexts(render_shell, viewport=DESK).pages[0]
    _open(page)
    _assert_rendered_home(page)

    screenshot = Page.screenshot

    def shoot_home(page: Page, **kwargs):
        assert kwargs.get("animations") == "disabled", "Home screenshots disable animations"
        _assert_rendered_home(page)
        return screenshot(page, **kwargs)

    monkeypatch.setattr(Page, "screenshot", shoot_home)
    ui_render(page, module="ui", fixed_text=True)
