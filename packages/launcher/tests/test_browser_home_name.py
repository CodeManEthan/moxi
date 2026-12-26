"""The session name in Home's Options panel in a browser, through a real shell that starts
the launcher's real page server: the name the shipped template gives, which a model picked
leaves as it is; a name typed over it, a change that reaches that one launch; the template's
editor rendering each edit unsaved, refusing a template the page server would refuse, and
saving through the shell's own settings route, after which the next read names the saved
template; the editor opened before the name is read, which opens on the template once it is; a folder inside a project named, and its template kept, as that project's; and
the save refused on a shell started with the template's key locked.

The shell's clock is real, so a name holding the date is matched by the minutes about now
in the zone of the test's time arrangement. The shell
runs the fake slots in slots' place and a fake `claude` first on its `PATH`, so a launch
from Home starts no real session.
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

import pytest
from playwright.sync_api import expect

import launcher_page_kit as kit

pytestmark = [pytest.mark.browser, pytest.mark.timeout(120, method="thread"),
              pytest.mark.skipif(not sys.platform.startswith("linux"),
                                 reason="projects' picker is checked in a browser on Linux")]

PREVIEW = "/m/launcher/api/preview"
SAVE = "/m/ui/api/settings/set"
UNSET = "/m/ui/api/settings/unset"
SHIPPED = "<date>-<time>-<project>-<agent>"
TYPE_OVER = "type over it to name this launch yourself."
LOCKED = "launcher name.template is locked for this run of the shell, so it can't be changed from a page"


@pytest.fixture(scope="module")
def harness(tmp_path_factory):
    return kit.Harness(tmp_path_factory.mktemp("fake-harness"))


@pytest.fixture(scope="module")
def on_path(harness):
    """The fake harnesses first on `PATH` for every shell this module starts."""
    with kit.first_on_path(harness.bin):
        yield


@pytest.fixture(scope="module")
def module_fake(tmp_path_factory):
    return kit.FakeSlots(tmp_path_factory.mktemp("fake-slots"))


@pytest.fixture
def shell(ui_shells, module_fake, on_path):
    """A shell with the project `proj-a` among the places."""
    module_fake.script(placed=2, slots=kit.free(2, 3))
    with kit.for_the_test(ui_shells(**module_fake.options())) as shell:
        root = Path(shell.env["HOME"]) / "work" / "proj-a"
        root.mkdir(parents=True, exist_ok=True)
        done = shell.moxi("projects", "add", "proj-a", "--root", str(root))
        assert done.returncode == 0, done.stdout + done.stderr
        kit.place(shell, "place-project", cwd=str(root), project_key="proj-a",
                  at="2001-01-01T09:00:00.000000Z")
        yield shell


@pytest.fixture(scope="module")
def locked_shell(ui_shells, module_fake, on_path):
    """A shell started with the name template's key locked for its run."""
    options = module_fake.options()
    return ui_shells(**{**options, "env": {**options["env"], "MOXI_UI_LOCKED_SETTINGS": "launcher.name.template"}})


@pytest.fixture
def fake(module_fake):
    module_fake.script(placed=2, slots=kit.free(2, 3))
    return module_fake


@pytest.fixture(name="work_dir")
def work_dir_fixture(shell):
    """Home opens on a folder of the test's own, which no launch has run in."""
    return kit.fresh_place(shell)


@pytest.fixture
def page(request, shell, fake, work_dir, ui_contexts):
    return kit.context_for(request, shell, ui_contexts).pages[0]


@pytest.fixture
def unsaved(shell):
    """Both template settings back at their shipped values after the test."""
    yield
    for key in ("name.template", "name.templates"):
        status, answer = kit.session(shell).post(UNSET, {"module": "launcher", "key": key})
        assert status == 200, (status, answer)


def name_row(piece):
    """Options opened, with Seat > Name & notes; returns the panel."""
    piece.get_by_role("button", name=re.compile(r"^Options")).click()
    panel = piece.get_by_role("complementary", name="Options")
    expect(panel).to_be_visible()
    panel.locator('button[data-group="seat"]').click()
    panel.locator('button[data-sub="seat/Name & notes"]').click()
    return panel


def field(panel):
    return panel.get_by_role("textbox", name="Session name")


def note(panel):
    return panel.locator('[data-row="name"] .tnote')


def editor(panel):
    """The template's editor, opened by the caret in the name's field."""
    panel.get_by_role("button", name="Edit the name template").click()
    found = panel.locator("[data-editor]")
    expect(found).to_be_visible()
    return found


def written(found):
    return found.get_by_role("textbox", name="The template as written")


def pick_model(page, piece, model: str) -> None:
    piece.locator(".chip").click()
    menu = piece.locator('[data-menu="chip"]')
    menu.locator('[data-list="model"] .row', has_text=re.compile(f"^\\W*{model}$")).click()
    page.keyboard.press("Escape")
    expect(menu).to_have_count(0)


def launch(page, piece, brief: str) -> dict:
    """A headless launch of `brief`, followed until it starts; returns the previewed body."""
    piece.locator(".more").click()
    piece.locator('[data-menu="run"] button[data-run="Headless"]').click()
    piece.locator("textarea").fill(brief)
    expect(piece.locator(".go")).to_be_enabled()
    with page.expect_request(lambda request: request.url.endswith(PREVIEW)) as sent:
        piece.locator(".go").click()
    expect(piece.locator('.said [data-line="started"]')).to_be_visible()
    return json.loads(sent.value.post_data)


def saved(page, found) -> dict:
    """`Save template` pressed; returns the body sent to the shell's settings route."""
    with page.expect_request(lambda request: request.url.endswith(SAVE)) as sent:
        found.get_by_role("button", name="Save template").click()
    return json.loads(sent.value.post_data)


def test_the_name_is_the_shipped_templates_and_a_typed_name_is_a_change_until_the_template_is_taken(
        page, shell, work_dir, ui_times):
    stamps = kit.name_stamps(ui_times)
    piece = kit.open_home(page)
    panel = name_row(piece)
    name = field(panel)
    expect(name).to_have_value("")
    expect(name).to_have_attribute("placeholder", re.compile(rf"^{stamps}-{work_dir.name}$"))
    expect(note(panel)).to_have_text(
        f"From the template for every launch. It follows the clock, the project and the seat; {TYPE_OVER}")
    kit.assert_colour(note(panel), "text-dim")
    ui_times.check(piece)
    # The shipped template holds no model, so a model picked leaves the name as it is.
    pick_model(page, piece, "opus")
    expect(name).to_have_attribute("placeholder", re.compile(rf"^{stamps}-{work_dir.name}$"))
    # A launch with no name typed leaves it out, and takes the template's.
    body = launch(page, piece, "name this launch from its template")
    assert "name" in body["leave_out"] and "name" not in body["values"], body
    assert re.fullmatch(rf"{stamps}-{work_dir.name}", kit.newest_launch(shell).values["name"])
    # Typed over, it is a change like any row, and the launch takes it.
    name.fill("orders-skeleton")
    expect(note(panel)).to_have_text("Typed for this launch. Use the template")
    expect(piece.locator('[data-line="changed"] [data-change="name"]')).to_have_text("Session name")
    expect(piece.get_by_role("button", name="Options · 1")).to_be_visible()
    # `Use the template` lets go of it.
    note(panel).get_by_role("button", name="Use the template").click()
    expect(name).to_have_value("")
    expect(piece.locator('[data-line="changed"]')).to_have_count(0)
    name.fill("orders-skeleton")
    body = launch(page, piece, "name this launch as typed")
    assert body["values"]["name"] == "orders-skeleton", body
    assert kit.newest_launch(shell).values["name"] == "orders-skeleton"
    # It names that one launch: once it starts the row is the template's again.
    expect(name).to_have_value("")
    expect(name).to_have_attribute("placeholder", re.compile(rf"^{stamps}-{work_dir.name}$"))
    expect(piece.locator('[data-line="changed"]')).to_have_count(0)
    expect(note(panel)).to_contain_text("From the template for every launch.")
    ui_times.check(piece)


def test_an_edited_template_renders_unsaved_is_refused_then_saved_and_the_next_read_names_it(
        page, work_dir, unsaved, ui_times):
    piece = kit.open_home(page)
    panel = name_row(piece)
    found = editor(panel)
    expect(found.locator(".tok")).to_have_text(["date", "time", "project", "agent"])
    expect(written(found)).to_have_value(SHIPPED)
    expect(found.get_by_role("button", name=re.compile(r"^Date "))).to_have_text(
        re.compile(rf"^{kit.day_stamps(ui_times)}▾$"))
    ui_times.check(piece)
    # The line names a folder, so there is no project to keep it for.
    expect(found.get_by_role("group", name="Keep for")).to_have_count(0)
    found.get_by_role("button", name="add", exact=True).click()
    expect(found.locator('[data-menu="name-add"] [data-piece]')).to_have_text(
        ["model", "identity", "scope", "instance"])
    found.locator('[data-menu="name-add"] [data-piece="model"]').click()
    expect(written(found)).to_have_value(f"{SHIPPED}-<model>")
    # Each edit is rendered unsaved.
    found.get_by_role("button", name="Take out date").click()
    found.get_by_role("button", name="Take out time").click()
    expect(written(found)).to_have_value("<project>-<agent>-<model>")
    expect(field(panel)).to_have_attribute("placeholder", work_dir.name)
    # A template the page server would refuse says why, and can't be saved.
    written(found).fill("<project>-<n>")
    expect(found.locator("[data-refused]")).to_have_text(re.compile(
        r"^the name template holds <n>, which is not a piece a name is made of\. use <project>, "))
    expect(found.get_by_role("button", name="Save template")).to_be_disabled()
    written(found).fill("<project>-kept")
    expect(field(panel)).to_have_attribute("placeholder", f"{work_dir.name}-kept")
    expect(found.locator("[data-refused]")).to_have_count(0)
    assert saved(page, found) == {"module": "launcher", "key": "name.template", "value": "<project>-kept"}
    expect(panel.locator("[data-editor]")).to_have_count(0)
    expect(note(panel)).to_have_text(f"From the template for every launch. It follows the project; {TYPE_OVER}")
    expect(field(panel)).to_have_attribute("placeholder", f"{work_dir.name}-kept")
    # A fresh Home reads the saved template.
    piece = kit.open_home(page)
    panel = name_row(piece)
    expect(field(panel)).to_have_attribute("placeholder", f"{work_dir.name}-kept")
    expect(written(editor(panel))).to_have_value("<project>-kept")
    ui_times.check(piece)


def test_a_template_kept_for_the_project_names_its_launches_and_says_whose_it_is(page, unsaved):
    piece = kit.open_home(page)
    piece.locator(".where .face").click()
    piece.locator('[data-menu="where"] [data-tab="project"]').click()
    piece.locator('[data-menu="where"] .prow[data-place="key:proj-a"]').click()
    expect(piece.locator(".where .face")).to_have_text("proj-a▾")
    panel = name_row(piece)
    found = editor(panel)
    keep = found.get_by_role("group", name="Keep for")
    expect(keep.get_by_role("button")).to_have_text(["proj-a", "every project"])
    expect(keep.get_by_role("button", name="every project")).to_have_attribute("aria-pressed", "true")
    keep.get_by_role("button", name="proj-a").click()
    written(found).fill("<project>-own")
    expect(field(panel)).to_have_attribute("placeholder", "proj-a-own")
    body = saved(page, found)
    assert body == {"module": "launcher", "key": "name.templates", "value": '{proj-a = "<project>-own"}'}, body
    expect(note(panel)).to_have_text(f"From proj-a's template. It follows the project; {TYPE_OVER}")
    expect(field(panel)).to_have_attribute("placeholder", "proj-a-own")


def test_a_dir_inside_a_project_says_the_projects_template_and_keeps_an_edit_for_it(
        page, shell, unsaved):
    (Path(shell.env["HOME"]) / "work" / "proj-a" / "sub").mkdir(exist_ok=True)
    status, answer = kit.session(shell).post(SAVE, {"module": "launcher", "key": "name.templates",
                                                    "value": '{proj-a = "<project>-own"}'})
    assert status == 200, (status, answer)
    piece = kit.open_home(page)
    piece.locator(".where .face").click()
    find = piece.locator('[data-menu="where"] .find')
    find.fill("~/work/proj-a/sub")
    find.press("Enter")
    expect(piece.locator(".where")).to_have_attribute("data-word", "Folder")
    panel = name_row(piece)
    expect(field(panel)).to_have_attribute("placeholder", "proj-a-own")
    expect(note(panel)).to_have_text(f"From proj-a's template. It follows the project; {TYPE_OVER}")
    found = editor(panel)
    keep = found.get_by_role("group", name="Keep for")
    expect(keep.get_by_role("button")).to_have_text(["proj-a", "every project"])
    expect(keep.get_by_role("button", name="proj-a")).to_have_attribute("aria-pressed", "true")
    written(found).fill("<project>-sub")
    expect(field(panel)).to_have_attribute("placeholder", "proj-a-sub")
    body = saved(page, found)
    assert body == {"module": "launcher", "key": "name.templates", "value": '{proj-a = "<project>-sub"}'}, body
    expect(note(panel)).to_have_text(f"From proj-a's template. It follows the project; {TYPE_OVER}")
    expect(field(panel)).to_have_attribute("placeholder", "proj-a-sub")


def test_on_a_shell_started_with_the_template_locked_the_save_is_refused_in_the_shells_words(
        locked_shell, fake, ui_times, ui_contexts):
    place_dir = kit.fresh_place(locked_shell)
    page = ui_times.context(locked_shell).pages[0]
    piece = kit.open_home(page)
    panel = name_row(piece)
    found = editor(panel)
    written(found).fill("<project>-locked")
    expect(field(panel)).to_have_attribute("placeholder", f"{place_dir.name}-locked")
    with page.expect_response(lambda answer: answer.url.endswith(SAVE)) as answered:
        found.get_by_role("button", name="Save template").click()
    assert answered.value.status == 422
    expect(found.locator("[data-saved]")).to_have_text(f"Not saved: {LOCKED}")
    expect(written(found)).to_have_value("<project>-locked")
    # Nothing was written: the name is still the shipped template's.
    found.get_by_role("button", name="Cancel").click()
    expect(panel.locator("[data-editor]")).to_have_count(0)
    expect(field(panel)).to_have_attribute(
        "placeholder", re.compile(rf"^{kit.name_stamps(ui_times)}-{place_dir.name}$"))
    ui_times.check(piece)
    written_file = locked_shell.config_file("launcher")
    assert not written_file.exists() or "<project>-locked" not in written_file.read_text()



def test_the_editor_opened_before_the_name_is_read_opens_on_the_template_once_it_is(
        page, work_dir, unsaved):
    # The name's reads are held until the caret is pressed, as on a slow page server.
    held = []
    released = False

    def hold(route):
        if released:
            route.continue_()
        else:
            held.append(route)
    page.route(re.compile(r"/m/launcher/api/name\?"), hold)
    piece = kit.open_home(page)
    panel = name_row(piece)
    for _ in range(200):
        if held:
            break
        page.wait_for_timeout(100)
    assert held, "the panel asked for no name in 20 s"
    caret = panel.get_by_role("button", name="Edit the name template")
    caret.click()
    expect(caret).to_have_attribute("aria-expanded", "true")
    released = True
    for route in held:
        route.continue_()
    found = panel.locator("[data-editor]")
    expect(found.locator(".tok")).to_have_text(["date", "time", "project", "agent"])
    expect(written(found)).to_have_value(SHIPPED)
