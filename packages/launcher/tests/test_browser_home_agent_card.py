"""The card on top of Options in Home's launch box, in a browser, through a real shell that
starts the launcher's real page server: a pick of an agent in the box's menu shows what it
brings (its model, permissions, tools and skills, as the launch takes them), with Edit, Use
no preset and its helpers, and opens Options where the window has room beside Home's column.
The presets file's own faults stand on top of Options, with or without a card, and Options
can be opened while a preset is applied even when the launch form can't be read or the
catalog can't draw it. Nothing is clipped and nothing scrolls sideways at 390, 1280, 1440
and 1920 px with an agent's name of 120 characters and no space, and at 390 px every act of
the card can be pressed. One render test shoots the card for a seat, a project preset with
names, a broken preset and a harmful value, and the filled values with no agent.

The shell runs a fake `claude` and `codex` first on its `PATH`, and the fake slots in slots'
place, so no launch starts a real session.
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

import pytest
from playwright.sync_api import expect

import launcher_page_kit as kit
from moxi_launcher import presets

_copying = pytest.importorskip("moxi_ui.testing.browser", reason="ui is not installed")
fetch_read = _copying.fetch_read

pytestmark = [pytest.mark.browser, pytest.mark.timeout(120, method="thread"),
              pytest.mark.skipif(not sys.platform.startswith("linux"),
                                 reason="the card is checked in a browser on Linux")]

PREVIEW = "/m/launcher/api/preview"
FORM = "/m/launcher/api/form"
CATALOG = "/m/launcher/api/catalog"
LAST = "/m/launcher/api/last"
AGENT_NAMES = "/m/launcher/api/agent-names"
CHILD = "watch"
#: An agent's name of 120 characters with no space in it.
LONG = "longagent" * 13 + "xyz"
#: The widths the card is checked at: a desk window's three, then a phone-wide window.
WIDTHS = (1280, 1440, 1920, 390)

PRESETS = f"""\
[seat.planner]
harness = "claude"
identity = "planner"
project = "proj-a"
model = "opus"
permission_mode = "acceptEdits"
skills = ["review", "commit"]

[seat.planner.child.{CHILD}]

[seat.coder]
harness = "codex"
identity = "coder"
project = "proj-a"
model = "gpt-5"
sandbox = "read-only"

[seat.runner]
harness = "pi"
identity = "runner"
project = "proj-a"
model = "test/model"
thinking = "high"
tool_limit = "read-only"

[seat.unnamed]
harness = "claude"
project = "proj-a"

[seat.broken]
harness = "claude"
identity = "broken"
project = "proj-a"
permission_mode = "nope"

[seat.harm]
harness = "claude"
identity = "harm"
project = "proj-a"
permission_mode = "bypassPermissions"

[seat.{LONG}]
harness = "claude"
identity = "{LONG}"
project = "proj-a"
model = "opus"
skills = ["{LONG}"]

[seat.{LONG}.child.{CHILD}]

[project.crew]
project = "proj-a"
harness = "claude"
model = "sonnet"

[child.{CHILD}]
start = "fork"
route = "session"
target = ["slot", "headless"]
trigger = "prompt-submit"
hold = "until-report"
delivery = "with-prompt"
lifetime = "until-report"
brief = "Look into the prompt."

[child.{CHILD}.report]
to = "parent"
"""


@pytest.fixture(scope="module")
def harness(tmp_path_factory):
    return kit.Harness(tmp_path_factory.mktemp("fake-harness"))


@pytest.fixture(scope="module")
def shell(ui_shells, tmp_path_factory, harness):
    fake = kit.FakeSlots(tmp_path_factory.mktemp("fake-slots"))
    fake.script(placed=2, slots=kit.free(2))
    with kit.first_on_path(harness.bin):
        shell = ui_shells(**fake.options())
    where = Path(shell.env["HOME"]) / "work" / "proj-a"
    where.mkdir(parents=True, exist_ok=True)
    done = shell.moxi("projects", "add", "proj-a", "--root", str(where))
    assert done.returncode == 0, done.stdout + done.stderr
    kit.place(shell, "card-place", cwd=str(where), project_key="proj-a", at="2098-01-01T09:00:00.000000Z")
    file = presets.path(env=shell.env)
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_text(PRESETS)
    return shell


@pytest.fixture(scope="module")
def unreadable_shell(ui_shells, tmp_path_factory, harness):
    """A shell whose presets file can't be read."""
    fake = kit.FakeSlots(tmp_path_factory.mktemp("fake-slots-unreadable"))
    fake.script(placed=2, slots=kit.free(2))
    with kit.first_on_path(harness.bin):
        shell = ui_shells(**fake.options())
    file = presets.path(env=shell.env)
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_text('[seat.planner\nharness = "claude"\n')
    return shell


@pytest.fixture
def page(shell, ui_contexts):
    page = ui_contexts(shell).pages[0]
    page.set_viewport_size({"width": 1280, "height": 900})
    return page


def panel(piece):
    return piece.locator("aside[data-panel]")


def card(piece):
    return panel(piece).locator("section.acard")


def rows(piece, labels: list[str] | None = None) -> dict[str, str]:
    """The card's rows, label to words, read at once; with `labels`, once the card has
    those rows, as it has when the form for its preset is read."""
    if labels is not None:
        expect(card(piece).locator("[data-card-row] .k")).to_have_text(labels)
    return card(piece).evaluate("""(card) => Object.fromEntries([...card.querySelectorAll('[data-card-row]')]
      .map((row) => [row.querySelector('.k').textContent, row.querySelector('.cv').textContent]))""")


def preview(page, piece) -> tuple[dict, str]:
    """The request the menu's Preview sends, and the command line the preview shows."""
    piece.locator(".more").click()
    with page.expect_request(lambda request: request.url.endswith(PREVIEW)) as sent:
        piece.locator('[data-menu="run"] [data-act="preview"]').click()
    shown = piece.locator(".preview")
    expect(shown).to_be_visible()
    return json.loads(sent.value.post_data), shown.inner_text()


def test_a_seat_of_claude_code_has_its_model_permissions_tools_and_skills_as_the_launch_takes_them(page):
    piece = kit.open_home(page)
    kit.pick_in_box(piece, "planner")
    # At 1280 px the pick opens Options, the caret stays in the box, and the card is on top.
    expect(panel(piece)).to_be_visible()
    expect(piece.locator("textarea")).to_be_focused()
    region = page.get_by_role("region", name="Agent planner")
    expect(region).to_be_visible()
    expect(card(piece).locator("h3")).to_have_text("planner")
    expect(card(piece).locator('[data-card="state"]')).to_have_text("not running")
    expect(region.get_by_role("button", name="Edit planner")).to_be_visible()
    expect(region.get_by_role("button", name="Use no preset")).to_be_visible()
    expect(piece.get_by_role("button", name=re.compile(r"^Options, planner$"))).to_be_visible()
    assert rows(piece, ["Model", "Permissions", "Tools", "Skills"]) == {"Model": "opus", "Permissions": "Edits without asking", "Tools": "All tools",
                           "Skills": "review, commit"}
    # The chips say the same words.
    expect(piece.locator('[data-chip="perm"] button')).to_contain_text("Edits without asking")
    expect(piece.locator('[data-chip="tools"] button')).to_contain_text("All tools")
    sent, shown = preview(page, piece)
    assert sent["seat"] == "planner", sent
    assert "--model opus" in shown and "--permission-mode acceptEdits" in shown, shown
    # Its helper.
    expect(card(piece).locator(f'[data-helper="{CHILD}"]')).to_be_visible()


def test_a_seat_of_codex_has_no_tools_row_and_its_sandbox_is_said(page):
    piece = kit.open_home(page)
    kit.pick_in_box(piece, "coder")
    expect(card(piece)).to_be_visible()
    found = rows(piece, ["Model", "Permissions", "Skills"])
    assert found == {"Model": "gpt-5", "Permissions": found["Permissions"], "Skills": "All skills"}, found
    assert found["Permissions"].lower().endswith("only reads"), found
    # The chip says the same words.
    expect(piece.locator('[data-chip="perm"] button')).to_have_text(re.compile("^" + re.escape(found["Permissions"])))
    sent, shown = preview(page, piece)
    assert sent["seat"] == "coder", sent
    assert "gpt-5" in shown and "read-only" in shown, shown


def test_a_seat_of_pi_shows_the_model_and_thinking_from_its_command(page):
    piece = kit.open_home(page)
    kit.pick_in_box(piece, "runner")
    expect(card(piece)).to_be_visible()
    expect(card(piece).locator('[data-card-row="tools"] .cv')).to_have_text("Read-only")
    found = rows(piece, ["Model", "Tools"])
    assert found["Tools"] == "Read-only", found
    sent, shown = preview(page, piece)
    assert sent["seat"] == "runner", sent
    model, effort = found["Model"].split(" · ")
    assert f"--model {model}" in shown and f"--thinking {effort}" in shown, shown


def test_edit_opens_the_presets_sheet_and_use_no_preset_takes_it_off(page):
    piece = kit.open_home(page)
    kit.pick_in_box(piece, "planner")
    card(piece).get_by_role("button", name="Edit planner").click()
    expect(piece.locator("[data-sheet]").first).to_be_visible()
    page.keyboard.press("Escape")
    kit.pick_in_box(piece, "coder")
    expect(panel(piece)).to_be_visible()
    card(piece).get_by_role("button", name="Use no preset").click()
    expect(piece.locator('[data-item="seat-preset"] button.pre')).to_have_text("none▾")
    sent, _ = preview(page, piece)
    assert "seat" not in sent and "project_preset" not in sent, sent


@pytest.mark.parametrize(("kind", "name"), [("seat", "unnamed"), ("project", "proj-a-lead")])
@pytest.mark.parametrize("typed", [False, True])
def test_use_no_preset_drops_only_the_identity_supplied_by_the_pick(page, kind, name, typed):
    piece = kit.open_home(page)
    if kind == "seat":
        kit.pick_in_box(piece, name)
    else:
        kit.pick_in_box(piece, preset="crew", name=name)
    side = open_options(piece)
    side.get_by_role("textbox", name="Find an option").fill("Comms identity")
    identity = side.locator('[data-row="identity"] [data-control="identity"]')
    expect(identity).to_have_value(name)
    if typed:
        identity.fill("my-agent")
        identity.press("Tab")
        expect(identity).to_have_value("my-agent")
    card(piece).get_by_role("button", name="Use no preset").click()
    expect(piece.locator('[data-item="seat-preset"] button.pre')).to_have_text("none▾")
    sent, _ = preview(page, piece)
    assert "seat" not in sent and "project_preset" not in sent, sent
    assert sent["values"]["project"] == "proj-a", sent
    assert sent["values"].get("identity") == ("my-agent" if typed else None), sent


def test_a_helpers_edit_opens_its_sheet_and_a_press_on_a_row_opens_its_group(page):
    piece = kit.open_home(page)
    kit.pick_in_box(piece, "planner")
    find = panel(piece).get_by_role("textbox", name="Find an option")
    find.fill("no matching option")
    expect(panel(piece).locator('button.cat[data-group="access"]')).to_have_count(0)
    card(piece).locator('[data-card-row="permissions"]').click()
    expect(find).to_have_value("")
    expect(panel(piece).locator('button.cat[data-group="access"]')).to_have_attribute("aria-expanded", "true")
    card(piece).locator('[data-card-row="skills"]').click()
    expect(panel(piece).locator('button.cat[data-group="tools"]')).to_have_attribute("aria-expanded", "true")
    card(piece).get_by_role("button", name=f"Edit {CHILD}").click()
    expect(piece.locator("[data-sheet='child']")).to_be_visible()


def test_the_card_model_opens_the_launch_box_menu_in_front_of_options(page):
    page.set_viewport_size({"width": 390, "height": 900})
    piece = kit.open_home(page)
    kit.pick_in_box(piece, "planner")
    open_options(piece)
    model = card(piece).get_by_role("button", name="Model: opus")
    model.click()
    menu = piece.locator('[data-menu="chip"] [data-list="model"]')
    expect(menu.get_by_role("button", name="opus", exact=True)).to_be_focused()
    menu.get_by_role("button", name="sonnet", exact=True).click()
    page.keyboard.press("Escape")
    expect(card(piece).get_by_role("button", name="Model: sonnet")).to_be_focused()
    expect(panel(piece)).to_be_visible()


def test_a_preset_that_needs_a_fix_says_what_to_fix(page):
    piece = kit.open_home(page)
    kit.pick_in_box(piece, "broken")
    fix = card(piece).locator('[data-card="fix"]')
    expect(fix.first).to_be_visible()
    expect(fix.first).to_contain_text("nope")
    expect(card(piece).get_by_role("button", name="Use no preset")).to_be_visible()


@pytest.mark.parametrize(("docked", "width", "opens"), [
    (False, 1099, False),
    (False, 1100, True),
    (True, 1100, False),
    (True, 1279, False),
    (True, 1280, True),
])
def test_a_pick_auto_opens_options_only_where_the_box_lies_clear_of_it(page, docked, width, opens):
    page.set_viewport_size({"width": width, "height": 900})
    page.add_init_script(f"""localStorage.setItem('moxi-ui-panels',
        JSON.stringify({{left: {{open: {json.dumps(docked)}, width: 280}}}}))""")
    piece = kit.open_home(page)
    expect(page.locator("#moxi-side-left")).to_have_attribute("data-pose", "docked" if docked else "strip")
    kit.pick_in_box(piece, "planner")
    expect(piece.locator("textarea")).to_be_focused()
    if not opens:
        expect(panel(piece)).to_have_count(0)
        piece.get_by_role("button", name=re.compile(r"^Options")).click()
        expect(card(piece)).to_be_visible()
        return
    expect(panel(piece)).to_be_visible()
    expect(piece.locator(".box")).to_be_visible()
    side = panel(piece).bounding_box()
    box = piece.locator(".box").bounding_box()
    assert box["x"] + box["width"] <= side["x"] + 1, (box, side)


def test_options_closed_after_a_pick_stays_closed_until_another_agent_is_picked(page):
    piece = kit.open_home(page)
    kit.pick_in_box(piece, "planner")
    expect(panel(piece)).to_be_visible()
    panel(piece).get_by_role("button", name="Close").click()
    kit.pick_in_box(piece, "planner")
    expect(panel(piece)).to_have_count(0)
    kit.pick_in_box(piece, "coder")
    expect(panel(piece)).to_be_visible()


def test_a_bare_comms_name_opens_the_live_session_from_the_roster(page):
    page.route("**/m/comms/api/roster", lambda route: route.fulfill(json={"state": "up", "rows": [
        {"qualified": "visitor", "live": True, "harness": "claude", "session_id": "existing"},
    ]}))
    page.goto("/m/ui/box/name/visitor")
    piece = kit.home_prompt(page)
    side = open_options(piece)
    region = side.get_by_role("region", name="Agent visitor")
    expect(region.locator('[data-card="state"]')).to_have_text(
        "running · held by a session this launcher did not start · Open")
    expect(region.get_by_role("link", name="Open")).to_have_attribute("href", "/m/sessions/claude/existing")


def open_options(piece):
    """Options, opened only when it is closed: a pick in the box's menu may have opened it."""
    word = piece.get_by_role("button", name=re.compile(r"^Options"))
    expect(word).to_be_visible()
    if word.get_attribute("aria-expanded") != "true":
        word.click()
    expect(panel(piece)).to_be_visible()
    return panel(piece)


def test_an_unreadable_presets_file_says_so_on_top_of_options_with_no_agent_picked(unreadable_shell, ui_contexts):
    page = ui_contexts(unreadable_shell).pages[0]
    page.set_viewport_size({"width": 1280, "height": 900})
    piece = kit.open_home(page)
    side = open_options(piece)
    expect(card(piece)).to_have_count(0)
    fault = side.locator('[data-panel-line="file"] .fprob')
    expect(fault).to_have_count(1)
    expect(fault).to_contain_text("is not valid TOML")
    expect(fault.locator(".hint")).to_have_text("correct the file's TOML syntax")
    # On top: the fault comes before the find field and the groups.
    assert side.evaluate("""(panel) => {
      const fault = panel.querySelector('[data-panel-line="file"]');
      return !!(fault.compareDocumentPosition(panel.querySelector('.pfind')) & Node.DOCUMENT_POSITION_FOLLOWING);
    }""")
    kit.assert_colour(fault, "warn")


def test_the_files_faults_stand_over_the_card_too(page):
    fault = {"where": "file", "key": None, "problem": "presets.toml has a key no preset reads",
             "hint": "take the key out", "code": "unknown-key", "level": "warning"}

    def with_fault(route):
        answer = fetch_read(route)
        data = answer.json()
        data["problems"] = [*data["problems"], fault]
        route.fulfill(response=answer, json=data)

    page.route(re.compile(r"/m/launcher/api/presets(\?|$)"), with_fault)
    piece = kit.open_home(page)
    kit.pick_in_box(piece, "planner")
    side = open_options(piece)
    expect(side.locator('[data-panel-line="file"] .fprob')).to_have_text(
        "presets.toml has a key no preset readstake the key out")
    expect(card(piece)).to_be_visible()
    expect(side.locator('[data-panel-line="file"] + section.acard')).to_have_count(1)


def test_with_the_launch_form_unreadable_a_picked_preset_keeps_the_options_word_and_use_no_preset_takes_it_off(page):
    page.route(re.compile(re.escape(FORM) + r"(\?|$)"),
               lambda route: route.fulfill(status=500, json={"state": "error", "detail": "the form broke"}))
    page.goto("/m/ui/")
    piece = kit.home_prompt(page)
    expect(piece.locator(".where .face")).to_be_visible()
    # With no form and no preset, Options has nothing to say.
    expect(piece.locator(".opt")).to_have_count(0)
    kit.pick_in_box(piece, "planner")
    side = open_options(piece)
    expect(piece.get_by_role("button", name=re.compile(r"^Options"))).to_be_visible()
    expect(card(piece).locator("h3")).to_have_text("planner")
    expect(card(piece).locator("[data-card-row]")).to_have_count(0)
    expect(side.locator('[data-panel-line="unread"]')).to_be_visible()
    expect(side.locator(".pfind")).to_have_count(0)
    card(piece).get_by_role("button", name="Use no preset").click()
    expect(piece.locator('[data-item="seat-preset"] button.pre')).to_have_text("none▾")
    expect(piece.locator(".opt")).to_have_count(0)
    expect(panel(piece)).to_have_count(0)


def test_switching_presets_when_the_form_read_fails_shows_the_new_preset_and_the_fault(page):
    piece = kit.open_home(page)
    kit.pick_in_box(piece, "planner")
    expect(card(piece).get_by_role("button", name="Model: opus")).to_be_visible()
    page.route(re.compile(re.escape(FORM) + r"(\?|$)"), lambda route: route.fulfill(status=500))
    kit.pick_in_box(piece, "coder")
    region = panel(piece).get_by_role("region", name="Agent coder")
    expect(region.get_by_role("button", name="Edit coder")).to_be_visible()
    expect(region.get_by_role("button", name="Use no preset")).to_be_visible()
    expect(panel(piece).get_by_role("region", name="Agent planner")).to_have_count(0)
    expect(panel(piece).locator('[data-panel-line="unread"]')).to_contain_text("answered 500")
    expect(region.locator("[data-card-row]")).to_have_count(0)
    expect(panel(piece).get_by_role("textbox", name="Find an option")).to_have_count(0)


def test_with_a_form_the_catalog_cant_draw_a_picked_preset_keeps_the_options_word(page):
    def without_claude(route):
        answer = fetch_read(route)
        data = answer.json()
        data["harnesses"] = [one for one in data["harnesses"] if one["name"] != "claude"]
        route.fulfill(response=answer, json=data)

    # From the first read on, so the page never had rows for the tool.
    page.route(re.compile(re.escape(CATALOG) + r"(\?|$)"), without_claude)
    page.goto("/m/ui/")
    piece = kit.home_prompt(page)
    expect(piece.locator(".where .face")).to_be_visible()
    expect(piece.locator(".opt")).to_have_count(0)
    kit.pick_in_box(piece, "planner")
    side = open_options(piece)
    expect(card(piece).locator("h3")).to_have_text("planner")
    expect(side.locator('[data-panel-line="unread"]')).to_contain_text("the catalog has no form for Claude")
    expect(side.locator(".pfind")).to_have_count(0)
    expect(side.locator("button.cat")).to_have_count(0)
    card(piece).get_by_role("button", name="Use no preset").click()
    expect(piece.locator(".opt")).to_have_count(0)


def test_the_card_by_role_its_region_its_buttons_and_the_options_words_name(page):
    piece = kit.open_home(page)
    kit.pick_in_box(piece, "harm")
    region = page.get_by_role("region", name="Agent harm")
    expect(region).to_be_visible()
    expect(region.get_by_role("heading", name="harm")).to_be_visible()
    expect(region.get_by_role("button", name="Edit harm")).to_be_visible()
    expect(region.get_by_role("button", name="Use no preset")).to_be_visible()
    expect(region.get_by_role("button", name=re.compile(r"^Permissions: "))).to_be_visible()
    expect(piece.get_by_role("button", name="Options, harm", exact=True)).to_be_visible()
    # A value that can do harm is in the warning colour, and said in words too.
    perm = card(piece).locator('[data-card-row="permissions"]')
    kit.assert_colour(perm.locator(".cv"), "danger")
    expect(card(piece).locator('[data-card="off"] b.dg')).to_have_count(1)


def _without_long(route):
    answer = fetch_read(route)
    data = answer.json()
    data["agents"] = [one for one in data["agents"] if one["name"] != LONG]
    route.fulfill(response=answer, json=data)


def no_long_tile(page) -> None:
    """Home's row of agent tiles leaves the long name out. A tile cuts a name under an
    ellipsis, with the whole name as its title, by its own design, which is not the box's;
    the box's menu reads the agents without a limit and still lists it."""
    page.route(re.compile(r"/m/launcher/api/agents\?limit="), _without_long)


@pytest.mark.parametrize("width", WIDTHS)
def test_a_long_name_wraps_and_nothing_is_clipped_or_scrolls_sideways(page, ui_clip_check, ui_width_check, width):
    page.set_viewport_size({"width": width, "height": 900})
    no_long_tile(page)
    piece = kit.open_home(page)
    kit.pick_in_box(piece, LONG)
    open_options(piece)
    expect(card(piece).locator("h3")).to_have_text(LONG)
    assert rows(piece, ["Model", "Permissions", "Tools", "Skills"])["Skills"] == LONG
    if width == 390:
        # Options lies over the whole page, and every act of the card can be pressed there.
        side = panel(piece).bounding_box()
        assert side["x"] <= 1 and side["width"] >= 389, side
        kit.fits_narrow(page, card(piece), covered=True)
        return
    ui_width_check(page, width=width, height=900)
    ui_clip_check(page, widths=(width,))
    assert not page.evaluate(kit.SIDEWAYS)


# --- the render test ----------------------------------------------------------------------------


def _names(route):
    route.fulfill(json={
        "state": "up", "detail": None, "comms": True, "checked": True,
        "projects": [{"preset": "crew", "next": "proj-a-lead", "then": "proj-a-helper", "names": [
            {"name": "proj-a-lead", "state": "next", "source": "lead"},
            {"name": "proj-a-helper", "state": "then", "source": "pattern"}]}],
        "seats": [], "asked": None})


def _filled(route):
    route.fulfill(json={"state": "up", "detail": None, "at": "2098-01-01T09:00:00.000000Z", "harness": "claude",
                        "values": [{"name": "native_name", "value": LONG, "items": None},
                                   {"name": "permission_mode", "value": "bypassPermissions", "items": None}],
                        "identities": []})


def pick_project_preset(piece, name: str) -> None:
    """The project preset `name` picked in the Project palette, so no name is set and the
    card gives the names in a row; a pick in the box's menu sets the name."""
    piece.locator('[data-item="project-preset"] button.pre').click()
    piece.locator(f'[data-menu="projects"] .pr[data-preset="project:{name}"]').click()
    expect(piece.locator('[data-menu="projects"]')).to_have_count(0)


#: Each page the render test shoots: how the box is set before Options opens.
RENDERS = {
    "agent-card-seat": lambda page, piece: kit.pick_in_box(piece, "planner"),
    "agent-card-crew": lambda page, piece: pick_project_preset(piece, "crew"),
    "agent-card-broken": lambda page, piece: kit.pick_in_box(piece, "broken"),
    "agent-card-harm": lambda page, piece: kit.pick_in_box(piece, "harm"),
    "agent-card-filled": lambda page, piece: None,
}


@pytest.mark.render
@pytest.mark.parametrize("name", list(RENDERS))
def test_the_card_and_the_filled_values_render_light_and_dark(page, ui_render, monkeypatch, name):
    open_page = _copying._open_page
    flip_band = _copying._flip_band

    def open_with_card(shown, module, route):
        # Each shot starts in a fresh context and opens the route again.
        shown.route(re.compile(re.escape(AGENT_NAMES) + r"(\?|$)"), _names)
        no_long_tile(shown)
        if route == "#agent-card-filled":
            shown.route(re.compile(re.escape(LAST) + r"\?"), _filled)
        open_page(shown, module, route)
        piece = kit.home_prompt(shown)
        piece.locator(".go:not([disabled])").wait_for()
        RENDERS[route[1:]](shown, piece)
        open_options(piece)
        if route == "#agent-card-filled":
            expect(panel(piece).locator('[data-block="fill"]')).to_be_visible()
        else:
            expect(card(piece)).to_be_visible()
        if route == "#agent-card-crew":
            expect(card(piece).locator('[data-card="names"]')).to_contain_text("proj-a-helper")

    def flip_with_options(shown, *, show):
        if shown.viewport_size["width"] > 400:
            flip_band(shown, show=show)
            return
        # Options covers the shell's button on a phone-wide window: set the band behind it.
        shown.evaluate(_copying._NEXT_FRAME)
        if _copying._band_open(shown) != show:
            shown.locator(_copying._BAND_BUTTON).dispatch_event("click")
        shown.locator(_copying._BAND).wait_for(state="visible" if show else "hidden")

    monkeypatch.setattr(_copying, "_open_page", open_with_card)
    monkeypatch.setattr(_copying, "_flip_band", flip_with_options)
    ui_render(page, module="ui", route=f"#{name}")
