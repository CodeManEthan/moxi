"""The two preset triggers on the line above Home's box in a browser, through a real shell
that starts the launcher's real page server, without comms: Home opening with no preset
and a project picked on the line applying none; the Project palette in its order, by
project and then by name, with find, its count and its keys; the Seat palette with a seat
a running launch holds marked `running` with `Open`, and a preset with an error marked
`needs a fix`; a preset picked and named in the launch with its values on the harness's
command line; a row's `Launch`, which launches the preset with no first turn and leaves
the box's text, and one with no place on the line, which says why and launches nothing
later; the seat line under the box; a seat that pins a slot launching in the slot
the button names; the line under the box for the rows a preset sets off the user's usual
values; a tool denied under a preset beside the preset's own rule; and, at phone width, a
palette that fills the screen with `Close`; and the Project palette open on a box address
with a preset a queue lane uses, which it leaves out.

A second, small install holds only ui and the launcher: no projects, so a project
preset's Project cell is empty, and no sessions, so `Open` opens the launch's row in
Home's Launches list; a presets file that can't be read shows both triggers and its
problem at each palette's foot.

The full shell runs the fake slots in slots' place, and both a fake `claude` first on
their `PATH`, so no launch starts a real session. The full shell's log is seeded with one
place ahead of the clock, the project `proj-a`, so Home always opens there.
"""

from __future__ import annotations

import json
import re
import sys
import uuid
from pathlib import Path

import pytest
from moxi import modules
from moxi_dev.testing import PROC_WAIT_S, wait_for
from playwright.sync_api import expect

import launcher_page_kit as kit
from moxi_launcher import presets

pytestmark = [pytest.mark.browser, pytest.mark.timeout(120, method="thread"),
              pytest.mark.skipif(not sys.platform.startswith("linux"),
                                 reason="projects' picker is checked in a browser on Linux")]

PREVIEW = "/m/launcher/api/preview"
DESK = {"width": 1280, "height": 900}
PHONE = {"width": 390, "height": 844}

PRESETS = """\
[seat.planner]
harness = "claude"
model = "opus"
effort = "high"
home = "proj-b"

[seat.pilot]
harness = "claude"
model = "sonnet"
slot = "3"

[seat.critic]
harness = "claude"
permission_mode = "bypassPermissions"

[seat.reviewer]
harness = "claude"
disallowed_tools = ["Bash(git push:*)"]

[seat.broken]
harness = "claude"
bogus_row = "x"

[project.proj-a]
project = "proj-a"
harness = "claude"
model = "sonnet"
effort = "low"

[project.B-main]
project = "proj-b"
harness = "claude"
model = "opus"

[project.a-review]
project = "proj-b"
harness = "claude"
effort = "high"

[project.anywhere]
harness = "claude"
model = "haiku"
"""

#: The Project palette's rows: by project, then by name, case folded; none-project last.
PROJECT_ROWS = ["No project preset", "proj-a", "a-review", "B-main", "anywhere"]
#: The Seat palette's rows: by name, case folded.
SEAT_ROWS = ["No seat preset", "broken", "critic", "pilot", "planner", "reviewer"]


@pytest.fixture(scope="module")
def harness(tmp_path_factory):
    return kit.Harness(tmp_path_factory.mktemp("fake-harness"))


@pytest.fixture(scope="module")
def on_path(harness):
    """The fake harness first on `PATH` for every shell this module starts."""
    with kit.first_on_path(harness.bin):
        yield


@pytest.fixture(scope="module")
def module_fake(tmp_path_factory):
    return kit.FakeSlots(tmp_path_factory.mktemp("fake-slots"))


def add_project(shell, key: str) -> Path:
    """The project `key` in the shell's own store, its root under the shell's home."""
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


def _without_comms(tmp_path_factory, module_fake) -> dict:
    """Shell options with fake slots and comms neither listed nor importable."""
    no_comms = kit.left_out(tmp_path_factory.mktemp("no-comms"), "comms")
    opts = module_fake.options()
    return {**opts, "site": [str(no_comms), *opts["site"]], "leave_out": ["comms"]}


@pytest.fixture(scope="module")
def shell(ui_shells, module_fake, tmp_path_factory, on_path):
    """A shell without comms, with the projects `proj-a` and `proj-b`, the presets above,
    both projects places the line offers, and `proj-a` the newest."""
    module_fake.script(placed=2, slots=kit.free(2, 3))
    shell = ui_shells(**_without_comms(tmp_path_factory, module_fake))
    root = add_project(shell, "proj-a")
    other = add_project(shell, "proj-b")
    write_presets(shell, PRESETS)
    kit.place(shell, "place-project-b", cwd=str(other), project_key="proj-b", at="2097-01-01T09:00:00.000000Z")
    kit.place(shell, "place-project", cwd=str(root), project_key="proj-a", at="2098-01-01T09:00:00.000000Z")
    return shell


@pytest.fixture(scope="module")
def fresh(ui_shells, module_fake, tmp_path_factory, on_path):
    """A shell without comms, with the projects `proj-a` and `proj-b`, the presets above and
    no place yet, so the line opens on `Project choose`."""
    module_fake.script(placed=2, slots=kit.free(2, 3))
    shell = ui_shells(**_without_comms(tmp_path_factory, module_fake))
    add_project(shell, "proj-a")
    add_project(shell, "proj-b")
    write_presets(shell, PRESETS)
    return shell


@pytest.fixture(scope="module")
def small(ui_shells, tmp_path_factory, on_path):
    """ui and the launcher alone, every other module neither listed nor importable, with
    the presets above."""
    gone = [found.name for found in modules.scan() if found.name not in ("ui", "launcher")]
    site = kit.left_out(tmp_path_factory.mktemp("small-site"), *gone)
    shell = ui_shells(site=[str(site)], leave_out=gone)
    write_presets(shell, PRESETS)
    return shell


@pytest.fixture
def fake(module_fake):
    """Slots 2 and 3 free, and a start placed in slot 2."""
    module_fake.script(placed=2, slots=kit.free(2, 3))
    return module_fake


@pytest.fixture(params=[DESK, PHONE], ids=["1280", "390"])
def size(request):
    return request.param


@pytest.fixture
def page(shell, fake, ui_contexts):
    return ui_contexts(shell, viewport=DESK).pages[0]


def trigger(piece, kind: str):
    """The `Project preset` (`project`) or `Seat preset` (`seat`) trigger's face."""
    return piece.locator(f'.where [data-item="{kind}-preset"] button.pre')


def palette(piece, kind: str):
    return piece.locator(f'[data-menu="{"projects" if kind == "project" else "seats"}"]')


def expect_faces(piece, project: str, seat: str) -> None:
    """The triggers read `project` and `seat`."""
    expect(trigger(piece, "project")).to_have_text(f"{project}▾")
    expect(trigger(piece, "seat")).to_have_text(f"{seat}▾")


def open_palette(piece, kind: str):
    trigger(piece, kind).click()
    menu = palette(piece, kind)
    expect(menu).to_be_visible()
    expect(menu.locator(".find")).to_be_focused()
    return menu


def pick_preset(piece, kind: str, key: str) -> None:
    """The preset `key` (`seat:<name>`, `project:<name>`, "" for none) picked in its palette."""
    open_palette(piece, kind).locator(f'.pr[data-preset="{key}"]').click()
    expect(palette(piece, kind)).to_have_count(0)


def pick_place(piece, key: str) -> None:
    """The project `key` picked from the places on the line above the box."""
    piece.locator(".where .face").click()
    piece.locator('[data-menu="where"] [data-tab="project"]').click()
    piece.locator(f'[data-menu="where"] .prow[data-place="key:{key}"]').click()


def expect_seat_line(piece, name: str, rest: str):
    """The seat line under the box reads `Seat <name> · <rest>`; returns the line."""
    line = piece.locator('[data-line="seat"]')
    expect(line.locator(".k")).to_have_text("Seat")
    expect(line.locator("b")).to_have_text(name)
    expect(line).to_have_text(f"Seat {name} · {rest}")
    return line


def headless(piece) -> None:
    piece.locator(".more").click()
    piece.locator('[data-menu="run"] button[data-run="Headless"]').click()
    expect(piece.locator(".go")).to_have_text("Launch headless")


def press(page, piece) -> dict:
    """Press the button once it can be pressed; returns the body the piece previews."""
    expect(piece.locator(".go")).to_be_enabled()
    with page.expect_request(lambda request: request.url.endswith(PREVIEW)) as sent:
        piece.locator(".go").click()
    return json.loads(sent.value.post_data)


def argv_of(harness, brief: str) -> list[str]:
    [run] = wait_for(lambda: [run for run in harness.runs() if brief in " ".join(run["argv"])],
                     PROC_WAIT_S, what="the fake harness's run with the brief")
    return run["argv"]


def flagged(argv: list[str], flag: str) -> list[str]:
    return [argv[at + 1] for at, word in enumerate(argv[:-1]) if word == flag]


# --- the full install ------------------------------------------------------------------------

def test_home_opens_with_no_preset_and_a_project_picked_applies_none(page):
    piece = kit.open_home(page)
    expect(piece.locator(".where .k")).to_have_text(["Project", "Project preset", "Seat preset"])
    expect(piece.locator(".where .face")).to_have_text("proj-a▾")
    # proj-a has a project preset of its own; Home opens with none applied all the same.
    expect_faces(piece, "none", "none")
    kit.assert_colour(trigger(piece, "project").locator(".p"), "text-dim")
    kit.expect_chip(piece.locator(".chip"), "claude · default model▾")
    # A project picked on the line moves the line and applies none.
    pick_place(piece, "proj-b")
    pick_place(piece, "proj-a")
    expect_faces(piece, "none", "none")
    # A project preset applies only when picked; a project picked then takes it off.
    pick_preset(piece, "project", "project:proj-a")
    expect_faces(piece, "proj-a", "none")
    kit.expect_chip(piece.locator(".chip"), "claude · sonnet · low▾")
    pick_place(piece, "proj-b")
    expect_faces(piece, "none", "none")
    kit.expect_chip(piece.locator(".chip"), "claude · default model▾")
    piece.locator("textarea").fill("say the word none")
    body = press(page, piece)
    assert "seat" not in body and "project_preset" not in body, body
    assert body["values"]["project"] == "proj-b", body
    expect(piece.locator('.said [data-line="started"]')).to_be_visible()


def test_the_project_palette_sorts_by_project_then_name_and_finds_as_typed(page):
    piece = kit.open_home(page)
    menu = open_palette(piece, "project")
    expect(menu.locator(".phd b")).to_have_text("Project presets")
    expect(menu.locator(".colh span")).to_have_text(["", "Preset", "Project", "Sets", "", ""])
    rows = menu.locator(".pr")
    expect(rows.locator(".nm")).to_have_text(PROJECT_ROWS)
    expect(menu.locator(".pr:not(.nopre) .pj")).to_have_text(["in proj-a", "in proj-b", "in proj-b", ""])
    expect(menu.locator('.pr[data-preset="project:proj-a"] .d')).to_contain_text("claude · sonnet · low")
    expect(menu.locator("[data-count]")).to_have_text("4 presets")
    expect(menu.locator(".keys")).to_have_text("↵pickshift ↵launcheedit")
    # Nothing applied: the `No project preset` row carries the tick and is the active one.
    expect(menu.locator('.pr[data-current="true"] .nm')).to_have_text(["No project preset"])
    expect(menu.locator(".pr.act .nm")).to_have_text("No project preset")
    find = menu.locator(".find")
    # Find matches a name, a project and what a preset sets, case folded, in the list's order.
    find.fill("REVIEW")
    expect(rows.locator(".nm")).to_have_text(["a-review"])
    expect(menu.locator("[data-count]")).to_have_text("1 of 4")
    find.fill("proj-b")
    expect(rows.locator(".nm")).to_have_text(["a-review", "B-main"])
    find.fill("haiku")
    expect(rows.locator(".nm")).to_have_text(["anywhere"])
    # The arrows move the active row, Enter picks it.
    find.fill("")
    expect(rows.locator(".nm")).to_have_text(PROJECT_ROWS)
    find.press("ArrowDown")
    find.press("ArrowDown")
    find.press("ArrowDown")
    find.press("ArrowUp")
    expect(menu.locator(".pr.act .nm")).to_have_text("a-review")
    find.press("Enter")
    expect(menu).to_have_count(0)
    expect_faces(piece, "a-review", "none")
    expect(piece.locator(".where .face")).to_have_text("proj-b▾")
    # Opened again, the applied preset is ticked and active; Escape closes it.
    menu = open_palette(piece, "project")
    expect(menu.locator('.pr[data-current="true"] .nm')).to_have_text(["a-review"])
    expect(menu.locator(".pr.act .nm")).to_have_text("a-review")
    page.keyboard.press("Escape")
    expect(menu).to_have_count(0)
    pick_preset(piece, "project", "")
    expect_faces(piece, "none", "none")


def test_the_seat_palette_marks_a_running_seat_and_a_preset_that_needs_a_fix(page, shell):
    sid = kit.seed(shell, "pilot-running", live=True, slot="3", preset_kind="seat", preset_name="pilot")
    try:
        piece = kit.open_home(page)
        menu = open_palette(piece, "seat")
        expect(menu.locator(".phd b")).to_have_text("Seat presets")
        rows = menu.locator(".pr")
        expect(rows.locator(".nm")).to_have_text(SEAT_ROWS)
        expect(menu.locator("[data-count]")).to_have_text("5 seats · 1 running")
        expect(menu.locator(".keys")).to_have_text("↵pickshift ↵launch or openeedit")
        pilot = menu.locator('.pr[data-preset="seat:pilot"]')
        expect(pilot).to_have_attribute("data-running", "true")
        expect(pilot.locator(".run")).to_have_text("running")
        expect(pilot.get_by_role("link", name="Open pilot")).to_have_text("Open")
        expect(menu.locator('.pr[data-running="true"]')).to_have_count(1)
        expect(menu.locator('.pr:not(.nopre) [data-act="launch"]')).to_have_count(4)
        # A preset with a problem at level `error` says so in the warning colour.
        broken = menu.locator('.pr[data-preset="seat:broken"]')
        expect(broken).to_have_attribute("data-broken", "true")
        expect(broken.locator(".fix")).to_have_text("needs a fix")
        kit.assert_colour(broken.locator(".fix"), "warn")
        expect(menu.locator('.pr[data-broken="true"]')).to_have_count(1)
        # A value that can do harm is in the danger colour in the row that says what it sets.
        danger = menu.locator('.pr[data-preset="seat:critic"] .d .dg')
        expect(danger).to_have_text("bypassPermissions")
        kit.assert_colour(danger, "danger")
        # The running seat picked: the seat line says where it runs, with `Open`.
        pilot.click()
        expect_faces(piece, "none", "pilot")
        line = expect_seat_line(piece, "pilot", "running in slot 3 · Open")
        line.get_by_role("link", name="Open").click()
        expect(page).to_have_url(re.compile(f"/m/sessions/claude/{sid}$"))
    finally:
        kit.end(shell, "pilot-running")


def test_shift_enter_on_a_running_seat_opens_its_session_and_a_seat_not_running_says_so(page, shell):
    sid = kit.seed(shell, "critic-running", live=True, target="headless", preset_kind="seat",
                   preset_name="critic")
    try:
        piece = kit.open_home(page)
        pick_preset(piece, "seat", "seat:planner")
        expect_seat_line(piece, "planner", "not running")
        menu = open_palette(piece, "seat")
        expect(menu.locator('.pr[data-preset="seat:critic"] .run')).to_have_text("running")
        menu.locator(".find").fill("critic")
        menu.locator(".find").press("Shift+Enter")
        expect(page).to_have_url(re.compile(f"/m/sessions/claude/{sid}$"))
    finally:
        kit.end(shell, "critic-running")


def test_a_preset_picked_is_named_in_the_launch_and_its_values_reach_the_command_line(page, harness):
    piece = kit.open_home(page)
    pick_preset(piece, "seat", "seat:planner")
    # The seat's home is the line's place now.
    expect(piece.locator(".where .face")).to_have_text("proj-b▾")
    expect_faces(piece, "none", "planner")
    kit.expect_chip(piece.locator(".chip"), "claude · opus · high▾")
    expect(piece.locator(".opt")).to_have_text("Options")
    expect(piece.locator('[data-line="changed"]')).to_have_count(0)
    expect(piece.locator('[data-line="preset"]')).to_have_count(0)
    headless(piece)
    brief = "say the word planner"
    piece.locator("textarea").fill(brief)
    body = press(page, piece)
    assert body["seat"] == "planner" and "project_preset" not in body, body
    assert body["values"]["project"] == "proj-b" and body["values"]["model"] == "opus", body
    assert "off_posture" not in body, body
    expect(piece.locator('.said [data-line="started"]')).to_be_visible()
    argv = argv_of(harness, brief)
    assert flagged(argv, "--model") == ["opus"] and flagged(argv, "--effort") == ["high"], argv
    # A project picked while the seat is applied is only the place: the seat stays.
    pick_place(piece, "proj-a")
    expect(piece.locator(".where .face")).to_have_text("proj-a▾")
    expect_faces(piece, "none", "planner")
    kit.expect_chip(piece.locator(".chip"), "claude · opus · high▾")
    piece.locator("textarea").fill("say the word planner again")
    body = press(page, piece)
    assert body["seat"] == "planner" and body["values"]["project"] == "proj-a", body
    expect(piece.locator('.said [data-line="started"]')).to_be_visible()


def test_a_rows_launch_launches_the_preset_with_no_first_turn_and_the_box_keeps_its_text(page, harness):
    piece = kit.open_home(page)
    box = piece.locator("textarea")
    box.fill("kept for later")
    menu = open_palette(piece, "project")
    with page.expect_request(lambda request: request.url.endswith(PREVIEW)) as sent:
        menu.locator('.pr[data-preset="project:B-main"]').get_by_role("button", name="Launch B-main").click()
    body = json.loads(sent.value.post_data)
    assert body["project_preset"] == "B-main" and "seat" not in body, body
    assert body["values"]["project"] == "proj-b" and body["values"]["model"] == "opus", body
    assert body["values"].get("brief") is None and body["values"].get("brief_file") is None, body
    expect(piece.locator('.said [data-line="started"]')).to_be_visible()
    expect(box).to_have_value("kept for later")
    expect_faces(piece, "B-main", "none")
    # Shift+Enter launches the active row the same way.
    menu = open_palette(piece, "project")
    menu.locator(".find").fill("a-review")
    with page.expect_request(lambda request: request.url.endswith(PREVIEW)) as sent:
        menu.locator(".find").press("Shift+Enter")
    body = json.loads(sent.value.post_data)
    assert body["project_preset"] == "a-review" and body["values"].get("brief") is None, body
    expect(box).to_have_value("kept for later")
    pick_preset(piece, "project", "")


def test_a_rows_launch_with_no_place_says_why_and_a_place_picked_later_launches_nothing(fresh, fake, ui_contexts,
                                                                                          tmp_path):
    page = ui_contexts(fresh, viewport=DESK).pages[0]
    page.goto("/m/ui/")
    piece = kit.home_prompt(page)
    expect(piece.locator(".where .face")).to_have_text("choose▾")
    asked = []
    page.on("request", lambda request: asked.append(request.url) if request.url.endswith(PREVIEW) else None)
    go = piece.locator(".go")
    # The seat names no place and the line names none: the press says why, and nothing waits.
    menu = open_palette(piece, "seat")
    menu.locator('.pr[data-preset="seat:pilot"]').get_by_role("button", name="Launch pilot").click()
    refused = piece.locator('.said [data-line="refused"]')
    expect(refused).to_have_text("Choose where the agent starts on the line above the box, then launch.")
    expect_faces(piece, "none", "pilot")
    expect(go).to_be_disabled()
    # A folder picked on the line gives the button its place, and the earlier press stays
    # spent: the button is back with no launch.
    piece.locator(".where .face").click()
    find = piece.locator('[data-menu="where"] .find')
    find.fill(str(tmp_path))
    find.press("Enter")
    expect(go).to_be_enabled()
    expect(go).to_have_text("Launch in slot 2")
    expect(piece.locator('.said [data-line="started"]')).to_have_count(0)
    assert asked == [], asked
    # With the place there, the row's `Launch` launches now.
    menu = open_palette(piece, "seat")
    with page.expect_request(lambda request: request.url.endswith(PREVIEW)) as sent:
        menu.locator('.pr[data-preset="seat:pilot"]').get_by_role("button", name="Launch pilot").click()
    body = json.loads(sent.value.post_data)
    assert body["seat"] == "pilot" and body["values"].get("brief") is None, body
    expect(piece.locator('.said [data-line="started"]')).to_be_visible()


def test_a_seat_whose_preset_pins_a_slot_launches_in_the_slot_the_button_names(page, fake, shell):
    piece = kit.open_home(page)
    pick_preset(piece, "seat", "seat:pilot")
    expect(trigger(piece, "seat")).to_have_text("pilot▾")
    go = piece.locator(".go")
    expect(go).to_have_text("Launch in slot 2")
    piece.locator("textarea").fill("say the word pilot")
    body = press(page, piece)
    assert body["seat"] == "pilot" and "slot" not in body["values"] and "slot" in body["leave_out"], body
    expect(piece.locator('.said [data-line="started"]')).to_contain_text("Started in slot 2")
    assert fake.starts()[-1]["slot"] is None, fake.starts()[-1]
    row = kit.newest_launch(shell)
    assert (row.target, row.slot, row.preset_kind, row.preset_name) == ("slot", "2", "seat", "pilot"), row


def test_a_preset_off_the_usual_permissions_says_so_under_the_box_and_launches_with_them(page, harness):
    piece = kit.open_home(page)
    pick_preset(piece, "seat", "seat:critic")
    line = piece.locator('[data-line="preset"]')
    expect(line).to_have_text("Preset critic sets Permission mode off your defaults")
    kit.assert_colour(line, "text-dim")
    kit.assert_colour(line.locator("b"), "danger")
    # The preset's value is the baseline: no Changed line, no count, nothing to turn on.
    expect(piece.locator('[data-line="changed"]')).to_have_count(0)
    expect(piece.locator(".opt")).to_have_text("Options")
    headless(piece)
    brief = "say the word critic"
    piece.locator("textarea").fill(brief)
    body = press(page, piece)
    assert body["seat"] == "critic" and body.get("off_posture") is True, body
    expect(piece.locator('.said [data-line="started"]')).to_be_visible()
    argv = argv_of(harness, brief)
    assert flagged(argv, "--permission-mode") == ["bypassPermissions"], argv
    # Taken off, the line goes with it.
    pick_preset(piece, "seat", "")
    expect(line).to_have_count(0)


def test_a_tool_denied_under_a_preset_launches_with_the_presets_scoped_rule_beside_it(page, harness):
    piece = kit.open_home(page)
    pick_preset(piece, "seat", "seat:reviewer")
    expect(piece.locator('[data-line="preset"]')).to_have_text(
        "Preset reviewer sets Disallowed tools off your defaults")
    piece.get_by_role("button", name="Options", exact=True).click()
    panel = piece.get_by_role("complementary", name="Options")
    panel.locator('button[data-group="tools"]').click()
    panel.locator('button[data-sub="tools/Built-in"]').click()
    view = panel.locator('[data-view="tools"]')
    bash = view.locator('[data-tool="Bash"]')
    bash.get_by_role("button", name="1 rule").click()
    expect(panel.locator('[data-rules="Bash"] [data-rule] .re')).to_have_text("Bash(git push:*)")
    search = view.locator('[data-tool="WebSearch"]')
    search.get_by_role("button", name="deny", exact=True).click()
    expect(piece.locator('[data-line="changed"] b')).to_have_text(["Disallowed tools"])
    expect(piece.locator(".opt")).to_have_text("Options · 1")
    # Typed now, the row is the Changed line's, not the preset's.
    expect(piece.locator('[data-line="preset"]')).to_have_count(0)
    headless(piece)
    brief = "say the word reviewer"
    piece.locator("textarea").fill(brief)
    body = press(page, piece)
    assert body["seat"] == "reviewer" and body.get("off_posture") is True, body
    assert body["values"]["disallowed_tools"] == ["Bash(git push:*)", "WebSearch"], body
    expect(piece.locator('.said [data-line="started"]')).to_be_visible()
    argv = argv_of(harness, brief)
    assert flagged(argv, "--disallowedTools") == ["Bash(git push:*)", "WebSearch"], argv


def test_at_each_width_the_palettes_open_inside_the_page(shell, fake, ui_contexts, ui_width_check, size):
    page = ui_contexts(shell, viewport=size).pages[0]
    piece = kit.open_home(page)
    phone = size["width"] < 720
    for kind in ("project", "seat"):
        menu = open_palette(piece, kind)
        found = menu.bounding_box()
        assert found["x"] >= 0 and found["x"] + found["width"] <= size["width"], (kind, found)
        close = menu.get_by_role("button", name="Close")
        if phone:
            # A palette fills the screen, with its title and `Close`.
            assert (found["x"], found["y"], found["width"]) == (0, 0, size["width"]), found
            assert found["height"] == size["height"], found
            expect(close).to_be_visible()
            ui_width_check(page, width=size["width"], height=size["height"])
            close.click()
            expect(trigger(piece, kind)).to_be_focused()
        else:
            expect(close).to_be_hidden()
            ui_width_check(page, width=size["width"], height=size["height"])
            page.keyboard.press("Escape")
        expect(menu).to_have_count(0)
    # The seat line wraps inside the page too.
    pick_preset(piece, "seat", "seat:planner")
    expect_seat_line(piece, "planner", "not running")
    ui_width_check(page, width=size["width"], height=size["height"])


#: The presets, with a project preset in proj-a that a queue lane uses.
WITH_A_LANE = PRESETS + """
[project.proj-a-queue]
project = "proj-a"
harness = "claude"
model = "haiku"

[rotation.night]
harness = "claude"
preset = "project.proj-a-queue"
max_running = 1
"""


@pytest.mark.render
def test_the_project_palette_open_beside_a_preset_a_lane_uses_renders_whole(
        shell, fake, ui_contexts, ui_render, monkeypatch):
    browser = pytest.importorskip("moxi_ui.testing.browser", reason="ui is not installed")
    file = write_presets(shell, WITH_A_LANE)
    route = "box/project/proj-b"

    def opened(shown):
        """The Project palette open on Home's box at `route`, without the lane's preset."""
        piece = kit.home_prompt(shown)
        menu = palette(piece, "project")
        if menu.count() == 0:
            open_palette(piece, "project")
        # The listed preset in proj-a stands where the lane's preset in proj-a would be.
        expect(menu.locator(".pr .nm")).to_have_text(PROJECT_ROWS)
        expect(menu.locator('.pr[data-preset="project:proj-a"]')).to_be_visible()
        expect(menu.locator('.pr[data-preset="project:proj-a-queue"]')).to_have_count(0)

    try:
        page = ui_contexts(shell, viewport=DESK).pages[0]
        page.goto(f"/m/ui/{route}")
        expect(kit.home_prompt(page).locator(".where .face")).to_have_text("proj-b▾")
        opened(page)
        open_page = browser._open_page
        flip_band = browser._flip_band

        def open_with_palette(shown, module, route):
            open_page(shown, module, route)
            opened(shown)

        def flip_band_beside_palette(shown, *, show):
            # Under 720 the palette fills the page and covers the band's button.
            if shown.viewport_size["width"] >= 720:
                flip_band(shown, show=show)
            opened(shown)

        monkeypatch.setattr(browser, "_open_page", open_with_palette)
        monkeypatch.setattr(browser, "_flip_band", flip_band_beside_palette)
        ui_render(page, module="ui", route=route)
    finally:
        file.write_text(PRESETS)


# --- the small install -----------------------------------------------------------------------

def test_without_projects_a_project_preset_names_no_project_and_open_goes_to_the_launch_on_home(
        small, ui_contexts, size):
    page = ui_contexts(small, viewport=size).pages[0]
    piece = kit.open_home(page)
    expect_faces(piece, "none", "none")
    menu = open_palette(piece, "project")
    # Without projects a project preset names no place, so all four sort by name.
    expect(menu.locator(".pr .nm")).to_have_text(["No project preset", "a-review", "anywhere", "B-main", "proj-a"])
    expect(menu.locator(".pr:not(.nopre) .pj")).to_have_text(["", "", "", ""])
    if size["width"] < 720:
        menu.get_by_role("button", name="Close").click()
    else:
        page.keyboard.press("Escape")
    expect(menu).to_have_count(0)
    request_id = f"small-{uuid.uuid4().hex[:8]}"
    kit.seed(small, request_id, live=True, target="headless", preset_kind="seat", preset_name="reviewer")
    try:
        menu = open_palette(piece, "seat")
        expect(menu.locator("[data-count]")).to_have_text("5 seats · 1 running")
        menu.locator('.pr[data-preset="seat:reviewer"]').get_by_role("link", name="Open reviewer").click()
        # Without sessions, the launch's row in Home's Launches list, opened.
        expect(page).to_have_url(re.compile(f"/m/ui/#launch-{request_id}$"))
        row = page.locator(f"moxi-launcher-launches li[data-request='{request_id}']")
        expect(row).to_have_attribute("data-open", "true")
        expect(row.locator("[data-field='request']")).to_have_text(f"launch {request_id}")
    finally:
        kit.end(small, request_id)


def test_a_presets_file_that_cant_be_read_shows_both_triggers_and_its_problem(small, ui_contexts):
    file = write_presets(small, "[seat.planner\nharness = \n")
    try:
        page = ui_contexts(small, viewport=DESK).pages[0]
        piece = kit.open_home(page)
        expect_faces(piece, "none", "none")
        for kind in ("project", "seat"):
            menu = open_palette(piece, kind)
            expect(menu.locator(".pr .nm")).to_have_text([f"No {kind} preset"])
            expect(menu.locator('.fprob[data-problem="bad-file"]')).to_have_count(1)
            kit.assert_colour(menu.locator(".fprob"), "warn")
            page.keyboard.press("Escape")
            expect(menu).to_have_count(0)
    finally:
        file.write_text(PRESETS)
