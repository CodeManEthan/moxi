"""Home's Projects row and the Projects page's picture test, in a real shell.

A seeded module declares a `tools` stand-in so the shell's desk layout switches on; the
tests verify:
- the Projects row shows projects ordered by last activity, as many as fit one row, with
  `All N projects` and `Add project`, and no heading promising pins;
- clicking a tile opens `/m/projects/open/<key>`, including an odd key and a project that
  was removed after Home loaded;
- `Add project` opens the add dialog (with no Browse button), fills the name from the
  folder (POSIX or Windows) until typed in then never again, and adds a project that then
  appears first in the row;
- an install with no projects shows `No projects yet` and `Add project`;
- a failed `/api/projects` read adds `couldn't read Projects` to Home's count line until
  a good read arrives;
- without a `tools` component, Home keeps its rows frame unchanged;
- no text is clipped at 390, 1280, 1440 or 1920 px;
- a `@pytest.mark.render` test shoots the Projects page with data.
"""

from __future__ import annotations

import re
import sys
import textwrap
from pathlib import Path

import pytest
from playwright.sync_api import expect

import projects_page_kit as kit
from moxi_projects import store

pytestmark = [pytest.mark.browser, pytest.mark.timeout(180, method="thread"),
              pytest.mark.skipif(not sys.platform.startswith("linux"),
                                 reason="projects' Home row is checked in a browser on "
                                        "Linux; the Windows and macOS runs are owed")]

#: A minimal module whose `tools` component turns on ui's desk layout on Home.
DESK_MODULE = textwrap.dedent('''\
    INTERFACES = frozenset()
    SUMMARY = "A stand-in tools section that switches on Home's desk layout."
    OPTIONAL = {}
    GATED = {}
    INTERNAL_ENV = {}
    PAGE = "moxi_desk.page:PAGE"
    COMPONENTS = {
        "tools": {"script": "tools.js", "title": "Tools", "doc": "Desk stand-in",
                  "contract": 1, "place": "block", "home": True, "home_as": "tools",
                  "order": 10},
    }
''')

DESK_PAGE = textwrap.dedent('''\
    from moxi import modules

    _ui = modules.load("ui", interface=3)
    lb = _ui.api.loopback
    PAGE = lb.Page(assets="web", routes=())
''')

DESK_JS = textwrap.dedent('''\
    class DeskTools extends HTMLElement {
      connectedCallback() {
        if (this.shadowRoot) return;
        const root = this.attachShadow({ mode: "open" });
        const box = document.createElement("div");
        box.textContent = "Nothing running";
        root.append(box);
      }
    }
    if (!customElements.get("moxi-desk-tools")) customElements.define("moxi-desk-tools", DeskTools);
''')

#: Five projects with distinct `created` times out of key order, plus an odd key.
SEED_ROWS = (
    ("alpha-old", "code/alpha-old", "2025-11-03T12:00:00Z"),
    ("delta.web", "code/delta.web", "2026-12-23T12:00:00Z"),
    ("zebra-mid", "code/zebra-mid", "2026-12-19T12:00:00Z"),
    ("Beta_1.2", "code/beta-1-2", "2026-12-21T12:00:00Z"),
    ("long-project-name-that-wraps-cleanly-across-narrow-widths", "code/long-name",
     "2026-12-15T12:00:00Z"),
)


def _install_desk(site: Path) -> Path:
    """Install the stand-in `desk` module into `site` alongside projects' hiding kit."""
    pkg = site / "moxi_desk"
    (pkg / "web").mkdir(parents=True, exist_ok=True)
    (pkg / "__init__.py").write_text("", encoding="utf-8")
    (pkg / "module.py").write_text(DESK_MODULE, encoding="utf-8")
    (pkg / "page.py").write_text(DESK_PAGE, encoding="utf-8")
    (pkg / "web" / "tools.js").write_text(DESK_JS, encoding="utf-8")
    info = site / "moxi_desk-0.1.0.dist-info"
    info.mkdir(exist_ok=True)
    (info / "METADATA").write_text("Metadata-Version: 2.1\nName: moxi-desk\nVersion: 0.1.0\n",
                                   encoding="utf-8")
    (info / "entry_points.txt").write_text("[moxi.modules]\ndesk = moxi_desk.module\n",
                                           encoding="utf-8")
    return site


def _desk_options(site: Path) -> dict:
    opts = kit.options(site, with_fixture=False)
    _install_desk(site)
    return opts


def _seed_timed(shell, rows=SEED_ROWS) -> None:
    """Seed `rows` with explicit `created` timestamps so activity order is deterministic."""
    for key, rel, _created in rows:
        (kit.home(shell) / rel).mkdir(parents=True, exist_ok=True)

    def fill(conn) -> None:
        conn.execute("DELETE FROM project_agents")
        conn.execute("DELETE FROM projects")
        for key, rel, created in rows:
            root = str(kit.home(shell) / rel)
            store.insert(conn, key=key, root=root)
            conn.execute("UPDATE projects SET created = ? WHERE key = ?", (created, key))

    store.write(fill, where=store.path(shell.env))


def _home(page):
    return page.locator("#moxi-panel > moxi-ui-page moxi-ui-home")


def _row_section(page):
    return _home(page).locator('[data-section="projects"] moxi-projects-home-projects')


@pytest.fixture(scope="module")
def desk_shell(ui_shells, tmp_path_factory):
    shell = ui_shells(**_desk_options(tmp_path_factory.mktemp("desk-projects")))
    kit.record_terminal(shell)
    _seed_timed(shell)
    return shell


@pytest.fixture
def desk_page(desk_shell, ui_contexts):
    _seed_timed(desk_shell)
    page = ui_contexts(desk_shell, viewport={"width": 1440, "height": 900}).pages[0]
    page.goto("/m/ui/")
    expect(_row_section(page).locator('[data-part="tiles"]')).to_be_visible()
    return page


# --- the Projects row on desk Home --------------------------------------------------------

def test_the_projects_row_orders_by_last_activity_and_fits_one_row(desk_shell, ui_contexts,
                                                                   ui_times):
    ui_times.apply(desk_shell)
    _seed_timed(desk_shell)
    page = ui_contexts(desk_shell, viewport={"width": 1440, "height": 900},
                       **ui_times.context_args).pages[0]
    page.clock.set_fixed_time(kit.noon(ui_times.zone))
    page.goto("/m/ui/")
    section = _row_section(page)
    expect(section.locator("h2")).to_have_text("Projects")
    expect(section).not_to_contain_text("Pinned")
    expect(section.locator('[data-action="all"]')).to_have_text("All 5 projects")
    expect(section.get_by_role("button", name="Add project")).to_be_visible()

    # At 1440 px (column 1120 px), four tiles fit on one row, newest activity first.
    tiles = section.locator("a.pj")
    expect(tiles).to_have_count(4)
    assert tiles.evaluate_all("els => els.map((el) => el.dataset.project)") == [
        "delta.web", "Beta_1.2", "zebra-mid",
        "long-project-name-that-wraps-cleanly-across-narrow-widths"]
    expect(section.locator('a.pj[data-project="delta.web"] .meta')).to_have_text(
        re.compile(r"^last used Dec 2[234]$"))
    ui_times.check(section)

    # Narrowing to 600 px fits fewer tiles on one row; narrowing to 390 px fits one.
    page.set_viewport_size({"width": 600, "height": 900})
    expect(tiles).to_have_count(2)
    page.set_viewport_size({"width": 390, "height": 844})
    expect(tiles).to_have_count(1)
    assert tiles.first.get_attribute("data-project") == "delta.web"


def test_all_projects_link_opens_the_projects_page(desk_page):
    _row_section(desk_page).locator('[data-action="all"]').click()
    expect(desk_page.locator("#moxi-panel > moxi-projects-page")).to_be_visible()
    assert desk_page.url.endswith("/m/projects/")


def test_clicking_an_odd_key_tile_opens_that_project_on_the_projects_page(desk_page):
    section = _row_section(desk_page)
    tile = section.locator('a.pj[data-project="delta.web"]')
    expect(tile).to_have_attribute("href", "/m/projects/open/delta.web")
    tile.click()
    panel = desk_page.locator("#moxi-panel > moxi-projects-page")
    expect(panel.locator('moxi-ui-row[data-key="delta.web"]')).to_have_attribute("open", "")
    assert desk_page.url.endswith("/m/projects/open/delta.web")

    # Mixed-case key with punctuation too.
    desk_page.goto("/m/ui/")
    expect(_row_section(desk_page).locator('a.pj[data-project="Beta_1.2"]')).to_be_visible()
    _row_section(desk_page).locator('a.pj[data-project="Beta_1.2"]').click()
    expect(panel.locator('moxi-ui-row[data-key="Beta_1.2"]')).to_have_attribute("open", "")
    assert desk_page.url.endswith("/m/projects/open/Beta_1.2")


def test_clicking_a_tile_whose_project_has_gone_since_opens_the_list_with_a_note(
        desk_shell, desk_page):
    tile = _row_section(desk_page).locator('a.pj[data-project="zebra-mid"]')
    expect(tile).to_be_visible()
    # Remove the project after Home already drew its tile.
    store.write(lambda conn: store.delete(conn, "zebra-mid"), where=store.path(desk_shell.env))
    tile.click()
    panel = desk_page.locator("#moxi-panel > moxi-projects-page")
    expect(panel.locator('section[data-part="list"]')).to_have_attribute("data-state", "up")
    expect(panel.locator('[data-line="unknown"]')).to_have_text("No project is named zebra-mid.")
    assert desk_page.url.endswith("/m/projects/")


def test_add_project_from_home_fills_name_from_folder_and_updates_the_row(desk_shell, desk_page):
    section = _row_section(desk_page)
    section.get_by_role("button", name="Add project").click()
    dialog = section.locator('[data-part="add-dialog"]')
    expect(dialog).to_be_visible()
    # No Browse button.
    expect(dialog.get_by_role("button", name=re.compile("Browse", re.I))).to_have_count(0)

    add = dialog.locator("moxi-projects-add")
    folder = add.get_by_label("Its folder", exact=True)
    name = add.get_by_label("Name", exact=True)
    expect(folder).to_be_focused()

    # Windows path fills its last segment.
    folder.fill(r"C:\Users\you\code\recipe-box\\")
    expect(name).to_have_value("recipe-box")

    # Switching to a real folder updates the name while untouched.
    where = kit.home(desk_shell) / "code" / "fresh-home"
    where.mkdir(parents=True, exist_ok=True)
    folder.fill(str(where))
    expect(name).to_have_value("fresh-home")

    # Typing a custom name locks it permanently for this form.
    name.fill("home-added")
    folder.fill(str(kit.home(desk_shell) / "code" / "other-place"))
    expect(name).to_have_value("home-added")
    folder.fill(str(where))
    expect(name).to_have_value("home-added")

    add.get_by_role("button", name="Add project").click()
    expect(dialog).to_have_count(0)
    expect(section.locator('[data-action="all"]')).to_have_text("All 6 projects")
    # Newly added project has the newest created time, so it stands first in the row.
    expect(section.locator("a.pj").first).to_have_attribute("data-project", "home-added")


def test_empty_install_shows_no_projects_yet_and_add_project(ui_shells, ui_contexts,
                                                             tmp_path_factory):
    shell = ui_shells(**_desk_options(tmp_path_factory.mktemp("desk-empty")))
    kit.record_terminal(shell)
    page = ui_contexts(shell, viewport={"width": 1440, "height": 900}).pages[0]
    page.goto("/m/ui/")
    section = _row_section(page)
    expect(section.locator("h2")).to_have_text("Projects")
    expect(section.locator('[data-action="all"]')).to_have_count(0)
    expect(section.locator('[data-part="empty"]')).to_contain_text("No projects yet")
    expect(section.get_by_role("button", name="Add project")).to_be_visible()

    # Adding the first project replaces the empty state with a tile.
    where = kit.home(shell) / "code" / "first-one"
    where.mkdir(parents=True, exist_ok=True)
    section.get_by_role("button", name="Add project").click()
    add = section.locator("moxi-projects-add")
    add.get_by_label("Its folder", exact=True).fill(str(where))
    expect(add.get_by_label("Name", exact=True)).to_have_value("first-one")
    add.get_by_role("button", name="Add project").click()
    expect(section.locator('[data-part="empty"]')).to_have_count(0)
    expect(section.locator('[data-action="all"]')).to_have_text("All 1 project")
    expect(section.locator('a.pj[data-project="first-one"]')).to_be_visible()


def test_failed_projects_read_marks_home_unread_until_it_recovers(desk_shell, ui_contexts):
    page = ui_contexts(desk_shell, viewport={"width": 1440, "height": 900}).pages[0]
    page.route("**/m/projects/api/projects", lambda route: route.fulfill(status=500, body="{}"))
    page.goto("/m/ui/")
    count = _home(page).locator("moxi-ui-home-count").get_by_test_id("count")
    expect(count).to_contain_text("couldn't read Projects")
    page.unroute("**/m/projects/api/projects")
    page.evaluate("document.dispatchEvent(new Event('moxi-projects-changed'))")
    expect(count).not_to_contain_text("couldn't read Projects")
    expect(_row_section(page).locator("a.pj")).to_have_count(4)


def test_without_a_tools_component_home_keeps_its_rows_frame(small_shell, ui_contexts):
    page = ui_contexts(small_shell, viewport={"width": 1440, "height": 900}).pages[0]
    page.goto("/m/ui/")
    home = _home(page)
    expect(home.get_by_text("Nothing needs you.")).to_be_visible()
    expect(home.locator('[data-section="projects"]')).to_have_count(0)


def test_home_projects_row_clips_no_text_at_any_width(desk_page, ui_clip_check):
    ui_clip_check(desk_page)


# --- render test of the Projects page with data -------------------------------------------

RENDER_ROWS = (
    kit.Row("atlas", "code/atlas", "project", "builder-1", ("planner", "reviewer"),
            "notes/atlas"),
    kit.Row("kestrel", "code/kestrel", "project", "builder-2", ("reviewer",), "notes/kestrel"),
    kit.Row("orbit", "code/orbit", "project", "planner", (), "notes/orbit"),
    kit.Row("quill", "code/quill", "project", "builder-2", (), "notes/quill"),
)


@pytest.mark.render
def test_the_projects_page_with_data_cuts_off_no_text(ui_shells, ui_contexts, ui_render,
                                                     tmp_path_factory):
    shell = ui_shells(**kit.options(tmp_path_factory.mktemp("render-projects"),
                                    with_fixture=False))
    kit.record_terminal(shell)
    kit.seed(shell, rows=RENDER_ROWS, with_notes=False, missing=("quill",))
    page = ui_contexts(shell, viewport={"width": 1280, "height": 900}).pages[0]
    page.goto("/m/projects/")
    panel = page.locator("#moxi-panel > moxi-projects-page")
    expect(panel.locator('section[data-part="list"]')).to_have_attribute("data-state", "up")
    expect(panel.locator("moxi-ui-row")).to_have_count(len(RENDER_ROWS))
    ui_render(page, module="projects")
