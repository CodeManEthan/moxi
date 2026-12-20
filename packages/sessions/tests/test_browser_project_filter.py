"""The list's `Project` filter, in a browser, through a real shell that starts sessions' real
page server, on two installs over the same sessions:

- **full**: every module of this environment, with two projects added through projects' own
  verb. The filter line reads `Project` in `Folder`'s place; its menu lists the projects the
  sessions ran in, newest first, narrows by typing and narrows the list; the address keeps
  `project=` across a reload and drops a `folder=`; a row names where it runs by its
  project, and a folder no project holds by its folder; the Projects page's `Sessions` link
  opens the list narrowed to its project; a session's page names where it ran by its
  project, also for a session comms bound a name to. At 1280 and 390 px.
- **small**: the core, ui and sessions. The line reads `Folder` as before, a row names its
  folder, and an address's `project=` is dropped and named; a session's page names its
  folder. At 1280 and 390 px.
"""

from __future__ import annotations

import json
import re
import subprocess
import sys
import time
from pathlib import Path

import pytest
from moxi import modules
from playwright.sync_api import expect

from moxi_sessions.testing import ClaudeTranscript
from test_browser_list import changed_at, clock_pattern, count_line, env_of, filter_button, in_zone, near_words, sid

pytestmark = [pytest.mark.browser, pytest.mark.timeout(180, method="thread"),
              pytest.mark.skipif(not sys.platform.startswith("linux"),
                                 reason="sessions' page is checked in a browser on Linux; the "
                                        "Windows and macOS runs are owed")]

LIST = "#moxi-panel > moxi-sessions-page moxi-sessions-list"
SMALL = ("sessions", "ui")
ALL = 4
#: When each seeded session started, by the seeding shell's home and the session's number.
STARTED: dict[tuple[str, int], float] = {}


def _seed(shell) -> None:
    """Two projects, `atlas` at `~/code/atlas` and `kestrel` at `~/code/kestrel`, and four
    sessions: a named one in a folder under atlas, ten minutes old; one at atlas's root an
    hour old; one in kestrel two hours old; one in `~/code/loose`, which no project holds."""
    home = Path(shell.env["HOME"])
    for key in ("atlas", "kestrel"):
        root = home / "code" / key
        root.mkdir(parents=True, exist_ok=True)
        if "projects" not in shell.leave_out:
            subprocess.run([sys.executable, "-m", "moxi", "projects", "add", key, "--root", str(root)],
                           env=dict(shell.env), check=True, capture_output=True, timeout=60)
    (home / "code" / "atlas" / "ui").mkdir(exist_ok=True)
    (home / "code" / "loose").mkdir(exist_ok=True)
    claude_root = Path(shell.env["CLAUDE_CONFIG_DIR"]) / "projects"
    now = time.time()
    for n, work_dir, ago, name in ((1, "atlas/ui", 600, "fix-tooltips"), (2, "atlas", 3600, None),
                                 (3, "kestrel", 7200, None), (4, "loose", 9000, None)):
        cwd = str(home / "code" / work_dir)
        STARTED[(shell.env["HOME"], n)] = now - ago - 600
        t = ClaudeTranscript(claude_root, session_id=sid(n), cwd=cwd, project=cwd.replace("/", "-"),
                             entrypoint="cli", start=STARTED[(shell.env["HOME"], n)])
        if name is not None:
            t.title(name)
        t.user("Do the thing.", origin="human")
        t.assistant("Done.")
        changed_at(t.write(), now - ago)


@pytest.fixture(scope="module")
def installs(ui_shells, tmp_path_factory) -> dict:
    made = {}
    for name, leave_out in (("full", []), ("small", [m.name for m in modules.scan() if m.name not in SMALL])):
        shell = ui_shells(leave_out=leave_out, **env_of(tmp_path_factory.mktemp(name)))
        # Times are shown in the zone the shell's time setting names.
        in_zone(shell)
        _seed(shell)
        made[name] = shell
    return made


def _open(ui_times, shell, route: str = "", *, width: int = 1280):
    page = ui_times.context(shell).pages[0]
    page.set_viewport_size({"width": width, "height": 900})
    page.goto(f"/m/sessions/{route}")
    view = page.locator(LIST)
    expect(count_line(view)).to_be_visible()
    return page, view


def _where(view, n: int):
    return view.locator(f'moxi-ui-row[data-key="claude/{sid(n)}"]')


def _started(shell, n: int, times) -> str:
    """When session `n` started, as a row's name words it in `times`' arrangement."""
    return near_words(STARTED[(shell.env["HOME"], n)], times)


@pytest.mark.parametrize("width", [1280, 390])
def test_the_full_install_filters_by_project_and_names_each_row_by_its_project(installs, ui_contexts, ui_times,
                                                                                ui_width_check, width):
    full = installs["full"]
    page, view = _open(ui_times, full, width=width)
    expect(count_line(view)).to_have_text(f"{ALL} sessions")
    expect(view.locator('[data-part="filters"] .k')).to_have_text(["Project", "Harness", "When"])
    expect(filter_button(view, "folder")).to_have_count(0)
    # Where a row runs: its project, else its folder.
    expect(_where(view, 1).locator(".name")).to_have_text("fix-tooltips")
    expect(_where(view, 1)).to_have_attribute("where", "atlas")
    expect(_where(view, 2).locator(".name")).to_have_text(f"atlas · started {_started(full, 2, ui_times)}")
    expect(_where(view, 3).locator(".name")).to_have_text(f"kestrel · started {_started(full, 3, ui_times)}")
    expect(_where(view, 4).locator(".name")).to_have_text(f"loose · started {_started(full, 4, ui_times)}")
    ui_times.check(view)

    filter_button(view, "project").click()
    menu = view.locator('[data-menu="project"]')
    items = menu.get_by_role("menuitemradio")
    expect(items).to_have_text([re.compile("All projects"), re.compile(r"^.?atlas"), re.compile(r"^.?kestrel")])
    ui_width_check(page)
    menu.get_by_label("Narrow the projects").fill("KES")
    expect(items).to_have_text([re.compile("All projects"), re.compile("kestrel")])
    menu.get_by_label("Narrow the projects").fill("zz")
    expect(menu.locator('[data-line="projects"]')).to_have_text("No project matches.")
    menu.get_by_label("Narrow the projects").fill("")
    menu.get_by_role("menuitemradio", name="atlas").click()
    expect(count_line(view)).to_have_text(f"2 of {ALL} sessions")
    expect(filter_button(view, "project")).to_have_text(re.compile("^atlas"))
    expect(view.locator("moxi-ui-row")).to_have_count(2)
    expect(page).to_have_url(re.compile(r"/m/sessions/\?project=atlas$"))
    ui_width_check(page)

    # A reload brings the filter back from the address; Clear lets it go.
    page.reload()
    expect(count_line(view)).to_have_text(f"2 of {ALL} sessions")
    expect(filter_button(view, "project")).to_have_text(re.compile("^atlas"))
    view.get_by_role("button", name="Clear").click()
    expect(count_line(view)).to_have_text(f"{ALL} sessions")
    expect(page).to_have_url(re.compile(r"/m/sessions/$"))


def test_with_projects_an_address_work_dir_is_dropped_and_named(installs, ui_contexts, ui_times):
    _, view = _open(ui_times, installs["full"], "?folder=/work/atlas&project=kestrel")
    expect(count_line(view)).to_have_text(f"1 of {ALL} sessions")
    expect(view.locator('[data-line="address"]')).to_have_text(
        "This address held folder=/work/atlas, which the list does not take; the list is shown without it.")
    expect(_where(view, 3).locator(".name")).to_have_text(re.compile(rf"^kestrel · started .*{clock_pattern(ui_times)}$"))
    ui_times.check(view)


def test_the_projects_page_sessions_link_opens_the_list_narrowed_to_its_project(installs, ui_contexts, ui_times):
    page = ui_times.context(installs["full"]).pages[0]
    page.goto("/m/projects/open/atlas")
    link = page.locator("#moxi-panel").get_by_role("link", name="Sessions", exact=True)
    expect(link).to_be_visible(timeout=15_000)
    link.click()
    view = page.locator(LIST)
    expect(page).to_have_url(re.compile(r"/m/sessions/\?project=atlas$"))
    expect(count_line(view)).to_have_text(f"2 of {ALL} sessions")
    expect(filter_button(view, "project")).to_have_text(re.compile("^atlas"))
    expect(_where(view, 2).locator(".name")).to_have_text(re.compile(rf"^atlas · started .*{clock_pattern(ui_times)}$"))
    ui_times.check(view)


@pytest.mark.parametrize("width", [1280, 390])
def test_the_small_install_keeps_the_work_dir_filter_and_drops_a_project(installs, ui_contexts, ui_times,
                                                                         ui_width_check, width):
    small = installs["small"]
    page, view = _open(ui_times, small, "?project=atlas", width=width)
    expect(count_line(view)).to_have_text(f"{ALL} sessions")
    expect(view.locator('[data-line="address"]')).to_have_text(
        "This address held project=atlas, which the list does not take; the list is shown without it.")
    expect(view.locator('[data-part="filters"] .k')).to_have_text(["Folder", "Harness", "When"])
    expect(_where(view, 1)).to_have_attribute("where", "ui")
    expect(_where(view, 2).locator(".name")).to_have_text(f"atlas · started {_started(small, 2, ui_times)}")
    ui_times.check(view)
    filter_button(view, "folder").click()
    expect(view.locator('[data-menu="folder"]').get_by_role("menuitemradio")).to_have_count(5)
    ui_width_check(page)


@pytest.mark.skipif(not any(found.name == "comms" for found in modules.scan()), reason="comms is not installed")
@pytest.mark.parametrize("width", [1280, 390])
def test_a_named_sessions_page_names_where_it_ran_by_its_project(installs, ui_contexts, ui_times, width):
    page = ui_times.context(installs["full"]).pages[0]
    spans = [{"qualified": "builder-1@atlas", "from": time.time() - 3600, "until": None}]
    page.route("**/m/comms/api/name-of?*", lambda route: route.fulfill(
        status=200, content_type="application/json",
        body=json.dumps({"state": "up", "detail": None, "spans": spans})))
    page.set_viewport_size({"width": width, "height": 900})
    page.goto(f"/m/sessions/claude/{sid(1)}")
    top = page.locator("#moxi-panel > moxi-sessions-page").locator('[data-part="head"]')
    expect(top.locator('[data-line="name"]')).to_have_text("builder-1@atlas")
    expect(top.locator('[data-line="where"]')).to_have_text("atlas")
    ui_times.check(page.locator("#moxi-panel > moxi-sessions-page"))


@pytest.mark.parametrize("width", [1280, 390])
def test_without_projects_a_sessions_page_says_where_it_ran_by_its_path(installs, ui_contexts, ui_times, width):
    page = ui_times.context(installs["small"]).pages[0]
    page.set_viewport_size({"width": width, "height": 900})
    page.goto(f"/m/sessions/claude/{sid(1)}")
    top = page.locator("#moxi-panel > moxi-sessions-page").locator('[data-part="head"]')
    expect(top.locator('[data-line="name"]')).to_have_text("fix-tooltips")
    expect(top.locator('[data-line="where"]')).to_have_text("ui")
    ui_times.check(page.locator("#moxi-panel > moxi-sessions-page"))
