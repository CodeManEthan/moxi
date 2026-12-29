"""comms' part on Home's desk in a browser, through a real shell whose comms page server
reads the rig's record and asks the rig's daemon.

No installed module declares a `home_as: "tools"` component yet, so the desk tests seed a
minimal distribution (`deskseed`) in a temporary site directory, the way ui's own Home
tests seed one. Every other installed module apart from `ui` and `comms` is left out, so
the count line, its list and the rows layout show only what `ui`, `comms` and the seed
report.

What the drawn page proves:

- with mail for a standing name nobody runs (`main@proj-b`) and one ask to the operator
  that no module keeps, ui's count line counts two items and opens one item each under the
  line, with its title, words, formatted time and link to comms' page;
- an ask marked as kept (`kept_by = "rounds"`) is not an item of comms' and is not
  counted, while its asker still reaches the seeded tools section as a `waiting on you`
  session fact alongside the unkept asker;
- no text of any message appears anywhere on the page;
- an ask sent while Home is open appears in the right feed and opens its thread;
- when comms' reads fail, the count line names Comms under `couldn't read` and keeps the
  last items until the reads recover;
- without a seeded desk, at desktop width and at 390 px, Home shows comms' one line as
  today.
"""

from __future__ import annotations

import os
import re
import time
from pathlib import Path
from typing import Any

import pytest
from playwright.sync_api import expect

import roster_kit
from moxi import modules
from moxi_comms import api, kept_asks, machine_line
from moxi_dev.testing import PROC_WAIT_S
from roster_kit import wait_for
from test_browser_page import RIG_ENV, rig_env

pytestmark = [pytest.mark.browser, pytest.mark.timeout(180, method="thread"),
              pytest.mark.parametrize("backend", ["local"], indirect=True)]

#: Standing name the rig provisions that no live session runs.
UNRUN_NAME = "main@proj-b"
#: Distinct message bodies that must never appear anywhere on Home.
MAIL_TEXT = "the parser fix is ready for review"
ASK_TEXT = "should the cache keep cold rows?"
KEPT_TEXT = "which layout should home take?"

#: Clock format expected in `since <time>` and `asked <time>` for each `ui_times` clock.
CLOCKS = {"12-hour": r"\d{1,2}:\d\d [AP]M", "24-hour": r"\d{2}:\d\d"}
#: A kept passing doctor check so Health reports quiet rather than `Checking…`.
PASS = {"module": "ui", "name": "shell", "state": "ok", "detail": "The shell answers",
        "fix": None}
#: Near-midnight margin in the shell's zone before a test seeds today's messages.
MIDNIGHT_MARGIN_S = 60.0

_SEED_MODULE = '''"""Minimal module that turns on Home's desk layout for comms' browser tests."""

INTERFACES = frozenset({1})
API = None
CLI = None
SUMMARY = "A test module that turns on Home's desk layout"
OPTIONAL = {}
GATED = {}
INTERNAL_ENV = {}
SETTINGS = None
CONFIG_CHECK = None
SETUP = None
SEGMENT = None
DOCTOR = None
PAGE = "moxi_deskseed.page:PAGE"
COMPONENTS = {
    "tools": {
        "script": "tools.js",
        "title": "Tools",
        "doc": "Seeded tools section for Home's desk",
        "contract": 1,
        "place": "block",
        "home": True,
        "home_as": "tools",
        "about": ["session"],
        "order": 10,
    },
}
'''

_SEED_PAGE = '''"""Empty page with web assets so ui serves the seeded tools script."""

from moxi import modules

_ui = modules.load("ui", interface=3)
if not _ui.ok:
    raise ImportError(f"deskseed needs the ui module: {_ui.reason}")
PAGE = _ui.api.loopback.Page(routes=(), assets="web")
'''

_SEED_TOOLS_JS = """const sheet = new CSSStyleSheet();
sheet.replaceSync(`
  :host { display: block; }
  section { border: 1px solid var(--moxi-border); border-radius: 10px; padding: 12px 14px;
            background: var(--moxi-bg-raised); font-family: var(--moxi-font-sans); }
  h2 { margin: 0 0 6px; font-size: 14px; font-weight: 600; color: var(--moxi-text); }
  ul { list-style: none; margin: 0; padding: 0; font-size: 13px; color: var(--moxi-text-dim); }
  li { padding: 2px 0; }
`);

export class DeskSeedTools extends HTMLElement {
  #facts = {};
  #list = null;

  connectedCallback() {
    if (this.shadowRoot === null) {
      const root = this.attachShadow({ mode: "open" });
      root.adoptedStyleSheets = [sheet];
      const box = document.createElement("section");
      const heading = document.createElement("h2");
      heading.textContent = "Tools";
      this.#list = document.createElement("ul");
      this.#list.dataset.testid = "session-facts";
      box.append(heading, this.#list);
      root.append(box);
      this.#draw();
    }
  }

  get facts() {
    return this.#facts;
  }

  set facts(value) {
    this.#facts = value && typeof value === "object" ? value : {};
    this.#draw();
  }

  #draw() {
    if (this.#list === null) return;
    const rows = Object.keys(this.#facts).sort().map((key) => {
      const item = document.createElement("li");
      item.dataset.factKey = key;
      item.textContent = `${key}: ${this.#facts[key]?.words ?? ""}`;
      return item;
    });
    this.#list.replaceChildren(...rows);
  }
}

if (!customElements.get("moxi-deskseed-tools")) {
  customElements.define("moxi-deskseed-tools", DeskSeedTools);
}
"""


def _others() -> list[str]:
    """Every installed module apart from `ui` and `comms`."""
    return [found.name for found in modules.scan() if found.name not in ("ui", "comms")]


def _install_desk_seed(site_dir: Path) -> Path:
    """Install the minimal `deskseed` distribution into `site_dir` and return `site_dir`."""
    pkg_dir = site_dir / "moxi_deskseed"
    web_dir = pkg_dir / "web"
    info_dir = site_dir / "moxi_deskseed-0.1.0.dist-info"
    web_dir.mkdir(parents=True, exist_ok=True)
    info_dir.mkdir(parents=True, exist_ok=True)
    (pkg_dir / "__init__.py").write_text("", encoding="utf-8")
    (pkg_dir / "module.py").write_text(_SEED_MODULE, encoding="utf-8")
    (pkg_dir / "page.py").write_text(_SEED_PAGE, encoding="utf-8")
    (web_dir / "tools.js").write_text(_SEED_TOOLS_JS, encoding="utf-8")
    (info_dir / "METADATA").write_text(
        "Metadata-Version: 2.1\nName: moxi-deskseed\nVersion: 0.1.0\n",
        encoding="utf-8",
    )
    (info_dir / "entry_points.txt").write_text(
        "[moxi.modules]\ndeskseed = moxi_deskseed.module\n",
        encoding="utf-8",
    )
    os.utime(site_dir)
    return site_dir


@pytest.fixture(autouse=True)
def _wait_out_midnight(ui_times, ui_days):
    """Avoid crossing midnight in the shell's zone between seeding and rendering."""
    type(ui_days)(zone=ui_times.zone, margin_s=MIDNIGHT_MARGIN_S).wait_out_midnight()


@pytest.fixture
def desk_site(tmp_path: Path) -> Path:
    """A site directory holding the seeded `deskseed` module."""
    return _install_desk_seed(tmp_path / "desk-site")


@pytest.fixture
def home_shell(ui_shells, rig, desk_site):
    """`home_shell(desk=True)`: a test shell over the rig, stopped when the test ends."""
    started = []

    def start(*, desk: bool = True) -> Any:
        assert all(key in os.environ for key in RIG_ENV)
        shell = ui_shells(
            env=rig_env(),
            site=[desk_site] if desk else (),
            leave_out=_others(),
            kept={"rows": [PASS]},
            child_args=["--idle-s", "1"],
        )
        started.append(shell)
        return shell

    yield start
    for shell in started:
        shell.stop()


def _home(page: Any) -> Any:
    return page.locator("#moxi-panel > moxi-ui-page moxi-ui-home")


def _count(page: Any) -> Any:
    return _home(page).locator("moxi-ui-home-count").get_by_test_id("count")


def _needs(page: Any) -> Any:
    return _home(page).get_by_test_id("needs")


def _row_line(page: Any, key: str) -> Any:
    return _home(page).locator(f".entry[data-row='{key}'] .row")


def _send_unrun_mail(rig: Any) -> None:
    """Send mail to `UNRUN_NAME`, which no session runs, and wait until it waits."""
    rig.shim(name="planner", scope="proj-a")
    code, out = rig.cli(["send", "--posture", "none", UNRUN_NAME, MAIL_TEXT],
                        name="planner", scope="proj-a")
    assert code == 0, out
    wait_for(lambda: any(row.qualified == UNRUN_NAME for row in api.roster().waiting),
             PROC_WAIT_S, what="mail for unrun name to wait")


def _post_ask(rig: Any, author: str, text: str, *, ago_s: float = 0.0) -> str:
    """Post a verified `[reply-once]` ask to the operator and return its message id."""
    rig.clock.t = time.time() - ago_s
    posted = rig.record.post_as_identity(
        author,
        rig.names_channel,
        machine_line.compose(["operator"], text, posture="once"),
    )
    return str(posted.id)


def _open_home(shell: Any, ui_times: Any, *, width: int = 1440, height: int = 900) -> Any:
    """Open Home on `shell` under `ui_times` at `width` x `height`."""
    page = ui_times.context(shell).pages[0]
    page.set_viewport_size({"width": width, "height": height})
    page.goto("/m/ui/")
    return page


def _expect_no_message_text(page: Any, ui_times: Any, *texts: str) -> None:
    """Assert none of `texts` appears anywhere on the page, open shadow roots included."""
    shown = ui_times.text(page)
    for text in texts:
        assert text not in shown, f"message text {text!r} leaked onto Home"


def test_an_ask_appears_in_the_right_feed_and_opens_its_thread(home_shell, rig, ui_contexts, ui_times):
    _send_unrun_mail(rig)
    shell = home_shell()
    page = _open_home(shell, ui_times)
    page.get_by_role("button", name=re.compile(r"^Needs you")).click()
    side = page.get_by_role("complementary", name="Needs you")
    tile = side.get_by_role("button", name=re.compile(r"^Waiting on you"))
    expect(tile.locator(".moxi-tile-figure")).to_have_text("1")
    expect(tile).to_contain_text("1 agent")
    expect(_count(page).get_by_role("button", name="1 needs you")).to_be_visible()
    side.get_by_role("tab", name="All", exact=True).click()
    expect(side.get_by_text("Nothing has happened in the last day.")).to_be_visible()
    page.evaluate("document.documentElement.dataset.feedTest = 'open'")

    code, out = rig.cli(["send", "--posture", "once", "operator", ASK_TEXT],
                        name="planner", scope="proj-a")
    assert code == 0, out

    link = side.get_by_role("link", name=re.compile(r"planner@proj-a asks you"))
    expect(link).to_be_visible(timeout=55_000)
    expect(page.locator("html")).to_have_attribute("data-feed-test", "open")
    expect(link).to_have_attribute("href", "/m/comms/thread/operator/planner%40proj-a")
    _expect_no_message_text(page, ui_times, ASK_TEXT)
    link.click()
    expect(page).to_have_url(f"{shell.url}/m/comms/thread/operator/planner%40proj-a")
    expect(page.locator('[data-message^="thread:"]').get_by_text(ASK_TEXT, exact=True)).to_be_visible()


def test_desk_shows_mail_and_unkept_ask_items_skips_kept_ask_and_hides_message_text(
        home_shell, rig, ui_contexts, ui_times):
    _send_unrun_mail(rig)
    unkept_id = _post_ask(rig, "planner@proj-a", ASK_TEXT, ago_s=60.0)
    kept_id = _post_ask(rig, "reviewer@proj-a", KEPT_TEXT, ago_s=30.0)
    assert kept_asks.keep(kept_id, "rounds")

    shell = home_shell(desk=True)
    status, mail_state = shell.session().get("/m/comms/api/mail-state")
    assert status == 200, mail_state
    assert [(row["message_id"], row["kept_by"]) for row in mail_state["owed"]] == [
        (unkept_id, None),
        (kept_id, "rounds"),
    ]

    page = _open_home(shell, ui_times)
    home = _home(page)
    expect(home.locator("moxi-deskseed-tools")).to_be_attached()
    expect(home.locator("moxi-ui-home-count h1")).to_have_text("Home")
    expect(home.locator(".rows")).to_have_count(0)

    button = home.get_by_role("button", name="2 need you")
    expect(button).to_be_visible()
    expect(_count(page)).not_to_contain_text("couldn't read")
    button.click()

    needs = _needs(page)
    expect(needs).to_be_visible()
    group = needs.locator("[data-group='comms.mail']")
    expect(group.locator(".gh a")).to_have_text("Comms")
    expect(group.locator(".gh a")).to_have_attribute("href", "/m/comms/")
    expect(group.locator(".gh")).to_have_text("Comms2")
    expect(needs.locator("[data-item]")).to_have_count(2)

    clock_re = CLOCKS[ui_times.clock]
    mail_item = needs.locator(f"[data-item='name/{UNRUN_NAME}']")
    expect(mail_item.locator(".title")).to_have_text("main")
    expect(mail_item.locator(".words")).to_have_text("1 message, nobody runs this name")
    expect(mail_item.locator(".detail")).to_have_text(re.compile(rf"^since (?:yesterday )?{clock_re}$"))
    expect(mail_item.get_by_role("link", name="Open")).to_have_attribute(
        "href", "/m/comms/agent/main%40proj-b")

    ask_item = needs.locator(f"[data-item='ask/{unkept_id}']")
    expect(ask_item.locator(".title")).to_have_text("planner")
    expect(ask_item.locator(".words")).to_have_text("waits for your reply")
    expect(ask_item.locator(".detail")).to_have_text(re.compile(rf"^asked (?:yesterday )?{clock_re}$"))
    expect(ask_item.get_by_role("link", name="Open")).to_have_attribute(
        "href", f"/m/comms/reply/{unkept_id}")

    # The kept ask is counted where rounds keeps it, never in comms' items.
    expect(needs.locator(f"[data-item='ask/{kept_id}']")).to_have_count(0)
    expect(needs).not_to_contain_text("reviewer")

    # Both waiting askers still reach the desk's tools section as session facts.
    tools_facts = home.locator("moxi-deskseed-tools").get_by_test_id("session-facts")
    expect(tools_facts.locator("[data-fact-key='@planner@proj-a']")).to_have_text(
        "@planner@proj-a: waiting on you")
    expect(tools_facts.locator("[data-fact-key='@reviewer@proj-a']")).to_have_text(
        "@reviewer@proj-a: waiting on you")

    _expect_no_message_text(page, ui_times, MAIL_TEXT, ASK_TEXT, KEPT_TEXT)
    ui_times.check(target=home)

    # Each item's link opens comms' page at that item's route.
    ask_item.get_by_role("link", name="Open").click()
    expect(page).to_have_url(f"{shell.url}/m/comms/reply/{unkept_id}")
    expect(page.locator("#moxi-panel > moxi-comms-page")).to_be_attached()

    page.goto("/m/ui/")
    home.get_by_role("button", name="2 need you").click()
    needs.locator(f"[data-item='name/{UNRUN_NAME}']").get_by_role("link", name="Open").click()
    expect(page).to_have_url(f"{shell.url}/m/comms/agent/main%40proj-b")
    expect(page.locator("#moxi-panel > moxi-comms-page")).to_be_attached()


def test_desk_says_could_not_read_comms_and_keeps_last_items_when_reads_fail(
        home_shell, rig, ui_contexts, ui_times):
    _send_unrun_mail(rig)
    unkept_id = _post_ask(rig, "planner@proj-a", ASK_TEXT, ago_s=60.0)
    shell = home_shell(desk=True)

    page = _open_home(shell, ui_times)
    home = _home(page)
    expect(home.locator("moxi-deskseed-tools")).to_be_attached()
    button = home.get_by_role("button", name="2 need you")
    expect(button).to_be_visible()
    expect(_count(page)).not_to_contain_text("couldn't read")
    button.click()
    needs = _needs(page)
    expect(needs.locator("[data-item]")).to_have_count(2)

    def fail_read(route: Any) -> None:
        route.fulfill(status=500, content_type="application/json", body='{"error": "unavailable"}')

    page.route("**/m/comms/api/mail", fail_read)
    page.route("**/m/comms/api/mail-state", fail_read)
    roster_kit.show_tab(page)

    expect(_count(page)).to_contain_text("couldn't read Comms")
    unread_link = home.get_by_role("link", name=re.compile("couldn't read Comms"))
    expect(unread_link).to_have_attribute("href", "/m/ui/modules")
    # The last good items stay under the count line while the reads fail.
    expect(button).to_be_visible()
    expect(needs.locator("[data-item]")).to_have_count(2)
    expect(needs.locator(f"[data-item='name/{UNRUN_NAME}'] .title")).to_have_text("main")
    expect(needs.locator(f"[data-item='ask/{unkept_id}'] .title")).to_have_text("planner")
    _expect_no_message_text(page, ui_times, MAIL_TEXT, ASK_TEXT)
    ui_times.check(target=home)

    # Once comms' reads recover, the unread notice clears and the items stay.
    page.unroute("**/m/comms/api/mail")
    page.unroute("**/m/comms/api/mail-state")
    roster_kit.show_tab(page)
    expect(_count(page)).not_to_contain_text("couldn't read")
    expect(button).to_be_visible()
    expect(needs.locator("[data-item]")).to_have_count(2)


def test_without_a_seeded_desk_home_shows_comms_one_line_at_desk_and_390_px(
        home_shell, rig, ui_contexts, ui_times, ui_width_check):
    _send_unrun_mail(rig)
    _post_ask(rig, "planner@proj-a", ASK_TEXT, ago_s=60.0)
    shell = home_shell(desk=False)

    page = _open_home(shell, ui_times, width=1440, height=900)
    home = _home(page)
    expect(home.locator("moxi-ui-home-count")).to_have_count(0)
    line = _row_line(page, "comms.mail")
    clock_re = CLOCKS[ui_times.clock]
    expect(line).to_be_visible()
    expect(line.locator(".label")).to_have_text("Comms")
    expect(line.locator(".fact")).to_have_text("1 message waiting · main isn't running")
    expect(line.locator(".fact .heavy")).to_have_text("1 message waiting")
    expect(line.locator(".time")).to_have_text(re.compile(rf"^since (?:yesterday )?{clock_re}$"))
    expect(line).to_have_attribute("href", "/m/comms/")
    expect(home.get_by_text("nobody runs this name")).to_have_count(0)
    expect(home.get_by_text("waits for your reply")).to_have_count(0)
    _expect_no_message_text(page, ui_times, MAIL_TEXT, ASK_TEXT)
    ui_times.check(target=home)

    # At 390 px Home keeps comms' one line, with label and time on the first line and the
    # fact wrapped under them, and no horizontal overflow.
    page.set_viewport_size({"width": 390, "height": 844})
    expect(page.locator("#moxi-pages")).to_be_hidden()
    expect(home.locator("moxi-ui-home-count")).to_have_count(0)
    expect(line).to_be_visible()
    expect(line.locator(".fact")).to_have_text("1 message waiting · main isn't running")
    label, when, fact = line.evaluate(
        """(row) => [".label", ".time", ".fact"].map((selector) => {
            const cell = row.querySelector(selector);
            return cell?.getClientRects().length ? cell.getBoundingClientRect().toJSON() : null;
        })"""
    )
    assert label is not None and when is not None and fact is not None
    assert label["y"] == when["y"] and fact["y"] >= label["y"] + label["height"]
    assert page.evaluate("() => document.documentElement.scrollWidth <= window.innerWidth")
    _expect_no_message_text(page, ui_times, MAIL_TEXT, ASK_TEXT)
    ui_times.check(target=home)
    ui_width_check(page)
