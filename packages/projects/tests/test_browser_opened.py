"""The Projects page's opened project in a browser, on the two installs of
projects_page_kit.py: one labelled row each (who leads and who also works there, the
folder and its kind, the notes folder, and the fixture's sections, ranked ones first,
each with its link), the foot's `Edit` and `Remove`, each with its address, and
`Change folder` from a folder that doesn't exist through the Edit panel to a saved root.
"""

from __future__ import annotations

import json
import re
import sqlite3
import sys
import time
from pathlib import Path

import pytest
from playwright.sync_api import expect

import projects_page_kit as kit

pytestmark = [pytest.mark.browser, pytest.mark.timeout(120, method="thread"),
              pytest.mark.skipif(not sys.platform.startswith("linux"),
                                 reason="projects' page is checked in a browser on Linux; the "
                                        "Windows and macOS runs are owed")]

MISSING_SAYS = ("Moxi keeps the project's name and settings. Point it at where the folder "
                "went, or remove the project.")


def panel_of(page):
    return page.locator("#moxi-panel > moxi-projects-page")


def row(page, key: str):
    return panel_of(page).locator(f'moxi-ui-row[data-key="{key}"]')


def opened(page, key: str):
    """Opens the page at `open/<key>` and gives the row, once it is open."""
    page.goto(f"/m/projects/open/{key}")
    item = row(page, key)
    expect(item).to_have_attribute("open", "")
    return item


def labels(item) -> list[str]:
    return item.locator('[data-part="opened"] .orow').evaluate_all(
        "rows => rows.map(row => row.dataset.label)")


def words(item, label: str):
    return item.locator(f'[data-part="opened"] [data-label="{label}"] .ol')


def path_of(page) -> str:
    return page.evaluate("() => location.pathname")


def expect_path(page, path: str) -> None:
    deadline = time.monotonic() + 10
    while path_of(page) != path and time.monotonic() < deadline:
        page.wait_for_timeout(50)
    assert path_of(page) == path


def saved_root(shell, key: str) -> str:
    """The root the shell's store holds for `key`, read without writing."""
    from moxi_projects import store

    conn = sqlite3.connect(f"file:{store.path(shell.env)}?mode=ro", uri=True)
    try:
        (found,) = conn.execute("SELECT root FROM projects WHERE key = ?", (key,)).fetchone()
    finally:
        conn.close()
    return found


@pytest.fixture
def small_page(small_shell, ui_contexts):
    return ui_contexts(small_shell).pages[0]


@pytest.fixture
def fixture_page(fixture_shell, ui_contexts, ui_times):
    """The fixture install's page in one of the two time arrangements: every test here
    draws the fixture's times in the list."""
    kit.reset(fixture_shell)
    yield ui_times.context(fixture_shell).pages[0]
    kit.reset(fixture_shell)


# --- who leads, and where -------------------------------------------------------------------

@pytest.mark.parametrize(("key", "root_words", "agents"), [
    ("atlas-api", "~/code/atlas-api · a code project",
     "builder-1 leads · planner and reviewer also work here"),
    ("kestrel-web", "~/code/kestrel-web · a code project", "builder-2 leads · reviewer also works here"),
    ("reviewer-home", "~/agents/reviewer · an agent's home", "no lead"),
])
def test_the_small_install_opens_a_project_to_its_root_and_who_leads(small_page, key, root_words, agents):
    item = opened(small_page, key)
    # No notes and no facts module: the folder and the agents, nothing else.
    assert labels(item) == ["Folder", "Agents"]
    expect(words(item, "Folder")).to_have_text(root_words)
    expect(words(item, "Agents")).to_have_text(agents)
    foot = item.locator('[data-part="foot"]')
    expect(foot.get_by_role("button")).to_have_text(["Edit", "Remove"])
    expect(item.locator('[data-part="opened"] a')).to_have_count(0)


def test_the_fixtures_sections_join_the_opened_project_ranked_first_with_their_links(
        fixture_shell, fixture_page, ui_times):
    kit.say(fixture_shell, kit.full_report(fixture_shell, clock=ui_times.clock))
    item = opened(fixture_page, "atlas-api")
    deadline = time.monotonic() + 10
    while labels(item)[0] != "Services" and time.monotonic() < deadline:
        fixture_page.wait_for_timeout(50)
    # The ranked section first, then the folder and the agents, then the rest in the
    # order the report lists them, then the notes folder.
    assert labels(item) == ["Services", "Folder", "Agents", "Sessions", "Cost", "Notes"]
    services = words(item, "Services")
    failed = f"queue-worker failed at {kit.clock_word('18:31', ui_times.clock)}"
    expect(services).to_have_text(f"{failed} · api-server running")
    expect(services.locator("strong")).to_have_text(failed)
    expect(words(item, "Folder")).to_have_text("~/code/atlas-api · a code project")
    expect(words(item, "Agents")).to_have_text(
        "builder-1 leads · running now in slot 4 · planner and reviewer also work here")
    expect(words(item, "Sessions")).to_contain_text("3 more this week")
    expect(words(item, "Cost")).to_contain_text("$8.49 today")
    expect(words(item, "Notes")).to_have_text("~/notes/code/atlas-api")
    expect(item.locator('[data-label="Cost"] a')).to_have_count(0)
    ui_times.check(panel_of(fixture_page))

    # A section's link shows the module's page at the route the report gave.
    link = item.locator('[data-label="Services"] a')
    expect(link).to_have_text("Fixture")
    link.click()
    expect_path(fixture_page, "/m/fixture/project/atlas-api")
    expect(fixture_page.locator("#moxi-panel > moxi-fixture-page").get_by_test_id("route")).to_contain_text(
        "project/atlas-api")


@pytest.mark.parametrize(("link_text", "wraps"), [
    ("Older ones are in All agents", True),
    ("All agents", False),
])
def test_an_opened_project_link_wraps_when_the_words_need_room(fixture_shell, fixture_page,
                                                              link_text, wraps):
    fixture_page.set_viewport_size({"width": 390, "height": 800})
    section = {
        "label": "Agents here",
        "lines": [{"parts": [{"text": "reviewer"}, {"text": "not running"}]}],
        "link": {"module": "fixture", "text": link_text, "route": "project/atlas-api"},
    }
    kit.say(fixture_shell, {"version": 1, "projects": {"atlas-api": {"sections": [section]}}})
    item = opened(fixture_page, "atlas-api")
    agents = words(item, "Agents here")
    link = item.get_by_role("link", name=link_text, exact=True)
    expect(agents).to_have_text("reviewer · not running")
    expect(link).to_be_visible()
    words_box = agents.bounding_box()
    link_box = link.bounding_box()
    assert words_box is not None and link_box is not None
    assert words_box["width"] >= 180, words_box
    if wraps:
        assert link_box["y"] >= words_box["y"] + words_box["height"], (words_box, link_box)
        assert link_box["x"] == words_box["x"], (words_box, link_box)
    else:
        assert link_box["y"] == words_box["y"], (words_box, link_box)
        assert link_box["x"] >= words_box["x"] + words_box["width"], (words_box, link_box)
    assert fixture_page.evaluate("() => document.documentElement.scrollWidth <= innerWidth")


def test_an_open_first_card_keeps_inside_the_frames_rounded_top_on_a_phone(fixture_page):
    # At 390 px the label row isn't drawn, so the first card holds the frame's top corners:
    # an open card's background, square, would paint over the rounded border there.
    fixture_page.set_viewport_size({"width": 390, "height": 800})
    fixture_page.goto("/m/projects/")
    first = panel_of(fixture_page).locator("moxi-ui-row").first
    expect(first).to_be_visible()
    item = opened(fixture_page, first.get_attribute("data-key"))
    corners = item.evaluate("""row => {
        const frame = getComputedStyle(row.closest('.moxi-box'));
        const card = getComputedStyle(row);
        return {frame: [frame.borderTopLeftRadius, frame.borderTopRightRadius],
                card: [card.borderTopLeftRadius, card.borderTopRightRadius],
                first: row.previousElementSibling.matches('.moxi-labels:first-child'),
                painted: card.backgroundColor !== 'rgba(0, 0, 0, 0)'};
    }""")
    assert corners["first"] and corners["painted"], corners
    assert corners["card"] == corners["frame"], corners


@pytest.mark.parametrize("width", [390, 1280])
def test_an_open_last_card_keeps_inside_the_frames_rounded_bottom_at_any_width(fixture_page, width):
    # The last card ends the frame: an open card's background, square, would paint over the
    # frame's rounded bottom corners, with the label row drawn or not.
    fixture_page.set_viewport_size({"width": width, "height": 800})
    fixture_page.goto("/m/projects/")
    last = panel_of(fixture_page).locator('[data-part="projects"] moxi-ui-row').last
    expect(last).to_be_visible()
    item = opened(fixture_page, last.get_attribute("data-key"))
    corners = item.evaluate("""row => {
        const frame = getComputedStyle(row.closest('.moxi-box'));
        const card = getComputedStyle(row);
        return {frame: [frame.borderBottomLeftRadius, frame.borderBottomRightRadius],
                card: [card.borderBottomLeftRadius, card.borderBottomRightRadius],
                last: row.nextElementSibling === null && row.parentElement.nextElementSibling === null,
                painted: card.backgroundColor !== 'rgba(0, 0, 0, 0)'};
    }""")
    assert corners["last"] and corners["painted"], corners
    assert corners["card"] == corners["frame"], corners


#: For each labelled row of the opened project: the left of its label and of its words, its
#: words' colour, the label's (dim), each dim phrase's text, and its words' height and line
#: height; and the foot's acts, each with its left and colour.
_LOOK = """item => {
  const colour = (el) => getComputedStyle(el).color;
  const rows = [...item.querySelectorAll('[data-part="opened"] .orow')].map((row) => {
    const words = row.querySelector('.ol');
    return {
      label: row.dataset.label, size: getComputedStyle(row).fontSize,
      labelX: row.querySelector('.ok').getBoundingClientRect().left, wordsX: words.getBoundingClientRect().left,
      text: colour(words), dim: colour(row.querySelector('.ok')),
      dims: [...words.querySelectorAll('.d')].map((el) => [el.textContent.trim(), colour(el)]),
      height: words.getBoundingClientRect().height, line: parseFloat(getComputedStyle(words).lineHeight),
    };
  });
  const acts = [...item.querySelectorAll('[data-part="foot"] button')].map((el) =>
    [el.textContent.trim(), el.getBoundingClientRect().left, colour(el)]);
  return { rows, acts };
}"""


def test_the_opened_project_draws_each_lines_tail_dim_in_a_96_px_column(fixture_shell, fixture_page,
                                                                         ui_times):
    fixture_page.set_viewport_size({"width": 1280, "height": 800})
    kit.say(fixture_shell, kit.full_report(fixture_shell, clock=ui_times.clock))
    item = opened(fixture_page, "atlas-api")
    expect(words(item, "Sessions")).to_contain_text("3 more this week")
    look = item.evaluate(_LOOK)
    by = {row["label"]: row for row in look["rows"]}
    for row in look["rows"]:
        assert row["size"] == "13px", row
        assert row["wordsX"] - row["labelX"] == 96, row
        assert row["text"] != row["dim"], row
        assert all(colour == row["dim"] for _, colour in row["dims"]), row
    # The first phrase in the text's colour, the rest dim.
    assert [text for text, _ in by["Folder"]["dims"]] == ["· a code project"]
    assert [text for text, _ in by["Agents"]["dims"]] == ["· running now in slot 4",
                                                         "· planner and reviewer also work here"]
    assert [text for text, _ in by["Services"]["dims"]] == ["· api-server running"]
    assert "3 more this week" in [text for text, _ in by["Sessions"]["dims"]]
    # At 1280 the Agents line fits on one line.
    assert by["Agents"]["height"] < 2 * by["Agents"]["line"], by["Agents"]
    # The foot under the words: Edit in the text's colour, Remove dim.
    (edit, edit_x, edit_colour), (remove, _, remove_colour) = look["acts"]
    assert (edit, remove) == ("Edit", "Remove")
    assert edit_x == by["Folder"]["wordsX"]
    assert (edit_colour, remove_colour) == (by["Folder"]["text"], by["Folder"]["dim"])
    # With the remove step open, Remove in the text's colour and Edit dim.
    item.locator('[data-part="foot"] [data-action="remove"]').click()
    expect(item.locator('[data-part="remove"]')).to_be_visible()
    look = item.evaluate(_LOOK)
    assert [colour for _, _, colour in look["acts"]] == [by["Folder"]["dim"], by["Folder"]["text"]]
    ui_times.check(panel_of(fixture_page))


def test_an_agent_that_isnt_running_says_so_after_its_name(fixture_shell, fixture_page, ui_times):
    kit.say(fixture_shell, kit.full_report(fixture_shell, clock=ui_times.clock))
    item = opened(fixture_page, "kestrel-web")
    expect(words(item, "Agents")).to_have_text(
        "builder-2 leads · not running now · reviewer also works here")
    ui_times.check(panel_of(fixture_page))


# --- the foot ------------------------------------------------------------------------------

def test_the_foots_edit_and_remove_each_have_their_address(small_page):
    item = opened(small_page, "orbit-cli")
    foot = item.locator('[data-part="foot"]')
    aside = panel_of(small_page).locator('moxi-projects-panel [data-part="panel"]')
    foot.get_by_role("button", name="Edit").click()
    expect_path(small_page, "/m/projects/edit/orbit-cli")
    expect(aside).to_have_attribute("data-panel", "edit")
    expect(aside.get_by_label("Folder", exact=True)).to_be_focused()
    expect(item).to_have_attribute("open", "")
    foot.get_by_role("button", name="Remove").click()
    expect_path(small_page, "/m/projects/remove/orbit-cli")
    expect(aside).to_have_count(0)
    expect(item.locator('[data-part="remove"]')).to_be_visible()
    item.get_by_role("button", name="Close orbit-cli").click()
    expect_path(small_page, "/m/projects/")


def test_start_a_session_opens_the_box_on_that_project(ui_shells, ui_contexts):
    shell = ui_shells()
    root = Path(shell.env["HOME"]) / "work" / "billing-export"
    root.mkdir(parents=True, exist_ok=True)
    done = shell.moxi("projects", "add", "billing-export", "--root", str(root))
    assert done.returncode == 0, done.stdout + done.stderr
    page = ui_contexts(shell).pages[0]
    item = opened(page, "billing-export")
    foot = item.locator('[data-part="foot"]')
    expect(foot.get_by_role("button")).to_have_text(["Edit", "Remove"])
    link = foot.get_by_role("link", name="Start a session", exact=True)
    expect(link).to_have_attribute("href", "/m/ui/box/project/billing-export")
    launches: list[str] = []
    page.on("request", lambda request: launches.append(request.url)
            if request.method == "POST" and request.url.endswith("/m/launcher/api/launch") else None)
    link.click()
    expect(page).to_have_url("/m/ui/box/project/billing-export")
    expect(page.locator("#moxi-pages-button")).to_contain_text("Home")
    piece = page.locator("moxi-launcher-prompt")
    expect(piece.locator("[data-box=project]")).to_be_visible()
    piece.locator(".go:not([disabled])").wait_for()
    expect(piece.locator(".go")).to_have_text(re.compile(r"^(Launch|Copy command)"))
    expect(piece.locator(".where")).to_have_attribute("data-word", "Project")
    expect(piece.locator(".where .face")).to_contain_text("billing-export")
    expect(piece.locator("[data-line=seat]")).to_have_count(0)
    with page.expect_request(lambda request: request.url.endswith("/m/launcher/api/preview")) as posted:
        piece.locator(".go").click()
    body = json.loads(posted.value.post_data)
    assert body["values"]["project"] == "billing-export" and "cwd" not in body["values"], body
    assert "seat" not in body and "project_preset" not in body, body
    assert launches == []


def test_without_launcher_the_foot_draws_no_start(small_page):
    item = opened(small_page, "atlas-api")
    foot = item.locator('[data-part="foot"]')
    expect(foot.get_by_role("button")).to_have_text(["Edit", "Remove"])
    expect(foot.get_by_role("link")).to_have_count(0)
    expect(foot.locator('[data-action="start"]')).to_have_count(0)
    expect(panel_of(small_page).locator("moxi-launcher-prompt")).to_have_count(0)


# --- a folder that doesn't exist --------------------------------------------------------------

def test_the_change_act_takes_a_missing_root_through_to_a_saved_one(small_shell, small_page):
    moved = kit.home(small_shell) / "code" / "quill-moved"
    moved.mkdir(parents=True, exist_ok=True)
    try:
        small_page.goto("/m/projects/")
        item = row(small_page, kit.MISSING)
        expect(item).to_have_attribute("note", re.compile("Its folder doesn't exist"))
        item.get_by_role("button", name="Change folder").click()
        expect(item).to_have_attribute("open", "")
        expect_path(small_page, f"/m/projects/edit/{kit.MISSING}")
        root_words = words(item, "Folder")
        expect(root_words.locator("strong")).to_have_text("~/code/quill-mobile doesn't exist")
        expect(root_words).to_contain_text(MISSING_SAYS)
        expect(item.locator('[data-label="Folder"] [data-action="change-folder"]')).to_have_text("Change folder")
        expect(words(item, "Agents")).to_have_text("builder-2 leads")

        # The Edit panel's folder field has the focus; a `~` path is taken as the home.
        aside = panel_of(small_page).locator('moxi-projects-panel [data-part="panel"]')
        field = aside.get_by_label("Folder", exact=True)
        expect(field).to_be_focused()
        expect(field).to_have_value("~/code/quill-mobile")
        field.fill("~/code/quill-moved")
        aside.get_by_role("button", name="Save").click()
        expect(aside).to_have_count(0)
        expect_path(small_page, f"/m/projects/open/{kit.MISSING}")
        expect(root_words).to_have_text("~/code/quill-moved · a code project")
        expect(item.locator('[data-label="Folder"] [data-action="change-folder"]')).to_have_count(0)
        assert item.get_attribute("note") is None
        expect(item.locator('[data-action="change-folder"]')).to_have_count(0)
        assert saved_root(small_shell, kit.MISSING) == str(moved)
    finally:
        kit.seed(small_shell, with_notes=False)
