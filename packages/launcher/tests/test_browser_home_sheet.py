"""The side sheet for one preset on Home, through a real shell without comms.

`Edit` on the active row of a palette, and `e` while its find field is empty, open
the sheet on that preset. `+ New project preset` and `+ New seat preset` open it
for a preset that does not exist yet. Start from copies another preset of the same
kind, or starts from the user's defaults with no rows set. The sheet draws the
preset's own rows and every catalog row of its harness, each with where the value
came from and `Clear` where the preset sets it. Start texts left out is the
start-cost part under the Preset group, not that row. A project preset, saved or not, where
projects is installed, shows the names `/api/agent-names` gives it as the sheet has it as
a line, `from the project` when it names one. `Save preset` and `Create preset`
write the preset; `Cancel` leaves it; a refusal sits under the row it names; a
table that changed on disk is answered with `Reopen`. A preset's harness draws each row some
launch target of it takes. Opening the sheet closes
Options, and the reverse. On a narrow page the sheet fills the screen. The sheet has
the focus from the moment it opens, so Escape closes it while its form is still read.
A sheet opened before a save's presets read answers holds the table that save wrote.
A names line that arrives after the Name field took the focus leaves the caret there.
A seat set off the lists opens at its address with its Listed line, reading No, in view.
"""

from __future__ import annotations

import re
import sys
import tomllib
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import pytest
from playwright.sync_api import Error as PlaywrightError, expect

import launcher_page_kit as kit
from moxi_launcher import presets
from test_browser_start_cost import COUNT, TEXTS, _count, _row, _texts

pytestmark = [pytest.mark.browser, pytest.mark.timeout(120, method="thread"),
              pytest.mark.skipif(not sys.platform.startswith("linux"),
                                 reason="projects' picker is checked in a browser on Linux")]

DESK = {"width": 1280, "height": 900}
PHONE = {"width": 390, "height": 844}

PRESETS = """\
[seat.planner]
harness = "claude"
model = "opus"
effort = "high"
home = "proj-b"
brief = "plan the week"

[seat.pilot]
harness = "claude"
model = "sonnet"

[project.proj-a]
project = "proj-a"
harness = "claude"
model = "sonnet"
effort = "low"

[project.anywhere]
harness = "claude"
model = "haiku"
"""

REFUSAL = {
    "refused": {"code": "bad-value", "row": "model",
                "problem": "opus is not a model this harness offers",
                "hint": "pick one it offers"},
    "rows": [], "changed": False, "preset": None,
    "problems": [{"where": "project.proj-a", "key": "model",
                  "problem": "opus is not a model this harness offers",
                  "hint": "pick one it offers", "code": "bad-value", "level": "error"}],
}

AGENT_NAMES = re.compile(r"/m/launcher/api/agent-names(\?.*)?$")


def _entry(name: str, state: str, source: str) -> dict:
    return {"name": name, "state": state, "source": source}


# The shell has no comms, so `/api/agent-names` is answered here as comms would have it.
NAMES = {
    "state": "up", "detail": None, "comms": True, "checked": True, "seats": [],
    "projects": [
        {"preset": "proj-a", "next": "helper", "then": "proj-a-worker-1",
         "names": [_entry("lead-a", "running", "lead"), _entry("helper", "next", "associated"),
                   _entry("proj-a-worker-1", "then", "pattern")]},
        {"preset": "anywhere", "next": "anywhere-lead", "then": "anywhere-helper",
         "names": [_entry("anywhere-lead", "next", "pattern"),
                   _entry("anywhere-helper", "then", "pattern")]},
    ],
}

# What comms would give for an unsaved preset of each project, by key.
ASKED = {
    "proj-a": [_entry("lead-a", "running", "lead"), _entry("helper", "next", "associated"),
               _entry("ops", "then", "associated"), _entry("review", "free", "associated"),
               _entry("proj-a-worker-1", "free", "pattern")],
    "proj-b": [_entry("proj-b-lead", "next", "lead"), _entry("proj-b-helper", "then", "pattern")],
}


def answer_names(route):
    """`/api/agent-names` as comms would answer it: `NAMES` for the page, and for a query's
    `project` and `name` the names of that preset (its own name's pattern when the
    project is none this fake knows)."""
    query = parse_qs(urlsplit(route.request.url).query)
    if not query:
        route.fulfill(json={**NAMES, "asked": None})
        return
    key = query.get("project", [""])[0]
    own = query.get("name", [key])[0]
    names = ASKED.get(key) or [_entry(f"{own}-lead", "next", "pattern"),
                               _entry(f"{own}-helper", "then", "pattern")]
    route.fulfill(json={"state": "up", "detail": None, "comms": True, "checked": True,
                        "projects": [], "seats": [], "asked": {
                            "project": key if key in ASKED else None,
                            "next": next(row["name"] for row in names if row["state"] == "next"),
                            "then": next(row["name"] for row in names if row["state"] == "then"),
                            "names": names}})


CHANGED = {
    "refused": {"code": "preset-changed", "row": None,
                "problem": "project.proj-a has changed in the presets file since it was read: model differs",
                "hint": "reopen it, which reads it as the file holds it now, and save again"},
    "rows": ["model"], "changed": False, "preset": None, "problems": [],
}


@pytest.fixture(scope="module")
def harness(tmp_path_factory):
    return kit.Harness(tmp_path_factory.mktemp("fake-harness"))


@pytest.fixture(scope="module")
def on_path(harness):
    with kit.first_on_path(harness.bin):
        yield


@pytest.fixture(scope="module")
def module_fake(tmp_path_factory):
    return kit.FakeSlots(tmp_path_factory.mktemp("fake-slots"))


def add_project(shell, key: str) -> Path:
    where = Path(shell.env["HOME"]) / "work" / key
    where.mkdir(parents=True, exist_ok=True)
    done = shell.moxi("projects", "add", key, "--root", str(where))
    assert done.returncode == 0, done.stdout + done.stderr
    return where


def write_presets(shell, text: str) -> Path:
    file = presets.path(env=shell.env)
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_text(text)
    return file


@pytest.fixture(scope="module")
def shell(ui_shells, module_fake, on_path):
    """A shell without comms, with two projects and the presets above."""
    module_fake.script(placed=2, slots=kit.free(2, 3))
    shell = ui_shells(leave_out=["comms"], **module_fake.options())
    root = add_project(shell, "proj-a")
    other = add_project(shell, "proj-b")
    write_presets(shell, PRESETS)
    kit.place(shell, "place-project-b", cwd=str(other), project_key="proj-b", at="2097-01-01T09:00:00.000000Z")
    kit.place(shell, "place-project", cwd=str(root), project_key="proj-a", at="2098-01-01T09:00:00.000000Z")
    return shell


@pytest.fixture
def page(shell, ui_contexts):
    return ui_contexts(shell, viewport=DESK).pages[0]


@pytest.fixture
def preset_file(shell):
    """The presets file, put back as this module wrote it once the test ends."""
    file = presets.path(env=shell.env)
    original = file.read_text()
    yield file
    file.write_text(original)


def trigger(piece, kind: str):
    return piece.locator(f'[data-item="{kind}-preset"] button.pre')


def open_palette(piece, kind: str):
    trigger(piece, kind).click()
    menu = piece.locator(f'[data-menu="{"projects" if kind == "project" else "seats"}"]')
    expect(menu).to_be_visible()
    expect(menu.locator(".find")).to_be_focused()
    return menu


def open_sheet(piece, kind: str, name: str):
    """The sheet for `kind` preset `name`, opened from `Edit` on its row."""
    menu = open_palette(piece, kind)
    row = menu.locator(f'.pr[data-preset="{kind}:{name}"]')
    row.hover()
    expect(row).to_have_class(re.compile(r"\bact\b"))
    row.get_by_role("button", name=f"Edit {name}").click()
    sheet = piece.locator("[data-sheet]")
    expect(sheet).to_be_visible()
    expect(sheet.get_by_role("button", name="Save preset")).to_be_enabled()
    expect(menu).to_have_count(0)
    return sheet


def open_group(sheet, key: str):
    sheet.locator(f'button[data-group="{key}"]').click()
    expect(sheet.locator(f'[data-body="{key}"]')).to_be_visible()


def open_new(piece, kind: str):
    """The sheet for a new preset of `kind`, opened from the palette foot."""
    menu = open_palette(piece, kind)
    word = "+ New project preset" if kind == "project" else "+ New seat preset"
    menu.get_by_role("button", name=word).click()
    sheet = piece.locator("[data-sheet]")
    expect(sheet).to_be_visible()
    expect(sheet.locator('button[data-group="model"]')).to_be_visible()
    expect(menu).to_have_count(0)
    return sheet


def test_project_and_place_menus_fit_the_box_beside_options(page):
    piece = kit.open_home(page)
    expect(page.locator("#moxi-side-left")).to_have_attribute("data-pose", "docked")
    piece.get_by_role("button", name="Options", exact=True).click()
    panel = piece.get_by_role("complementary", name="Options")
    expect(panel).to_be_visible()

    project = open_palette(piece, "project")
    row = project.locator('[data-preset="project:proj-a"]')
    row.hover()
    expect(row.locator(".nm")).to_have_text("proj-a")
    project_box = project.bounding_box()
    assert project_box["width"] == piece.locator(".box").bounding_box()["width"] == 536
    assert project_box["x"] + project_box["width"] < panel.bounding_box()["x"]
    row.get_by_role("button", name="Edit proj-a").click(trial=True)
    project.get_by_role("combobox").press("Escape")
    expect(project).to_have_count(0)

    piece.locator(".where .face").click()
    place = piece.locator('[data-menu="where"]')
    expect(place).to_be_visible()
    place_box = place.bounding_box()
    assert place_box["width"] == 536
    assert place_box["x"] + place_box["width"] < panel.bounding_box()["x"]


def test_edit_opens_the_sheet_and_save_writes_the_preset(page, shell, preset_file):
    piece = kit.open_home(page)
    piece.get_by_role("button", name="Options", exact=True).click()
    expect(piece.locator("[data-panel]")).to_be_visible()
    sheet = open_sheet(piece, "project", "proj-a")
    # The sheet takes Options' place.
    expect(piece.locator("[data-panel]")).to_have_count(0)
    expect(sheet.locator(".ph b")).to_have_text("Project preset proj-a")
    expect(sheet.locator(".ssub")).to_have_text("where to work, by project")
    expect(sheet.locator('[data-row="name"] input')).to_have_value("proj-a")
    expect(sheet.locator('[data-row="project"]')).to_be_visible()
    expect(sheet.locator('[data-source="project"]')).to_contain_text("set by the project preset proj-a")
    # Rows the Options panel leaves out are here, in the Preset group.
    for name in ("cwd", "brief", "brief_file", "target", "slot"):
        expect(sheet.locator(f'[data-row="{name}"]')).to_be_visible()
    expect(sheet.locator('[data-source="cwd"]')).to_have_count(0)
    expect(sheet.locator('button[data-group="model"]')).to_contain_text("Harness")
    expect(sheet.locator('button[data-group="seat"]')).to_be_visible()
    open_group(sheet, "model")
    model = sheet.locator('[data-row="model"]')
    expect(model.locator("input")).to_have_value("sonnet")
    expect(sheet.locator('[data-source="model"]')).to_contain_text("set by the project preset proj-a")
    expect(model.get_by_role("button", name="Clear Model")).to_be_visible()
    # Cancel writes nothing.
    before = preset_file.read_text()
    sheet.get_by_role("button", name="Cancel", exact=True).click()
    expect(sheet).to_have_count(0)
    assert preset_file.read_text() == before
    # Save writes the row the user set, and keeps the preset's other rows.
    sheet = open_sheet(piece, "project", "proj-a")
    open_group(sheet, "model")
    sheet.locator('[data-row="model"] input').fill("opus")
    sheet.get_by_role("button", name="Save preset").click()
    expect(sheet).to_have_count(0)
    saved = tomllib.loads(preset_file.read_text())["project"]["proj-a"]
    assert saved["model"] == "opus", saved
    assert saved["effort"] == "low" and saved["project"] == "proj-a", saved
    # Clear takes the row out of the preset.
    sheet = open_sheet(piece, "project", "proj-a")
    open_group(sheet, "model")
    sheet.locator('[data-row="model"]').get_by_role("button", name="Clear Model").click()
    expect(sheet.locator('[data-row="model"]').get_by_role("button", name="Clear Model")).to_have_count(0)
    sheet.get_by_role("button", name="Save preset").click()
    expect(sheet).to_have_count(0)
    cleared = tomllib.loads(preset_file.read_text())["project"]["proj-a"]
    assert "model" not in cleared, cleared
    assert cleared["effort"] == "low", cleared
    # A seat's sheet names it, its home, and a withheld brief as words.
    sheet = open_sheet(piece, "seat", "planner")
    expect(sheet.locator(".ph b")).to_have_text("Seat preset planner")
    expect(sheet.locator(".ssub")).to_have_text("a named agent, with its project")
    expect(sheet.locator('[data-row="home"] input')).to_have_value("proj-b")
    expect(sheet.locator('[data-source="home"]')).to_contain_text("set by the seat planner")
    # The catalog calls the row Comms identity. It sits in the Preset group, not again under Seat.
    expect(sheet.locator('[data-row="identity"]')).to_have_count(1)
    open_group(sheet, "seat")
    expect(sheet.locator('[data-body="seat"] [data-row="identity"]')).to_have_count(0)
    brief = sheet.locator('[data-row="brief"]')
    expect(brief).to_contain_text("inline text, kept")
    expect(brief.get_by_role("button", name="Replace")).to_be_visible()
    expect(brief.get_by_role("button", name="Clear Brief")).to_be_visible()
    # Opening Options closes the sheet.
    piece.get_by_role("button", name="Options", exact=True).click()
    expect(sheet).to_have_count(0)
    expect(piece.locator("[data-panel]")).to_be_visible()


def test_the_preset_sheet_saves_and_reopens_the_writing_skill(page, preset_file):
    piece = kit.open_home(page)
    sheet = open_sheet(piece, "seat", "planner")
    open_group(sheet, "seat")
    sheet.get_by_role("button", name=re.compile(r"^Instructions\b")).click(timeout=5_000)
    field = sheet.get_by_label("Writes in my name", exact=True)
    expect(field).to_have_value("")
    field.fill("write-as-anna")
    sheet.get_by_role("button", name="Save preset").click()
    expect(sheet).to_have_count(0)
    assert tomllib.loads(preset_file.read_text())["seat"]["planner"]["writing_skill"] == "write-as-anna"

    sheet = open_sheet(piece, "seat", "planner")
    open_group(sheet, "seat")
    sheet.get_by_role("button", name=re.compile(r"^Instructions\b")).click(timeout=5_000)
    expect(sheet.get_by_label("Writes in my name", exact=True)).to_have_value("write-as-anna")


def test_a_completed_save_keeps_focus_in_a_palette_opened_during_its_presets_read(page, preset_file):
    piece = kit.open_home(page)
    sheet = open_sheet(piece, "project", "proj-a")
    open_group(sheet, "model")
    sheet.locator('[data-row="model"] input').fill("opus")
    kit.hold_next_presets_read(page)
    sheet.get_by_role("button", name="Save preset").click()
    expect(sheet).to_have_count(0)

    menu = open_palette(piece, "seat")
    find = menu.locator(".find")
    kit.release_presets_read(page)
    expect(find).to_be_focused()


HOLD_PRESETS_READS = """
() => {
  const fetchNow = window.fetch.bind(window);
  let release;
  const gate = new Promise(resolve => { release = resolve; });
  window.__releasePresetsReads = release;
  window.__presetsReadsHeld = 0;
  window.fetch = async (input, init) => {
    const request = input instanceof Request ? input : new Request(input, init);
    if (request.method === "GET"
        && new URL(request.url, location.href).pathname.endsWith("/m/launcher/api/presets")) {
      window.__presetsReadsHeld += 1;
      await gate;
    }
    return fetchNow(input, init);
  };
}
"""


def test_a_sheet_opened_before_the_presets_are_read_again_saves_over_the_table_just_saved(page, preset_file):
    piece = kit.open_home(page)
    saves = []
    page.on("request", lambda request: saves.append(request.url) if request.method == "POST"
            and request.url.endswith("/m/launcher/api/preset") else None)
    sheet = open_sheet(piece, "project", "proj-a")
    open_group(sheet, "model")
    sheet.locator('[data-row="model"] input').fill("opus")
    # Every presets read is held: the save's own and the palette's.
    page.evaluate(HOLD_PRESETS_READS)
    try:
        sheet.get_by_role("button", name="Save preset").click()
        expect(sheet).to_have_count(0)
        assert tomllib.loads(preset_file.read_text())["project"]["proj-a"]["model"] == "opus"
        sheet = open_sheet(piece, "project", "proj-a")
        assert page.evaluate("() => window.__presetsReadsHeld") == 2
        open_group(sheet, "model")
        model = sheet.locator('[data-row="model"]')
        expect(model.locator("input")).to_have_value("opus")
        model.get_by_role("button", name="Clear Model").click()
        expect(model.get_by_role("button", name="Clear Model")).to_have_count(0)
        sheet.get_by_role("button", name="Save preset").click()
        expect(sheet).to_have_count(0)
        expect(piece.locator("[data-banner]")).to_have_count(0)
        cleared = tomllib.loads(preset_file.read_text())["project"]["proj-a"]
        assert "model" not in cleared, cleared
        assert cleared["effort"] == "low", cleared
    finally:
        page.evaluate("() => window.__releasePresetsReads()")
    # Once the held reads answer, the palette lists the preset as saved, and each click
    # sent one save.
    menu = open_palette(piece, "project")
    expect(menu.locator('.pr[data-preset="project:proj-a"]')).to_have_count(1)
    assert len(saves) == 2, saves


def test_a_completed_remove_keeps_focus_in_a_palette_opened_during_its_presets_read(page, preset_file):
    piece = kit.open_home(page)
    sheet = open_sheet(piece, "seat", "planner")
    remove = sheet.locator('[data-act="remove"]')
    remove.click()
    expect(sheet.locator(".askrm")).to_be_visible()
    kit.hold_next_presets_read(page)
    remove.click()
    expect(sheet).to_have_count(0)

    menu = open_palette(piece, "project")
    find = menu.locator(".find")
    kit.release_presets_read(page)
    expect(find).to_be_focused()


def test_a_refusal_sits_under_its_row_and_a_changed_table_offers_reopen(page, preset_file):
    piece = kit.open_home(page)
    sheet = open_sheet(piece, "project", "proj-a")
    open_group(sheet, "model")
    sheet.locator('[data-row="model"] input').fill("opus")
    held = [REFUSAL]

    def answer(route):
        if route.request.method != "POST":
            route.continue_()
            return
        route.fulfill(json=held[0])

    page.route("**/m/launcher/api/preset", answer)
    try:
        sheet.get_by_role("button", name="Save preset").click()
        expect(sheet.locator('[data-row="model"] [data-problem="model"]')).to_have_text(
            "opus is not a model this harness offers. pick one it offers.")
        expect(sheet.locator("[data-banner]")).to_have_count(0)
        expect(sheet).to_be_visible()
        held[0] = CHANGED
        sheet.get_by_role("button", name="Save preset").click()
        banner = sheet.locator('[data-banner="preset-changed"]')
        expect(banner).to_contain_text("model differs. reopen it")
        expect(banner.get_by_role("button", name="Reopen")).to_be_visible()
        expect(sheet.locator('[data-problem="model"]')).to_have_count(0)
        banner.get_by_role("button", name="Reopen").click()
        expect(banner).to_have_count(0)
        expect(sheet.locator('[data-row="model"] input')).to_have_value("sonnet")
        assert tomllib.loads(preset_file.read_text())["project"]["proj-a"]["model"] == "sonnet"
    finally:
        page.unroute("**/m/launcher/api/preset", answer)


def test_e_edits_the_active_preset_and_any_other_e_is_typed(page):
    page.route(AGENT_NAMES, answer_names)
    piece = kit.open_home(page)
    menu = open_palette(piece, "project")
    find = menu.locator(".find")
    # The none row is active, and it has no Edit. e types into the find field.
    expect(menu.locator(".pr.act .nm")).to_have_text("No project preset")
    expect(menu.locator('[data-act="edit"]')).to_have_count(0)
    find.press("e")
    expect(find).to_have_value("e")
    expect(piece.locator("[data-sheet]")).to_have_count(0)
    find.fill("")
    find.press("ArrowDown")
    expect(menu.locator(".pr.act")).to_have_attribute("data-preset", "project:proj-a")
    expect(menu.locator('[data-act="edit"]')).to_have_count(1)
    expect(menu.locator(".pr.act").get_by_role("button", name="Edit proj-a")).to_be_visible()
    # A search can contain e.
    find.fill("r")
    find.press("e")
    expect(find).to_have_value("re")
    expect(piece.locator("[data-sheet]")).to_have_count(0)
    find.fill("")
    find.press("ArrowDown")
    find.press("e")
    sheet = piece.locator("[data-sheet]")
    expect(sheet.locator(".ph b")).to_have_text("Project preset proj-a")
    expect(menu).to_have_count(0)
    expect(sheet.locator('[data-row="names"]')).to_be_visible()
    expect(piece.locator("[data-sheet]:focus-within")).to_have_count(1)
    page.keyboard.press("Escape")
    expect(sheet).to_have_count(0)


class HeldSheetNames:
    """Holds the sheet's names read (one with a `project` query) from the moment it is
    made until `release`; every other names read is answered at once."""

    def __init__(self, page):
        self.page = page
        self.held = []
        self.holding = True
        page.route(AGENT_NAMES, self.answer)

    def answer(self, route):
        query = parse_qs(urlsplit(route.request.url).query)
        if self.holding and "project" in query:
            self.held.append(route)
        else:
            answer_names(route)

    def release(self):
        self.holding = False
        for route in self.held:
            answer_names(route)
        self.held.clear()
        self.page.unroute(AGENT_NAMES, self.answer)


def test_the_sheet_keeps_the_caret_in_name_when_its_names_line_arrives_late(page):
    held = HeldSheetNames(page)
    piece = kit.open_home(page)
    menu = open_palette(piece, "project")
    menu.locator(".find").press("ArrowDown")
    expect(menu.locator(".pr.act")).to_have_attribute("data-preset", "project:proj-a")
    menu.locator(".find").press("e")
    sheet = piece.locator("[data-sheet]")
    expect(sheet.locator(".ph b")).to_have_text("Project preset proj-a")
    expect(menu).to_have_count(0)
    name = sheet.locator('[data-row="name"] input')
    expect(name).to_be_focused()
    held.release()
    expect(sheet.locator('[data-row="names"]')).to_be_visible()
    expect(name).to_be_focused()
    page.keyboard.press("Escape")
    expect(sheet).to_have_count(0)


FORM = re.compile(r"/m/launcher/api/form(\?.*)?$")


class HeldForms:
    """Holds every read of a form from the moment it is made until `release`; reads made
    after that go on at once."""

    def __init__(self, page):
        self.page = page
        self.held = []
        self.holding = True
        page.route(FORM, self.answer)

    def answer(self, route):
        if self.holding:
            self.held.append(route)
        else:
            route.continue_()

    def release(self):
        self.holding = False
        for route in self.held:
            route.continue_()
        self.held.clear()
        self.page.unroute(FORM, self.answer)


def opened_on_hold(page, piece, opens):
    """The sheet `opens` brings up while its form is still on its way: the focus is in it
    at once, and Escape closes it. The form, answered late, opens nothing again."""
    forms = HeldForms(page)
    try:
        with page.expect_request(FORM):
            opens()
        sheet = piece.locator("[data-sheet]")
        expect(sheet).to_be_visible()
        expect(sheet.locator('[data-act="save"]')).to_be_disabled()
        expect(sheet).to_be_focused()
        page.keyboard.press("Escape")
        expect(sheet).to_have_count(0)
        expect(piece.locator("textarea")).to_be_focused()
    finally:
        forms.release()
    expect(piece.locator("[data-sheet]")).to_have_count(0)


@pytest.mark.parametrize("viewport", [DESK, PHONE], ids=["desk", "phone"])
def test_escape_closes_the_sheet_while_its_form_is_still_being_read(shell, ui_contexts, viewport):
    page = ui_contexts(shell, viewport=viewport).pages[0]
    piece = kit.open_home(page)

    def press_e():
        menu = open_palette(piece, "project")
        menu.locator(".find").press("ArrowDown")
        expect(menu.locator(".pr.act")).to_have_attribute("data-preset", "project:proj-a")
        menu.locator(".find").press("e")

    def click_edit():
        menu = open_palette(piece, "seat")
        row = menu.locator('.pr[data-preset="seat:planner"]')
        row.hover()
        expect(row).to_have_class(re.compile(r"\bact\b"))
        row.get_by_role("button", name="Edit planner").click()

    def click_new():
        open_palette(piece, "seat").get_by_role("button", name="+ New seat preset").click()

    for opens in (press_e, click_edit, click_new):
        opened_on_hold(page, piece, opens)
    # Reopen reads the preset again; the sheet keeps the focus while it does.
    sheet = open_sheet(piece, "project", "proj-a")

    def changed(route):
        if route.request.method != "POST":
            route.continue_()
            return
        route.fulfill(json=CHANGED)

    page.route("**/m/launcher/api/preset", changed)
    try:
        sheet.get_by_role("button", name="Save preset").click()
        banner = sheet.locator('[data-banner="preset-changed"]')

        def reopen():
            banner.get_by_role("button", name="Reopen").click()
            expect(banner).to_have_count(0)

        opened_on_hold(page, piece, reopen)
    finally:
        page.unroute("**/m/launcher/api/preset", changed)


def test_the_sheet_fills_a_narrow_page_and_sits_at_the_desk_edge(page, shell, ui_contexts):
    piece = kit.open_home(page)
    sheet = open_sheet(piece, "project", "proj-a")
    box = sheet.bounding_box()
    width = page.viewport_size["width"]
    assert box["width"] < 500, box
    assert abs(box["x"] + box["width"] - width) <= 2, box
    phone = ui_contexts(shell, viewport=PHONE).pages[0]
    piece = kit.open_home(phone)
    menu = open_palette(piece, "seat")
    expect(menu.get_by_role("button", name="+ New seat preset")).to_be_visible()
    menu.locator("button.close").click()
    expect(menu).to_have_count(0)
    sheet = open_sheet(piece, "seat", "planner")
    box = sheet.bounding_box()
    assert box["x"] < 1 and box["y"] < 1, box
    assert abs(box["width"] - PHONE["width"]) <= 1, box
    assert abs(box["height"] - PHONE["height"]) <= 1, box
    expect(sheet.locator(".ph b")).to_have_text("Seat preset planner")


def test_new_project_preset_starts_from_defaults_and_writes_only_the_rows_set(page, preset_file):
    piece = kit.open_home(page)
    piece.get_by_role("button", name="Options", exact=True).click()
    expect(piece.locator("[data-panel]")).to_be_visible()
    sheet = open_new(piece, "project")
    expect(piece.locator("[data-panel]")).to_have_count(0)
    expect(sheet.locator(".ph b")).to_have_text("New project preset")
    expect(sheet.locator(".ssub")).to_have_text("where to work, by project")
    start = sheet.locator('[data-row="start_from"] select')
    expect(start.locator('option[value=""]')).to_have_text("Your defaults")
    expect(start.locator('option[value="project.proj-a"]')).to_have_text("proj-a")
    expect(start.locator('option[value="project.anywhere"]')).to_have_text("anywhere")
    expect(start.locator('option[value="seat.planner"]')).to_have_count(0)
    create = sheet.get_by_role("button", name="Create preset")
    expect(create).to_have_class(re.compile(r"\bwait\b"))
    sheet.locator('[data-row="name"] input').fill("fresh")
    open_group(sheet, "model")
    sheet.locator('[data-control="model"]').fill("haiku")
    create.click()
    expect(sheet).to_have_count(0)
    saved = tomllib.loads(preset_file.read_text())
    fresh = saved["project"]["fresh"]
    assert fresh.get("model") == "haiku", fresh
    assert "effort" not in fresh, fresh
    assert saved["seat"]["planner"]["brief"] == "plan the week"


def test_new_seat_preset_copies_another_seat_and_a_taken_name_sits_under_name(page, preset_file):
    piece = kit.open_home(page)
    sheet = open_new(piece, "seat")
    expect(sheet.locator(".ph b")).to_have_text("New seat preset")
    expect(sheet.locator('[data-row="start_from"] select option[value="project.proj-a"]')).to_have_count(0)
    sheet.locator('[data-row="start_from"] select').select_option("seat.planner")
    expect(sheet.locator('[data-row="home"] input')).to_have_value("proj-b")
    expect(sheet.locator('[data-source="home"]')).to_contain_text("set in this preset")
    expect(sheet.locator('[data-row="brief"]')).to_contain_text("inline text, kept")
    open_group(sheet, "model")
    expect(sheet.locator('[data-control="model"]')).to_have_value("opus")
    expect(sheet.locator('[data-source="model"]')).to_contain_text("set in this preset")
    expect(sheet.locator('[data-control="effort"]')).to_have_value("high")
    sheet.locator('[data-row="name"] input').fill("scout")
    sheet.get_by_role("button", name="Create preset").click()
    expect(sheet).to_have_count(0)
    expect(piece.locator("textarea")).to_be_focused()
    saved = tomllib.loads(preset_file.read_text())["seat"]["scout"]
    assert saved["model"] == "opus", saved
    assert saved["effort"] == "high", saved
    assert saved["home"] == "proj-b", saved
    assert saved["brief"] == "plan the week", saved
    assert saved["harness"] == "claude", saved

    sheet = open_new(piece, "seat")
    sheet.locator('[data-row="start_from"] select').select_option("seat.planner")
    open_group(sheet, "model")
    expect(sheet.locator('[data-control="model"]')).to_have_value("opus")
    sheet.locator('[data-control="model"]').fill("sonnet")
    sheet.locator('[data-row="name"] input').fill("helper")
    sheet.get_by_role("button", name="Create preset").click()
    expect(sheet).to_have_count(0)
    expect(piece.locator("textarea")).to_be_focused()
    overlaid = tomllib.loads(preset_file.read_text())["seat"]["helper"]
    assert overlaid["model"] == "sonnet", overlaid
    assert overlaid["effort"] == "high" and overlaid["brief"] == "plan the week", overlaid

    sheet = open_new(piece, "seat")
    sheet.locator('[data-row="name"] input').fill("planner")
    sheet.get_by_role("button", name="Create preset").click()
    expect(sheet.locator('[data-problem="name"]')).to_contain_text("already exists")
    expect(sheet.locator(".pbanner")).to_have_count(0)
    assert tomllib.loads(preset_file.read_text())["seat"]["planner"]["brief"] == "plan the week"


def test_a_project_preset_shows_its_names_from_agent_names(page, shell):
    """The names line draws the names `/api/agent-names` gives the preset as the sheet has
    it: the project's lead and every associated agent, the pattern's next name, each
    marked running, taken or next, then `…`; `from the project` when it names one. It
    follows an unsaved Project."""
    page.route(AGENT_NAMES, answer_names)
    piece = kit.open_home(page)
    sheet = open_sheet(piece, "project", "proj-a")
    rows = sheet.locator('[data-body="preset"] [data-row]')
    expect(rows.nth(2)).to_have_attribute("data-row", "names")
    names = sheet.locator('[data-row="names"]')
    expect(names).to_contain_text(
        "lead-a (running), helper (next), ops, review, proj-a-worker-1, …")
    expect(names.locator("b")).to_have_text("helper")
    expect(names).to_contain_text("from the project")
    expect(names.locator("input, select, textarea")).to_have_count(0)
    project = sheet.locator('[data-row="project"] [data-control="project"]')
    project.fill("proj-b")
    project.blur()
    expect(names).to_contain_text("proj-b-lead (next), proj-b-helper, …")
    expect(names).not_to_contain_text("lead-a")
    sheet.get_by_role("button", name="Cancel").click()
    expect(sheet).to_have_count(0)

    sheet = open_sheet(piece, "project", "anywhere")
    names = sheet.locator('[data-row="names"]')
    expect(names).to_contain_text("anywhere-lead (next), anywhere-helper, …")
    expect(names.locator('[data-source="names"]')).to_have_count(0)
    expect(names).not_to_contain_text("from the project")

    sheet = open_sheet(piece, "seat", "planner")
    expect(sheet.locator('[data-row="names"]')).to_have_count(0)
    sheet.get_by_role("button", name="Cancel").click()
    expect(sheet).to_have_count(0)


def test_a_new_project_preset_shows_the_names_of_the_project_it_names(page):
    """A new project preset has no names line until it has a name or a project; then it
    draws the names that preset would take, before it is created."""
    page.route(AGENT_NAMES, answer_names)
    piece = kit.open_home(page)
    sheet = open_new(piece, "project")
    rows = sheet.locator('[data-body="preset"] [data-row]')
    expect(rows.nth(2)).to_have_attribute("data-row", "start_from")
    names = sheet.locator('[data-row="names"]')
    expect(names).to_have_count(0)
    project = sheet.locator('[data-row="project"] [data-control="project"]')
    project.fill("proj-b")
    project.blur()
    expect(rows.nth(2)).to_have_attribute("data-row", "names")
    expect(names).to_contain_text("proj-b-lead (next), proj-b-helper, …")
    expect(names).to_contain_text("from the project")
    # A project projects doesn't know gives the preset's own pattern, not the project's.
    project.fill("nowhere")
    project.blur()
    expect(names).to_contain_text("nowhere-lead (next), nowhere-helper, …")
    expect(names).not_to_contain_text("from the project")
    project.fill("")
    project.blur()
    sheet.locator('[data-row="name"] input').fill("scratch")
    sheet.locator('[data-row="name"] input').blur()
    expect(names).to_contain_text("scratch-lead (next), scratch-helper, …")
    expect(names).not_to_contain_text("from the project")
    sheet.get_by_role("button", name="Cancel").click()
    expect(sheet).to_have_count(0)


def test_without_projects_a_project_preset_draws_no_names_line_at_desk_and_phone_width(
        ui_shells, ui_contexts, module_fake, on_path):
    shell = ui_shells(leave_out=["comms", "projects"], **module_fake.options())
    write_presets(shell, PRESETS)
    page = ui_contexts(shell, viewport=DESK).pages[0]
    page.route(AGENT_NAMES, answer_names)
    piece = kit.open_home(page)
    sheet = open_sheet(piece, "project", "proj-a")
    expect(sheet.locator('[data-row="project"] [data-control="project"]')).to_have_value("proj-a")
    expect(sheet.locator('[data-row="names"]')).to_have_count(0)

    # The same small install on a phone: the sheet fills the screen and draws no names.
    phone = ui_contexts(shell, viewport=PHONE).pages[0]
    phone.route(AGENT_NAMES, answer_names)
    piece = kit.open_home(phone)
    sheet = open_sheet(piece, "project", "proj-a")
    box = sheet.bounding_box()
    assert box["x"] < 1 and box["y"] < 1, box
    assert abs(box["width"] - PHONE["width"]) <= 1, box
    assert abs(box["height"] - PHONE["height"]) <= 1, box
    expect(sheet.locator(".ph b")).to_have_text("Project preset proj-a")
    expect(sheet.locator('[data-row="names"]')).to_have_count(0)
    sheet.get_by_role("button", name="Cancel").click()
    expect(sheet).to_have_count(0)
    sheet = open_new(piece, "seat")
    expect(sheet.locator(".ph b")).to_have_text("New seat preset")
    assert sheet.bounding_box()["width"] <= PHONE["width"] + 1


def test_remove_asks_once_then_takes_the_preset_out(page, preset_file):
    piece = kit.open_home(page)
    sheet = open_new(piece, "project")
    expect(sheet.locator('[data-act="remove"]')).to_have_count(0)
    sheet.get_by_role("button", name="Cancel").click()
    expect(sheet).to_have_count(0)

    sheet = open_sheet(piece, "project", "anywhere")
    remove = sheet.locator('[data-act="remove"]')
    expect(remove).to_have_text("Remove")
    remove.click()
    expect(sheet.locator(".askrm")).to_have_text("Remove this preset?")
    assert "anywhere" in tomllib.loads(preset_file.read_text())["project"]
    remove.click()
    expect(sheet).to_have_count(0)
    expect(piece.locator("textarea")).to_be_focused()
    assert "anywhere" not in tomllib.loads(preset_file.read_text())["project"]

    menu = open_palette(piece, "seat")
    menu.locator('.pr[data-preset="seat:planner"] .nm').click()
    expect(piece.locator('[data-item="seat-preset"] button.pre')).to_contain_text("planner")
    sheet = open_sheet(piece, "seat", "planner")
    sheet.locator('[data-act="remove"]').click()
    sheet.locator('[data-act="remove"]').click()
    expect(sheet).to_have_count(0)
    expect(piece.locator('[data-item="seat-preset"] button.pre')).to_contain_text("none")
    assert "planner" not in tomllib.loads(preset_file.read_text())["seat"]

    sheet = open_sheet(piece, "project", "proj-a")

    def answer(route):
        if route.request.method != "POST":
            route.continue_()
            return
        route.fulfill(status=200, content_type="application/json", json=CHANGED)

    page.route("**/m/launcher/api/preset-remove", answer)
    try:
        sheet.locator('[data-act="remove"]').click()
        sheet.locator('[data-act="remove"]').click()
        banner = sheet.locator('[data-banner="preset-changed"]')
        expect(banner).to_contain_text("model differs")
        expect(banner.get_by_role("button", name="Reopen")).to_be_visible()
        expect(sheet.locator(".askrm")).to_have_count(0)
        banner.get_by_role("button", name="Reopen").click()
        expect(banner).to_have_count(0)
        assert tomllib.loads(preset_file.read_text())["project"]["proj-a"]["model"] == "sonnet"
    finally:
        page.unroute("**/m/launcher/api/preset-remove", answer)


# --- the rows some launch target takes -------------------------------------------------------

@pytest.fixture(scope="module")
def toy(ui_shells, module_fake, tmp_path_factory, on_path):
    """A shell whose page servers ship the test harness `toy` (`kit.toy_site`), whose comms
    rows its `acp` target and a slot take and its terminal doesn't, with a seat on it."""
    options = module_fake.options()
    site = kit.toy_site(tmp_path_factory.mktemp("toy-site"))
    shell = ui_shells(**{**options, "site": [str(site), *options["site"]]})
    write_presets(shell, '[seat.scout]\nharness = "toy"\n')
    return shell


def test_a_seats_sheet_draws_a_row_only_some_target_of_its_harness_takes(toy, ui_contexts):
    kit.fresh_place(toy)
    page = ui_contexts(toy, viewport=DESK).pages[0]
    piece = kit.open_home(page)
    sheet = open_sheet(piece, "seat", "scout")
    expect(sheet.locator('[data-row="identity"]')).to_have_count(1)
    open_group(sheet, "seat")
    sheet.locator('button[data-sub="seat/Comms"]').click()
    takes = sheet.locator('[data-body="seat"] [data-row="takes_policy_directors"]')
    expect(takes).to_be_visible()
    # Saving checks the preset: a row some target takes is saved.
    takes.get_by_label("Takes policy directors", exact=True).uncheck()
    sheet.get_by_role("button", name="Save preset").click()
    expect(sheet).to_have_count(0)
    saved = tomllib.loads(presets.path(env=toy.env).read_text())["seat"]["scout"]
    assert saved == {"harness": "toy", "takes_policy_directors": False}, saved



def test_a_seats_sheet_draws_who_may_steer_it_beside_the_directors_and_saves_it(
        toy, ui_contexts):
    write_presets(toy, '[seat.scout]\nharness = "toy"\n')
    kit.fresh_place(toy)
    page = ui_contexts(toy, viewport=DESK).pages[0]
    piece = kit.open_home(page)
    sheet = open_sheet(piece, "seat", "scout")
    open_group(sheet, "seat")
    sheet.locator('button[data-sub="seat/Comms"]').click()
    steer = sheet.locator('[data-body="seat"] [data-row="steered_by"]')
    expect(steer).to_be_visible()
    drawn = sheet.locator('[data-body="seat"] [data-row]').evaluate_all(
        "rows => rows.map(row => row.dataset.row)")
    assert drawn.index("director") < drawn.index("takes_policy_directors") \
        < drawn.index("steered_by"), drawn
    assert drawn.index("steered_by") == drawn.index("takes_policy_directors") + 1, drawn
    expect(steer).to_contain_text("Who may steer it")
    steer.locator("select").select_option("nobody")
    sheet.get_by_role("button", name="Save preset").click()
    expect(sheet).to_have_count(0)
    saved = tomllib.loads(presets.path(env=toy.env).read_text())["seat"]["scout"]
    assert saved == {"harness": "toy", "steered_by": "nobody"}, saved


def test_a_seats_sheet_draws_always_gets_comms_tools_after_who_may_steer_it_and_saves_it(
        toy, ui_contexts):
    write_presets(toy, '[seat.scout]\nharness = "toy"\n')
    kit.fresh_place(toy)
    page = ui_contexts(toy, viewport=DESK).pages[0]
    piece = kit.open_home(page)
    sheet = open_sheet(piece, "seat", "scout")
    open_group(sheet, "seat")
    sheet.locator('button[data-sub="seat/Comms"]').click()
    tools = sheet.locator('[data-body="seat"] [data-row="comms_tools"]')
    expect(tools).to_be_visible()
    drawn = sheet.locator('[data-body="seat"] [data-row]').evaluate_all(
        "rows => rows.map(row => row.dataset.row)")
    assert drawn.index("comms_tools") == drawn.index("steered_by") + 1, drawn
    tools.get_by_label("Always gets comms' tools", exact=True).check()
    sheet.get_by_role("button", name="Save preset").click()
    expect(sheet).to_have_count(0)
    saved = tomllib.loads(presets.path(env=toy.env).read_text())["seat"]["scout"]
    assert saved == {"harness": "toy", "comms_tools": True}, saved


# --- At its start on the sheet -----------------------------------------------------------

LISTED = PRESETS.replace(
    '[seat.planner]\nharness = "claude"\n',
    '[seat.planner]\nharness = "claude"\nstart_text_off = ["memory"]\n',
    1,
)
DEFAULTS_OFF = '[defaults]\nstart_text_off = ["memory"]\n\n' + PRESETS


def _sheet_count(body):
    """A count answer whose own-files line fits the sheet, named for the launch's tool."""
    off = body.get("off") or []
    harness = ((body.get("launch") or {}).get("values") or {}).get("harness")
    rows = []
    for key, label, tokens in (("memory", "Memory", 65), ("notes", "Notes", 42)):
        rows.append(_row(key, label, None, is_off=True) if key in off else _row(key, label, tokens))
    rows.append(_row("launcher", "Launcher", 100, fixed="always there"))
    answer = _count(sum(row["tokens"] or 0 for row in rows), rows=rows,
                    harness_name="Codex" if harness == "codex" else "Claude Code")
    answer["own"]["reasons"] = ["global.md: once you allow it"]
    return answer


def _cost_routes(page, *, defaults=(), seen=None):
    """Start texts and the count, answered here so the sheet does not wait on turns."""
    page.route(TEXTS, lambda route: route.fulfill(json=_texts(off=list(defaults))))

    def answer(route):
        body = route.request.post_data_json or {}
        if seen is not None:
            seen.append(body)
        route.fulfill(json=_sheet_count(body))

    page.route(COUNT, answer)


def _open_listed(page, shell, text, *, kind="seat", name="planner", defaults=(), settled=True):
    write_presets(shell, text)
    piece = kit.open_home(page)
    sheet = open_new(piece, kind) if name is None else open_sheet(piece, kind, name)
    part = sheet.get_by_role("group", name="At its start")
    if settled:
        expect(part.get_by_role("status")).to_have_text(re.compile(r"tokens from Moxi"))
    else:
        # A held count never reaches a total, and past its own wait the line is a failure.
        expect(part.get_by_role("switch", name="Memory")).to_be_visible()
    return piece, sheet, part


def _tab_to(page, target, limit=80):
    for _ in range(limit):
        if target.evaluate("el => el.matches(':focus')"):
            return
        page.keyboard.press("Tab")
    raise AssertionError("the control was not reached")


def _drop(routes, *, answer=None):
    """Finish routes a test held, so a failure does not leave them pending at teardown."""
    while routes:
        route = routes.pop()
        try:
            if answer is None:
                route.abort()
            else:
                route.fulfill(json=answer)
        except PlaywrightError:
            pass


def _within_panel(sheet):
    boxes = sheet.evaluate("""el => {
        const part = el.querySelector("[data-start-cost]");
        const host = el.querySelector("moxi-launcher-start-cost");
        const panel = el.getBoundingClientRect();
        const box = part === null ? null : part.getBoundingClientRect();
        return {
            panel: {x: panel.x, right: panel.right},
            part: box === null ? null : {x: box.x, right: box.right},
            host: host === null ? null : {
                scroll: host.scrollHeight, client: host.clientHeight,
                wide: host.scrollWidth, box: host.clientWidth,
            },
        };
    }""")
    assert boxes["part"] is not None and boxes["host"] is not None, boxes
    assert boxes["part"]["x"] >= boxes["panel"]["x"] - 1, boxes
    assert boxes["part"]["right"] <= boxes["panel"]["right"] + 1, boxes
    host = boxes["host"]
    assert host["scroll"] <= host["client"] + 1, host
    assert host["wide"] <= host["box"] + 1, host


def test_a_saved_seat_opens_on_its_list_and_save_writes_a_switch(page, shell, preset_file):
    """The switches open as the preset saved them. Turning one off and Save writes that
    list. Closing Preset leaves the part. Options still draws the plain row."""
    _cost_routes(page)
    piece, sheet, part = _open_listed(page, shell, LISTED)
    expect(sheet.locator('[data-row="start_text_off"]')).to_have_count(0)
    expect(part.get_by_role("switch", name="Memory")).not_to_be_checked()
    expect(part.get_by_role("switch", name="Notes")).to_be_checked()
    expect(part.get_by_text("Your own instruction files:", exact=False)).to_be_visible()
    expect(sheet.locator('[data-source="start_text_off"]')).to_contain_text("set by the seat planner")
    sheet.locator('button[data-group="preset"]').click()
    expect(sheet.locator('[data-body="preset"]')).to_have_count(0)
    expect(part).to_be_visible()
    expect(sheet.locator('button[data-group="seat"] .sum')).not_to_contain_text("Start texts")
    part.get_by_role("switch", name="Notes").click()
    expect(part.get_by_role("switch", name="Notes")).not_to_be_checked()
    sheet.get_by_role("button", name="Save preset").click()
    expect(sheet).to_have_count(0)
    saved = tomllib.loads(preset_file.read_text())["seat"]["planner"]
    assert saved["start_text_off"] == ["memory", "notes"], saved

    piece.get_by_role("button", name="Options", exact=True).click()
    panel = piece.locator("[data-panel]")
    panel.locator('button[data-group="seat"]').click()
    panel.locator('button[data-sub="seat/Instructions"]').click()
    expect(panel.locator('[data-row="start_text_off"]')).to_be_visible()
    expect(panel.locator("moxi-launcher-start-cost")).to_have_count(0)


def test_turning_every_text_on_over_the_defaults_writes_an_empty_list(page, shell, preset_file):
    _cost_routes(page, defaults=["memory"])
    _piece, sheet, part = _open_listed(page, shell, DEFAULTS_OFF)
    memory = part.get_by_role("switch", name="Memory")
    expect(memory).not_to_be_checked()
    memory.click()
    expect(memory).to_be_checked()
    sheet.get_by_role("button", name="Save preset").click()
    expect(sheet).to_have_count(0)
    saved = tomllib.loads(preset_file.read_text())["seat"]["planner"]
    assert saved["start_text_off"] == [], saved


def test_clear_drops_the_list_and_save_without_a_change_keeps_the_file(page, shell, preset_file):
    _cost_routes(page)
    _piece, sheet, part = _open_listed(page, shell, LISTED)
    before = preset_file.read_bytes()
    sheet.get_by_role("button", name="Save preset").click()
    expect(sheet).to_have_count(0)
    assert preset_file.read_bytes() == before

    _piece, sheet, part = _open_listed(page, shell, LISTED)
    sheet.get_by_role("button", name="Clear Start texts left out").click()
    expect(part.get_by_role("switch", name="Memory")).to_be_checked()
    expect(part.get_by_role("switch", name="Notes")).to_be_checked()
    sheet.get_by_role("button", name="Save preset").click()
    expect(sheet).to_have_count(0)
    assert "start_text_off" not in tomllib.loads(preset_file.read_text())["seat"]["planner"]


def test_find_shows_the_part_once_and_a_refusal_stands_under_it(page, shell, preset_file):
    _cost_routes(page)

    def refuse(route):
        path = urlsplit(route.request.url).path
        if route.request.method == "POST" and path.endswith("/api/preset"):
            route.fulfill(json={
                "refused": {"code": "bad-value", "row": "start_text_off",
                            "problem": "notes is not a start text", "hint": "name one turns lists"},
                "rows": [], "changed": False, "preset": None,
                "problems": [{"where": "seat.planner", "key": "start_text_off",
                              "problem": "notes is not a start text", "hint": "name one turns lists",
                              "code": "bad-value", "level": "error"}],
            })
            return
        route.fallback()

    page.route("**/m/launcher/api/preset", refuse)
    _piece, sheet, part = _open_listed(page, shell, LISTED)
    find = sheet.get_by_role("textbox", name="Find an option")
    for query in ("start texts", "start_text_off", "run:<path>"):
        find.fill(query)
        expect(sheet.locator("[data-start-cost]")).to_have_count(1)
        expect(sheet.locator('[data-row="start_text_off"]')).to_have_count(0)
        expect(sheet.locator("[data-start-cost] .at")).to_have_text("Seat › Instructions")
    find.fill("no-such-option-zz")
    expect(sheet.get_by_text("No option matches.")).to_be_visible()
    expect(sheet.locator("[data-start-cost]")).to_have_count(0)
    find.fill("")
    expect(part).to_be_visible()
    expect(sheet.locator('[data-body="preset"] [data-row="name"]')).to_be_visible()
    sheet.get_by_role("button", name="Save preset").click()
    expect(sheet.locator('[data-problem="start_text_off"]')).to_have_text(
        "notes is not a start text. name one turns lists.")
    expect(sheet.locator("[data-banner]")).to_have_count(0)
    expect(sheet.locator("[data-start-cost]")).to_contain_text("notes is not a start text")


def test_save_while_the_count_hangs_still_writes_the_list(page, shell, preset_file):
    held = []
    saves = []
    page.route(TEXTS, lambda route: route.fulfill(json=_texts()))
    page.route(COUNT, lambda route: held.append(route))
    try:
        _piece, sheet, part = _open_listed(page, shell, LISTED, settled=False)
        expect(part.get_by_role("status")).to_have_text("counting")
        notes = part.get_by_role("switch", name="Notes")
        notes.click()
        expect(notes).not_to_be_checked()

        def hold_save(route):
            path = urlsplit(route.request.url).path
            if route.request.method == "POST" and path.endswith("/api/preset"):
                saves.append(route)
                return
            route.fallback()

        page.route("**/m/launcher/api/preset", hold_save)
        with page.expect_request(lambda request: request.method == "POST"
                                  and urlsplit(request.url).path.endswith("/api/preset")) as sent:
            sheet.get_by_role("button", name="Save preset").click()
        assert sent.value.post_data_json["values"]["start_text_off"] == ["memory", "notes"]
        expect(notes).to_be_disabled()
        expect(sheet.get_by_role("button", name="Clear Start texts left out")).to_be_disabled()
        assert held, "the count was not still out"
        saves.pop().continue_()
        expect(sheet).to_have_count(0)
        saved = tomllib.loads(preset_file.read_text())["seat"]["planner"]
        assert saved["start_text_off"] == ["memory", "notes"], saved
    finally:
        _drop(saves)
        _drop(held, answer=_count())


def test_a_switch_keeps_focus_through_the_count_and_escape_closes(page, shell, preset_file):
    held = []
    page.route(TEXTS, lambda route: route.fulfill(json=_texts()))
    page.route(COUNT, lambda route: held.append(route))
    try:
        _piece, sheet, part = _open_listed(page, shell, LISTED, settled=False)
        name = sheet.locator('[data-row="name"] input')
        expect(name).to_be_focused()
        switch = part.get_by_role("switch", name="Memory")
        _tab_to(page, switch)
        page.keyboard.press("Space")
        expect(switch).to_be_checked()
        expect(switch).to_be_focused()
        expect(part.get_by_role("status")).to_have_text("counting")
        # A press asks again once the open count returns, so later counts answer at once.
        page.unroute(COUNT)
        page.route(COUNT, lambda route: route.fulfill(json=_count()))
        while held:
            held.pop(0).fulfill(json=_count())
        expect(part.get_by_role("status")).to_have_text(re.compile(r"tokens from Moxi"))
        expect(switch).to_be_focused()
        _tab_to(page, sheet.get_by_role("button", name="Save preset"))
        switch.focus()
        page.keyboard.press("Escape")
        expect(sheet).to_have_count(0)
    finally:
        _drop(held, answer=_count())


def test_changing_the_tool_counts_once_when_the_new_form_is_in(page, shell, preset_file):
    seen = []

    def answer(route):
        body = route.request.post_data_json or {}
        seen.append(body)
        payload = _sheet_count(body)
        if ((body.get("launch") or {}).get("values") or {}).get("harness") == "codex":
            payload["total_tokens"] = 321
        route.fulfill(json=payload)

    page.route(TEXTS, lambda route: route.fulfill(json=_texts()))
    page.route(COUNT, answer)
    _piece, sheet, part = _open_listed(page, shell, LISTED)
    expect(part.locator(".heading")).to_contain_text("on Claude Code")
    part.locator("[role=status]").evaluate("""el => {
        window.costTotals = [];
        new MutationObserver(() => window.costTotals.push(el.textContent.trim()))
          .observe(el, {subtree: true, characterData: true, childList: true});
    }""")
    held = []

    def gate(route):
        if "harness=codex" in route.request.url and "seat=planner" in route.request.url:
            held.append(route)
            return
        route.fallback()

    page.route("**/m/launcher/api/form**", gate)
    open_group(sheet, "model")
    select = sheet.locator('[data-control="harness"]')
    with page.expect_request(lambda request: "harness=codex" in request.url and "seat=planner" in request.url):
        select.select_option("codex")
    assert held
    assert not any(((body.get("launch") or {}).get("values") or {}).get("harness") == "codex" for body in seen)
    expect(part.locator(".heading")).to_contain_text("on Claude Code")
    before = len(seen)
    held.pop().fallback()
    expect(part.locator(".heading")).to_contain_text("on Codex")
    expect(part.get_by_role("status")).to_have_text("About 321 tokens from Moxi")
    codex = [body for body in seen[before:]
             if ((body.get("launch") or {}).get("values") or {}).get("harness") == "codex"]
    assert len(codex) == 1, seen[before:]
    assert codex[0]["own_folder"] is False
    assert page.evaluate("window.costTotals") == ["About 321 tokens from Moxi"]


def test_a_project_preset_and_an_address_show_the_part(page, shell, preset_file):
    _cost_routes(page)
    piece, sheet, _part = _open_listed(page, shell, LISTED, kind="project", name="proj-a")
    expect(sheet.locator("[data-start-cost]")).to_have_count(1)
    expect(sheet.locator('[data-row="start_text_off"]')).to_have_count(0)
    sheet.get_by_role("button", name="Cancel").click()
    sheet = open_new(piece, "project")
    expect(sheet.get_by_role("group", name="At its start")).to_be_visible()
    sheet.get_by_role("button", name="Cancel").click()

    page.goto("/m/ui/box/edit-seat/planner")
    piece = kit.home_prompt(page)
    sheet = piece.locator("[data-sheet]")
    expect(sheet.get_by_role("button", name="Save preset")).to_be_enabled()
    expect(sheet.get_by_role("switch", name="Memory")).not_to_be_checked()
    page.keyboard.press("Escape")
    expect(sheet).to_have_count(0)


@pytest.mark.timeout(240, method="thread")
def test_the_part_stays_inside_the_panel_at_each_width(page, shell, preset_file, ui_clip_check):
    """At a desk, a narrow window and a phone, in light and dark, the part stays inside
    the sheet and does not scroll on its own. The window is set before the sheet opens.
    At 720 and under the sheet fills the page, so the clipped-text check leaves the band
    as it is."""
    _cost_routes(page)
    sizes = ((1440, 900, True), (720, 900, False), (390, 844, False))
    for scheme in ("light", "dark"):
        page.emulate_media(color_scheme=scheme)
        for width, height, band in sizes:
            page.set_viewport_size({"width": width, "height": height})
            _piece, sheet, part = _open_listed(page, shell, LISTED)
            expect(part.get_by_text("Your own instruction files:", exact=False)).to_be_visible()
            _within_panel(sheet)
            ui_clip_check(page, widths=(width,), height=height, toggle_band=band)
            expect(part).to_be_visible()
            _within_panel(sheet)


@pytest.mark.render
def test_a_saved_seat_sheet_with_its_start_renders_whole(page, shell, preset_file, ui_render, monkeypatch):
    browser = pytest.importorskip("moxi_ui.testing.browser", reason="ui is not installed")
    write_presets(shell, LISTED)

    def show(shown):
        _cost_routes(shown)
        shown.goto("/m/ui/box/edit-seat/planner")
        piece = kit.home_prompt(shown)
        part = piece.get_by_role("group", name="At its start")
        expect(part.get_by_role("status")).to_have_text("About 142 tokens from Moxi")
        expect(part.get_by_text("Your own instruction files:", exact=False)).to_be_visible()
        expect(part.get_by_role("switch", name="Memory")).not_to_be_checked()
        part.scroll_into_view_if_needed()

    show(page)
    open_page = browser._open_page
    flip_band = browser._flip_band

    def open_sheet_page(shown, module, route):
        open_page(shown, module, "")
        show(shown)

    def flip_band_beside_sheet(shown, *, show):
        # At 720 and under the sheet fills the page and covers the band's button.
        if shown.viewport_size["width"] > 720:
            flip_band(shown, show=show)

    monkeypatch.setattr(browser, "_open_page", open_sheet_page)
    monkeypatch.setattr(browser, "_flip_band", flip_band_beside_sheet)
    ui_render(page, module="ui", route="box/edit-seat/planner", fixed_text=True)


#: The presets, with the seat pilot set off the lists.
PILOT_UNLISTED = PRESETS.replace('[seat.pilot]\nharness = "claude"\n',
                                 '[seat.pilot]\nharness = "claude"\nlisted = false\n', 1)


@pytest.mark.render
def test_a_seat_sheet_at_its_top_with_its_listed_line_renders_whole(page, shell, preset_file, ui_render,
                                                                    monkeypatch):
    browser = pytest.importorskip("moxi_ui.testing.browser", reason="ui is not installed")
    write_presets(shell, PILOT_UNLISTED)
    route = "box/edit-seat/pilot"

    def listed_line(shown):
        sheet = kit.home_prompt(shown).locator('[data-sheet=""]')
        return sheet, sheet.locator('[data-row="listed"]')

    def show(shown):
        _cost_routes(shown)
        shown.goto(f"/m/ui/{route}")
        sheet, listed = listed_line(shown)
        expect(sheet.locator(".ph b")).to_have_text("Seat preset pilot")
        expect(listed.locator("select")).to_have_value("No")
        # The sheet opens at its top, with its Listed line in view.
        expect(listed).to_be_in_viewport()

    show(page)
    open_page = browser._open_page
    flip_band = browser._flip_band

    def open_sheet_page(shown, module, route):
        open_page(shown, module, "")
        show(shown)

    def flip_band_beside_sheet(shown, *, show):
        # At 720 and under the sheet fills the page and covers the band's button.
        if shown.viewport_size["width"] > 720:
            flip_band(shown, show=show)
        _sheet, listed = listed_line(shown)
        listed.scroll_into_view_if_needed()
        expect(listed).to_be_in_viewport()

    monkeypatch.setattr(browser, "_open_page", open_sheet_page)
    monkeypatch.setattr(browser, "_flip_band", flip_band_beside_sheet)
    ui_render(page, module="ui", route=route)
