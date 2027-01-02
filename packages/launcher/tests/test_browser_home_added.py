"""A project added on the page, as Home's box takes it, in a browser, through a real shell
that starts the launcher's real page server, with comms and projects. The box hears the
event projects' add form sends once an add succeeds: the new project goes on the line above
the box, a seat and a project preset come off, and its lead fills the comms name, before the
name an earlier project of that key last launched under and over a name set by hand or
given by the page's address, which stays when the project has no lead. The box's text and
the focus stay where they were. A lead with a seat gets its seat. A box open on a session
to resume or on an earlier launch stays as it is, an event whose detail can't be read is
passed over, and a launcher without projects takes none.

Most tests send the event themselves, for a project added from the terminal, so each says
exactly what the box is handed; one adds a project in Home's own window, with the lead's
settings saved in its seat.

Each test has a shell of its own, so none reads a launch or a place another left. The shell
runs the fake slots in slots' place and a fake `claude` first on its `PATH`, so no launch
starts a real session.
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

import pytest
from playwright.sync_api import expect

from moxi import paths, terminal

import launcher_page_kit as kit
from moxi_launcher import presets

pytestmark = [pytest.mark.browser, pytest.mark.timeout(120, method="thread"),
              pytest.mark.skipif(not sys.platform.startswith("linux"),
                                 reason="projects' picker is checked in a browser on Linux")]

PREVIEW = "/m/launcher/api/preview"
DESK = {"width": 1280, "height": 900}
BRIEF = "Plan the first week."

#: A seat that names no project, a project preset, and a seat for one project's lead.
PRESETS = """\
[seat.planner]
harness = "claude"
model = "haiku"

[seat.meadow-lead]
harness = "claude"
model = "sonnet"
identity = "meadow-lead"
project = "meadow"

[project.orchard]
project = "orchard"
harness = "claude"
model = "opus"
"""

#: Sends the event as the add form does: from inside the page, bubbling and composed.
SEND = """(detail) => {
  document.body.dispatchEvent(new CustomEvent("moxi-projects-added", { bubbles: true, composed: true, detail }));
}"""

#: Puts a button of the test's own on the page and gives it the focus.
FOCUS_ELSEWHERE = """() => {
  const button = document.createElement("button");
  button.id = "elsewhere";
  button.textContent = "Elsewhere";
  document.getElementById("moxi-shell").append(button);
  button.focus();
}"""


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


def add_project(shell, key: str, *more: str) -> Path:
    """The project `key` in the shell's own store, its root under the shell's home."""
    where = Path(shell.env["HOME"]) / "work" / key
    where.mkdir(parents=True, exist_ok=True)
    done = shell.moxi("projects", "add", key, "--root", str(where), *more)
    assert done.returncode == 0, done.stdout + done.stderr
    return where


@pytest.fixture
def shell(ui_shells, module_fake, on_path):
    """A shell with the project `orchard`, which has a project preset, and the presets
    above."""
    module_fake.script(placed=3, slots=kit.free(3))
    with kit.for_the_test(ui_shells(**module_fake.options())) as shell:
        add_project(shell, "orchard")
        file = presets.path(env=shell.env)
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text(PRESETS)
        yield shell


@pytest.fixture
def fake(module_fake):
    """The shell's fake slots, with slot 3 free."""
    module_fake.script(placed=3, slots=kit.free(3))
    return module_fake


@pytest.fixture
def page(shell, fake, ui_contexts):
    return ui_contexts(shell, viewport=DESK).pages[0]


def detail_of(key: str, root: Path, lead: str | None) -> dict:
    """The event's detail for the project `key`, as the add form writes it."""
    return {"project": {"key": key, "root": str(root), "kind": "repo", "lead": lead, "associated": [],
                        "agents": [], "notes_root": None, "created": "2026-01-01T00:00:00.000000Z"},
            "hasNotices": False}


def added(page, shell, key: str, lead: str | None = None) -> None:
    """Adds the project `key` from the terminal, with `lead` when one is given, and sends the
    page the event for it."""
    root = add_project(shell, key, *(("--lead", lead) if lead else ()))
    page.evaluate(SEND, detail_of(key, root, lead))


def settled(piece) -> None:
    """The piece has drawn what the event it was sent set."""
    piece.evaluate("(node) => node.updateComplete")


def seat_face(piece):
    return piece.locator('[data-item="seat-preset"] button.pre')


def preset_face(piece):
    return piece.locator('[data-item="project-preset"] button.pre')


#: The Options word with the one comms name filled, beside any rows changed by hand.
FILLED_ONE = re.compile(r"^Options( · \d+)? · 1 (from last launch|by default)$")


def fill_face(piece):
    """The Options word, which counts what was filled."""
    return piece.locator(".opt")


def expect_project(piece, key: str) -> None:
    """The line above the box names the project `key`."""
    expect(piece.locator(".where")).to_have_attribute("data-word", "Project")
    expect(piece.locator(".where .face")).to_have_text(re.compile(rf"(^|\s){re.escape(key)}▾$"))


def expect_lead_filled(piece) -> None:
    """The comms name is a filled value, with its `Clear`."""
    expect(fill_face(piece)).to_have_text(FILLED_ONE)
    expect(piece.locator(".go")).to_be_enabled()


def previewed(page, piece) -> dict:
    """Preview what the button would launch, without launching; returns the body sent."""
    expect(piece.locator(".go")).to_be_enabled()
    piece.locator(".more").click()
    with page.expect_request(lambda request: request.url.endswith(PREVIEW)) as sent:
        piece.locator('[data-menu="run"] [data-act="preview"]').click()
    return json.loads(sent.value.post_data)


def type_name(piece, name: str) -> None:
    """Sets the comms name by hand in the Options panel, and closes the panel."""
    piece.get_by_role("button", name=re.compile(r"^Options")).click()
    panel = piece.get_by_role("complementary", name="Options")
    panel.get_by_role("textbox", name="Find an option").fill("identity")
    control = panel.locator('[data-row="identity"] [data-control="identity"]')
    control.fill(name)
    control.press("Tab")
    panel.get_by_role("button", name="Close").click()
    expect(panel).to_have_count(0)


def test_a_project_added_goes_on_the_line_with_its_lead_and_the_text_and_focus_stay(page, shell):
    kit.fresh_place(shell)
    piece = kit.open_home(page)
    expect(piece.locator(".where")).to_have_attribute("data-word", "Folder")
    piece.locator("textarea").fill(BRIEF)
    page.evaluate(FOCUS_ELSEWHERE)
    with page.expect_request(lambda request: request.url.endswith(kit.PLACES)):
        added(page, shell, "brook", "brook-lead")
    expect_project(piece, "brook")
    expect_lead_filled(piece)
    expect(seat_face(piece)).to_have_text("none▾")
    # What was typed is still there, and the focus is where it was.
    expect(piece.locator("textarea")).to_have_value(BRIEF)
    expect(page.locator("#elsewhere")).to_be_focused()
    # The name is a filled value, the project's default, with its Clear.
    fill_face(piece).click()
    listed = piece.locator('aside[data-panel] [data-block="fill"]')
    expect(listed.locator("[data-fill]")).to_have_count(1)
    expect(listed.locator('[data-fill="identity"]')).to_contain_text("Comms identitybrook-leadClear")
    page.keyboard.press("Escape")
    body = previewed(page, piece)
    assert body["values"]["project"] == "brook" and body["values"]["identity"] == "brook-lead", body
    assert "seat" not in body and "project_preset" not in body and "cwd" not in body["values"], body
    assert body["values"]["brief"] == BRIEF, body
    # The new project is among the places the line's menu lists.
    piece.locator(".where .face").click()
    expect(piece.locator('[data-menu="where"] .prow[data-place="key:brook"]')).to_be_visible()


@pytest.mark.parametrize("kind", ["seat", "project"])
def test_a_seat_and_a_project_preset_come_off(page, shell, kind):
    kit.fresh_place(shell)
    piece = kit.open_home(page)
    if kind == "seat":
        seat_face(piece).click()
        piece.locator('[data-menu="seats"] .pr[data-preset="seat:planner"]').click()
        expect(seat_face(piece)).to_have_text("planner▾")
        expect(piece.locator(".chip")).to_contain_text("haiku")
    else:
        preset_face(piece).click()
        piece.locator('[data-menu="projects"] .pr[data-preset="project:orchard"]').click()
        expect(preset_face(piece)).to_have_text("orchard▾")
        expect(piece.locator(".chip")).to_contain_text("opus")
    added(page, shell, "brook", "brook-lead")
    expect_project(piece, "brook")
    expect_lead_filled(piece)
    expect(seat_face(piece)).to_have_text("none▾")
    expect(preset_face(piece)).to_have_text("none▾")
    expect(piece.locator('[data-line="seat"]')).to_have_count(0)
    expect(piece.locator(".chip")).not_to_contain_text("haiku" if kind == "seat" else "opus")
    body = previewed(page, piece)
    assert "seat" not in body and "project_preset" not in body, body
    assert body["values"]["project"] == "brook" and body["values"]["identity"] == "brook-lead", body


def test_a_name_typed_by_hand_gives_way_to_the_lead(page, shell):
    kit.fresh_place(shell)
    piece = kit.open_home(page)
    type_name(piece, "scout")
    assert previewed(page, piece)["values"]["identity"] == "scout"
    piece.locator("textarea").fill(BRIEF)
    added(page, shell, "brook", "brook-lead")
    expect_project(piece, "brook")
    expect_lead_filled(piece)
    body = previewed(page, piece)
    assert body["values"]["identity"] == "brook-lead" and body["values"]["project"] == "brook", body
    assert body["values"]["brief"] == BRIEF, body


def test_a_name_typed_by_hand_stays_for_a_project_with_no_lead(page, shell):
    kit.fresh_place(shell)
    piece = kit.open_home(page)
    type_name(piece, "scout")
    piece.locator("textarea").fill(BRIEF)
    added(page, shell, "quarry")
    expect_project(piece, "quarry")
    expect(piece.locator(".go")).to_be_enabled()
    expect(fill_face(piece)).not_to_have_text(FILLED_ONE)
    body = previewed(page, piece)
    assert body["values"]["identity"] == "scout" and body["values"]["project"] == "quarry", body
    assert body["values"]["brief"] == BRIEF, body


def test_every_other_row_set_by_hand_stays(page, shell):
    kit.fresh_place(shell)
    piece = kit.open_home(page)
    piece.get_by_role("button", name=re.compile(r"^Options")).click()
    panel = piece.get_by_role("complementary", name="Options")
    panel.get_by_role("textbox", name="Find an option").fill("native")
    control = panel.locator('[data-row="native_name"] [data-control="native_name"]')
    control.fill("helper-1")
    control.press("Tab")
    panel.get_by_role("button", name="Close").click()
    type_name(piece, "scout")
    added(page, shell, "brook", "brook-lead")
    expect_project(piece, "brook")
    expect_lead_filled(piece)
    body = previewed(page, piece)
    assert body["values"]["native_name"] == "helper-1" and body["values"]["identity"] == "brook-lead", body


def test_a_name_the_address_gave_gives_way_to_the_lead_and_stays_with_none(page, shell):
    kit.fresh_place(shell)
    page.goto("/m/ui/box/name/scout")
    piece = kit.home_prompt(page)
    expect(piece.locator("[data-box=name]")).to_be_visible()
    piece.locator(".go:not([disabled])").wait_for()
    assert previewed(page, piece)["values"]["identity"] == "scout"
    # A project with no lead leaves the address's name.
    added(page, shell, "quarry")
    expect_project(piece, "quarry")
    body = previewed(page, piece)
    assert body["values"]["identity"] == "scout" and body["values"]["project"] == "quarry", body
    # One with a lead takes its place.
    added(page, shell, "brook", "brook-lead")
    expect_project(piece, "brook")
    expect_lead_filled(piece)
    body = previewed(page, piece)
    assert body["values"]["identity"] == "brook-lead" and body["values"]["project"] == "brook", body


def test_the_lead_goes_before_the_name_the_key_last_launched_under(page, shell):
    kit.fresh_place(shell)
    # The key was a project before, and its last launch bound another agent's name.
    root = Path(shell.env["HOME"]) / "work" / "brook"
    kit.seed(shell, "helper-launch", target="headless", cwd=str(root), by=kit.actor(shell),
             project_key="brook", identity="brook-helper",
             values={"sources": {"cwd": "typed", "identity": "typed"}})
    piece = kit.open_home(page)
    added(page, shell, "brook", "brook-lead")
    expect_project(piece, "brook")
    expect_lead_filled(piece)
    body = previewed(page, piece)
    assert body["values"]["identity"] == "brook-lead" and body["values"]["project"] == "brook", body
    # Picked by hand afterwards, the project fills as its last launch says.
    piece.locator(".where .face").click()
    piece.locator('[data-menu="where"] .prow[data-place="key:orchard"]').click()
    expect_project(piece, "orchard")
    piece.locator(".where .face").click()
    piece.locator('[data-menu="where"] .prow[data-place="key:brook"]').click()
    expect_project(piece, "brook")
    expect_lead_filled(piece)
    body = previewed(page, piece)
    assert body["values"]["identity"] == "brook-helper", body


def test_a_lead_with_a_seat_gets_its_seat(page, shell):
    kit.fresh_place(shell)
    piece = kit.open_home(page)
    piece.locator("textarea").fill(BRIEF)
    added(page, shell, "meadow", "meadow-lead")
    expect_project(piece, "meadow")
    expect(seat_face(piece)).to_have_text("meadow-lead▾")
    expect(piece.locator('[data-line="seat"] b')).to_have_text("meadow-lead")
    expect(piece.locator(".chip")).to_contain_text("sonnet")
    expect(piece.locator("textarea")).to_have_value(BRIEF)
    body = previewed(page, piece)
    assert body["seat"] == "meadow-lead" and body["values"]["project"] == "meadow", body


def test_a_box_on_a_session_to_resume_stays_as_it_is(page, shell):
    work_dir = kit.fresh_place(shell)
    sid = kit.seed(shell, "picked-up", target="slot", cwd=str(work_dir), by=kit.actor(shell))
    page.goto(f"/m/ui/box/resume/{sid}")
    piece = kit.home_prompt(page)
    expect(piece.locator("[data-box=resume]")).to_be_visible()
    expect(piece.locator(".go")).to_be_enabled()
    face = piece.locator(".where .face").text_content()
    piece.locator("textarea").fill(BRIEF)
    added(page, shell, "brook", "brook-lead")
    settled(piece)
    expect(piece.locator(".where")).to_have_attribute("data-word", "Folder")
    expect(piece.locator(".where .face")).to_have_text(face)
    expect(piece.locator("[data-box=resume]")).to_be_visible()
    expect(fill_face(piece)).not_to_have_text(FILLED_ONE)
    expect(piece.locator("textarea")).to_have_value(BRIEF)


def test_a_box_on_an_earlier_launch_stays_as_it_is(page, shell):
    work_dir = kit.fresh_place(shell)
    kit.seed(shell, "ran-before", target="headless", cwd=str(work_dir), by=kit.actor(shell),
             values={"brief": "Say the word.", "sources": {"cwd": "typed", "brief": "typed"}})
    page.goto("/m/ui/box/again/ran-before")
    piece = kit.home_prompt(page)
    expect(piece.locator("[data-box=again]")).to_be_visible()
    expect(piece.locator('.box [data-line="past"]')).to_be_visible()
    face = piece.locator(".where .face").text_content()
    added(page, shell, "brook", "brook-lead")
    settled(piece)
    expect(piece.locator(".where")).to_have_attribute("data-word", "Folder")
    expect(piece.locator(".where .face")).to_have_text(face)
    expect(piece.locator("[data-box=again]")).to_be_visible()
    expect(piece.locator('.box [data-line="past"]')).to_be_visible()


def test_an_event_whose_detail_cant_be_read_is_passed_over(page, shell):
    kit.fresh_place(shell)
    broken: list[str] = []
    page.on("pageerror", lambda error: broken.append(str(error)))
    piece = kit.open_home(page)
    piece.locator("textarea").fill(BRIEF)
    face = piece.locator(".where .face").text_content()
    root = add_project(shell, "brook", "--lead", "brook-lead")
    good = detail_of("brook", root, "brook-lead")
    for detail in (None, "brook", 3, [], {}, {"project": None}, {"project": "brook"},
                   {"project": {**good["project"], "key": ""}}, {"project": {**good["project"], "key": 3}},
                   {"project": {"lead": "brook-lead"}}, {"project": {**good["project"], "lead": 3}},
                   {"project": {"key": "brook"}}):
        page.evaluate(SEND, detail)
        settled(piece)
        expect(piece.locator(".where")).to_have_attribute("data-word", "Folder")
        expect(piece.locator(".where .face")).to_have_text(face)
    expect(piece.locator("textarea")).to_have_value(BRIEF)
    expect(piece.locator(".go")).to_be_enabled()
    # The box still listens: one it can read is taken.
    page.evaluate(SEND, good)
    expect_project(piece, "brook")
    expect_lead_filled(piece)
    assert broken == []


def test_a_project_added_in_homes_own_window_is_on_the_line_with_its_leads_seat(page, shell, ui_press):
    kit.fresh_place(shell)
    # The page's add compares its environment with a recorded terminal's: the shell's own.
    terminal.write(dict(shell.env), path=paths.terminal_record(shell.env))
    piece = kit.open_home(page)
    piece.locator("textarea").fill(BRIEF)
    where = Path(shell.env["HOME"]) / "work" / "fern"
    where.mkdir(parents=True, exist_ok=True)
    home = page.locator("#moxi-panel > moxi-ui-page moxi-ui-home")
    home.get_by_role("button", name="Add project", exact=True).click()
    dialog = page.get_by_role("dialog", name="Add a project")
    posted = []

    def record_add(request):
        if request.method == "POST" and request.url.endswith("/m/projects/api/add"):
            posted.append(request.url)

    page.on("request", record_add)
    dialog.get_by_role("radio", name=re.compile(r"One I already have")).check()
    dialog.get_by_label("Its folder", exact=True).fill(str(where))
    expect(dialog.locator('[data-line="name"]')).to_have_text("Moxi will call it fern.")
    dialog.get_by_label("Lead agent", exact=True).fill("fern-lead")
    add = dialog.get_by_role("button", name="Add project", exact=True)
    expect(add).to_be_enabled()
    question = dialog.get_by_role("checkbox", name="Set up how fern-lead starts?", exact=True)
    expect(question).to_be_visible()
    expect(question).to_be_checked()
    assert posted == []
    ui_press(add)
    expect(page.get_by_role("dialog", name="Add a project")).to_have_count(0)
    # The lead's settings were saved in its seat, so the box applies that seat.
    expect_project(piece, "fern")
    expect(seat_face(piece)).to_have_text("fern-lead▾")
    expect(piece.locator('[data-line="seat"] b')).to_have_text("fern-lead")
    expect(piece.locator("textarea")).to_have_value(BRIEF)
    body = previewed(page, piece)
    assert body["seat"] == "fern-lead" and body["values"]["project"] == "fern", body
    assert body["values"]["brief"] == BRIEF, body


@pytest.fixture
def small_shell(ui_shells, tmp_path_factory, on_path):
    """A shell where projects is not installed: left out of the shell's list and of what
    the launcher's page server can import."""
    site = kit.left_out(tmp_path_factory.mktemp("no-projects"), "projects")
    with kit.for_the_test(ui_shells(site=[str(site)], leave_out=["projects"])) as shell:
        yield shell


def test_a_launcher_without_projects_takes_no_project(small_shell, ui_contexts):
    page = ui_contexts(small_shell, viewport=DESK).pages[0]
    broken: list[str] = []
    page.on("pageerror", lambda error: broken.append(str(error)))
    piece = kit.open_home(page)
    expect(piece.locator(".where")).to_have_attribute("data-word", "Folder")
    face = piece.locator(".where .face").text_content()
    piece.locator("textarea").fill(BRIEF)
    root = Path(small_shell.env["HOME"]) / "work" / "brook"
    page.evaluate(SEND, detail_of("brook", root, "brook-lead"))
    settled(piece)
    expect(piece.locator(".where")).to_have_attribute("data-word", "Folder")
    expect(piece.locator(".where .face")).to_have_text(face)
    expect(piece.locator("textarea")).to_have_value(BRIEF)
    expect(piece.locator(".go")).to_be_enabled()
    assert broken == []
