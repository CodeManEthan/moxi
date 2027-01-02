"""Child presets on Home in a browser, through a real shell that starts the launcher's real
page server, with a test module's shipped child listed.

A seat's sheet ends in a Children group: Attach child attaches a child, a child that
reports to its parent through comms gets a callout with the seat's own Identity row, and
Save writes the seat's rows and its attachment in one write. The preview lists the
children the launch records, with `Leave out`; the launch records the child in its
values. Without an identity the preview refuses in the guard's words, and leaving the
child out of the launch is the remedy. The Child presets palette lists every child, with
Copy and Edit on a shipped one; its sheet is the catalog's generated child form. A
harness that runs no children offers no child form; Antigravity's seat offers one.
All agents lists the same helpers at its foot: from there a shipped one is copied and
edited, the user's own edited and a new one made, each sheet opening in one press.

The shell runs the fake slots in slots' place and a fake `claude` first on its `PATH`, so a
launch starts no real session.
"""

from __future__ import annotations

import json
import re
import subprocess
import sys
import tomllib
from pathlib import Path

import pytest
from moxi import paths
from moxi_dev.testing import PROC_WAIT_S, wait_for
from playwright.sync_api import expect

import launcher_page_kit as kit
from moxi_launcher import presets

pytestmark = [pytest.mark.browser, pytest.mark.timeout(120, method="thread"),
              pytest.mark.skipif(sys.platform == "win32",
                                 reason="the fake harness is a script run by its #! line")]

PREVIEW = "/m/launcher/api/preview"
PRESET = "/m/launcher/api/preset"
CHILD = "fixture"
LEAVE_OUT = f"--leave-out child.{CHILD}"

CHILD_PRESET = f'''\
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
'''

PRESETS = """\
[seat.planner]
harness = "claude"
model = "sonnet"

[seat.pilot]
harness = "claude"
model = "sonnet"

[seat.drafter]
harness = "antigravity"

[seat.coder]
harness = "codex"
"""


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


@pytest.fixture(scope="module")
def child_preset_site(tmp_path_factory):
    """A distribution on the test shell's site that ships one child preset."""
    site = tmp_path_factory.mktemp("child-preset-site")
    package = site / "launcher_test_presets"
    package.mkdir()
    (package / "__init__.py").write_text("")
    (package / "presets.toml").write_text(CHILD_PRESET)
    info = site / "launcher_test_presets-0.1.0.dist-info"
    info.mkdir()
    (info / "METADATA").write_text(
        "Metadata-Version: 2.1\nName: launcher-test-presets\nVersion: 0.1.0\n")
    (info / "entry_points.txt").write_text(
        "[moxi.launcher.presets]\nfixture = launcher_test_presets:presets.toml\n")
    return site


@pytest.fixture(scope="module")
def ui_shell_options(module_fake, on_path, child_preset_site):
    options = module_fake.options()
    options["site"].append(str(child_preset_site))
    return options


@pytest.fixture(scope="module")
def comms_daemon(ui_shell):
    """comms' own daemon, run on the shell's home, so a seat's comms identity is asked about
    as a launch asks; stopped at the module's end."""
    sock = Path(paths.socket_path("comms", "daemon", env=ui_shell.env))
    daemon = subprocess.Popen([str(Path(sys.executable).parent / "moxi-comms-daemon")], env=ui_shell.env,
                              stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        wait_for(sock.exists, PROC_WAIT_S, what="comms' daemon socket")
        yield daemon
    finally:
        daemon.terminate()
        try:
            daemon.wait(timeout=PROC_WAIT_S)
        except subprocess.TimeoutExpired:
            daemon.kill()
            daemon.wait()


@pytest.fixture
def fake(module_fake):
    """The shell's fake slots, with slots 2 and 3 free and a start placed in slot 2."""
    module_fake.script(placed=2, slots=kit.free(2, 3))
    return module_fake


@pytest.fixture
def preset_file(ui_shell):
    """The presets file as this module writes it, put back once the test ends."""
    file = presets.path(env=ui_shell.env)
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_text(PRESETS)
    yield file
    file.write_text(PRESETS)


@pytest.fixture(autouse=True)
def own_dir(ui_shell):
    """Home opens on a folder of the test's own, so it fills nothing from another test's launch."""
    return kit.fresh_place(ui_shell)


def placed(fake, number: int) -> bool:
    """Whether the fake's `start` has placed a session in slot `number`."""
    script = json.loads((fake.dir / "script.json").read_text())
    return script.get("slots", {}).get(str(number), {}).get("state") == "occupied"


def newest(shell):
    """The shell's newest launch record, or None before the first."""
    try:
        return kit.newest_launch(shell)
    except IndexError:
        return None


def read(file) -> dict:
    return tomllib.loads(file.read_text())


def open_seats(piece):
    piece.locator('[data-item="seat-preset"] button.pre').click()
    menu = piece.locator('[data-menu="seats"]')
    expect(menu).to_be_visible()
    return menu


def open_seat_sheet(piece, name: str):
    """The sheet for seat `name`, opened from `Edit` on its palette row."""
    menu = open_seats(piece)
    row = menu.locator(f'.pr[data-preset="seat:{name}"]')
    row.hover()
    row.get_by_role("button", name=f"Edit {name}").click()
    sheet = piece.locator('[data-sheet=""]')
    expect(sheet.get_by_role("button", name="Save preset")).to_be_enabled()
    return sheet


def apply_seat(piece, name: str) -> None:
    open_seats(piece).locator(f'.pr[data-preset="seat:{name}"]').click()
    expect(piece.locator('[data-menu="seats"]')).to_have_count(0)
    expect(piece.locator('[data-item="seat-preset"] button.pre')).to_contain_text(name)


def preview(page, piece) -> dict:
    """`Preview` in the button's menu; returns the body it sent once the answer is drawn."""
    piece.locator(".more").click()
    with page.expect_request(lambda request: request.url.endswith(PREVIEW)) as sent:
        piece.locator('[data-menu="run"] button[data-act="preview"]').click()
    expect(piece.locator('[data-part="preview"]')).to_be_visible()
    return json.loads(sent.value.post_data)


def attach(sheet, name: str):
    """Attach child `name` in the sheet's Children group; returns its row."""
    group = sheet.get_by_role("region", name="Children")
    group.get_by_label("Attach child").select_option(name)
    row = group.locator(f'[data-child="{name}"][data-layer="local"]')
    expect(row).to_be_visible()
    return row


def test_a_seat_saves_its_child_with_its_identity_previews_it_and_launches_it_into_the_record(
        fake, comms_daemon, ui_page, ui_shell, preset_file):
    piece = kit.open_home(ui_page)
    sheet = open_seat_sheet(piece, "planner")
    row = attach(sheet, CHILD)
    expect(row.locator("[data-leave-out]")).to_have_text(LEAVE_OUT)
    callout = row.locator('[data-callout="identity"]')
    expect(callout).to_contain_text("reports to its parent through comms")
    expect(callout.locator("[data-identity-note]")).to_have_text("launch will refuse")
    # The callout's Identity row is the seat's own: filled there, the seat holds it.
    callout.locator('[data-row="identity"] input').fill("planner-bot")
    callout.locator('[data-row="identity"] input').press("Tab")
    expect(callout.locator("[data-identity-note]")).to_have_text("identity set")
    expect(sheet.locator('[data-body="preset"] [data-row="identity"] input')).to_have_value("planner-bot")
    with ui_page.expect_request(lambda request: request.url.endswith(PRESET)) as sent:
        sheet.get_by_role("button", name="Save preset").click()
    expect(piece.locator('[data-sheet=""]')).to_have_count(0)
    body = json.loads(sent.value.post_data)
    # One write: the seat's identity and its attachment together.
    assert body["values"]["identity"] == "planner-bot" and json.loads(body["children"]) == {CHILD: {}}, body
    saved = read(preset_file)["seat"]["planner"]
    assert saved["identity"] == "planner-bot" and saved["child"] == {CHILD: {}}, saved
    apply_seat(piece, "planner")
    sent_body = preview(ui_page, piece)
    assert not any(name.startswith("child.") for name in sent_body["leave_out"]), sent_body
    shown = piece.locator('[data-part="preview"]')
    expect(shown.locator(".refused")).to_have_count(0)
    child = shown.locator(f'[data-part="children"] [data-child="{CHILD}"]')
    expect(child).to_contain_text("fixture")
    expect(child.locator('[data-line="runs"]')).to_contain_text("report to parent")
    expect(child.get_by_role("button", name=f"Leave out {CHILD}")).to_be_visible()
    before = getattr(newest(ui_shell), "request_id", None)
    shown.locator('[data-action="launch"]').click()
    # The launch writes its record before it starts; the fake slots run no comms wrapper, so
    # the session itself never binds the name, and the line under the box says so.
    row = wait_for(lambda: (found := newest(ui_shell)) is not None and found.request_id != before and found,
                   PROC_WAIT_S, what="the launch's record")
    expect(piece.locator(".said p").first).to_be_visible()
    recorded = json.loads(row.values_json)
    assert (row.identity, row.preset_name) == ("planner-bot", "planner"), row
    [entry] = recorded["children"]
    assert (entry["preset"], entry["origin"], entry["route"], entry["report"]["to"]) == (
        CHILD, "fixture", "session", "parent"), entry
    wait_for(lambda: placed(fake, 2), PROC_WAIT_S, what="the fake's start to end")


def test_without_an_identity_the_preview_refuses_and_leaving_the_child_out_is_the_remedy(
        fake, ui_page, preset_file):
    piece = kit.open_home(ui_page)
    sheet = open_seat_sheet(piece, "pilot")
    row = attach(sheet, CHILD)
    expect(row.locator("[data-identity-note]")).to_have_text("launch will refuse")
    sheet.get_by_role("button", name="Save preset").click()
    expect(piece.locator('[data-sheet=""]')).to_have_count(0)
    assert read(preset_file)["seat"]["pilot"]["child"] == {CHILD: {}}
    apply_seat(piece, "pilot")
    preview(ui_page, piece)
    shown = piece.locator('[data-part="preview"]')
    refusal = shown.locator('.refused [data-code="child-no-parent-name"]')
    expect(refusal).to_contain_text("no comms name for the report to reach")
    expect(refusal).to_contain_text(LEAVE_OUT)
    expect(shown.locator('[data-action="launch"]')).to_have_count(0)
    # A refused preview lists no child's settings; the attached child is named with Leave
    # out, which previews again with the child left out of this launch alone.
    expect(shown.locator(f'[data-unlisted-child="{CHILD}"]')).to_contain_text(LEAVE_OUT)
    with ui_page.expect_request(lambda request: request.url.endswith(PREVIEW)) as sent:
        shown.get_by_role("button", name=f"Leave out {CHILD}").click()
    assert f"child.{CHILD}" in json.loads(sent.value.post_data)["leave_out"]
    shown = piece.locator('[data-part="preview"]')
    expect(shown.locator(".refused")).to_have_count(0)
    expect(shown.locator('[data-line="left-out"]')).to_contain_text(f"child.{CHILD}")
    expect(shown.locator(f'[data-left-child="{CHILD}"]')).to_contain_text(LEAVE_OUT)
    expect(shown.locator(f'[data-part="children"] [data-child="{CHILD}"]')).to_have_count(0)
    expect(shown.locator('[data-action="launch"]')).to_be_visible()
    # The file is untouched: leaving out is for one launch.
    assert read(preset_file)["seat"]["pilot"]["child"] == {CHILD: {}}


def test_an_antigravity_seat_offers_the_child_form_as_any_harness_that_runs_children(
        ui_page, preset_file):
    piece = kit.open_home(ui_page)
    sheet = open_seat_sheet(piece, "drafter")
    expect(sheet.locator('[data-row="name"] input')).to_have_value("drafter")
    expect(sheet.get_by_role("region", name="Children")).to_be_visible()
    sheet.get_by_role("button", name="Cancel", exact=True).click()
    sheet = open_seat_sheet(piece, "planner")
    expect(sheet.get_by_role("region", name="Children")).to_be_visible()


def test_a_harness_that_runs_no_children_offers_no_child_form(ui_page, preset_file):
    piece = kit.open_home(ui_page)
    sheet = open_seat_sheet(piece, "coder")
    expect(sheet.locator('[data-row="name"] input')).to_have_value("coder")
    expect(sheet.get_by_role("region", name="Children")).to_have_count(0)
    sheet.get_by_role("button", name="Cancel", exact=True).click()
    # Home on that harness offers no Child presets palette either.
    expect(piece.get_by_role("button", name="Child presets")).to_be_visible()
    apply_seat(piece, "coder")
    expect(piece.get_by_role("button", name="Child presets")).to_have_count(0)


def test_the_agent_card_copies_a_shipped_helper_with_its_defaults(ui_page, preset_file):
    preset_file.write_text(PRESETS + f"\n[seat.planner.child.{CHILD}]\n")
    piece = kit.open_home(ui_page)
    apply_seat(piece, "planner")
    piece.get_by_role("button", name="Options").click()
    region = piece.get_by_role("region", name="Agent planner")
    region.get_by_role("button", name=f"Copy {CHILD}").click()
    sheet = piece.locator('[data-sheet="child"]')
    expect(sheet.locator(".ph b")).to_have_text(f"Copy of child preset {CHILD}")
    expect(sheet.get_by_label("Preset name")).to_have_value("")
    expect(sheet.get_by_label("Start from", exact=True)).to_have_value(CHILD)
    expect(sheet.get_by_label("Lifetime", exact=True)).to_have_value("")
    expect(sheet.get_by_label("Lifetime", exact=True).locator("option:checked")).to_have_text(
        "unset (until-report)")
    expect(sheet.locator('[data-source="lifetime"]')).to_have_text(f"from {CHILD}")
    expect(sheet.get_by_role("button", name="Create child preset")).to_be_visible()


def test_the_child_palette_copies_a_shipped_child_under_a_new_name_and_removes_it(ui_page, preset_file):
    piece = kit.open_home(ui_page)
    piece.get_by_role("button", name="Child presets").click()
    menu = piece.locator('[data-menu="children"]')
    row = menu.locator(f'[data-child="{CHILD}"]')
    expect(row).to_contain_text("fixture")
    expect(row.get_by_role("button", name=f"Edit {CHILD}")).to_be_visible()
    row.get_by_role("button", name=f"Copy {CHILD}").click()
    sheet = piece.locator('[data-sheet="child"]')
    expect(sheet.locator(".ph b")).to_have_text(f"Copy of child preset {CHILD}")
    # The copy's base is the shipped child: its rows say where they come from.
    expect(sheet.get_by_label("Start from", exact=True)).to_have_value(CHILD)
    expect(sheet.locator('[data-source="lifetime"]')).to_have_text(f"from {CHILD}")
    # Every lifetime runs: a child that lives with its parent is offered unmarked.
    later = sheet.get_by_label("Lifetime", exact=True).locator('option[value="with-parent"]')
    expect(later).to_have_text("with-parent")
    expect(later).to_have_js_property("disabled", value=False)
    sheet.get_by_label("Preset name").fill("mine")
    sheet.get_by_label("Lifetime", exact=True).select_option("until-report")
    sheet.get_by_role("button", name="Create child preset").click()
    expect(sheet).to_have_count(0)
    assert read(preset_file)["child"]["mine"] == {"from": CHILD, "lifetime": "until-report"}
    piece.get_by_role("button", name="Child presets").click()
    row = menu.locator('[data-child="mine"]')
    expect(row).to_contain_text(f"from {CHILD}")
    expect(row.get_by_role("button", name="Copy mine")).to_have_count(0)
    row.get_by_role("button", name="Edit mine").click()
    expect(sheet.locator(".ph b")).to_have_text("Child preset mine")
    sheet.get_by_role("button", name="Remove", exact=True).click()
    expect(sheet.locator(".askrm")).to_have_text("Remove this child preset?")
    sheet.get_by_role("button", name="Remove", exact=True).click()
    expect(sheet).to_have_count(0)
    assert "child" not in read(preset_file)


def test_a_child_save_or_remove_keeps_focus_in_a_palette_opened_during_its_presets_read(
        ui_page, preset_file):
    piece = kit.open_home(ui_page)
    sheet = piece.locator('[data-sheet="child"]')
    piece.get_by_role("button", name="Child presets").click()
    piece.locator(f'[data-menu="children"] [data-child="{CHILD}"]').get_by_role(
        "button", name=f"Copy {CHILD}").click()
    sheet.get_by_label("Preset name").fill("mine")
    kit.hold_next_presets_read(ui_page)
    sheet.get_by_role("button", name="Create child preset").click()
    expect(sheet).to_have_count(0)
    find = open_seats(piece).locator(".find")
    expect(find).to_be_focused()
    kit.release_presets_read(ui_page)
    expect(find).to_be_focused()
    assert read(preset_file)["child"]["mine"] == {"from": CHILD}
    find.press("Escape")
    expect(piece.locator('[data-menu="seats"]')).to_have_count(0)

    piece.get_by_role("button", name="Child presets").click()
    piece.locator('[data-menu="children"] [data-child="mine"]').get_by_role("button", name="Edit mine").click()
    expect(sheet.locator(".ph b")).to_have_text("Child preset mine")
    remove = sheet.get_by_role("button", name="Remove", exact=True)
    remove.click()
    expect(sheet.locator(".askrm")).to_be_visible()
    kit.hold_next_presets_read(ui_page)
    remove.click()
    expect(sheet).to_have_count(0)
    find = open_seats(piece).locator(".find")
    expect(find).to_be_focused()
    kit.release_presets_read(ui_page)
    expect(find).to_be_focused()
    assert "child" not in read(preset_file)


def test_a_child_is_removed_while_a_launch_with_no_preset_takes_a_harness_that_runs_no_children(
        ui_page, preset_file):
    preset_file.write_text('[defaults]\nharness = "codex"\n\n'
                           f'[child.mine]\nfrom = "{CHILD}"\nhold_s = 30\n\n' + PRESETS)
    piece = kit.open_home(ui_page)
    # Home on a seat whose harness runs children offers the palette.
    apply_seat(piece, "planner")
    piece.get_by_role("button", name="Child presets").click()
    piece.locator('[data-menu="children"] [data-child="mine"]').get_by_role("button", name="Edit mine").click()
    sheet = piece.locator('[data-sheet="child"]')
    expect(sheet.locator(".ph b")).to_have_text("Child preset mine")
    sheet.get_by_role("button", name="Remove", exact=True).click()
    expect(sheet.locator(".askrm")).to_have_text("Remove this child preset?")
    sheet.get_by_role("button", name="Remove", exact=True).click()
    expect(sheet).to_have_count(0)
    assert "child" not in read(preset_file)


def test_a_save_the_checker_refuses_shows_its_problem_at_the_top_of_the_child_sheet(ui_page, preset_file):
    piece = kit.open_home(ui_page)
    piece.get_by_role("button", name="Child presets").click()
    piece.locator('[data-menu="children"]').get_by_role("button", name="+ New child preset").click()
    sheet = piece.locator('[data-sheet="child"]')
    sheet.get_by_label("Preset name").fill("helper")
    sheet.locator('[data-row="hold_s"] input').fill("999")
    sheet.locator('[data-row="hold_s"] input').press("Tab")
    before = preset_file.read_text()
    sheet.get_by_role("button", name="Create child preset").click()
    expect(sheet.locator('[data-problem="child"]').first).to_contain_text("hold_s")
    expect(sheet).to_be_visible()
    assert preset_file.read_text() == before
    assert re.search(r"\bhelper\b", preset_file.read_text()) is None


def test_a_fork_child_shows_its_context_rows_off_and_a_fresh_child_takes_them(ui_page, preset_file):
    piece = kit.open_home(ui_page)
    piece.get_by_role("button", name="Child presets").click()
    piece.locator('[data-menu="children"]').get_by_role("button", name="+ New child preset").click()
    sheet = piece.locator('[data-sheet="child"]')
    context = sheet.get_by_label("Context", exact=True)
    turns = sheet.locator('[data-row="context_turns"] input')
    expect(context).to_be_disabled()
    expect(sheet.locator('[data-off-note="context"]')).to_have_text("unused for a fork")
    expect(turns).to_be_disabled()
    expect(sheet.locator('[data-row="context_turns"] .off-line')).to_have_text("unused for a fork")
    sheet.get_by_label("Start", exact=True).select_option("fresh")
    expect(context).to_be_enabled()
    expect(turns).to_be_enabled()
    expect(sheet.locator('[data-off-note="context"]')).to_have_count(0)
    expect(sheet.locator('[data-row="context_turns"] .off-line')).to_have_count(0)


CATALOG = "/m/launcher/api/catalog"


def opened_after_presets(page, path: str):
    """The box opened through the address `path`, its catalog read held back until the presets
    are read and drawn, and no side sheet open before the catalog answers."""
    held = []

    def hold(route) -> None:
        held.append(route)

    page.route(f"**{CATALOG}", hold)
    page.goto(path)
    piece = kit.home_prompt(page)
    expect(piece.locator('[data-item="seat-preset"] button.pre')).to_be_visible()
    wait_for(lambda: page.wait_for_timeout(20) or len(held) >= 1, PROC_WAIT_S, what="the catalog read")
    expect(piece.locator("aside.panel")).to_have_count(0)
    for route in held:
        route.continue_()
    page.unroute(f"**{CATALOG}")
    return piece


def test_a_shipped_helpers_address_opens_its_sheet_and_its_copy_saves_under_a_new_name(ui_page, preset_file):
    piece = opened_after_presets(ui_page, f"/m/ui/box/edit-helper/{CHILD}")
    sheet = piece.locator('[data-sheet="child"]')
    expect(sheet.locator(".ph b")).to_have_text(f"Child preset {CHILD}")
    expect(sheet.get_by_label("Lifetime", exact=True)).to_have_value("until-report")
    expect(piece.locator('[data-item="seat-preset"] button.pre')).to_contain_text("none")
    sheet.get_by_role("button", name="Close").click()
    expect(sheet).to_have_count(0)
    expect(piece.locator("textarea")).to_be_focused()

    piece = opened_after_presets(ui_page, f"/m/ui/box/new/helper/{CHILD}")
    expect(sheet.locator(".ph b")).to_have_text(f"Copy of child preset {CHILD}")
    expect(sheet.get_by_label("Start from", exact=True)).to_have_value(CHILD)
    expect(sheet.get_by_label("Preset name")).to_have_value("")
    sheet.get_by_label("Preset name").fill("mine")
    sheet.get_by_role("button", name="Create child preset").click()
    expect(sheet).to_have_count(0)
    assert read(preset_file)["child"]["mine"] == {"from": CHILD}
    assert ui_page.url.endswith(f"/m/ui/box/new/helper/{CHILD}")


def test_a_new_helpers_address_opens_an_empty_sheet(ui_page, preset_file):
    piece = opened_after_presets(ui_page, "/m/ui/box/new/helper")
    sheet = piece.locator('[data-sheet="child"]')
    expect(sheet.locator(".ph b")).to_have_text("New child preset")
    expect(sheet.get_by_label("Preset name")).to_have_value("")
    sheet.press("Escape")
    expect(sheet).to_have_count(0)


def test_the_users_own_helper_opens_by_its_address_and_is_not_offered_as_a_copy(ui_page, preset_file):
    preset_file.write_text(f'[child.mine]\nfrom = "{CHILD}"\nhold_s = 30\n\n' + PRESETS)
    piece = opened_after_presets(ui_page, "/m/ui/box/edit-helper/mine")
    sheet = piece.locator('[data-sheet="child"]')
    expect(sheet.locator(".ph b")).to_have_text("Child preset mine")
    expect(sheet.locator('[data-row="hold_s"] input')).to_have_value("30")

    piece = opened_after_presets(ui_page, "/m/ui/box/new/helper/mine")
    expect(piece.locator('[data-line="address"]')).to_have_text(
        "Only a helper that comes with a module can be copied.")
    expect(sheet).to_have_count(0)


@pytest.mark.parametrize("address", ["edit-helper/tidy", "new/helper/tidy"])
def test_a_helpers_address_whose_helper_is_gone_says_so_and_opens_no_sheet(ui_page, preset_file, address):
    piece = opened_after_presets(ui_page, f"/m/ui/box/{address}")
    expect(piece.locator('[data-line="address"]')).to_have_text("No helper is named tidy.")
    expect(piece.locator("aside.panel")).to_have_count(0)


def test_an_encoded_helper_copy_id_is_read_on_load_and_reload(ui_page, preset_file):
    # The catalog accepts helper keys made of letters, digits, dots, underscores and hyphens.
    piece = opened_after_presets(ui_page, "/m/ui/box/new/helper/tidy~3A~2F~20~7E~25~C3~A9")
    line = piece.locator('[data-line="address"]')
    expect(line).to_have_text("No helper is named tidy:/ ~%é.")
    assert ui_page.reload().status == 200
    expect(line).to_have_text("No helper is named tidy:/ ~%é.")


@pytest.mark.parametrize("address", [f"edit-helper/{CHILD}", "new/helper", f"new/helper/{CHILD}"])
def test_each_helpers_sheet_opened_by_its_address_fits_a_narrow_window(ui_page, preset_file, address):
    ui_page.set_viewport_size({"width": 390, "height": 844})
    piece = opened_after_presets(ui_page, f"/m/ui/box/{address}")
    sheet = piece.locator('[data-sheet="child"]')
    expect(sheet).to_be_visible()
    kit.fits_narrow(ui_page, sheet, covered=True)


def test_from_all_agents_a_shipped_helper_is_copied_and_edited_your_own_edited_and_a_new_one_made(
        ui_page, preset_file):
    preset_file.write_text(f'[child.mine]\nfrom = "{CHILD}"\nhold_s = 30\n\n' + PRESETS)
    ui_page.set_viewport_size({"width": 1440, "height": 900})
    ui_page.goto("/m/ui/#agents")
    view = ui_page.locator("moxi-ui-home [data-section=agents] moxi-launcher-agents").get_by_role(
        "region", name="All agents")
    piece = kit.home_prompt(ui_page)
    sheet = piece.locator('[data-sheet="child"]')
    shipped = view.locator(f'tr[data-helper="{CHILD}"]')
    own = view.locator('tr[data-helper="mine"]')
    # Each helper has the words the box's own list has for it, and its acts.
    expect(shipped).to_contain_text("not attached")
    expect(shipped.get_by_role("link")).to_have_text(["Copy", "Edit"])
    expect(own).to_contain_text(f"from {CHILD}")
    expect(own.get_by_role("link")).to_have_text(["Edit"])
    expect(own.get_by_role("link")).to_have_accessible_name("Edit helper mine")

    # Copy of a shipped one: a new helper's sheet filled from it.
    copy = shipped.get_by_role("link", name=f"Copy helper {CHILD}", exact=True)
    expect(copy).to_have_attribute("href", f"/m/ui/box/new/helper/{CHILD}")
    copy.click()
    expect(sheet.locator(".ph b")).to_have_text(f"Copy of child preset {CHILD}")
    expect(sheet.get_by_label("Start from", exact=True)).to_have_value(CHILD)
    sheet.get_by_label("Preset name").fill("copied")
    sheet.get_by_role("button", name="Create child preset").click()
    expect(sheet).to_have_count(0)
    assert read(preset_file)["child"]["copied"] == {"from": CHILD}

    # Edit of the user's own.
    own.get_by_role("link", name="Edit helper mine", exact=True).click()
    expect(sheet.locator(".ph b")).to_have_text("Child preset mine")
    expect(sheet.locator('[data-row="hold_s"] input')).to_have_value("30")
    sheet.locator('[data-row="hold_s"] input').fill("45")
    sheet.locator('[data-row="hold_s"] input').press("Tab")
    sheet.get_by_role("button", name="Save child preset").click()
    expect(sheet).to_have_count(0)
    assert read(preset_file)["child"]["mine"] == {"from": CHILD, "hold_s": 45}

    # Edit of a shipped one opens its sheet, which saves a table of the user's own.
    edit = shipped.get_by_role("link", name=f"Edit helper {CHILD}", exact=True)
    expect(edit).to_have_attribute("href", f"/m/ui/box/edit-helper/{CHILD}")
    edit.click()
    expect(sheet.locator(".ph b")).to_have_text(f"Child preset {CHILD}")
    expect(sheet.get_by_label("Lifetime", exact=True)).to_have_value("until-report")
    sheet.get_by_label("Lifetime", exact=True).select_option("with-parent")
    sheet.get_by_role("button", name="Create child preset").click()
    expect(sheet).to_have_count(0)
    assert read(preset_file)["child"][CHILD]["lifetime"] == "with-parent"

    # A new one.
    view.get_by_role("link", name="New helper", exact=True).click()
    expect(sheet.locator(".ph b")).to_have_text("New child preset")
    expect(sheet.get_by_label("Preset name")).to_have_value("")
    sheet.get_by_label("Preset name").fill("fresh")
    sheet.get_by_label("Start from", exact=True).select_option(CHILD)
    sheet.get_by_role("button", name="Create child preset").click()
    expect(sheet).to_have_count(0)
    assert read(preset_file)["child"]["fresh"]["from"] == CHILD

    # The foot shows what was saved once the pointer comes back into All agents.
    ui_page.mouse.move(2, 2)
    view.get_by_role("heading", name="Helpers").hover()
    for name in ("copied", "fresh"):
        expect(view.locator(f'tr[data-helper="{name}"]')).to_contain_text(f"from {CHILD}", timeout=15_000)
    expect(view.locator(f'tr[data-helper="{CHILD}"]')).to_contain_text("replaces the shipped", timeout=15_000)
