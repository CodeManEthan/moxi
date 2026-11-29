"""Keep-warm on Home's Sessions row in a browser, through a real shell that starts the
launcher's real page server: a waiting session nothing keeps warm is a loud row, a plain
warning with nothing to press, even where launcher's `/api/running` says keep-warm could
cover it; its only act is `Open`, and the page posts nothing to launcher's keep-warm route.

The shell runs the fake turns in turns' place and reads the real cache and sessions over
transcripts the tests write, as `test_browser_home_running.py` does. Each launch is a
slot launch whose process is this test's own, waiting on one subagent, with an hour cache
lifetime; the cache watcher's clock record says whether its timer asks keep-warm about
the session. No test starts a harness session or a keep-warm ask, and the shell's page
server reaches no comms daemon: its homes are its own.
"""

from __future__ import annotations

import re
import sys
import uuid

import pytest
from moxi_dev.testing import wait_for
from playwright.sync_api import expect

import launcher_page_kit as kit

from moxi_launcher import cachetimers, keepwarm, store

pytest.importorskip("moxi_cache.api", reason="cache is not installed")
pytest.importorskip("moxi_sessions.api", reason="sessions is not installed")
WAIT_S = pytest.importorskip("moxi_ui.testing", reason="ui is not installed").WAIT_S

pytestmark = [pytest.mark.browser, pytest.mark.timeout(120, method="thread"),
              pytest.mark.skipif(sys.platform == "win32",
                                 reason="a launch's process is read through the process table")]

ROW, PEER, HEALTH = "launcher.running", "peer.row", "ui.health"
#: Home's Launches row, last of its rows, which a seeded launch puts there.
LAUNCHES = "launcher.launches"
HOUR = r"\d{1,2}[:.]\d{2}(\s?[AaPp][Mm])?"
#: Launcher's keep-warm route, which the page never posts to.
KEEP_WARM_ROUTE = "/m/launcher/api/keep-warm"


@pytest.fixture(scope="module")
def turns(tmp_path_factory):
    return kit.FakeTurns(tmp_path_factory.mktemp("fake-turns"))


@pytest.fixture(scope="module")
def ui_shell_options(turns, tmp_path_factory):
    peer = kit.install_peer(tmp_path_factory.mktemp("peer-site"))
    options = turns.options()
    return {**options, "site": [*options["site"], str(peer)]}


class Launches:
    """The waiting launches one test seeds in a shell, ended when the test ends."""

    def __init__(self, shell, turns, root):
        self.shell, self.turns, self.root = shell, turns, root
        self.ids: list[str] = []
        self.sessions: dict[str, dict] = {}

    def seed(self, name: str, *, ago_s: float = 600.0, asks: bool = True) -> tuple[str, str]:
        """A live launch named `name` with keep-warm off, waiting on one subagent, its last
        request `ago_s` seconds ago on an hour lifetime; its clock record says the timer
        asks keep-warm about it when `asks`, and says nothing of it otherwise. Returns its
        request and session ids."""
        request_id = f"{name}-{uuid.uuid4().hex[:8]}"
        config = self.root / request_id
        sid = kit.seed(self.shell, request_id, live=True, claimed=True, config_dir=config,
                       values={"name": name})
        kit.transcript(config, sid, ago_s=ago_s, hour=True)
        kit.timed(self.shell, sid, asks=[cachetimers.KEEP_WARM] if asks else None)
        self.ids.append(request_id)
        self.sessions[sid] = kit.waiting(draft=False)
        self.turns.script(sessions=self.sessions)
        return request_id, sid

    def close(self) -> None:
        self.turns.script()
        kit.end(self.shell, *self.ids)
        kit.published(self.shell, "running", lambda data: data["count"] == 0)


@pytest.fixture
def launches(ui_shell, turns, tmp_path):
    seeded = Launches(ui_shell, turns, tmp_path)
    try:
        yield seeded
    finally:
        seeded.close()


def _home(page):
    return page.locator("#moxi-panel > moxi-ui-page moxi-ui-home")


def _entry(page, key: str = ROW):
    return _home(page).locator(f".entry[data-row='{key}']")


def _line(page, key: str = ROW):
    return _entry(page, key).locator(".row")


def _component(page):
    return _entry(page).locator("moxi-launcher-running")


def _session(page, request_id: str):
    return _component(page).locator(f"moxi-ui-row[data-request='{request_id}']")


def _shown(page) -> list[str]:
    """The rows in sight, top first."""
    return _home(page).locator(".entry").evaluate_all(
        """entries => entries.filter((entry) => entry.getBoundingClientRect().height > 0)
             .sort((a, b) => a.getBoundingClientRect().top - b.getBoundingClientRect().top)
             .map((entry) => entry.dataset.row)""")


def _listed(page) -> list[str]:
    """The request ids of the opened list's rows, top first."""
    return _component(page).locator("moxi-ui-row").evaluate_all(
        "rows => rows.map((row) => row.dataset.request)")


def _joined(shell, request_id: str, **want) -> dict:
    """The running entry of `request_id` once each key of `want` holds its value."""
    def matches(data: dict) -> bool:
        return any(entry["request_id"] == request_id
                   and all(entry.get(k) == v for k, v in want.items())
                   for entry in data["sessions"])

    data = kit.published(shell, "running", matches)
    return next(entry for entry in data["sessions"] if entry["request_id"] == request_id)


def _opened(page):
    """Home opened, with the Sessions row's list opened in place."""
    page.goto("/m/ui/")
    _line(page).click()
    expect(_line(page)).to_have_attribute("aria-expanded", "true")
    return _component(page)


def _covers(shell, request_id: str) -> list[str]:
    """The states of the keep-warm cover events of `request_id`, oldest first."""
    with kit.launch_log(shell) as conn:
        return [e.detail["state"] for e in store.events(conn, request_id)
                if e.kind == keepwarm.COVER]


WAITS = {"kind": "subagents", "count": 1}


def test_a_loud_row_is_a_plain_warning_with_nothing_to_press_and_the_page_posts_no_keep_warm(
        ui_page, ui_shell, launches):
    posts: list[str] = []
    ui_page.on("request", lambda request: posts.append(request.url)
               if request.method == "POST" and KEEP_WARM_ROUTE in request.url else None)
    coverable, _ = launches.seed("planner", ago_s=600)
    late, _ = launches.seed("reviewer", ago_s=3200)
    unasked, _ = launches.seed("curator", ago_s=600, asks=False)
    # Launcher still says keep-warm could cover the first; the page draws nothing for it.
    assert _joined(ui_shell, coverable, waits=WAITS)["coverable"] == {"cap": 3}
    _joined(ui_shell, late, waits=WAITS, covered=False)
    _joined(ui_shell, unasked, waits=WAITS, covered=False)

    ui_page.goto("/m/ui/")
    expect(_line(ui_page).locator(".fact .heavy")).to_have_text(
        re.compile(f"^reviewer goes cold at {HOUR}$"))
    wait_for(lambda: _shown(ui_page) == [ROW, PEER, HEALTH, LAUNCHES], WAIT_S, interval=0.05,
             what=lambda: f"the Sessions row first; seen {_shown(ui_page)}")

    component = _opened(ui_page)
    wait_for(lambda: _listed(ui_page)[:1] == [late], WAIT_S, interval=0.05,
             what=lambda: f"the soonest cold first; seen {_listed(ui_page)}")
    # All three are loud, each with `Open` alone: no button, no note, no title of a cost.
    for request_id in (coverable, late, unasked):
        row = _session(ui_page, request_id)
        expect(row.locator(".fact.strong")).to_have_text(
            re.compile(f"^goes cold at {HOUR}$"))
        expect(row.locator(".lead.strong")).to_have_text("waiting on 1 subagent")
        assert row.locator("[slot='acts']").evaluate_all(
            "acts => acts.map((act) => act.textContent.trim())") == ["Open"]
        expect(row).not_to_have_attribute("note", re.compile("."))
    expect(component.get_by_role("button")).to_have_count(0)
    expect(component.locator("[data-act='keep-warm']")).to_have_count(0)

    # Closed again, the row still names the session that goes cold soonest; nothing was posted.
    _line(ui_page).click()
    expect(_line(ui_page)).to_have_attribute("aria-expanded", "false")
    expect(_line(ui_page).locator(".fact .heavy")).to_have_text(
        re.compile(f"^reviewer goes cold at {HOUR}$"))
    assert posts == []
    assert _covers(ui_shell, coverable) == []
