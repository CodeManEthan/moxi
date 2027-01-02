"""Home's Projects row and the Projects page's picture test, in a real shell.

A seeded module declares a `tools` stand-in so the shell's desk layout switches on; the
tests verify:
- the Projects row shows projects ordered by last activity, as many as fit one row, with
  `All N projects` and `Add project`, and no heading promising pins;
- clicking a tile opens `/m/projects/open/<key>`, including an odd key and a project that
  was removed after Home loaded;
- `Add project` opens the add dialog on a new folder: with no projects folder set it asks
  for one, says a parent that isn't there is made too, saves it with `Make this my
  default`, and makes the named folder in it with its Git repo, a project that then
  appears first in the row; a new folder with files in it stops the add and `Use that
  folder` goes over to the folder with the lead kept; a name with a space and a taken name
  say so; a question asked yes or no with a suggestion is a tick box; a folder you have
  that is missing sends nothing until `Make it`, which shows the questions for a made
  folder first and makes it with its Git repo, and one that didn't answer goes ahead; the
  lead box under the name holds the name and `-lead` until typed in, a cleared one stays
  empty, a press right after the name is typed sends nothing until the prefilled lead's
  questions show, that press keeps the first question's focus until the question is drawn
  (the draw landing after the press's update, or the questions' route moving and coming
  back) and gives it up when someone moves the focus, types, closes the form or the
  questions on screen are for a different ask, and a lead cleared while its read is out
  drops them;
- `Browse` in the dialog lists the folders under the home folder, folders alone with hidden
  ones left out and names that differ by case alone kept apart, opens a folder and goes
  back up its path, and `Use this folder` fills the parent box; it works by
  keyboard inside the one dialog, Escape shutting the panel alone, and its roots line, a
  gone root, a long list's count and long names clip no text at any width;
- an install with no projects shows `No projects yet` and `Add project`;
- a failed `/api/projects` read adds `couldn't read Projects` to Home's count line until
  a good read arrives;
- without a `tools` component, Home keeps its rows frame unchanged;
- no text is clipped at 390, 1280, 1440 or 1920 px;
- render tests shoot the Projects page and Home with a pinned project;
- a project pinned in the list stands first on the row, after a reload and from another
  tab, a pin of a removed project draws nothing, Home asks for no pin route, a change of
  the pins with Home open asks none of the row's routes, the list with
  a long name clips no text, and the phone shows no control.
"""

from __future__ import annotations

import collections
import json
import re
import subprocess
import sys
import textwrap
import time
from datetime import datetime
from pathlib import Path
from urllib.parse import parse_qs, urlsplit
from zoneinfo import ZoneInfo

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


def _noon_after_the_seed(zone: str | None) -> float:
    """Noon of Dec 31, 2026 in `zone` (the process's own when None): the page's clock for
    the seeded days, which the page words without their year only in that year."""
    there = datetime(2026, 12, 31, 12, tzinfo=None if zone is None else ZoneInfo(zone))
    return there.timestamp()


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


#: A stand-in launcher module serving `/api/running` and `/api/launches` from a JSON file
#: written by the test in its state directory (`feed.json`).
FAKE_LAUNCHER_MODULE = textwrap.dedent('''\
    INTERFACES = frozenset()
    SUMMARY = "A stand-in launcher for Home Projects row tests."
    OPTIONAL = {}
    GATED = {}
    INTERNAL_ENV = {}
    PAGE = "fake_launcher.page:PAGE"
    COMPONENTS = {}
''')

FAKE_LAUNCHER_PAGE = textwrap.dedent('''\
    import json
    import os
    from pathlib import Path
    from moxi import modules

    _ui = modules.load("ui", interface=3)
    lb = _ui.api.loopback
    Out, Field = lb.Out, lb.Field

    WHERE = Out("table", items={"target": Out("string"),
                                "slot": Out("string", nullable=True),
                                "project_key": Out("string", nullable=True),
                                "folder": Out("string")})
    ACTIVITY = Out("table", nullable=True, items={"at": Out("string"),
                                                  "by": Out("string", nullable=True),
                                                  "text": Out("string", nullable=True)})
    SESSION = Out("table", items={"request_id": Out("string"), "where": WHERE,
                                  "started_at": Out("string"), "activity": ACTIVITY})
    RUNNING = {"state": Out("string"), "detail": Out("string", nullable=True),
               "count": Out("int"), "sessions": Out("list", items=SESSION)}
    LAUNCH = Out("table", items={"request_id": Out("string"), "created_at": Out("string"),
                                 "project_key": Out("string", nullable=True),
                                 "state": Out("string")})
    LAUNCHES = {"state": Out("string"), "detail": Out("string", nullable=True),
                "launches": Out("list", items=LAUNCH)}

    def _feed():
        path = Path(os.environ["XDG_STATE_HOME"]) / "fake-launcher.json"
        if not path.exists():
            return {"running": {"state": "up", "detail": None, "count": 0, "sessions": []},
                    "launches": {"state": "up", "detail": None, "launches": []}}
        return json.loads(path.read_text(encoding="utf-8"))

    def read_running(call):
        return _feed()["running"]

    def read_launches(call):
        return _feed()["launches"]

    PAGE = lb.Page(
        assets="web",
        routes=(
            lb.Route("/api/running", "read", "fake_launcher.page:read_running",
                     returns=RUNNING, gateway=True),
            lb.Route("/api/launches", "read", "fake_launcher.page:read_launches",
                     query={"limit": Field("int", required=False, max=200)},
                     returns=LAUNCHES),
        ),
    )
''')


def _install_fake_launcher(site: Path) -> Path:
    """Install the stand-in `launcher` module into `site`."""
    pkg = site / "fake_launcher"
    (pkg / "web").mkdir(parents=True, exist_ok=True)
    (pkg / "__init__.py").write_text("", encoding="utf-8")
    (pkg / "module.py").write_text(FAKE_LAUNCHER_MODULE, encoding="utf-8")
    (pkg / "page.py").write_text(FAKE_LAUNCHER_PAGE, encoding="utf-8")
    # Moxi takes the module `launcher` only from a distribution named moxi-launcher.
    info = site / "moxi_launcher-0.1.0.dist-info"
    info.mkdir(exist_ok=True)
    (info / "METADATA").write_text("Metadata-Version: 2.1\nName: moxi-launcher\nVersion: 0.1.0\n",
                                   encoding="utf-8")
    (info / "entry_points.txt").write_text("[moxi.modules]\nlauncher = fake_launcher.module\n",
                                           encoding="utf-8")
    return site


def _desk_options(site: Path, *, with_fixture: bool = False, with_launcher: bool = False) -> dict:
    opts = kit.options(site, with_fixture=with_fixture)
    _install_desk(site)
    if with_launcher:
        _install_fake_launcher(site)
        opts["leave_out"] = [name for name in opts["leave_out"] if name != "launcher"]
        _keep_site_launcher(site)
    return opts


#: Appended to the kit's `sitecustomize.py` when the stand-in launcher is installed: the
#: environment's own moxi-launcher stays hidden, and the stand-in in this directory, of
#: the same name, is found.
_KEEP_SITE_LAUNCHER = '''

from pathlib import Path as _Path

_SITE = _Path(__file__).resolve().parent


def _found_here(cls, **kwargs):
    for dist in _discover(**kwargs):
        name = (dist.name or "").lower().replace("_", "-")
        where = getattr(dist, "_path", None)
        if name == "moxi-launcher":
            if where is not None and _Path(str(where)).resolve().parent == _SITE:
                yield dist
        elif name not in HIDDEN:
            yield dist


Distribution.discover = classmethod(_found_here)
'''


def _keep_site_launcher(site: Path) -> None:
    hide = site / "sitecustomize.py"
    hide.write_text(hide.read_text(encoding="utf-8") + _KEEP_SITE_LAUNCHER, encoding="utf-8")


def _write_launcher_feed(shell, *, sessions: list[dict], launches: list[dict]) -> None:
    path = Path(shell.env["XDG_STATE_HOME"]) / "fake-launcher.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    data = {
        "running": {"state": "up", "detail": None, "count": len(sessions), "sessions": sessions},
        "launches": {"state": "up", "detail": None, "launches": launches},
    }
    path.write_text(json.dumps(data), encoding="utf-8")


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


@pytest.fixture(scope="module")
def launcher_desk_shell(ui_shells, tmp_path_factory):
    shell = ui_shells(**_desk_options(tmp_path_factory.mktemp("desk-launcher"),
                                      with_launcher=True))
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
    page.clock.set_fixed_time(_noon_after_the_seed(ui_times.zone))
    launcher_reqs: list[str] = []
    page.on("request", lambda req: launcher_reqs.append(req.url) if "/m/launcher/" in req.url else None)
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
        re.compile(r"^added Dec 2[234]$"))
    assert launcher_reqs == []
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


def _add_dialog(page):
    section = _row_section(page)
    section.get_by_role("button", name="Add project", exact=True).click()
    dialog = section.locator('[data-part="add-dialog"]')
    expect(dialog).to_be_visible()
    add = dialog.locator("moxi-projects-add")
    expect(add.locator("form")).to_have_attribute("data-state", "up")
    return dialog, add


def _git_name(shell) -> None:
    (kit.home(shell) / ".gitconfig").write_text(
        "[user]\n\tname = Pat Example\n\temail = pat@example.com\n", encoding="utf-8")


@pytest.fixture
def bare_shell(ui_shells, tmp_path):
    """A desk shell of its own, with no projects folder set, whose Git has a name and email."""
    shell = ui_shells(**_desk_options(tmp_path / "bare"))
    kit.record_terminal(shell)
    _git_name(shell)
    _seed_timed(shell)
    return shell


def test_add_project_from_home_makes_the_named_root_in_the_parent_and_updates_the_row(
        bare_shell, ui_contexts, ui_press):
    page = ui_contexts(bare_shell, viewport={"width": 1440, "height": 900}).pages[0]
    page.goto("/m/ui/")
    dialog, add = _add_dialog(page)
    section = _row_section(page)
    parent = add.get_by_label("Where it goes", exact=True)
    name = add.get_by_label("Name", exact=True)
    press = add.get_by_role("button", name="Add project", exact=True)
    expect(add.get_by_role("radio", name=re.compile(r"A new folder"))).to_be_checked()
    expect(parent).to_be_focused()
    # With no projects folder set the box is empty, and the add waits for one.
    expect(parent).to_have_value("")
    expect(add.locator('[data-line="parent"]')).to_have_text("Pick the folder your projects live in.")
    name.fill("robotics")
    expect(press).to_be_disabled()
    # A parent that isn't there will be made too.
    parent.fill("~/code/new-place")
    expect(add.locator('[data-line="parent"]')).to_have_text(
        "That folder doesn't exist yet. It will be made too.")
    expect(add.locator('[data-line="makes"]')).to_have_text(
        "Makes ~/code/new-place/robotics, with a Git repo in it.")
    expect(add.get_by_text("The folder's name, and what Moxi calls the project.")).to_be_visible()
    # Make this my default saves the setting and adds no project.
    add.get_by_role("button", name="Make this my default").click()
    expect(add.locator('[data-line="default"]')).to_have_text(
        "Saved. New projects start in this folder.")
    assert not (kit.home(bare_shell) / "code" / "new-place").exists()
    expect(section.locator('[data-action="all"]')).to_have_text("All 5 projects")

    expect(press).to_be_enabled()
    ui_press(press)
    expect(dialog).to_have_count(0)
    expect(section.locator('[data-action="all"]')).to_have_text("All 6 projects")
    expect(section.locator("a.pj").first).to_have_attribute("data-project", "robotics")
    made = kit.home(bare_shell) / "code" / "new-place" / "robotics"
    assert (made / ".git").is_dir()
    first = subprocess.run(["git", "-C", str(made), "log", "--format=%s"], capture_output=True,
                           text=True, check=True, env=bare_shell.env)
    assert first.stdout.strip() == "First commit"
    added = store.write(lambda conn: store.project(conn, "robotics"), where=store.path(bare_shell.env))
    assert added.root == str(made)

    # The next form starts in the saved folder, with nothing to save.
    _dialog, add = _add_dialog(page)
    expect(add.get_by_label("Where it goes", exact=True)).to_have_value("~/code/new-place")
    expect(add.get_by_role("button", name="Make this my default")).to_have_count(0)
    add.get_by_label("Where it goes", exact=True).fill("~/code")
    expect(add.get_by_role("button", name="Make this my default")).to_be_visible()
    add.get_by_label("Where it goes", exact=True).fill("code")
    expect(add.get_by_role("button", name="Make this my default")).to_have_count(0)


def test_a_new_root_with_files_in_it_stops_and_use_that_one_goes_over(desk_shell, desk_page):
    code = kit.home(desk_shell) / "code"
    (code / "has-files").mkdir(parents=True, exist_ok=True)
    (code / "has-files" / "notes.txt").write_text("kept", encoding="utf-8")
    (code / "left-empty").mkdir(parents=True, exist_ok=True)
    _dialog, add = _add_dialog(desk_page)
    press = add.get_by_role("button", name="Add project", exact=True)
    add.get_by_label("Where it goes", exact=True).fill("~/code")
    add.get_by_label("Lead agent", exact=True).fill("kept-lead")
    # An empty folder is taken as a new one.
    add.get_by_label("Name", exact=True).fill("left-empty")
    expect(press).to_be_enabled()
    expect(add.locator('[data-line="filled"]')).to_have_count(0)
    add.get_by_label("Name", exact=True).fill("has-files")
    filled = add.locator('[data-line="filled"]')
    expect(filled).to_contain_text("~/code/has-files is there already, with files in it.")
    expect(press).to_be_disabled()
    filled.get_by_role("button", name="Use that folder").click()
    expect(add.get_by_role("radio", name=re.compile(r"One I already have"))).to_be_checked()
    expect(add.get_by_label("Its folder", exact=True)).to_have_value("~/code/has-files")
    expect(add.get_by_label("Lead agent", exact=True)).to_have_value("kept-lead")
    expect(add.locator('[data-line="name"]')).to_have_text("Moxi will call it has-files.")
    expect(press).to_be_enabled()


def test_a_new_roots_name_that_cant_be_used_or_is_taken_says_so(desk_shell, desk_page):
    _dialog, add = _add_dialog(desk_page)
    press = add.get_by_role("button", name="Add project", exact=True)
    name = add.get_by_label("Name", exact=True)
    add.get_by_label("Where it goes", exact=True).fill("~/code")
    name.fill("my robots")
    expect(add.locator('[data-line="name"]')).to_have_text(
        "Use letters, digits, '.', '_' and '-', and start with a letter or digit.")
    expect(press).to_be_disabled()
    name.fill("Delta.Web")
    expect(add.locator('[data-line="name"]')).to_have_text("That name is taken.")
    name.fill("free-name")
    expect(add.locator('[data-line="name"]')).to_have_count(0)
    expect(press).to_be_enabled()


@pytest.fixture
def questions_shell(ui_shells, tmp_path):
    shell = ui_shells(**_desk_options(tmp_path / "questions", with_fixture=True))
    kit.record_terminal(shell)
    kit.seed(shell)
    kit.asks(shell)
    return shell


def _open_home_add(page, *, root: str = f"~/{kit.LOOSE}"):
    page.goto("/m/ui/")
    _row_section(page).get_by_role("button", name="Add project", exact=True).click()
    dialog = page.get_by_role("dialog", name="Add a project")
    dialog.get_by_role("radio", name=re.compile(r"One I already have")).check()
    if root:
        dialog.get_by_label("Its folder", exact=True).fill(root)
        expect(dialog.locator('[data-line="name"]')).to_have_text(
            f"Moxi will call it {root.rsplit('/', 1)[-1]}.")
    dialog.get_by_role("button", name="More settings").click()
    return dialog


@pytest.mark.parametrize("gesture", ["enter", "click"])
def test_home_add_waits_for_the_typed_leads_questions(questions_shell, ui_contexts, gesture, ui_press):
    page = ui_contexts(questions_shell).pages[0]
    dialog = _open_home_add(page)
    lead = dialog.get_by_label("Lead agent", exact=True)
    add = dialog.get_by_role("button", name="Add project", exact=True)
    held = []
    posts = []

    def hold(route):
        if "lead=fern-lead" in route.request.url:
            held.append(route)
        else:
            route.continue_()

    def record_add(request):
        if request.method == "POST" and request.url.endswith("/m/projects/api/add"):
            posts.append(request.post_data_json)

    page.route("**/m/projects/api/questions?*", hold)
    page.on("request", record_add)
    with page.expect_request(lambda req: "/api/questions?" in req.url and "lead=fern-lead" in req.url):
        lead.fill("fern-lead")
        if gesture == "enter":
            lead.press("Enter")
        else:
            add.click()
    # The request is seen before its route's handler runs: wait for the handler to hold it.
    for _ in range(400):
        if held:
            break
        page.wait_for_timeout(25)
    pending = held[0]
    assert "key=finch-scripts" in pending.request.url
    assert posts == []
    pending.continue_()
    first = dialog.get_by_label("Set up how fern-lead starts?")
    expect(first).to_be_focused()
    # Asked yes or no with a suggested answer, it is a tick box, ticked.
    expect(first).to_have_attribute("type", "checkbox")
    expect(first).to_be_checked()
    assert posts == []
    assert kit.answers(questions_shell) == []

    warning = dialog.get_by_label("When should fern-lead be warned about context?")
    expect(warning).to_have_value("30%")
    warning.select_option("40%")
    ui_press(add)
    expect(page.get_by_role("dialog", name="Add a project")).to_have_count(0)
    assert len(posts) == 1
    assert posts[0]["lead"] == "fern-lead"
    assert posts[0]["answers"][:3] == ["fixture.start=yes", "fixture.warning=40%",
                                      "fixture.relaunch=yes"]
    assert ["finch-scripts", "warning", "40%"] in kit.answers(questions_shell)


@pytest.mark.parametrize("unavailable", ["failed-read", "default-folder"])
def test_home_add_lists_lead_questions_it_could_not_ask(
        questions_shell, ui_contexts, unavailable, ui_press):
    page = ui_contexts(questions_shell).pages[0]
    if unavailable == "default-folder":
        (kit.home(questions_shell) / "code" / "default-fern").mkdir()
        dialog = _open_home_add(page, root="")
        dialog.get_by_label("A different name in Moxi (optional)").fill("default-fern")
    else:
        dialog = _open_home_add(page)
        page.route("**/m/projects/api/questions?*", lambda route: route.fulfill(status=500, json={}))
    dialog.get_by_label("Lead agent", exact=True).fill("fern-lead")
    ui_press(dialog.get_by_role("button", name="Add project", exact=True))
    expect(dialog.get_by_role("status")).to_contain_text(
        "Not asked: fixture asks: Set up how fern-lead starts?")
    assert kit.answers(questions_shell) == []


def test_home_add_of_a_missing_root_stops_is_made_and_shows_its_new_questions_first(
        questions_shell, ui_contexts, ui_press):
    _git_name(questions_shell)
    page = ui_contexts(questions_shell).pages[0]
    posts = []
    page.on("request", lambda request: posts.append(request.post_data_json)
            if request.method == "POST" and request.url.endswith("/m/projects/api/add") else None)
    dialog = _open_home_add(page, root="~/code/projcts-robotics")
    path_box = dialog.get_by_label("Its folder", exact=True)
    missing = dialog.locator('[data-line="missing"]')
    press = dialog.get_by_role("button", name="Add project", exact=True)
    expect(missing).to_have_text(re.compile(r"~/code/projcts-robotics\s*That folder doesn't exist\. Make it\?"))
    # A press sends nothing: the focus goes to Make it.
    make = missing.get_by_role("button", name="Make it")
    for gesture in ("enter", "click"):
        path_box.focus()
        if gesture == "enter":
            path_box.press("Enter")
        else:
            ui_press(press)
        expect(make).to_be_focused()
    assert posts == []

    # Make it goes through the same press: the questions for a made folder show first.
    with page.expect_request(lambda req: "/api/questions?" in req.url and "create=true" in req.url):
        make.click()
    readme = dialog.get_by_label("Put a README in the new folder?")
    expect(readme).to_be_visible()
    expect(readme).not_to_be_checked()
    expect(dialog.locator("[data-question]").first).to_be_focused()
    expect(missing).to_have_text(re.compile(r"It will be made, with a Git repo in it\."))
    assert posts == []

    # A changed path takes the mark off.
    path_box.fill("~/code/projcts-robots")
    expect(missing).to_contain_text("That folder doesn't exist. Make it?")
    expect(readme).to_have_count(0)
    path_box.fill("~/code/projcts-robotics")
    missing.get_by_role("button", name="Make it").click()
    expect(readme).to_be_visible()
    readme.check()
    ui_press(press)
    expect(page.get_by_role("dialog", name="Add a project")).to_have_count(0)
    assert len(posts) == 1
    assert posts[0]["create"] is True and posts[0]["root"] == "~/code/projcts-robotics"
    assert "fixture.readme=yes" in posts[0]["answers"]
    made = kit.home(questions_shell) / "code" / "projcts-robotics"
    assert (made / ".git").is_dir()
    assert ["projcts-robotics", "readme", "yes"] in kit.answers(questions_shell)


def test_home_add_of_a_root_that_didnt_answer_goes_ahead_as_it_is(desk_shell, desk_page, ui_press):
    where = str(kit.home(desk_shell) / "code" / "slow-disk")

    def slow(route) -> None:
        route.fulfill(status=200, json={"path": where, "exists": None, "has_git": None, "is_empty": None,
                                        "project": None, "how": None, "key": "slow-disk", "taken": False})

    desk_page.route("**/m/projects/api/folder?*", slow)
    try:
        _dialog, add = _add_dialog(desk_page)
        add.get_by_role("radio", name=re.compile(r"One I already have")).check()
        add.get_by_label("Its folder", exact=True).fill(where)
        expect(add.locator('[data-line="name"]')).to_have_text("Moxi will call it slow-disk.")
        with desk_page.expect_request(lambda req: req.method == "POST" and req.url.endswith("/api/add")) as sent:
            ui_press(add.get_by_role("button", name="Add project", exact=True))
        assert "create" not in sent.value.post_data_json
        expect(add.locator('[data-line="missing"]')).to_have_count(0)
    finally:
        desk_page.unroute("**/m/projects/api/folder?*")


def test_the_lead_box_follows_the_name_until_typed_in_and_a_cleared_one_stays_empty(desk_page):
    _dialog, add = _add_dialog(desk_page)
    name = add.get_by_label("Name", exact=True)
    lead = add.get_by_label("Lead agent", exact=True)
    expect(add.get_by_text("The agent in charge of it. Clear this for a project with no lead.")).to_be_visible()
    # No name yet: no lead.
    expect(lead).to_have_value("")
    name.fill("robotics")
    expect(lead).to_have_value("robotics-lead")
    name.fill("robots")
    expect(lead).to_have_value("robots-lead")
    add.get_by_role("button", name=re.compile(r"More settings")).click()
    other = add.get_by_label("A different name in Moxi (optional)")
    other.fill("bots")
    expect(lead).to_have_value("bots-lead")
    other.fill("")
    expect(lead).to_have_value("robots-lead")
    name.fill("")
    expect(lead).to_have_value("")
    # A typed lead stays, whatever the name becomes.
    name.fill("robotics")
    lead.fill("chief")
    name.fill("robots")
    expect(lead).to_have_value("chief")
    # A cleared one stays empty, and none comes back.
    lead.fill("")
    name.fill("robotics")
    expect(lead).to_have_value("")
    other.fill("bots")
    expect(lead).to_have_value("")


def _hold_lead_questions(page, lead: str) -> list:
    held = []

    def hold(route) -> None:
        if f"lead={lead}" in route.request.url:
            held.append(route)
        else:
            route.continue_()

    page.route("**/m/projects/api/questions?*", hold)
    return held


def _held(page, held: list) -> None:
    """Waits for the route's handler to hold a request it has seen."""
    for _ in range(400):
        if held:
            return
        page.wait_for_timeout(25)
    raise AssertionError("no questions request was held")


def _hold_every_question(page) -> dict:
    """Holds every questions read until `release` lets the ones already held continue."""
    gate = {"holding": True, "held": []}

    def handle(route) -> None:
        if gate["holding"]:
            gate["held"].append(route)
        else:
            route.continue_()

    page.route("**/m/projects/api/questions?*", handle)
    gate["release"] = lambda: _release_questions(gate)
    return gate


def _release_questions(gate: dict) -> None:
    gate["holding"] = False
    held = gate["held"]
    gate["held"] = []
    for route in held:
        route.continue_()


def _named_and_pressed(questions_shell, ui_contexts):
    """Opens Add project, holds the lead's questions, types the name and presses Enter.

    The press is waiting on that held read when this returns: the question is not drawn."""
    _git_name(questions_shell)
    page = ui_contexts(questions_shell).pages[0]
    page.goto("/m/ui/")
    dialog, add = _add_dialog(page)
    gate = _hold_every_question(page)
    add.get_by_label("Where it goes", exact=True).fill("~/code")
    name = add.get_by_label("Name", exact=True)
    with page.expect_request(lambda req: "/api/questions?" in req.url and "lead=robotics-lead" in req.url):
        name.fill("robotics")
    _held(page, gate["held"])
    name.press("Enter")
    return page, dialog, add, name, gate


def _hold_draws(add) -> None:
    """The next draws wait. `updateComplete` resolves while they wait, so a press that
    looks for the question at that moment finds it not drawn yet."""
    add.evaluate("""(el) => {
      const orig = el.requestUpdate.bind(el);
      el.__holdDraws = true;
      el.__deferredDraws = [];
      el.requestUpdate = function(...args) {
        if (el.__holdDraws) {
          el.__deferredDraws.push(() => orig(...args));
          return;
        }
        return orig(...args);
      };
      Object.defineProperty(el, "updateComplete", {
        configurable: true,
        get() { return Promise.resolve(true); },
      });
    }""")


def _flush_draws(page, add) -> None:
    """Waits until a draw was held and the press has run past it, then lets the draw happen."""
    for _ in range(400):
        if add.evaluate("el => (el.__deferredDraws || []).length > 0"):
            break
        page.wait_for_timeout(25)
    else:
        raise AssertionError("no draw was held")
    page.evaluate("() => new Promise((resolve) => requestAnimationFrame(() => requestAnimationFrame(resolve)))")
    expect(add.locator("[data-question]")).to_have_count(0)
    add.evaluate("""(el) => {
      el.__holdDraws = false;
      const runs = el.__deferredDraws || [];
      el.__deferredDraws = [];
      for (const run of runs) run();
    }""")


def _record_adds(page) -> list:
    posts = []
    page.on("request", lambda request: posts.append(request.post_data_json)
            if request.method == "POST" and request.url.endswith("/m/projects/api/add") else None)
    return posts


@pytest.mark.parametrize("gesture", ["enter", "click"])
@pytest.mark.parametrize("first_reply", ["folder", "questions"])
def test_a_press_reviews_questions_drawn_while_checking_the_root(
        questions_shell, ui_contexts, gesture, first_reply):
    _git_name(questions_shell)
    page = ui_contexts(questions_shell).pages[0]
    page.goto("/m/ui/")
    dialog, add = _add_dialog(page)
    root_checks = []

    def checks_root(req):
        url = urlsplit(req.url)
        path = parse_qs(url.query).get("path", [""])[0]
        return url.path == "/m/projects/api/folder" and path.replace("\\", "/") == "~/code/robotics"

    def hold_root_check(route):
        if checks_root(route.request):
            root_checks.append(route)
        else:
            route.continue_()

    page.route("**/m/projects/api/folder?*", hold_root_check)
    questions = _hold_lead_questions(page, "robotics-lead")
    posts = _record_adds(page)
    add.get_by_label("Where it goes", exact=True).fill("~/code")
    name = add.get_by_label("Name", exact=True)
    submit = add.get_by_role("button", name="Add project", exact=True)
    first = add.get_by_label("Set up how robotics-lead starts?")
    name.fill("robotics")
    expect(submit).to_be_enabled()
    if gesture == "enter":
        name.press("Enter")
    else:
        submit.click()
    _held(page, root_checks)
    _held(page, questions)
    expect(first).to_have_count(0)

    if first_reply == "folder":
        with page.expect_request_finished(checks_root):
            root_checks[0].continue_()
        expect(first).to_have_count(0)
        assert posts == []
        questions[0].continue_()
    else:
        questions[0].continue_()
        expect(first).to_be_visible()
        assert posts == []
        with page.expect_request_finished(checks_root):
            root_checks[0].continue_()

    expect(first).to_be_focused()
    expect(first).to_be_checked()
    assert posts == []
    first.uncheck()
    if gesture == "enter":
        name.press("Enter")
    else:
        submit.click()
    expect(dialog).to_have_count(0)
    assert len(posts) == 1
    assert posts[0]["root"].replace("\\", "/") == "~/code/robotics"
    assert "fixture.start=no" in posts[0]["answers"]
    assert ["robotics", "start", "no"] in kit.answers(questions_shell)


@pytest.mark.parametrize("gesture", ["enter", "click"])
def test_a_press_right_after_the_name_sends_nothing_until_the_prefilled_leads_questions_show(
        questions_shell, ui_contexts, gesture, ui_press):
    _git_name(questions_shell)
    page = ui_contexts(questions_shell).pages[0]
    page.goto("/m/ui/")
    dialog, add = _add_dialog(page)
    held = _hold_lead_questions(page, "robotics-lead")
    posts = _record_adds(page)
    add.get_by_label("Where it goes", exact=True).fill("~/code")
    name = add.get_by_label("Name", exact=True)
    with page.expect_request(lambda req: "/api/questions?" in req.url and "lead=robotics-lead" in req.url):
        name.fill("robotics")
        if gesture == "enter":
            name.press("Enter")
        else:
            add.get_by_role("button", name="Add project", exact=True).click()
    _held(page, held)
    assert "key=robotics" in held[0].request.url and "create=true" in held[0].request.url
    assert posts == []
    held[0].continue_()
    first = add.get_by_label("Set up how robotics-lead starts?")
    expect(first).to_be_focused()
    expect(first).to_be_checked()
    assert posts == []
    ui_press(add.get_by_role("button", name="Add project", exact=True))
    expect(dialog).to_have_count(0)
    assert len(posts) == 1
    assert posts[0]["lead"] == "robotics-lead" and posts[0]["root"] == "~/code/robotics"
    assert "fixture.start=yes" in posts[0]["answers"]
    assert ["robotics", "start", "yes"] in kit.answers(questions_shell)


@pytest.mark.parametrize("after_enter", ["stay", "tab"])
def test_enter_while_add_reads_the_project_list(questions_shell, ui_contexts, after_enter):
    page = ui_contexts(questions_shell).pages[0]
    page.goto("/m/ui/")
    expect(_row_section(page).get_by_role("button", name="Add project", exact=True)).to_be_visible()
    project_reads = []
    projects_route = "**/m/projects/api/projects"
    page.route(projects_route, lambda route: project_reads.append(route))
    with page.expect_request_finished(lambda req: req.url.endswith("/api/new-folder")):
        _dialog, add = _add_dialog(page)

    posts = _record_adds(page)
    add.get_by_label("Where it goes", exact=True).fill("~/code")
    name = add.get_by_label("Name", exact=True)
    submit = add.get_by_role("button", name="Add project", exact=True)
    first = add.get_by_label("Set up how robotics-lead starts?")
    name.fill("robotics")
    expect(submit).to_be_disabled()
    name.press("Enter")
    expect(name).to_be_focused()

    if after_enter == "tab":
        name.press("Tab")
        expect(add.get_by_label("Lead agent", exact=True)).to_be_focused()

    with page.expect_response(projects_route):
        (project_read,) = project_reads
        project_read.continue_()

    expect(first).to_be_checked()
    if after_enter == "tab":
        expect(add.get_by_label("Lead agent", exact=True)).to_be_focused()
    else:
        expect(first).to_be_focused()
    assert posts == []


def test_a_press_focuses_the_first_question_when_it_is_drawn_after_the_update(
        questions_shell, ui_contexts):
    page, _dialog, add, _name, gate = _named_and_pressed(questions_shell, ui_contexts)
    _hold_draws(add)
    with page.expect_response(lambda res: "/api/questions?" in res.url and "lead=robotics-lead" in res.url):
        gate["release"]()
    _flush_draws(page, add)
    first = add.get_by_label("Set up how robotics-lead starts?")
    expect(first).to_be_visible()
    expect(first).to_be_checked()
    expect(first).to_be_focused()


def test_a_press_focuses_the_first_question_when_its_route_comes_back(
        questions_shell, ui_contexts):
    page, _dialog, add, _name, gate = _named_and_pressed(questions_shell, ui_contexts)
    # The lead changes and comes back while the press waits, so the read answers stale,
    # and the same question is drawn afterwards.
    add.evaluate("(el) => { el.form = { ...el.form, lead: 'other-lead' }; }")
    expect(add.get_by_label("Lead agent", exact=True)).to_have_value("other-lead")
    add.evaluate("(el) => { el.form = { ...el.form, lead: 'robotics-lead' }; }")
    expect(add.get_by_label("Lead agent", exact=True)).to_have_value("robotics-lead")
    gate["release"]()
    first = add.get_by_label("Set up how robotics-lead starts?")
    expect(first).to_be_visible()
    expect(first).to_be_checked()
    expect(first).to_be_focused()


def test_a_press_leaves_the_focus_where_someone_moved_it(questions_shell, ui_contexts):
    _page, _dialog, add, name, gate = _named_and_pressed(questions_shell, ui_contexts)
    name.press("Shift+Tab")
    moved = add.evaluate("""el => {
      const active = el.shadowRoot && el.shadowRoot.activeElement;
      if (!active) return "";
      return active.getAttribute("name") || active.getAttribute("data-action") || "";
    }""")
    assert moved not in ("", "name")
    gate["release"]()
    expect(add.get_by_label("Set up how robotics-lead starts?")).to_be_visible()
    still = add.evaluate("""el => {
      const active = el.shadowRoot && el.shadowRoot.activeElement;
      if (!active) return "";
      return active.getAttribute("name") || active.getAttribute("data-action") || "";
    }""")
    assert still == moved


def test_a_press_leaves_the_focus_when_someone_types(questions_shell, ui_contexts):
    _page, _dialog, add, name, gate = _named_and_pressed(questions_shell, ui_contexts)
    name.press("x")
    expect(name).to_have_value("roboticsx")
    gate["release"]()
    expect(add.get_by_label("Set up how roboticsx-lead starts?")).to_be_visible()
    expect(name).to_be_focused()


def test_a_press_gives_the_focus_to_nothing_after_the_form_is_closed(questions_shell, ui_contexts):
    page, dialog, add, _name, gate = _named_and_pressed(questions_shell, ui_contexts)
    add.get_by_role("button", name="Cancel", exact=True).click()
    expect(dialog).to_have_count(0)
    button = _row_section(page).get_by_role("button", name="Add project", exact=True)
    expect(button).to_be_focused()
    with page.expect_response(lambda res: "/api/questions?" in res.url and "lead=robotics-lead" in res.url):
        gate["release"]()
    page.evaluate("() => new Promise((resolve) => requestAnimationFrame(() => requestAnimationFrame(resolve)))")
    expect(button).to_be_focused()
    expect(page.locator("[data-question]")).to_have_count(0)


def test_a_press_gives_no_focus_when_the_questions_are_for_a_different_ask(
        questions_shell, ui_contexts):
    _page, _dialog, add, name, gate = _named_and_pressed(questions_shell, ui_contexts)
    add.evaluate("(el) => { el.form = { ...el.form, lead: 'other-lead' }; }")
    expect(add.get_by_label("Lead agent", exact=True)).to_have_value("other-lead")
    gate["release"]()
    other = add.get_by_label("Set up how other-lead starts?")
    expect(other).to_be_visible()
    expect(name).to_be_focused()
    expect(other).not_to_be_focused()


def test_a_lead_cleared_while_its_questions_are_read_drops_them_and_sends_no_lead(
        questions_shell, ui_contexts, ui_press):
    page = ui_contexts(questions_shell).pages[0]
    page.goto("/m/ui/")
    _dialog, add = _add_dialog(page)
    held = _hold_lead_questions(page, "robotics-lead")
    posts = _record_adds(page)
    add.get_by_label("Where it goes", exact=True).fill("~/code")
    with page.expect_request(lambda req: "/api/questions?" in req.url and "lead=robotics-lead" in req.url):
        add.get_by_label("Name", exact=True).fill("robotics")
    _held(page, held)
    lead = add.get_by_label("Lead agent", exact=True)
    lead.fill("")
    tidy = add.get_by_label("Keep this folder tidy?")
    expect(tidy).to_be_visible()
    held[0].continue_()
    # The answer for the cleared lead comes back and is dropped.
    with page.expect_response(lambda res: "lead=robotics-lead" in res.url):
        pass
    expect(add.get_by_label("Set up how robotics-lead starts?")).to_have_count(0)
    expect(tidy).to_be_visible()
    with page.expect_request(lambda req: req.method == "POST" and req.url.endswith("/api/add")):
        ui_press(add.get_by_role("button", name="Add project", exact=True))
    assert len(posts) == 1 and "lead" not in posts[0]
    expect(add.get_by_label("Set up how robotics-lead starts?")).to_have_count(0)


@pytest.mark.render
def test_home_add_of_a_new_root_with_its_lead_renders_at_phone_and_desktop_widths(
        questions_shell, ui_contexts, ui_render, monkeypatch):
    browser = pytest.importorskip("moxi_ui.testing.browser", reason="ui is not installed")

    def open_new_root(page, _module, _route):
        page.goto("/m/ui/")
        _dialog, add = _add_dialog(page)
        add.get_by_label("Where it goes", exact=True).fill("~/code")
        add.get_by_label("Name", exact=True).fill("robotics")
        expect(add.get_by_label("Lead agent", exact=True)).to_have_value("robotics-lead")
        expect(add.locator('[data-line="makes"]')).to_have_text("Makes ~/code/robotics, with a Git repo in it.")
        expect(add.get_by_label("May robotics-lead write a handoff and relaunch?")).to_be_checked()
        expect(add.get_by_role("button", name="Make this my default")).to_be_visible()
        add.get_by_role("button", name="Add project", exact=True).scroll_into_view_if_needed()

    monkeypatch.setattr(browser, "_open_page", open_new_root)
    monkeypatch.setattr(browser, "_flip_band", lambda _page, *, show: None)
    page = ui_contexts(questions_shell, viewport={"width": 1280, "height": 900}).pages[0]
    ui_render(page, module="ui", route="#projects-add-new", fixed_text=True)


@pytest.mark.render
def test_home_add_with_lead_questions_renders_at_phone_and_desktop_widths(
        questions_shell, ui_contexts, ui_render, monkeypatch):
    browser = pytest.importorskip("moxi_ui.testing.browser", reason="ui is not installed")

    def open_home_add(page, _module, _route):
        dialog = _open_home_add(page)
        dialog.get_by_label("Lead agent", exact=True).fill("fern-lead")
        expect(dialog.get_by_label("May fern-lead write a handoff and relaunch?")).to_be_checked()
        dialog.get_by_role("button", name="Add project", exact=True).scroll_into_view_if_needed()

    def keep_band_behind_dialog(_page, *, show):
        # The open modal makes the shell's band button inert.
        return None

    monkeypatch.setattr(browser, "_open_page", open_home_add)
    monkeypatch.setattr(browser, "_flip_band", keep_band_behind_dialog)
    page = ui_contexts(questions_shell, viewport={"width": 1280, "height": 900}).pages[0]
    ui_render(page, module="ui", route="#projects-add", fixed_text=True)


def test_empty_install_shows_no_projects_yet_and_add_project(ui_shells, ui_contexts,
                                                             tmp_path_factory, ui_press):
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
    add.get_by_label("Where it goes", exact=True).fill(str(where.parent))
    add.get_by_label("Name", exact=True).fill("first-one")
    ui_press(add.get_by_role("button", name="Add project"))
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


def test_with_launcher_orders_by_running_then_launches_then_added_in_at_most_two_reads(
        launcher_desk_shell, ui_contexts, ui_times):
    ui_times.apply(launcher_desk_shell)
    _seed_timed(launcher_desk_shell, rows=(
        ("alpha-old", "code/alpha-old", "2025-11-03T12:00:00Z"),
        ("zeta-run", "code/zeta-run", "2025-10-01T12:00:00Z"),
        ("zebra-mid", "code/zebra-mid", "2026-12-10T12:00:00Z"),
        ("delta.web", "code/delta.web", "2026-12-21T12:00:00Z"),
        ("Beta_1.2", "code/beta-1-2", "2026-12-15T12:00:00Z"),
    ))
    _write_launcher_feed(
        launcher_desk_shell,
        sessions=[
            {"request_id": "r1", "where": {"target": "slot", "slot": "1",
                                           "project_key": "alpha-old", "folder": "alpha-old"},
             "started_at": "2026-12-24T10:00:00Z",
             "activity": {"at": "2026-12-24T11:30:00Z", "by": "agent", "text": "working"}},
            {"request_id": "r2", "where": {"target": "slot", "slot": "2",
                                           "project_key": "alpha-old", "folder": "alpha-old"},
             "started_at": "2026-12-24T11:00:00Z", "activity": None},
            {"request_id": "r3", "where": {"target": "slot", "slot": "3",
                                           "project_key": "zeta-run", "folder": "zeta-run"},
             "started_at": "2026-12-24T11:45:00Z", "activity": None},
        ],
        launches=[
            {"request_id": "l1", "created_at": "2026-12-23T09:00:00Z",
             "project_key": "zebra-mid", "state": "started"},
            {"request_id": "l2", "created_at": "2026-12-24T08:00:00Z",
             "project_key": "Beta_1.2", "state": "failed"},
        ],
    )
    page = ui_contexts(launcher_desk_shell, viewport={"width": 1440, "height": 900},
                       **ui_times.context_args).pages[0]
    page.clock.set_fixed_time(_noon_after_the_seed(ui_times.zone))
    launcher_reqs: list[str] = []
    page.on("request", lambda req: launcher_reqs.append(req.url) if "/m/launcher/" in req.url else None)
    page.goto("/m/ui/")
    section = _row_section(page)
    tiles = section.locator("a.pj")
    expect(tiles).to_have_count(4)
    expect(section.locator('a.pj[data-project="alpha-old"] .meta')).to_have_text("2 running")
    assert tiles.evaluate_all("els => els.map((el) => el.dataset.project)") == [
        "alpha-old", "zeta-run", "zebra-mid", "delta.web"]
    expect(section.locator('a.pj[data-project="zeta-run"] .meta')).to_have_text("1 running")
    expect(section.locator('a.pj[data-project="zebra-mid"] .meta')).to_have_text(
        re.compile(r"^last used Dec 2[234]$"))
    expect(section.locator('a.pj[data-project="delta.web"] .meta')).to_have_text(
        re.compile(r"^added Dec 2[012]$"))
    # At most two launcher reads for all five projects (never one per project).
    assert len(launcher_reqs) <= 2, launcher_reqs


def test_failed_or_old_launcher_reads_fall_back_with_no_home_error(launcher_desk_shell, ui_contexts):
    _seed_timed(launcher_desk_shell)
    page = ui_contexts(launcher_desk_shell, viewport={"width": 1440, "height": 900}).pages[0]
    page.clock.set_fixed_time(_noon_after_the_seed(None))
    page.route("**/m/launcher/api/running", lambda route: route.fulfill(status=404, body="{}"))
    page.route("**/m/launcher/api/launches*", lambda route: route.fulfill(status=500, body="{}"))
    page.goto("/m/ui/")
    section = _row_section(page)
    expect(section.locator("a.pj")).to_have_count(4)
    expect(section.locator('a.pj[data-project="delta.web"] .meta')).to_have_text(
        re.compile(r"^added Dec 2[234]$"))
    expect(section).not_to_contain_text("running")
    count = _home(page).locator("moxi-ui-home-count").get_by_test_id("count")
    expect(count).not_to_contain_text("couldn't read")


def test_add_dialog_holds_focus_on_tab_and_shift_tab_and_returns_it_on_close(desk_page):
    section = _row_section(desk_page)
    add_btn = section.get_by_role("button", name="Add project")
    add_btn.click()
    dialog = section.locator('[data-part="add-dialog"]')
    expect(dialog).to_be_visible()

    inside_dialog = """() => {
      let el = document.activeElement;
      while (el && el.shadowRoot && el.shadowRoot.activeElement) {
        el = el.shadowRoot.activeElement;
      }
      if (!el) return null;
      let node = el;
      while (node) {
        if (node.dataset && node.dataset.part === "add-dialog") {
          return el.localName + ":" + (el.getAttribute("name") || el.getAttribute("data-action") || el.textContent.trim());
        }
        node = node.parentNode || (node.getRootNode && node.getRootNode().host) || null;
      }
      return null;
    }"""

    # Tab forward past every control in the dialog; focus must never leave it.
    forward = []
    for _ in range(10):
        desk_page.keyboard.press("Tab")
        where = desk_page.evaluate(inside_dialog)
        assert where is not None, "Tab escaped the Add project dialog"
        forward.append(where)
    assert len(set(forward)) >= 4, forward

    # Shift+Tab backward past every control in the dialog; focus must never leave it.
    backward = []
    for _ in range(10):
        desk_page.keyboard.press("Shift+Tab")
        where = desk_page.evaluate(inside_dialog)
        assert where is not None, "Shift+Tab escaped the Add project dialog"
        backward.append(where)
    assert len(set(backward)) >= 4, backward

    # Escape closes and returns focus to Add project.
    desk_page.keyboard.press("Escape")
    expect(dialog).to_have_count(0)
    expect(add_btn).to_be_focused()

    # Clicking the scrim closes and returns focus to Add project.
    add_btn.click()
    expect(dialog).to_be_visible()
    box = dialog.bounding_box()
    assert box is not None
    desk_page.mouse.click(5, 5)
    expect(dialog).to_have_count(0)
    expect(add_btn).to_be_focused()


def _deep_active(page) -> dict | None:
    """The focused element inside shadow roots: its tag, `data-*` set and whether it sits in
    the Add dialog."""
    return page.evaluate("""() => {
      let el = document.activeElement;
      while (el && el.shadowRoot && el.shadowRoot.activeElement) el = el.shadowRoot.activeElement;
      if (!el) return null;
      let node = el, inside = false;
      while (node) {
        if (node.dataset && node.dataset.part === "add-dialog") inside = true;
        node = node.parentNode || (node.getRootNode && node.getRootNode().host) || null;
      }
      return { tag: el.localName, data: { ...el.dataset }, text: el.textContent.trim(), inside };
    }""")


def _open_browse(page):
    section = _row_section(page)
    section.get_by_role("button", name="Add project").click()
    dialog = section.locator('[data-part="add-dialog"]')
    add = dialog.locator("moxi-projects-add")
    add.get_by_role("button", name="Browse", exact=True).click()
    panel = add.locator('[data-part="browse"]')
    expect(panel).to_have_attribute("data-state", "up")
    return dialog, add, panel


def _shown_dirs(panel) -> list[str]:
    return panel.locator('[data-part="folders"] button').all_text_contents()


def test_browse_lists_dirs_and_use_fills_the_dir_and_name(desk_shell, desk_page):
    code = kit.home(desk_shell) / "code"
    for name in ("wren", ".wren-hidden"):
        (code / name).mkdir(parents=True, exist_ok=True)
    # Wren beside wren only where the disk keeps names that differ by case alone apart.
    apart = not (code / "Wren").exists()
    if apart:
        (code / "Wren").mkdir()
    (code / "wren.txt").write_text("not a folder", encoding="utf-8")
    dialog, add, panel = _open_browse(desk_page)
    crumbs = panel.locator('[data-part="crumbs"]')
    expect(crumbs).to_have_text(str(kit.home(desk_shell)))
    panel.locator(f'[data-folder="{code}"]').click()
    expect(crumbs).to_contain_text("code")
    shown = _shown_dirs(panel)
    if apart:
        assert shown.index("Wren") + 1 == shown.index("wren"), shown
    assert ".wren-hidden" not in shown and "wren.txt" not in shown
    assert shown == sorted(shown, key=lambda name: (name.casefold(), name))

    # Opening a folder, then going back up its path.
    panel.locator(f'[data-folder="{code / "wren"}"]').click()
    expect(panel.locator('[data-line="list"]')).to_have_text("No folders here.")
    panel.locator(f'[data-part="crumbs"] button[data-path="{code}"]').click()
    expect(panel.locator(f'[data-folder="{code / "wren"}"]')).to_be_visible()

    panel.locator(f'[data-folder="{code / "wren"}"]').click()
    expect(panel.locator('[data-line="list"]')).to_have_text("No folders here.")
    panel.get_by_role("button", name="Use this folder").click()
    expect(panel).to_have_count(0)
    expect(add.get_by_label("Where it goes", exact=True)).to_have_value("~/code/wren")
    expect(add.get_by_label("Name", exact=True)).to_have_value("")
    expect(add.get_by_role("button", name="Browse", exact=True)).to_be_focused()
    expect(desk_page.locator("dialog[open]")).to_have_count(1)


def test_browse_works_by_keyboard_inside_the_one_dialog(desk_shell, desk_page):
    code = kit.home(desk_shell) / "code"
    (code / "kbd-only").mkdir(parents=True, exist_ok=True)
    section = _row_section(desk_page)
    section.get_by_role("button", name="Add project").click()
    dialog = section.locator('[data-part="add-dialog"]')
    add = dialog.locator("moxi-projects-add")
    expect(add.get_by_label("Where it goes", exact=True)).to_be_focused()
    desk_page.keyboard.press("Tab")
    assert _deep_active(desk_page)["data"].get("action") == "browse"
    desk_page.keyboard.press("Enter")
    panel = add.locator('[data-part="browse"]')
    expect(panel).to_have_attribute("data-state", "up")
    expect(panel.locator('[data-part="folders"] button').first).to_be_focused()

    # Down to code by Tab and Enter, never leaving the dialog.
    for _ in range(60):
        if _deep_active(desk_page)["data"].get("folder") == str(code):
            break
        desk_page.keyboard.press("Tab")
        assert _deep_active(desk_page)["inside"], "Tab left the Add project dialog"
    desk_page.keyboard.press("Enter")
    expect(panel.locator('[data-part="crumbs"] [aria-current]')).to_have_text("code")
    expect(panel.locator('[data-part="folders"] button').first).to_be_focused()
    for _ in range(12):
        desk_page.keyboard.press("Shift+Tab")
        assert _deep_active(desk_page)["inside"], "Shift+Tab left the Add project dialog"

    # Escape shuts the panel alone and gives the focus back to Browse; a second closes the dialog.
    desk_page.keyboard.press("Escape")
    expect(panel).to_have_count(0)
    expect(dialog).to_be_visible()
    expect(add.get_by_role("button", name="Browse", exact=True)).to_be_focused()
    desk_page.keyboard.press("Escape")
    expect(dialog).to_have_count(0)


#: A Browse answer with two roots, one gone, a long list past 200 and long names, for the
#: clip check: the page server's own answer for a real folder is in test_browse.py.
LONG = "a-folder-name-long-enough-to-wrap-at-the-narrowest-width-there-is-" * 2


def _long_answer(home: str) -> dict:
    rows = [{"name": f"{i:03d}-{LONG}", "path": f"{home}/{i:03d}-{LONG}"} for i in range(200)]
    return {"roots": [{"path": home, "state": "up"}, {"path": f"/srv/{LONG}", "state": "gone"}],
            "note": None, "path": home, "root": home, "crumbs": [{"name": home, "path": home}],
            "folders": rows, "more": 41, "problem": None}


def test_browse_with_two_roots_and_a_long_list_clips_no_text(desk_shell, desk_page, ui_clip_check):
    home = str(kit.home(desk_shell))
    desk_page.route("**/m/projects/api/browse*", lambda route: route.fulfill(
        status=200, content_type="application/json", body=json.dumps(_long_answer(home))))
    try:
        _dialog, _add, panel = _open_browse(desk_page)
        roots = panel.locator('[data-part="roots"] button')
        expect(roots).to_have_count(2)
        expect(roots.nth(0)).to_have_attribute("aria-pressed", "true")
        expect(roots.nth(1)).to_contain_text("isn't there")
        expect(panel.locator('[data-part="folders"] button')).to_have_count(200)
        expect(panel.locator('[data-line="list"]')).to_have_text(
            "41 more folders aren't shown. Type the path to reach one.")
        # The open dialog covers the top line, so the band is left as it is.
        ui_clip_check(desk_page, toggle_band=False)
    finally:
        desk_page.unroute("**/m/projects/api/browse*")


def test_home_projects_row_clips_no_text_at_any_width(desk_page, ui_clip_check):
    ui_clip_check(desk_page)


# --- pins ---------------------------------------------------------------------------------

PINS = "/m/ui/api/pins"
PIN_ACT = "/m/ui/api/pin"
#: Today's order of the seeded projects on the row, newest first.
TODAY = ["delta.web", "Beta_1.2", "zebra-mid", "long-project-name-that-wraps-cleanly-across-narrow-widths",
         "alpha-old"]


def _unpin_all(shell) -> None:
    session = shell.session()
    status, value = session.get(PINS)
    assert status == 200, value
    for item in value["pins"]:
        session.post(PIN_ACT, {"act": "remove", "kind": item["kind"], "key": item["key"]})


def _pin(shell, *keys: str, kind: str = "project") -> None:
    for key in keys:
        status, value = shell.session().post(PIN_ACT, {"act": "add", "kind": kind, "key": key, "label": key})
        assert status == 200, value


def _kept(shell) -> list[tuple[str, str]]:
    status, value = shell.session().get(PINS)
    assert status == 200, value
    return [(item["kind"], item["key"]) for item in value["pins"]]


def _tile_keys(page) -> list[str]:
    return _row_section(page).locator("a.pj").evaluate_all("els => els.map((el) => el.dataset.project)")


def _expect_tiles(page, keys: list[str]) -> None:
    tiles = _row_section(page).locator("a.pj")
    expect(tiles).to_have_count(len(keys))
    for at, key in enumerate(keys):
        expect(tiles.nth(at)).to_have_attribute("data-project", key)


@pytest.fixture
def pins_page(desk_shell, ui_contexts):
    """Home's desk on `desk_shell` at 1440 px, with no pin kept, before the test and after."""
    _seed_timed(desk_shell)
    _unpin_all(desk_shell)
    page = ui_contexts(desk_shell, viewport={"width": 1440, "height": 900}).pages[0]
    yield page
    _unpin_all(desk_shell)
    _seed_timed(desk_shell)


def tab(page) -> None:
    """Moves the focus on by the key ui's test kit presses for the page's engine and system."""
    pytest.importorskip("moxi_ui.testing.browser", reason="ui is not installed").tab(page)


def _list_row(page, key: str):
    return page.locator(f'#moxi-panel > moxi-projects-page moxi-ui-row[data-key="{key}"]')


def test_a_project_pinned_in_the_list_stands_first_on_home_after_a_reload(desk_shell, pins_page):
    page = pins_page
    page.goto("/m/ui/")
    _expect_tiles(page, TODAY[:4])
    page.goto("/m/projects/")
    # By mouse: the row doesn't open.
    alpha = _list_row(page, "alpha-old")
    alpha.locator('[data-line="folder"]').hover()
    alpha.get_by_role("button", name="Pin alpha-old", exact=True).click()
    expect(alpha.get_by_role("button", name="Unpin alpha-old", exact=True)).to_be_focused()
    expect(alpha).not_to_have_attribute("open", "")
    # By keyboard, from the row before: the row doesn't open either.
    zebra = _list_row(page, "zebra-mid")
    _list_row(page, "long-project-name-that-wraps-cleanly-across-narrow-widths").get_by_role(
        "button", name=re.compile("^Open long-project")).focus()
    tab(page)
    expect(zebra.get_by_role("button", name="Pin zebra-mid", exact=True)).to_be_focused()
    page.keyboard.press("Enter")
    expect(zebra.get_by_role("button", name="Unpin zebra-mid", exact=True)).to_be_focused()
    expect(zebra).not_to_have_attribute("open", "")
    assert _kept(desk_shell) == [("project", "alpha-old"), ("project", "zebra-mid")]
    page.goto("/m/ui/")
    _expect_tiles(page, ["alpha-old", "zebra-mid", "delta.web", "Beta_1.2"])
    expect(_row_section(page)).not_to_contain_text("Pinned")
    page.reload()
    _expect_tiles(page, ["alpha-old", "zebra-mid", "delta.web", "Beta_1.2"])
    # Unpinned, the row goes back.
    page.goto("/m/projects/")
    _list_row(page, "alpha-old").get_by_role("button", name="Unpin alpha-old", exact=True).click()
    expect(_list_row(page, "alpha-old").get_by_role("button", name="Pin alpha-old", exact=True)).to_be_focused()
    _list_row(page, "zebra-mid").get_by_role("button", name="Unpin zebra-mid", exact=True).click()
    page.goto("/m/ui/")
    _expect_tiles(page, TODAY[:4])


def test_a_pin_from_another_tab_moves_the_tile_at_once_and_its_focus_stays(desk_shell, pins_page):
    page = pins_page
    page.goto("/m/ui/")
    _expect_tiles(page, TODAY[:4])
    tile = _row_section(page).locator('a.pj[data-project="zebra-mid"]')
    tile.focus()
    other = page.context.new_page()
    other.goto("/m/projects/")
    _list_row(other, "zebra-mid").get_by_role("button", name="Pin zebra-mid", exact=True).click()
    expect(_list_row(other, "zebra-mid").get_by_role("button", name="Unpin zebra-mid", exact=True)).to_be_attached()
    _expect_tiles(page, ["zebra-mid", "delta.web", "Beta_1.2", "long-project-name-that-wraps-cleanly-across-narrow-widths"])
    assert _row_section(page).evaluate("(row) => row.shadowRoot.activeElement?.dataset.project ?? null") == "zebra-mid"
    other.close()


def test_a_pin_of_a_removed_project_draws_nothing_and_stays(desk_shell, pins_page):
    _pin(desk_shell, "zebra-mid", "alpha-old")
    store.write(lambda conn: store.delete(conn, "zebra-mid"), where=store.path(desk_shell.env))
    page = pins_page
    page.goto("/m/ui/")
    _expect_tiles(page, ["alpha-old", "delta.web", "Beta_1.2",
                         "long-project-name-that-wraps-cleanly-across-narrow-widths"])
    assert _kept(desk_shell) == [("project", "zebra-mid"), ("project", "alpha-old")]


def test_more_pins_than_fit_show_the_first_pinned_and_another_kind_none(desk_shell, pins_page):
    _pin(desk_shell, "Beta_1.2")
    _pin(desk_shell, "delta.web", kind="agent")
    _pin(desk_shell, "alpha-old", "zebra-mid")
    page = pins_page
    page.set_viewport_size({"width": 600, "height": 900})
    page.goto("/m/ui/")
    _expect_tiles(page, ["Beta_1.2", "alpha-old"])


def _requests(page) -> list[str]:
    seen: list[str] = []
    page.on("request", lambda request: seen.append(f"{request.method} {request.url}"))
    return seen


def _topics(line: str) -> list[str]:
    """The topics a request to the push stream asks for, sorted."""
    query = parse_qs(urlsplit(line.split(" ", 1)[1]).query)
    return sorted(",".join(query.get("topics", [])).split(","))


#: The row's own routes: its read of the projects, and its two optional reads of launcher.
ROW_ROUTES = re.compile(r"^GET \S*/m/(projects/api/projects|launcher/api/running|launcher/api/launches)(?:\?|$)")


def _row_calls(lines: list[str]) -> collections.Counter:
    """How often each of the row's routes was asked, by route."""
    return collections.Counter(found.group(1) for found in map(ROW_ROUTES.match, lines) if found)


def test_home_opened_with_five_pins_asks_no_pin_route_and_calls_the_row_as_often(
        desk_shell, pins_page, ui_contexts):
    """Home opened with no pin and with five: no request to ui's pin routes; the same set of
    request paths; each of the row's routes asked as often; and the last push stream asks
    for the same topics, `ui.pins` once. Home's other rows and the push stream itself open
    again on their own timing, so their counts aren't compared here; a change of the pins
    with Home open is counted whole below, with launcher's routes too."""
    made, rows, streams = [], [], []
    for keys in ((), tuple(TODAY[::-1])):
        _pin(desk_shell, *keys)
        page = ui_contexts(desk_shell, viewport={"width": 1440, "height": 900}).pages[0]
        seen = _requests(page)
        page.goto("/m/ui/")
        _expect_tiles(page, list(keys[:4]) or TODAY[:4])
        page.wait_for_timeout(1500)
        assert not [line for line in seen if "/m/ui/api/pin" in line], seen
        pushed = [line for line in seen if "/m/ui/api/push" in line]
        assert pushed and _topics(pushed[-1]).count("ui.pins") == 1, pushed
        streams.append(_topics(pushed[-1]))
        made.append({line.split("?")[0] for line in seen if line not in pushed})
        rows.append(_row_calls(seen))
        page.close()
    assert made[0] == made[1], made
    assert rows[0]["projects/api/projects"] >= 1 and rows[0] == rows[1], rows
    assert streams[0] == streams[1], streams


def test_a_change_of_the_pins_with_home_open_calls_none_of_the_rows_routes(launcher_desk_shell, ui_contexts):
    """With launcher installed, five pins made while Home is open and quiet move the tiles,
    and in that time the page asks none of the row's routes, no pin route, and opens no
    push stream."""
    shell = launcher_desk_shell
    _seed_timed(shell)
    _unpin_all(shell)
    try:
        page = ui_contexts(shell, viewport={"width": 1440, "height": 900}).pages[0]
        seen = _requests(page)
        page.goto("/m/ui/")
        expect(_row_section(page).locator("a.pj").first).to_be_visible()
        settled = pytest.importorskip("moxi_ui.testing.browser", reason="ui is not installed").settled
        settled(page)
        page.wait_for_timeout(1500)
        before = len(seen)
        assert _row_calls(seen)["projects/api/projects"] >= 1, seen
        assert _row_calls(seen)["launcher/api/running"] >= 1, seen
        keys = tuple(TODAY[::-1])
        _pin(shell, *keys)
        _expect_tiles(page, list(keys[:4]))
        page.wait_for_timeout(1500)
        after = seen[before:]
        assert not _row_calls(after), after
        assert not [line for line in after if "/m/ui/api/pin" in line or "/m/ui/api/push" in line], after
    finally:
        _unpin_all(shell)


#: A new gateway server's first page reads every module's scripts: as ui's own phone tests
#: give it, up to a minute.
PHONE_FIRST_PAGE_MS = 60_000


@pytest.fixture(scope="module")
def phone_desk(tmp_path_factory):
    """A gateway-mode shell of the desk install with the seeded projects, and the bridge to
    it."""
    phone = pytest.importorskip("moxi_ui.testing.phone", reason="ui's gateway kit is not installed")
    site = _desk_options(tmp_path_factory.mktemp("desk-phone-site"))["site"]
    shell = phone.gateway_shell(tmp_path_factory.mktemp("desk-phone"), site)
    bridge = phone.PhoneBridge(shell.home, shell.gateway_port).start()
    try:
        kit.record_terminal(shell)
        _seed_timed(shell)
        yield shell, bridge, phone
    finally:
        bridge.stop()
        shell.stop()


def test_through_the_gateway_home_draws_no_pin_control_and_the_pins_stay(phone_desk, ui_browser):
    """The phone's Home seats no Projects row and the phone reaches no Projects page, so it
    shows no project and no control; the pin kept at the desk stays."""
    shell, bridge, phone = phone_desk
    wait_ms = pytest.importorskip("moxi_ui.testing", reason="ui is not installed").WAIT_MS
    settled = pytest.importorskip("moxi_ui.testing.browser", reason="ui is not installed").settled
    _unpin_all(shell)
    _pin(shell, "alpha-old")
    browser = bridge.launch(ui_browser.browser_type)
    try:
        context = browser.new_context(**phone.PhoneBridge.context_args(ui_browser.browser_type.name))
        context.set_default_timeout(wait_ms)
        page = phone.pair_page(context, shell)
        page.goto(f"{phone.ORIGIN}/m/ui/")
        expect(page.locator("moxi-ui-home")).to_be_attached()
        settled(page, wait_ms=PHONE_FIRST_PAGE_MS)
        expect(page.get_by_role("button", name=re.compile(r"^(Un)?[Pp]in "))).to_have_count(0)
        assert _kept(shell) == [("project", "alpha-old")]
    finally:
        browser.close()
        _unpin_all(shell)


#: A long key, and the list's rows with it among the seeded ones.
LONG_KEY = "a-project-name-that-runs-on-and-on-without-a-break-" * 2
LONG_ROWS = (*SEED_ROWS, (LONG_KEY, "code/long-key", "2026-12-14T12:00:00Z"))


@pytest.mark.parametrize("scheme", ["light", "dark"])
def test_the_list_with_a_long_name_and_a_pin_cuts_off_no_text(desk_shell, pins_page, ui_clip_check, scheme):
    _seed_timed(desk_shell, rows=LONG_ROWS)
    _pin(desk_shell, LONG_KEY)
    page = pins_page
    page.emulate_media(color_scheme=scheme)
    page.goto("/m/projects/")
    expect(page.get_by_role("button", name=f"Unpin {LONG_KEY}", exact=True)).to_be_attached()
    expect(page.get_by_role("button", name="Pin delta.web", exact=True)).to_be_attached()
    _list_row(page, "delta.web").locator('[data-line="folder"]').hover()
    ui_clip_check(page, widths=(390, 1280, 1920))


def _name_layout(item, control) -> tuple[list[float], float, float]:
    """The name's text lines, the space before the button, and the row's height."""
    rects = item.locator('[data-line="name"]').evaluate("""name => {
        const range = document.createRange();
        range.selectNodeContents(name);
        return Array.from(range.getClientRects(), ({top, right}) => ({top, right}));
    }""")
    button_box = control.bounding_box()
    row_box = item.bounding_box()
    assert button_box is not None and row_box is not None
    lines = sorted({rect["top"] - row_box["y"] for rect in rects})
    gap = button_box["x"] - max(rect["right"] for rect in rects)
    return lines, gap, row_box["height"]


@pytest.mark.parametrize("width", [1280, 1440, 1920])
def test_short_project_names_stay_on_one_line_as_the_pin_shows(desk_shell, pins_page, width):
    _seed_timed(desk_shell, rows=(*SEED_ROWS, ("empty-proj", "code/empty", "2026-12-20T12:00:00Z")))
    _pin(desk_shell, "zebra-mid")
    page = pins_page
    page.set_viewport_size({"width": width, "height": 900})
    page.goto("/m/projects/open/Beta_1.2")
    for key, word in (("delta.web", "Pin"), ("empty-proj", "Pin"), ("zebra-mid", "Unpin")):
        item = _list_row(page, key)
        control = item.get_by_role("button", name=f"{word} {key}", exact=True)
        expect(control).to_be_attached()
        page.mouse.move(1, 1)
        expect(control).to_have_css("opacity", "0" if word == "Pin" else "1")
        idle = _name_layout(item, control)
        item.locator('[data-line="name"]').hover()
        expect(control).to_have_css("opacity", "1")
        hovered = _name_layout(item, control)
        page.mouse.move(1, 1)
        control.focus()
        expect(control).to_be_focused()
        expect(control).to_have_css("opacity", "1")
        focused = _name_layout(item, control)
        assert len(idle[0]) == 1, (key, width, idle)
        assert idle == hovered == focused, (key, width, idle, hovered, focused)
        assert focused[1] >= 3, (key, width, focused)


def test_project_pin_shows_without_hover_and_clears_the_name(desk_shell, ui_contexts):
    page = ui_contexts(desk_shell, has_touch=True, viewport={"width": 390, "height": 844}).pages[0]
    page.goto("/m/projects/")
    item = _list_row(page, "delta.web")
    control = item.get_by_role("button", name="Pin delta.web", exact=True)
    assert page.evaluate('matchMedia("(hover: none)").matches')
    expect(control).to_have_css("opacity", "1")
    lines, gap, _ = _name_layout(item, control)
    assert len(lines) == 1 and gap >= 3, (lines, gap)


# --- render tests with data ---------------------------------------------------------------

RENDER_ROWS = (
    kit.Row("atlas", "code/atlas", "project", "builder-1", ("planner", "reviewer"),
            "notes/atlas"),
    kit.Row("kestrel", "code/kestrel", "project", "builder-2", ("reviewer",), "notes/kestrel"),
    kit.Row("empty-proj", "code/empty-proj", "project", "planner", (), "notes/empty-proj"),
    kit.Row("quill", "code/quill", "project", "builder-2", (), "notes/quill"),
)


@pytest.mark.render
def test_the_projects_page_with_data_cuts_off_no_text(ui_shells, ui_contexts, ui_render,
                                                     tmp_path_factory):
    shell = ui_shells(**kit.options(tmp_path_factory.mktemp("render-projects"),
                                    with_fixture=False))
    kit.record_terminal(shell)
    kit.seed(shell, rows=RENDER_ROWS, with_notes=False, missing=("quill",))
    _pin(shell, "kestrel")
    page = ui_contexts(shell, viewport={"width": 1280, "height": 900}).pages[0]
    page.goto("/m/projects/")
    panel = page.locator("#moxi-panel > moxi-projects-page")
    expect(panel.locator('section[data-part="list"]')).to_have_attribute("data-state", "up")
    expect(panel.locator("moxi-ui-row")).to_have_count(len(RENDER_ROWS))
    expect(panel.get_by_role("button", name="Unpin kestrel", exact=True)).to_be_attached()
    ui_render(page, module="projects", fixed_text=True)


@pytest.mark.render
def test_home_with_a_pinned_project_cuts_off_no_text(desk_shell, pins_page, ui_render):
    long_key = TODAY[3]
    _pin(desk_shell, long_key)
    page = pins_page
    page.goto("/m/ui/#projects")
    _expect_tiles(page, [long_key, *TODAY[:3]])
    ui_render(page, module="ui", route="#projects", fixed_text=True)
