"""The seat a project on the line above Home's box applies, in a browser, through a real
shell that starts the launcher's real page server, with comms and projects: a project whose
filled comms name is a seat's applies that seat, shown on the `Seat preset` trigger and the
seat line, with the line still on the project; another project picked takes it off and
applies its own; a project with no such name applies none; `No seat preset` takes it off,
and it stays off on that project until another place is picked; a seat picked in its palette
stays through a project picked; Home opened on the project used last applies its seat; a
project whose last launch bound another agent's name fills that name and applies none; and
`Start a session` on a project's page, and the project's address, apply it too.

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

import launcher_page_kit as kit
from moxi_launcher import presets

pytestmark = [pytest.mark.browser, pytest.mark.timeout(120, method="thread"),
              pytest.mark.skipif(not sys.platform.startswith("linux"),
                                 reason="projects' picker is checked in a browser on Linux")]

PREVIEW = "/m/launcher/api/preview"
DESK = {"width": 1280, "height": 900}

#: A seat for each of two projects' leads, each with a model of its own, and a seat that
#: names no project and no comms name.
SEATS = """\
[seat.orchard-lead]
harness = "claude"
model = "opus"
identity = "orchard-lead"
project = "orchard"
warn_at = "30%"

[seat.meadow-lead]
harness = "claude"
model = "sonnet"
identity = "meadow-lead"
project = "meadow"

[seat.planner]
harness = "claude"
model = "haiku"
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


def add_project(shell, key: str, *more: str) -> Path:
    """The project `key` in the shell's own store, its root under the shell's home."""
    where = Path(shell.env["HOME"]) / "work" / key
    where.mkdir(parents=True, exist_ok=True)
    done = shell.moxi("projects", "add", key, "--root", str(where), *more)
    assert done.returncode == 0, done.stdout + done.stderr
    return where


@pytest.fixture
def shell(ui_shells, module_fake, on_path):
    """A shell with the projects `orchard` and `meadow`, each with a lead that has a seat,
    `quarry` with no lead, and the seats above."""
    module_fake.script(placed=3, slots=kit.free(3))
    with kit.for_the_test(ui_shells(**module_fake.options())) as shell:
        add_project(shell, "orchard", "--lead", "orchard-lead")
        add_project(shell, "meadow", "--lead", "meadow-lead")
        add_project(shell, "quarry")
        file = presets.path(env=shell.env)
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text(SEATS)
        yield shell


@pytest.fixture
def fake(module_fake):
    """The shell's fake slots, with slot 3 free."""
    module_fake.script(placed=3, slots=kit.free(3))
    return module_fake


@pytest.fixture
def page(shell, fake, ui_contexts):
    return ui_contexts(shell, viewport=DESK).pages[0]


def seat_face(piece):
    """The `Seat preset` trigger's face."""
    return piece.locator('[data-item="seat-preset"] button.pre')


def expect_seat(piece, name: str, model: str) -> None:
    """The seat `name` is applied: the trigger and the seat line name it, and the chip shows
    its model."""
    expect(seat_face(piece)).to_have_text(f"{name}▾")
    expect(piece.locator('[data-line="seat"] b')).to_have_text(name)
    expect(piece.locator(".chip")).to_contain_text(model)
    expect(piece.locator(".go")).to_be_enabled()


def expect_no_seat(piece) -> None:
    """No seat is applied, once the box has settled."""
    expect(piece.locator(".go")).to_be_enabled()
    expect(seat_face(piece)).to_have_text("none▾")
    expect(piece.locator('[data-line="seat"]')).to_have_count(0)


def pick_project(piece, key: str) -> None:
    """The project `key` picked from the places on the line above the box."""
    piece.locator(".where .face").click()
    piece.locator(f'[data-menu="where"] .prow[data-place="key:{key}"]').click()
    expect(piece.locator(".where .face")).to_have_text(re.compile(rf"(^|\s){re.escape(key)}▾$"))


def pick_seat(piece, name: str) -> None:
    """The seat `name` picked in the Seat palette; "" picks `No seat preset`."""
    seat_face(piece).click()
    menu = piece.locator('[data-menu="seats"]')
    menu.locator(f'.pr[data-preset="{f"seat:{name}" if name else ""}"]').click()
    expect(menu).to_have_count(0)


def previewed(page, piece) -> dict:
    """Preview what the button would launch, without launching; returns the body sent."""
    expect(piece.locator(".go")).to_be_enabled()
    piece.locator(".more").click()
    with page.expect_request(lambda request: request.url.endswith(PREVIEW)) as sent:
        piece.locator('[data-menu="run"] [data-act="preview"]').click()
    return json.loads(sent.value.post_data)


def identity_row(piece):
    """The comms identity's control in the Options panel, found by name."""
    piece.get_by_role("button", name=re.compile(r"^Options")).click()
    panel = piece.get_by_role("complementary", name="Options")
    panel.get_by_role("textbox", name="Find an option").fill("identity")
    return panel.locator('[data-row="identity"] [data-control="identity"]')


def test_a_project_picked_applies_its_leads_seat_and_another_project_takes_it_off(page, shell):
    kit.fresh_place(shell)
    piece = kit.open_home(page)
    # Home opened on a folder: no name is filled and no seat applied.
    expect(piece.locator(".where")).to_have_attribute("data-word", "Folder")
    expect_no_seat(piece)
    pick_project(piece, "orchard")
    expect_seat(piece, "orchard-lead", "opus")
    # The line stays on the project picked.
    expect(piece.locator(".where")).to_have_attribute("data-word", "Project")
    expect(piece.locator(".where .face")).to_have_text(re.compile(r"(^|\s)orchard▾$"))
    expect(piece.locator('[data-line="seat"]')).to_contain_text("not running")
    body = previewed(page, piece)
    assert body["seat"] == "orchard-lead" and "project_preset" not in body, body
    assert body["values"]["project"] == "orchard", body
    # Another project takes it off and applies its own lead's seat.
    pick_project(piece, "meadow")
    expect_seat(piece, "meadow-lead", "sonnet")
    body = previewed(page, piece)
    assert body["seat"] == "meadow-lead" and body["values"]["project"] == "meadow", body
    # A project that fills no name applies none.
    pick_project(piece, "quarry")
    expect_no_seat(piece)
    expect(piece.locator(".chip")).not_to_contain_text("sonnet")
    body = previewed(page, piece)
    assert "seat" not in body and body["values"]["project"] == "quarry", body
    assert "identity" not in body["values"], body
    # Picked again, the first project applies its seat again.
    pick_project(piece, "orchard")
    expect_seat(piece, "orchard-lead", "opus")


@pytest.mark.parametrize("pick_before_save", [False, True], ids=["new-pick", "same-pick"])
def test_a_project_pick_applies_a_seat_saved_after_home_opened(page, shell, *, pick_before_save):
    kit.fresh_place(shell)
    piece = kit.open_home(page)
    expect_no_seat(piece)
    add_project(shell, "brook", "--lead", "brook-lead")
    if pick_before_save:
        pick_project(piece, "brook")
        expect_no_seat(piece)

    presets.path(env=shell.env).write_text(SEATS + """
[seat.brook-lead]
harness = "claude"
model = "haiku"
identity = "brook-lead"
project = "brook"
warn_at = "30%"
""")
    expect_no_seat(piece)
    pick_project(piece, "brook")
    expect_seat(piece, "brook-lead", "haiku")
    body = previewed(page, piece)
    assert body["seat"] == "brook-lead" and body["values"]["project"] == "brook", body


def test_no_seat_preset_takes_the_seat_off_and_it_stays_off_on_that_project(page, shell):
    kit.fresh_place(shell)
    piece = kit.open_home(page)
    pick_project(piece, "orchard")
    expect_seat(piece, "orchard-lead", "opus")
    pick_seat(piece, "")
    expect_no_seat(piece)
    expect(piece.locator(".where .face")).to_have_text(re.compile(r"(^|\s)orchard▾$"))
    expect(piece.locator(".chip")).not_to_contain_text("opus")
    # The project still fills its lead's name, as a bare name, and applies no seat again.
    expect(piece.locator(".opt")).to_have_text(re.compile(r"^Options · 1 (from last launch|by default)$"))
    body = previewed(page, piece)
    assert "seat" not in body and body["values"]["project"] == "orchard", body
    assert body["values"]["identity"] == "orchard-lead", body
    expect_no_seat(piece)
    # The same project picked again changes nothing; another place, then this one, applies it.
    pick_project(piece, "orchard")
    expect_no_seat(piece)
    pick_project(piece, "quarry")
    expect_no_seat(piece)
    pick_project(piece, "orchard")
    expect_seat(piece, "orchard-lead", "opus")


def test_a_seat_picked_by_hand_stays_through_a_project_picked(page, shell):
    kit.fresh_place(shell)
    piece = kit.open_home(page)
    pick_seat(piece, "planner")
    expect_seat(piece, "planner", "haiku")
    # A project with a lead's seat leaves the seat picked by hand, and so does the next.
    pick_project(piece, "orchard")
    expect_seat(piece, "planner", "haiku")
    pick_project(piece, "meadow")
    expect_seat(piece, "planner", "haiku")
    body = previewed(page, piece)
    assert body["seat"] == "planner" and body["values"]["project"] == "meadow", body
    # A seat the project applied, then picked in the palette, is picked by hand from then.
    pick_seat(piece, "")
    pick_project(piece, "quarry")
    pick_project(piece, "orchard")
    expect_seat(piece, "orchard-lead", "opus")
    pick_seat(piece, "orchard-lead")
    expect_seat(piece, "orchard-lead", "opus")
    pick_project(piece, "meadow")
    expect_seat(piece, "orchard-lead", "opus")
    expect(piece.locator(".where .face")).to_have_text(re.compile(r"(^|\s)meadow▾$"))


def test_home_opened_on_the_project_used_last_applies_its_leads_seat(page, shell):
    root = Path(shell.env["HOME"]) / "work" / "orchard"
    kit.place(shell, "place-orchard", cwd=str(root), project_key="orchard", at=kit.AHEAD)
    piece = kit.open_home(page)
    expect(piece.locator(".where .face")).to_have_text(re.compile(r"(^|\s)orchard▾$"))
    expect_seat(piece, "orchard-lead", "opus")
    body = previewed(page, piece)
    assert body["seat"] == "orchard-lead" and body["values"]["project"] == "orchard", body


def test_a_project_whose_last_launch_was_another_agents_fills_that_name_and_applies_none(page, shell):
    root = Path(shell.env["HOME"]) / "work" / "orchard"
    kit.seed(shell, "helper-launch", target="headless", cwd=str(root), by=kit.actor(shell),
             project_key="orchard", identity="orchard-helper",
             values={"sources": {"cwd": "typed", "identity": "typed"}})
    piece = kit.open_home(page)
    expect(piece.locator(".where .face")).to_have_text(re.compile(r"(^|\s)orchard▾$"))
    expect_no_seat(piece)
    expect(identity_row(piece)).to_have_value("orchard-helper")
    body = previewed(page, piece)
    assert "seat" not in body and body["values"]["identity"] == "orchard-helper", body
    # Another project picked still applies its own lead's seat.
    pick_project(piece, "meadow")
    expect_seat(piece, "meadow-lead", "sonnet")


def test_start_a_session_on_a_projects_page_applies_its_leads_seat(page, shell):
    page.goto("/m/projects/open/orchard")
    item = page.locator('#moxi-panel > moxi-projects-page moxi-ui-row[data-key="orchard"]')
    expect(item).to_have_attribute("open", "")
    link = item.locator('[data-part="foot"]').get_by_role("link", name="Start a session", exact=True)
    expect(link).to_have_attribute("href", "/m/ui/box/project/orchard")
    launches: list[str] = []
    page.on("request", lambda request: launches.append(request.url)
            if request.method == "POST" and request.url.endswith("/m/launcher/api/launch") else None)
    link.click()
    expect(page).to_have_url(re.compile(r"/m/ui/box/project/orchard$"))
    piece = kit.home_prompt(page)
    expect(piece.locator("[data-box=project]")).to_be_visible()
    expect(piece.locator(".where")).to_have_attribute("data-word", "Project")
    expect(piece.locator(".where .face")).to_have_text(re.compile(r"(^|\s)orchard▾$"))
    expect_seat(piece, "orchard-lead", "opus")
    body = previewed(page, piece)
    assert body["seat"] == "orchard-lead" and body["values"]["project"] == "orchard", body
    assert "cwd" not in body["values"] and "project_preset" not in body, body
    # `No seat preset` takes it off here as on Home.
    pick_seat(piece, "")
    expect_no_seat(piece)
    assert launches == []


@pytest.mark.render
def test_a_projects_address_applies_its_leads_seat_and_renders(page, shell, ui_render):
    page.goto("/m/ui/box/project/meadow")
    piece = kit.home_prompt(page)
    expect(piece.locator("[data-box=project]")).to_be_visible()
    expect(piece.locator(".where .face")).to_have_text(re.compile(r"(^|\s)meadow▾$"))
    expect_seat(piece, "meadow-lead", "sonnet")
    expect(piece.locator('[data-line="seat"]')).to_have_text(re.compile(r"^Seat meadow-lead · not running"))
    ui_render(page, module="ui", route="box/project/meadow", fixed_text=True)


def test_a_project_address_with_no_leads_seat_applies_none(page, shell):
    page.goto("/m/ui/box/project/quarry")
    piece = kit.home_prompt(page)
    expect(piece.locator("[data-box=project]")).to_be_visible()
    expect(piece.locator(".where .face")).to_have_text(re.compile(r"(^|\s)quarry▾$"))
    expect_no_seat(piece)
    body = previewed(page, piece)
    assert "seat" not in body and body["values"]["project"] == "quarry", body
