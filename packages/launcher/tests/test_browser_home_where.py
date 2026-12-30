"""The launcher's piece on Home in a browser, through a real shell that starts the
launcher's real page server: the piece in Home's main spot with Home's desk under it, and
the line above the box that says where the session starts: the newest place when Home
opens, the menu of places in tabs by kind (One-offs, Projects, Topics, Agents) with its
keys, search and counts, a typed folder, Scratch and a new inbox folder as the launch's
one place, a new inbox folder named from the brief and made by notes at launch, an agent
home picked with a seat preset applied, which stays, and a topic picked, a Home that never launched with no project, one and several, an
install with projects and no notes, where there is no Topics tab and no inbox folder, and
an install without projects, notes or slots, where the menu has no tabs, every place is a
folder and the button copies. The menu is looked at at desk width and at a phone's.

Every shell here runs the fake slots in slots' place and a fake `claude` first on its
`PATH`, so no launch starts a real session. No shell runs comms' daemon, so an agent
home's launch, filled with its key as its comms name, goes with that name cleared. A shell's launch log is seeded once, before a
page opens, with times far ahead of the clock, so a launch a test makes is never the
newest place.
"""

from __future__ import annotations

import json
import os
import re
import sys
from pathlib import Path

import pytest
from playwright.sync_api import expect

import launcher_page_kit as kit
from moxi_launcher import presets

_copying = pytest.importorskip("moxi_ui.testing.browser", reason="ui is not installed")

pytestmark = [pytest.mark.browser, pytest.mark.timeout(120, method="thread")]

SENTENCE = "Nothing needs you."
PREVIEW = "/m/launcher/api/preview"
OUTSIDE = Path("C:/srv/work/elsewhere" if sys.platform == "win32" else "/srv/work/elsewhere")


@pytest.fixture(scope="module")
def harness(tmp_path_factory):
    return kit.Harness(tmp_path_factory.mktemp("fake-harness"))


@pytest.fixture(scope="module")
def on_path(harness):
    """The fake harness first on `PATH` for every shell this module starts."""
    with kit.first_on_path(harness.bin):
        yield


def started(ui_shells, tmp_path_factory, **options):
    """One more shell on the fake slots, with one slot free; returns it and its fake."""
    fake = kit.FakeSlots(tmp_path_factory.mktemp("fake-slots"))
    fake.script(placed=2, slots=kit.free(2))
    return ui_shells(**fake.options(), **options), fake


def root(shell, name: str) -> Path:
    """A folder under the shell's home, made."""
    found = Path(shell.env["HOME"]) / "work" / name
    found.mkdir(parents=True, exist_ok=True)
    return found


def add_project(shell, key: str, kind: str = "project") -> Path:
    """The projects row `key` of `kind` in the shell's own store, its root under the
    shell's home."""
    where = root(shell, key)
    done = shell.moxi("projects", "add", key, "--root", str(where), "--kind", kind)
    assert done.returncode == 0, done.stdout + done.stderr
    return where


def add_topic(shell, key: str) -> None:
    """The topic `key`, its folder made by notes under the notes' topics folder."""
    done = shell.moxi("projects", "add", key, "--kind", "topic", "--create")
    assert done.returncode == 0, done.stdout + done.stderr


def add_inbox(shell, slug: str) -> Path:
    """The inbox one-off `slug`, its folder made by notes."""
    done = shell.moxi("notes", "inbox", "add", slug)
    assert done.returncode == 0, done.stdout + done.stderr
    return Path(done.stdout.strip())


@pytest.fixture(scope="module")
def shell(ui_shells, tmp_path_factory, on_path):
    """A shell with two projects, an agent home, a topic and a kept inbox folder, whose
    user launched in three places: a folder under the home folder last, the project
    `proj-a` before it, from a folder inside the project, and a folder outside the home
    folder first."""
    shell, _ = started(ui_shells, tmp_path_factory)
    add_project(shell, "proj-a")
    inside = root(shell, "proj-a/docs")
    add_project(shell, "proj-b")
    add_project(shell, "desk-agent", "agent")
    add_topic(shell, "gardening")
    add_inbox(shell, "2026-11-20-tax-forms")
    kit.place(shell, "place-outside", cwd=str(OUTSIDE), at="2098-01-01T08:00:00.000000Z")
    kit.place(shell, "place-project", cwd=str(inside), project_key="proj-a",
              at="2098-01-01T09:00:00.000000Z")
    kit.place(shell, "place-folder", cwd=str(root(shell, "notes")),
              at="2098-01-01T10:00:00.000000Z")
    return shell


@pytest.fixture
def page(shell, ui_contexts):
    return ui_contexts(shell).pages[0]


def where(piece):
    """The line above the box."""
    return piece.locator(".where")


def open_where(piece):
    """The line's menu, opened."""
    where(piece).locator(".face").click()
    menu = piece.locator('[data-menu="where"]')
    expect(menu).to_be_visible()
    return menu


def names(menu) -> list[str]:
    """The open tab's places, top first."""
    return menu.locator(".prow .nm").all_inner_texts()


def to_tab(menu, tab: str) -> None:
    """The menu's tab `tab` opened, where the menu has tabs."""
    menu.locator(f'[role="tab"][data-tab="{tab}"]').click()
    expect(menu.locator(f'[role="tab"][data-tab="{tab}"]')).to_have_attribute("aria-selected", "true")


def previewed(page, piece) -> dict:
    """Press the button, and return the body the piece sends to be previewed."""
    with page.expect_request(lambda request: request.url.endswith(PREVIEW)) as sent:
        piece.locator(".go").click()
    return json.loads(sent.value.post_data)


# --- the spot -------------------------------------------------------------------------------

#: The top of Home's first desk section in sight, in px.
_FIRST_SECTION = """home => Math.min(...[...home.shadowRoot.querySelectorAll('[data-section]')]
  .map((section) => section.getBoundingClientRect()).filter((box) => box.height > 0).map((box) => box.top))"""


def test_the_piece_fills_homes_main_spot_and_homes_sections_keep_their_places(page):
    page.set_viewport_size({"width": 1600, "height": 900})
    piece = kit.open_home(page)
    home = page.locator("#moxi-panel > moxi-ui-page moxi-ui-home")
    expect(home.get_by_text(SENTENCE)).to_have_count(0)
    box = piece.locator("textarea")
    expect(box).to_be_focused()
    expect(box).to_have_attribute("placeholder", "What should the agent do?")
    # The piece is the spot's whole column, the desk's, and the desk's sections start
    # under the spot.
    expect(home.locator("moxi-launcher-tools")).to_be_attached()
    spot = home.locator(".spot").bounding_box()
    held = piece.bounding_box()
    assert spot["width"] == 1120 and held["width"] == 1120 and held["x"] == spot["x"]
    framed = piece.locator(".box").bounding_box()
    # The box is at least today's 150 px, and its title takes a line of its own inside it.
    assert framed["height"] >= 150
    title = piece.locator(".box [data-title]").bounding_box()
    assert framed["y"] < title["y"] and title["y"] + title["height"] < framed["y"] + framed["height"]
    first = home.evaluate(_FIRST_SECTION)
    assert first >= spot["y"] + spot["height"], (first, spot)
    # The line sits above the box, and nothing of the piece covers a section.
    line = where(piece).bounding_box()
    assert line["y"] + line["height"] <= framed["y"]
    assert first >= held["y"] + held["height"]


# --- the line at load, and its menu ---------------------------------------------------------

def test_home_opens_on_the_newest_place_with_the_home_dir_written_short(page):
    piece = kit.open_home(page)
    expect(where(piece)).to_have_attribute("data-word", "Folder")
    expect(where(piece).locator(".k")).to_have_text("Folder")
    face = where(piece).locator(".face")
    expect(face).to_contain_text("~/work/notes")
    # The folder's own name is in the text colour, what leads to it is dim.
    expect(face.locator(".p")).to_have_text("~/work/")
    kit.assert_colour(face.locator(".p"), "text-dim")
    kit.assert_colour(face, "text")


def test_the_menu_opens_on_the_tab_of_the_place_with_a_tick_on_it(page):
    piece = kit.open_home(page)
    menu = open_where(piece)
    expect(menu.locator(".find")).to_be_focused()
    tabs = menu.locator('[role="tab"]')
    expect(tabs).to_have_text(["One-offs5", "Projects2", "Topics1", "Agents1"])
    expect(menu.locator('[role="tab"][data-tab="oneoff"]')).to_have_attribute("aria-selected", "true")
    expect(menu.locator(".find")).to_have_attribute("placeholder", "Find an inbox folder, or type a folder path")
    # Scratch, a new inbox folder, the kept one, then the folders no project holds, newest first.
    assert names(menu) == ["Scratch", "+ New inbox folder", "inbox/2026-11-20-tax-forms", "~/work/notes",
                           OUTSIDE.as_posix()]
    current = menu.locator('.prow[data-current="true"]')
    expect(current).to_have_count(1)
    expect(current.locator(".nm")).to_have_text("~/work/notes")
    expect(current).to_contain_text("✓")
    name, when = current.locator(".nm").bounding_box(), current.locator(".r").bounding_box()
    assert when["x"] >= name["x"] + name["width"], "the time is at the right"
    expect(current.locator(".r")).not_to_be_empty()
    page.keyboard.press("Escape")
    expect(menu).to_have_count(0)
    expect(where(piece).locator(".face")).to_be_focused()


def test_tab_and_the_arrows_change_tabs_and_each_lists_its_kind(page):
    piece = kit.open_home(page)
    menu = open_where(piece)
    find = menu.locator(".find")
    find.press("Tab")
    expect(menu.locator('[role="tab"][data-tab="project"]')).to_have_attribute("aria-selected", "true")
    assert names(menu) == ["proj-a", "proj-b"]
    expect(menu.locator("[data-count]")).to_have_text("2 projects")
    find.press("ArrowRight")
    expect(menu.locator('[role="tab"][data-tab="topic"]')).to_have_attribute("aria-selected", "true")
    assert names(menu) == ["gardening"]
    find.press("Tab")
    assert names(menu) == ["desk-agent"]
    expect(menu.locator('.prow[data-place="key:desk-agent"] .d')).to_have_text("~/work/desk-agent")
    find.press("Shift+Tab")
    expect(menu.locator('[role="tab"][data-tab="topic"]')).to_have_attribute("aria-selected", "true")
    find.press("ArrowLeft")
    find.press("ArrowLeft")
    expect(menu.locator('[role="tab"][data-tab="oneoff"]')).to_have_attribute("aria-selected", "true")
    # A seat is a preset, never a place: the Agents tab lists the agent home alone.
    to_tab(menu, "agent")
    expect(menu.locator(".prow")).to_have_count(1)


def test_a_search_counts_each_tab_and_a_miss_names_the_tab_that_has_it(page):
    piece = kit.open_home(page)
    menu = open_where(piece)
    to_tab(menu, "project")
    find = menu.locator(".find")
    find.fill("TAX")
    expect(menu.locator('[role="tab"]')).to_have_text(["One-offs1", "Projects0", "Topics0", "Agents0"])
    expect(menu.locator('[role="tab"][data-tab="agent"]')).to_have_class(re.compile("zero"))
    expect(menu.locator("[data-miss]")).to_have_text("No projects match “TAX”. 1 in One-offs")
    find.press("Enter")
    expect(menu.locator('[role="tab"][data-tab="oneoff"]')).to_have_attribute("aria-selected", "true")
    assert names(menu) == ["inbox/2026-11-20-tax-forms"]
    find.fill("proj")
    find.press("Enter")
    expect(menu.locator('[role="tab"][data-tab="project"]')).to_have_attribute("aria-selected", "true")
    find.press("ArrowDown")
    find.press("Enter")
    expect(menu).to_have_count(0)
    expect(where(piece).locator(".face")).to_contain_text("proj-b")


def test_a_project_picked_is_the_line_and_the_launch_names_it(page, shell):
    piece = kit.open_home(page)
    menu = open_where(piece)
    to_tab(menu, "project")
    menu.locator('.prow[data-place="key:proj-a"]').click()
    expect(menu).to_have_count(0)
    expect(where(piece)).to_have_attribute("data-word", "Project")
    expect(where(piece).locator(".face")).to_contain_text("proj-a")
    expect(piece.locator("textarea")).to_be_focused()
    body = previewed(page, piece)
    assert body["values"]["project"] == "proj-a" and "cwd" not in body["values"], body
    # The launch starts at the project's root, not in the folder of its last launch.
    expect(piece.locator('[data-line="started"]')).to_be_visible()
    row = kit.newest_launch(shell)
    assert (row.project_key, row.cwd) == ("proj-a", str(root(shell, "proj-a"))), row
    # The menu opens on the project's tab, with the tick on it.
    menu = open_where(piece)
    expect(menu.locator('[role="tab"][data-tab="project"]')).to_have_attribute("aria-selected", "true")
    expect(menu.locator('.prow[data-current="true"] .nm')).to_have_text("proj-a")


@pytest.fixture
def seat_pilot(shell):
    """The seat preset `pilot`, which names no home, in the shell's presets file while the
    test runs; the file is gone after, as the other tests here expect."""
    file = presets.path(env=shell.env)
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_text('[seat.pilot]\nharness = "claude"\n')
    yield
    file.unlink()


def test_an_agent_home_picked_reads_agent_and_launches_in_its_home(page, shell, seat_pilot):
    piece = kit.open_home(page)
    seat = where(piece).locator('[data-item="seat-preset"] button.pre')
    seat.click()
    piece.locator('[data-menu="seats"] .pr[data-preset="seat:pilot"]').click()
    expect(piece.locator('[data-menu="seats"]')).to_have_count(0)
    expect(seat).to_have_text("pilot▾")
    menu = open_where(piece)
    to_tab(menu, "agent")
    menu.locator('.prow[data-place="key:desk-agent"]').click()
    expect(where(piece)).to_have_attribute("data-word", "Agent")
    expect(where(piece).locator(".k").first).to_have_text("Agent")
    expect(where(piece).locator(".face")).to_contain_text("desk-agent")
    # A place sets no seat: the seat applied before the pick stays applied.
    expect(seat).to_have_text("pilot▾")
    # Its comms name is its own key; no comms daemon runs here, so it goes cleared.
    piece.get_by_role("button", name="Default Comms identity").click()
    named = piece.locator('[data-menu="fill"] [data-fill="identity"]')
    expect(named.locator(".d")).to_have_text("desk-agent")
    named.get_by_role("button", name="Clear Comms identity").click()
    body = previewed(page, piece)
    assert body["values"]["project"] == "desk-agent" and body["seat"] == "pilot", body
    expect(piece.locator('[data-line="started"]')).to_be_visible()
    row = kit.newest_launch(shell)
    assert (row.project_key, row.cwd) == ("desk-agent", str(root(shell, "desk-agent"))), row
    assert (row.preset_kind, row.preset_name) == ("seat", "pilot"), row


def test_a_topic_picked_reads_topic_and_launches_in_its_root(page, shell):
    piece = kit.open_home(page)
    menu = open_where(piece)
    to_tab(menu, "topic")
    menu.locator('.prow[data-place="key:gardening"]').click()
    expect(where(piece)).to_have_attribute("data-word", "Topic")
    body = previewed(page, piece)
    assert body["values"]["project"] == "gardening", body
    expect(piece.locator('[data-line="started"]')).to_be_visible()
    row = kit.newest_launch(shell)
    assert row.project_key == "gardening" and Path(row.cwd).parts[-2:] == ("topics", "gardening"), row


def test_a_kept_inbox_one_off_picked_reads_as_it(page, shell):
    piece = kit.open_home(page)
    menu = open_where(piece)
    menu.locator('.prow[data-place="inbox:2026-11-20-tax-forms"]').click()
    expect(where(piece)).to_have_attribute("data-word", "One-off")
    expect(where(piece).locator(".face")).to_contain_text("inbox/2026-11-20-tax-forms")
    body = previewed(page, piece)
    assert Path(body["values"]["cwd"]).parts[-2:] == ("inbox", "2026-11-20-tax-forms"), body
    expect(piece.locator('[data-line="started"]')).to_be_visible()


def test_a_new_inbox_one_off_is_named_from_the_brief_and_made_by_notes_at_launch(page, shell):
    piece = kit.open_home(page)
    box = piece.locator("textarea")
    box.fill("Compare home insurance quotes")
    menu = open_where(piece)
    new = menu.locator('.prow[data-place="new-inbox"]')
    expect(new.locator(".nm")).to_have_text("+ New inbox folder")
    expect(new.locator(".d")).to_have_text(re.compile(r"^notes makes inbox/\d{4}-\d\d-\d\d-compare-home-insurance at launch$"))
    new.click()
    expect(menu).to_have_count(0)
    expect(where(piece)).to_have_attribute("data-word", "One-off")
    expect(where(piece).locator(".face")).to_contain_text("inbox/new folder")
    # The line under the box follows the box as it is typed in.
    line = piece.locator('[data-line="place"]')
    expect(line.locator(".k")).to_have_text("Inbox")
    expect(line).to_contain_text("-compare-home-insurance at launch")
    box.fill("Paint the garden fence green")
    expect(line).to_have_text(re.compile(r"notes makes inbox/(\d{4}-\d\d-\d\d)-paint-the-garden at launch$"))
    slug = re.search(r"inbox/(\S+) at launch", line.inner_text()).group(1)
    body = previewed(page, piece)
    assert body["values"]["inbox"] == slug, body
    assert "cwd" not in body["values"] and "project" not in body["values"], body
    expect(piece.locator('[data-line="started"]')).to_be_visible()
    row = kit.newest_launch(shell)
    assert row.values["inbox"] == slug and row.project_key is None, row
    assert Path(row.cwd).parts[-2:] == ("inbox", slug) and Path(row.cwd).is_dir(), row


@pytest.mark.parametrize("width", [1280, 390])
def test_the_menu_is_drawn_at_desk_width_and_fills_a_phone(page, width):
    page.set_viewport_size({"width": width, "height": 844})
    piece = kit.open_home(page)
    menu = open_where(piece)
    box = menu.bounding_box()
    title = menu.locator(".mh")
    if width == 390:
        expect(title).to_be_visible()
        expect(title.locator("b")).to_have_text("Where this launch goes")
        assert box["x"] == 0 and box["width"] == 390, box
        # The tab strip scrolls inside itself; the page never scrolls sideways.
        assert page.evaluate("document.documentElement.scrollWidth") <= 390
        title.get_by_role("button", name="Close").click()
        expect(menu).to_have_count(0)
    else:
        expect(title).to_be_hidden()
        assert box["x"] >= 16 and box["x"] + box["width"] <= width - 16, box
        expect(menu.locator(".keys")).to_contain_text("next kind")


@pytest.fixture(scope="module")
def scratch_made():
    """The scratch dirs this module's launches made in the real `/tmp/scratch-<uid>` (the
    page server's shell has no stand-in for it): each one a test adds that lies in that
    parent is removed when the module ends, and the parent too when it wasn't there
    before. Only empty dirs go, so nothing a session wrote is lost. Module scope, since
    the test fence refuses a test's own write outside its tmp."""
    parent = Path(f"/tmp/scratch-{os.getuid()}")
    had_parent = parent.exists()
    made: list[Path] = []
    yield made
    gone = [each for each in made if each.parent == parent]
    for each in [*gone, *([] if had_parent else [parent])]:
        try:
            each.rmdir()
        except FileNotFoundError:
            pass


@pytest.mark.skipif(sys.platform == "win32",
                    reason="the scratch folder is /tmp/scratch-<uid> where there is a uid")
def test_scratch_picked_on_the_line_is_the_launchs_one_place_and_a_dir_turns_it_off(
        page, shell, scratch_made):
    piece = kit.open_home(page)
    menu = open_where(piece)
    scratch = menu.locator('.prow[data-place="scratch"]')
    expect(scratch.locator(".nm")).to_have_text("Scratch")
    expect(scratch.locator(".d")).to_have_text("a throwaway folder")
    expect(scratch).to_have_attribute("data-current", "false")
    scratch.click()
    expect(menu).to_have_count(0)
    expect(where(piece)).to_have_attribute("data-word", "Scratch")
    expect(where(piece).locator(".face")).to_contain_text("a throwaway folder")
    expect(piece.locator("textarea")).to_be_focused()
    # A scratch folder has no past session: the + says so and offers no other place's.
    piece.get_by_role("button", name="More ways to start").click()
    entry = piece.locator('[data-menu="plus"] [data-plus="continue"]')
    expect(entry).to_contain_text("none to continue in a throwaway folder")
    expect(entry).to_have_attribute("aria-disabled", "true")
    page.keyboard.press("Escape")
    body = previewed(page, piece)
    assert body["values"]["scratch"] == "true", body
    assert "cwd" not in body["values"] and "project" not in body["values"], body
    assert "cwd" in body["leave_out"] and "project" in body["leave_out"], body
    expect(piece.locator('[data-line="started"]')).to_be_visible()
    row = kit.newest_launch(shell)
    scratch_made.append(Path(row.cwd))
    assert row.values.get("scratch") is True and row.project_key is None, row
    # The folder is named by the session name under this user's own parent in /tmp,
    # whatever the shell's TMPDIR says.
    assert row.cwd == f"/tmp/scratch-{os.getuid()}/{row.values['name']}", row
    # The tick is on Scratch; a folder picked again sends the folder alone.
    menu = open_where(piece)
    expect(menu.locator('.prow[data-current="true"]')).to_have_attribute("data-place", "scratch")
    menu.locator('.prow[data-place="folder:~/work/notes"]').click()
    expect(where(piece)).to_have_attribute("data-word", "Folder")
    body = previewed(page, piece)
    assert body["values"]["cwd"] == str(root(shell, "notes")) and "scratch" not in body["values"], body
    assert "scratch" in body["leave_out"], body
    expect(piece.locator('[data-line="started"]')).to_be_visible()


def test_a_typed_dir_is_taken_only_as_an_absolute_path_or_one_from_home(page, shell):
    piece = kit.open_home(page)
    menu = open_where(piece)
    find = menu.locator(".find")
    # A word that is no path searches; with no match, Enter picks nothing.
    find.fill("work/nowhere")
    find.press("Enter")
    expect(menu.locator("[data-miss]")).to_contain_text("Type a folder path")
    expect(where(piece).locator(".face")).to_contain_text("~/work/notes")
    find.fill("~/work/proj-b")
    expect(menu.locator(".prow").first).to_have_attribute("data-place", "typed:~/work/proj-b")
    expect(menu.locator(".prow").first.locator(".d")).to_have_text("a folder, as typed")
    find.press("Enter")
    expect(menu).to_have_count(0)
    expect(where(piece)).to_have_attribute("data-word", "Folder")
    expect(where(piece).locator(".face")).to_contain_text("~/work/proj-b")
    body = previewed(page, piece)
    assert body["values"]["cwd"] == "~/work/proj-b" and "project" not in body["values"], body
    expect(piece.locator('[data-line="started"]')).to_be_visible()
    assert kit.newest_launch(shell).cwd == str(root(shell, "proj-b"))


def test_a_long_dir_is_cut_in_its_dim_middle_and_its_name_is_whole(page):
    piece = kit.open_home(page)
    deep = str(OUTSIDE.parents[1].joinpath(*(["a-folder-with-a-long-name"] * 4), "the-last-folder-of-them-all"))
    head = "C:/" if sys.platform == "win32" else "/srv/"
    menu = open_where(piece)
    menu.locator(".find").fill(deep)
    menu.locator(".find").press("Enter")
    face = where(piece).locator(".face")
    expect(face).to_contain_text("the-last-folder-of-them-all")
    expect(face.locator(".p")).to_have_text(re.compile(rf"^{re.escape(head)}…/"))
    assert len(face.locator(".p").inner_text()) < len(deep) - len("the-last-folder-of-them-all")
    kit.assert_colour(face.locator(".p"), "text-dim")


# --- a Home that never launched -------------------------------------------------------------

def test_a_home_that_never_launched_opens_on_home_then_the_one_project_then_asks(
        ui_shells, ui_contexts, tmp_path_factory, on_path):
    shell, _ = started(ui_shells, tmp_path_factory)
    page = ui_contexts(shell).pages[0]
    # No project: the home folder.
    piece = kit.open_home(page)
    expect(where(piece)).to_have_attribute("data-word", "Folder")
    expect(where(piece).locator(".face")).to_have_text(re.compile(r"^~\s*▾$"))
    menu = open_where(piece)
    expect(menu.locator('.prow[data-place^="folder:"]')).to_have_count(0)
    # One project: it is picked.
    add_project(shell, "proj-a")
    piece = kit.open_home(page)
    expect(where(piece)).to_have_attribute("data-word", "Project")
    expect(where(piece).locator(".face")).to_contain_text("proj-a")
    # Several: the line asks, and the button is off until one is picked.
    add_project(shell, "proj-b")
    page.goto("/m/ui/")
    piece = kit.home_prompt(page)
    expect(where(piece)).to_have_attribute("data-word", "Project")
    expect(where(piece).locator(".face")).to_have_text(re.compile(r"^choose\s*▾$"))
    go = piece.locator(".go")
    expect(go).to_have_text("Launch in slot 2")
    expect(go).to_be_disabled()
    menu = open_where(piece)
    expect(menu.locator('[role="tab"][data-tab="project"]')).to_have_attribute("aria-selected", "true")
    menu.locator('.prow[data-place="key:proj-b"]').click()
    expect(where(piece).locator(".face")).to_contain_text("proj-b")
    expect(go).to_be_enabled()


# --- with projects and without notes ---------------------------------------------------------

@pytest.fixture(scope="module")
def no_notes(ui_shells, tmp_path_factory, on_path):
    """A shell with projects and no notes: a project and an agent home, and one place."""
    shell, _ = started(ui_shells, tmp_path_factory, leave_out=["notes"])
    add_project(shell, "proj-a")
    add_project(shell, "desk-agent", "agent")
    kit.place(shell, "no-notes-place", cwd=str(root(shell, "notes")), at="2098-01-01T10:00:00.000000Z")
    return shell


@pytest.mark.parametrize("width", [1280, 390])
def test_without_notes_there_is_no_topics_tab_and_no_inbox_row(no_notes, ui_contexts, width):
    page = ui_contexts(no_notes).pages[0]
    page.set_viewport_size({"width": width, "height": 844})
    piece = kit.open_home(page)
    menu = open_where(piece)
    expect(menu.locator('[role="tab"]')).to_have_text(["One-offs2", "Projects1", "Agents1"])
    assert names(menu) == ["Scratch", "~/work/notes"]
    to_tab(menu, "agent")
    menu.locator('.prow[data-place="key:desk-agent"]').click()
    expect(where(piece)).to_have_attribute("data-word", "Agent")
    expect(piece.locator('[data-line="place"]')).to_have_count(0)
    body = previewed(page, piece)
    assert body["values"]["project"] == "desk-agent" and "inbox" not in body["values"], body


# --- without projects, notes or slots -------------------------------------------------------

@pytest.fixture(scope="module")
def small(ui_shells, tmp_path_factory, on_path):
    """A shell that lists neither projects nor notes and whose slots can't be used, with one
    place, launched in a project from a folder inside it."""
    fake = kit.FakeSlots(tmp_path_factory.mktemp("fake-slots"))
    fake.script(supported={"ok": False, "why": "tmux is not on PATH"})
    shell = ui_shells(leave_out=["projects", "notes"], **fake.options())
    kit.place(shell, "small-place", cwd=str(root(shell, "proj-a/docs")),
              project_key="proj-a", at="2098-01-01T09:00:00.000000Z")
    return shell


@pytest.mark.parametrize("width", [1280, 390])
def test_without_projects_a_place_is_a_dir_and_a_pick_of_it_launches_in_that_dir(
        small, ui_contexts, width):
    context = ui_contexts(small)
    _copying.ready_copying(context)
    page = context.pages[0]
    page.set_viewport_size({"width": width, "height": 844})
    piece = kit.open_home(page)
    expect(where(piece)).to_have_attribute("data-word", "Folder")
    expect(where(piece).locator(".face")).to_contain_text("~/work/proj-a/docs")
    menu = open_where(piece)
    # One tab: no strip, and the menu is One-offs' list.
    expect(menu.locator('[role="tab"]')).to_have_count(0)
    assert names(menu) == ["Scratch", "~/work/proj-a/docs"]
    menu.locator('.prow[data-place="folder:~/work/proj-a/docs"]').click()
    body = previewed(page, piece)
    assert body["values"]["cwd"] == str(root(small, "proj-a/docs")), body
    assert "project" not in body["values"], body
    expect(piece.locator('[data-line="copied"]')).to_be_visible()


def test_without_slots_the_button_copies_and_offers_the_terminal_and_headless_alone(
        small, ui_contexts):
    page = ui_contexts(small).pages[0]
    piece = kit.open_home(page)
    go = piece.locator(".go")
    expect(go).to_have_text("Copy command")
    expect(go).to_have_attribute("data-target", "terminal")
    piece.locator(".more").click()
    menu = piece.locator('[data-menu="run"]')
    expect(menu.locator(".row[data-run]")).to_have_count(2)
    assert menu.locator(".row[data-run]").evaluate_all("rows => rows.map((row) => row.dataset.run)") == [
        "Your terminal", "Headless"]
    # No rule over the places with no slot listed: the one rule is Preview's, under them.
    expect(menu.locator("hr")).to_have_count(1)
    expect(menu.locator('hr + [data-act="preview"]')).to_have_count(1)
    expect(menu.locator('[data-run="Your terminal"]')).to_have_attribute("data-current", "true")
    # Nothing on the piece names a module this install lacks.
    said = piece.inner_text().lower()
    assert "slot" not in said and "project" not in said, said


def test_without_projects_a_home_that_never_launched_opens_on_the_home_dir(
        ui_shells, ui_contexts, tmp_path_factory, on_path):
    fake = kit.FakeSlots(tmp_path_factory.mktemp("fake-slots"))
    fake.script(supported={"ok": False, "why": "tmux is not on PATH"})
    shell = ui_shells(leave_out=["projects", "notes"], **fake.options())
    piece = kit.open_home(ui_contexts(shell).pages[0])
    expect(where(piece)).to_have_attribute("data-word", "Folder")
    expect(where(piece).locator(".face")).to_have_text(re.compile(r"^~\s*▾$"))
    expect(piece.locator(".go")).to_have_text("Copy command")
