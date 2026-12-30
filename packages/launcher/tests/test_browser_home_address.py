"""Home's box opened through an address, through a real shell that starts the launcher's
real page server. `/m/ui/box/resume/<id>` opens the box on that one past session, its text
the brief a press sends, and resumes it only when the button is pressed. `/m/ui/box/name/<id>`
fills the box with that comms name, or opens the seat whose comms name it is, with its
preset, or, when no seat's comms name is the name, the seat that sets none by its preset's
name, with the name as its comms name. `/m/ui/box/project/<id>` puts the box on that
project. `/m/ui/box/seat/<preset>` and `/m/ui/box/preset/<preset>[:<name>]` put that seat or
project preset on, by its own name; one that is gone, or presets that can't be read, say so
in the box and apply nothing. Only a seat's name or a preset's address applies a preset.

The shell runs the fake slots in slots' place and fake `claude` first on its `PATH`, so no
resume starts a real session.
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

import pytest
from moxi_dev.testing import PROC_WAIT_S, wait_for
from playwright.sync_api import expect

import launcher_page_kit as kit
from moxi_launcher import presets, store

_copying = pytest.importorskip("moxi_ui.testing.browser", reason="ui is not installed")
fetch_read = _copying.fetch_read

pytestmark = [pytest.mark.browser, pytest.mark.timeout(120, method="thread"),
              pytest.mark.skipif(not sys.platform.startswith("linux"),
                                 reason="the fake harness is a script run by its #! line")]

RESUME = "/m/launcher/api/resume"
#: One seat whose comms name is `ops-lead`; no seat has the name `planner`.
SEATS = """\
[seat.ops]
harness = "claude"
model = "opus"
identity = "ops-lead"
"""
PREVIEW = "/m/launcher/api/preview"
COPIED = "Copied. Paste it in your terminal."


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


@pytest.fixture
def shell(request, ui_shells, module_fake, on_path, tmp_path_factory):
    module_fake.script(placed=3, slots=kit.free(3))
    options = module_fake.options()
    if getattr(request, "param", None) == "without-comms":
        site = kit.left_out(tmp_path_factory.mktemp("no-comms"), "comms")
        options = {**options, "site": [str(site), *options["site"]], "leave_out": ["comms"]}
    with kit.for_the_test(ui_shells(**options)) as shell:
        file = presets.path(env=shell.env)
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text(SEATS)
        yield shell


@pytest.fixture
def fake(module_fake):
    """The shell's fake slots, with slot 3 free."""
    module_fake.script(placed=3, slots=kit.free(3))
    return module_fake


@pytest.fixture(name="work_dir")
def work_dir_fixture(shell):
    """A folder of the test's own, seeded as the newest place, so a resume address that
    opens elsewhere is not merely the place Home would have opened on."""
    return kit.fresh_place(shell)


@pytest.fixture
def context(request, shell, fake, work_dir, ui_contexts):
    return kit.context_for(request, shell, ui_contexts)


@pytest.fixture
def page(context):
    return context.pages[0]


def posts(page) -> list[str]:
    """The resume posts this page makes from here on."""
    sent: list[str] = []

    def see(request) -> None:
        if request.method == "POST" and request.url.endswith(RESUME):
            sent.append(request.post_data or "")

    page.on("request", see)
    return sent


def live_after_first(page) -> list[str]:
    """Answers the page's reads of one past session: the first as launcher answers it, each
    later one with the entry live and not resumable, as after a resume. Returns the reads."""
    reads: list[str] = []

    def answer(route) -> None:
        response = fetch_read(route)
        body = response.json()
        reads.append(route.request.url)
        if len(reads) > 1:
            for entry in body.get("sessions", []):
                entry.update(live=True, resumable=False, why="it is live", hint=None)
        route.fulfill(response=response, json=body)

    page.route("**/m/launcher/api/sessions?session=*", answer)
    return reads


def ran(shell, request_id: str, times, page) -> str:
    """When the launch `request_id` ran, as the past session's line says it under `times`."""
    at = kit.launched(shell, request_id).created_at
    return f"ran {kit.place_time_text(at, times, page)}"


def opened(page, path: str):
    """The box, once the address `path` has opened Home and the button has settled."""
    page.goto(path)
    piece = kit.home_prompt(page)
    expect(piece.locator(".box")).to_be_visible()
    return piece


def test_a_resume_address_opens_the_box_on_that_session_and_resumes_on_the_button(
        page, shell, fake, work_dir, ui_times):
    kit.wait_for_day(ui_times.zone)
    other = Path(shell.env["HOME"]) / "work" / "picked-up"
    other.mkdir(parents=True, exist_ok=True)
    sid = kit.seed(shell, "picked-up", target="slot", cwd=str(other), by=kit.actor(shell))
    sent = posts(page)
    reads = live_after_first(page)
    piece = opened(page, f"/m/ui/box/resume/{sid}")
    expect(page.locator("#moxi-pages-button")).to_contain_text("Home")
    expect(page).to_have_title("Home - Moxi")
    expect(piece.locator("[data-box=resume]")).to_be_visible()
    expect(piece.locator("textarea")).to_have_value("")
    expect(piece.locator(".where")).to_have_attribute("data-word", "Folder")
    expect(piece.locator(".where .face")).to_contain_text("picked-up")
    expect(piece.locator(".where .face")).not_to_contain_text(work_dir.name)
    # The box names the session it is on, and what the press ignores is shown off.
    expect(piece.locator('.box [data-line="past"]')).to_have_text(
        re.compile(rf"^Session\s*claude · slot 3 · .*picked-up · {re.escape(ran(shell, 'picked-up', ui_times, page))}$"))
    ui_times.check(piece)
    for control in (".where .face", ".opt"):
        expect(piece.locator(control)).to_be_disabled()
    expect(piece.get_by_role("button", name="Harness and model")).to_have_count(0)
    go = piece.locator(".go")
    expect(go).to_be_enabled()
    expect(go).to_have_text("Resume in slot 3")
    expect(piece.locator(".more")).to_have_count(0)
    expect(piece.locator("[data-line=seat]")).to_have_count(0)
    assert sent == []
    piece.locator("textarea").fill("Pick this back up.")
    before = len(fake.starts())
    with page.expect_request(lambda request: request.url.endswith(RESUME)) as posted:
        go.click()
    assert json.loads(posted.value.post_data) == {"session": sid, "brief": "Pick this back up."}
    expect(piece.locator('.said [data-line="started"]')).to_have_text(re.compile(r"^Resumed in slot 3 · "),
                                                                       timeout=20_000)
    expect(piece.locator('.said [data-line="started"]')).to_have_text(
        kit.started_line(shell, ui_times, "Resumed in slot 3"))
    ui_times.check(piece)
    wait_for(lambda: len(fake.starts()) >= before + 1, PROC_WAIT_S, what="the resume's start")
    start = fake.starts()[before]
    assert start["cwd"] == str(other) and sid in start["argv"], start
    row = kit.newest_launch(shell)
    assert (row.resume_of, row.brief) == ("picked-up", "Pick this back up."), row
    # Once the resume has ended the session is read again, and the button follows that
    # read, not the one from before the press.
    expect(piece.locator("[data-line=resume]")).to_have_text("it is live")
    expect(go).to_have_text("Resume in slot 3")
    expect(go).to_be_disabled()
    assert len(reads) >= 2, reads


def test_an_unknown_session_opens_the_box_with_the_button_off(page):
    sent = posts(page)
    piece = opened(page, "/m/ui/box/resume/not-a-session")
    expect(piece.locator("[data-line=resume]")).to_have_text("Nothing to resume")
    expect(piece.locator('.box [data-line="past"]')).to_have_text(re.compile(r"^Session\s*not-a-session$"))
    expect(piece.locator(".go")).to_be_disabled()
    expect(piece.locator(".go")).to_have_text("Resume")
    expect(piece.locator(".more")).to_have_count(0)
    assert sent == []


def test_a_session_that_cannot_be_resumed_keeps_the_button_off(page, shell, work_dir, ui_times):
    kit.wait_for_day(ui_times.zone)
    sid = kit.seed(shell, "ran-headless", target="headless", cwd=str(work_dir), by=kit.actor(shell))
    sent = posts(page)
    piece = opened(page, f"/m/ui/box/resume/{sid}")
    expect(piece.locator(".go")).to_be_disabled()
    expect(piece.locator("[data-line=resume]")).to_contain_text("headless")
    when = re.escape(ran(shell, "ran-headless", ui_times, page))
    expect(piece.locator('.box [data-line="past"]')).to_have_text(re.compile(rf" · {when}$"))
    ui_times.check(piece)
    assert sent == []


def test_a_terminal_session_copies_the_resume_and_sends_the_box(context, shell, work_dir, ui_times):
    _copying.ready_copying(context)
    page = context.pages[0]
    kit.wait_for_day(ui_times.zone)
    sid = kit.seed(shell, "in-a-terminal", target="terminal", cwd=str(work_dir), by=kit.actor(shell))
    sent = posts(page)
    piece = opened(page, f"/m/ui/box/resume/{sid}")
    expect(piece.locator(".go")).to_have_text("Copy resume")
    expect(piece.locator(".more")).to_have_count(0)
    when = re.escape(ran(shell, "in-a-terminal", ui_times, page))
    expect(piece.locator('.box [data-line="past"]')).to_have_text(re.compile(rf" · {when}$"))
    ui_times.check(piece)
    assert sent == []
    piece.locator("textarea").fill("Carry the notes.")
    with page.expect_request(lambda request: request.url.endswith(RESUME)) as posted:
        piece.locator(".go").click()
    assert json.loads(posted.value.post_data) == {"session": sid, "brief": "Carry the notes."}
    expect(piece.locator('.said [data-line="copied"]')).to_have_text(COPIED)
    ui_times.check(piece)


@pytest.mark.parametrize(("segment", "name"), [("planner", "planner"), ("ops%3A2%2Fcaf%C3%A9", "ops:2/café")])
def test_a_name_address_followed_in_the_document_fills_that_name_and_applies_no_preset(page, segment, name):
    kit.open_home(page)
    page.evaluate("""(route) => {
      const link = document.createElement("a");
      link.href = "/m/ui/" + route;
      link.dataset.module = "ui";
      link.dataset.route = route;
      link.textContent = "Open the box";
      document.getElementById("moxi-shell").append(link);
    }""", f"box/name/{segment}")
    page.get_by_role("link", name="Open the box").click()
    expect(page).to_have_url(re.compile(rf"/m/ui/box/name/{re.escape(segment)}$"))
    piece = kit.home_prompt(page)
    expect(piece.locator("[data-box=name]")).to_be_visible()
    expect(page.locator("#moxi-pages-button")).to_contain_text("Home")
    piece.locator(".go:not([disabled])").wait_for()
    expect(piece.locator(".go")).to_have_text(re.compile(r"^Launch"))
    # No seat has this name, so it stays a bare name.
    expect(piece.locator("[data-line=seat]")).to_have_count(0)
    piece.get_by_role("button", name=re.compile(r"^Options")).click()
    panel = piece.get_by_role("complementary", name="Options")
    panel.get_by_role("textbox", name="Find an option").fill("identity")
    expect(panel.locator('[data-row="identity"] [data-control="identity"]')).to_have_value(name)
    panel.get_by_role("button", name="Close").click()
    with page.expect_request(lambda request: request.url.endswith(PREVIEW)) as posted:
        piece.locator(".go").click()
    body = json.loads(posted.value.post_data)
    assert body["values"]["identity"] == name, body
    assert "seat" not in body and "project_preset" not in body, body
    expect(page.locator('#moxi-pages a[aria-current="page"]')).to_have_text("Home")


def test_a_name_that_is_a_seats_identity_opens_that_seat_with_its_preset(page):
    piece = opened(page, "/m/ui/box/name/ops-lead")
    expect(piece.locator("[data-box=name]")).to_be_visible()
    line = piece.locator("[data-line=seat]")
    expect(line.locator("b")).to_have_text("ops")
    expect(piece.locator('[data-item="seat-preset"] .pre')).to_have_text("ops▾")
    expect(piece.locator(".chip")).to_contain_text("opus")
    expect(piece.locator('[data-line="changed"]')).to_have_count(0)
    piece.locator(".go:not([disabled])").wait_for()
    with page.expect_request(lambda request: request.url.endswith(PREVIEW)) as posted:
        piece.locator(".go").click()
    body = json.loads(posted.value.post_data)
    assert body["seat"] == "ops" and "project_preset" not in body, body


def test_a_seat_that_sets_no_identity_opens_by_its_name_with_the_name_as_its_comms_name(
        page, shell):
    drafts_dir = Path(shell.env["HOME"]) / "work" / "drafts"
    drafts_dir.mkdir(parents=True, exist_ok=True)
    file = presets.path(env=shell.env)
    file.write_text(SEATS + f'[seat.drafter]\nharness = "claude"\nmodel = "opus"\n'
                            f'cwd = "{drafts_dir.as_posix()}"\n')
    piece = opened(page, "/m/ui/box/name/drafter")
    expect(piece.locator("[data-line=seat] b")).to_have_text("drafter")
    expect(piece.locator(".where")).to_have_attribute("data-word", "Folder")
    expect(piece.locator(".where .face")).to_contain_text("drafts")
    expect(piece.locator(".chip")).to_contain_text("opus")
    piece.locator(".go:not([disabled])").wait_for()
    with page.expect_request(lambda request: request.url.endswith(PREVIEW)) as posted:
        piece.locator(".go").click()
    body = json.loads(posted.value.post_data)
    assert body["seat"] == "drafter" and body["values"]["identity"] == "drafter", body


def test_a_seats_own_name_opens_no_seat_when_it_sets_another_identity(page):
    piece = opened(page, "/m/ui/box/name/ops")
    expect(piece.locator("[data-box=name]")).to_be_visible()
    piece.locator(".go:not([disabled])").wait_for()
    expect(piece.locator("[data-line=seat]")).to_have_count(0)
    with page.expect_request(lambda request: request.url.endswith(PREVIEW)) as posted:
        piece.locator(".go").click()
    body = json.loads(posted.value.post_data)
    assert body["values"]["identity"] == "ops" and "seat" not in body, body


def test_a_project_address_opens_the_box_on_that_project_with_no_preset(page, shell):
    root = Path(shell.env["HOME"]) / "work" / "billing-export"
    root.mkdir(parents=True, exist_ok=True)
    done = shell.moxi("projects", "add", "billing-export", "--root", str(root))
    assert done.returncode == 0, done.stdout + done.stderr
    piece = opened(page, "/m/ui/box/project/billing-export")
    expect(piece.locator("[data-box=project]")).to_be_visible()
    piece.locator(".go:not([disabled])").wait_for()
    expect(piece.locator(".where")).to_have_attribute("data-word", "Project")
    expect(piece.locator(".where .face")).to_contain_text("billing-export")
    expect(piece.locator("[data-line=seat]")).to_have_count(0)
    expect(piece.locator('[data-line="past"]')).to_have_count(0)
    for control in (".where .face", ".chip", ".opt"):
        expect(piece.locator(control)).to_be_enabled()
    expect(page.locator("#moxi-pages-button")).to_contain_text("Home")
    with page.expect_request(lambda request: request.url.endswith(PREVIEW)) as posted:
        piece.locator(".go").click()
    body = json.loads(posted.value.post_data)
    assert body["values"]["project"] == "billing-export" and "cwd" not in body["values"], body
    assert "seat" not in body and "project_preset" not in body, body


#: Two seats with one comms name, each with its own place and model; a seat that sets no
#: comms name; and a project preset of `billing-export`.
TWO_SEATS = """\
[seat.north]
harness = "claude"
model = "opus"
identity = "shared-lead"
cwd = "{north}"

[seat.south]
harness = "claude"
model = "sonnet"
identity = "shared-lead"
cwd = "{south}"

[seat.drafter]
harness = "claude"
model = "haiku"

[project.crew]
project = "billing-export"
harness = "claude"
model = "sonnet"
"""
AGENT_NAMES = "/m/launcher/api/agent-names"
NEXT_NAMES = {
    "state": "up", "detail": None, "comms": True, "checked": True, "seats": [],
    "projects": [{"preset": "crew", "next": "billing-export-helper", "then": "billing-export-worker-1", "names": [
        {"name": "billing-export-lead", "state": "running", "source": "lead"},
        {"name": "billing-export-helper", "state": "next", "source": "pattern"}]}],
}


@pytest.fixture
def seats(shell):
    """The presets of `TWO_SEATS`, their roots made, and the project `billing-export`."""
    work = Path(shell.env["HOME"]) / "work"
    roots = {name: work / name for name in ("north", "south", "billing-export")}
    for root in roots.values():
        root.mkdir(parents=True, exist_ok=True)
    done = shell.moxi("projects", "add", "billing-export", "--root", str(roots["billing-export"]))
    assert done.returncode == 0, done.stdout + done.stderr
    presets.path(env=shell.env).write_text(TWO_SEATS.format(north=roots["north"].as_posix(),
                                                            south=roots["south"].as_posix()))
    return roots


def previewed(page, piece) -> dict:
    """The body the button's press sends to the preview."""
    piece.locator(".go:not([disabled])").wait_for()
    with page.expect_request(lambda request: request.url.endswith(PREVIEW)) as posted:
        piece.locator(".go").click()
    return json.loads(posted.value.post_data)


@pytest.mark.parametrize(("seat", "model", "other"), [("north", "opus", "south"), ("south", "sonnet", "north")])
def test_two_seats_with_one_comms_name_each_open_by_their_own_address(page, seats, seat, model, other):
    piece = opened(page, f"/m/ui/box/seat/{seat}")
    expect(piece.locator("[data-box=seat]")).to_be_visible()
    expect(piece.locator("[data-line=seat] b")).to_have_text(seat)
    expect(piece.locator('[data-item="seat-preset"] .pre')).to_have_text(f"{seat}▾")
    expect(piece.locator(".chip")).to_contain_text(model)
    expect(piece.locator(".where .face")).to_contain_text(seat)
    expect(piece.locator(".where .face")).not_to_contain_text(other)
    expect(piece.locator('[data-line="address"]')).to_have_count(0)
    body = previewed(page, piece)
    assert body["seat"] == seat and "project_preset" not in body, body
    assert body["values"]["cwd"] == seats[seat].as_posix(), body
    assert body["values"].get("identity") in (None, "", "shared-lead"), body


def test_a_seat_with_no_comms_name_of_its_own_previews_under_its_presets_name(page, seats):
    piece = opened(page, "/m/ui/box/seat/drafter")
    expect(piece.locator("[data-line=seat] b")).to_have_text("drafter")
    expect(piece.locator(".chip")).to_contain_text("haiku")
    body = previewed(page, piece)
    assert body["seat"] == "drafter" and body["values"]["identity"] == "drafter", body


def test_an_agent_projects_name_opens_with_that_name_at_its_root(page, shell):
    root = Path(shell.env["HOME"]) / "work" / "scout"
    root.mkdir(parents=True, exist_ok=True)
    done = shell.moxi("projects", "add", "scout", "--root", str(root), "--kind", "agent")
    assert done.returncode == 0, done.stdout + done.stderr
    piece = opened(page, "/m/ui/box/name/scout")
    expect(piece.locator(".where .face")).to_contain_text("scout")
    expect(piece.locator("[data-line=seat]")).to_have_count(0)
    body = previewed(page, piece)
    assert body["values"]["identity"] == "scout" and body["values"]["project"] == "scout", body
    assert "seat" not in body and "project_preset" not in body, body


def give_next_names(page) -> None:
    page.route(f"**{AGENT_NAMES}", lambda route: route.fulfill(
        status=200, content_type="application/json", body=json.dumps(NEXT_NAMES)))


def test_a_project_presets_address_without_a_name_takes_the_next_free_one(page, seats):
    give_next_names(page)
    piece = opened(page, "/m/ui/box/preset/crew")
    expect(piece.locator("[data-box=preset]")).to_be_visible()
    expect(piece.locator('[data-item="project-preset"] .pre')).to_have_text("crew▾")
    expect(piece.locator(".where .face")).to_contain_text("billing-export")
    expect(piece.locator(".split .go")).to_have_text("Launch billing-export-helper")
    body = previewed(page, piece)
    assert body["project_preset"] == "crew" and "seat" not in body, body
    assert not body["values"].get("identity"), body


@pytest.mark.parametrize(("route", "name"), [
    ("preset/crew:ops~3A2", "ops:2"),
    ("preset/crew:ops~2F2", "ops/2"),
    ("preset/crew:ops~202", "ops 2"),
    ("preset/crew:ops~252", "ops%2"),
    ("preset/crew:ops~7E3A", "ops~3A"),
    ("preset/crew:caf~C3~A9", "café"),
])
def test_a_project_presets_address_with_a_name_takes_that_name_on_load_and_reload(page, seats, route, name):
    give_next_names(page)
    address = f"/m/ui/box/{route}"
    assert page.goto(address).status == 200
    for load in (None, page.reload):
        if load is not None:
            assert load().status == 200
        named = kit.home_prompt(page)
        expect(named.locator('[data-item="project-preset"] .pre')).to_have_text("crew▾")
        expect(named.locator(".split .go")).not_to_contain_text("billing-export-helper")
        body = previewed(page, named)
        assert body["project_preset"] == "crew" and body["values"]["identity"] == name, body


@pytest.mark.parametrize(("route", "kind"), [
    ("seat/ops~3A~2F~20~7E~25~C3~A9", "seat"),
    ("preset/ops~3A~2F~20~7E~25~C3~A9:planner", "project"),
])
def test_an_encoded_preset_id_is_read_on_load_and_reload(page, seats, route, kind):
    # Preset keys accept letters, digits, dots, underscores and hyphens.
    piece = opened(page, f"/m/ui/box/{route}")
    line = piece.locator('[data-line="address"]')
    words = f"No {kind} preset is named ops:/ ~%é."
    expect(line).to_have_text(words)
    assert page.reload().status == 200
    expect(line).to_have_text(words)


@pytest.mark.parametrize("route", ["preset/crew:", "preset/:ops", "new/helper//", "preset/crew:~FF"])
def test_malformed_box_addresses_show_the_unknown_page(page, route):
    assert page.goto(f"/m/ui/box/{route}").status == 200
    expect(page.get_by_role("heading", name="Nothing is here")).to_be_visible()



@pytest.mark.parametrize(("address", "words"), [
    ("seat/planner", "No seat preset is named planner."),
    ("preset/gone:ops", "No project preset is named gone."),
])
def test_an_address_whose_preset_is_gone_says_so_and_applies_none(page, seats, address, words):
    piece = opened(page, f"/m/ui/box/{address}")
    expect(piece.locator('[data-line="address"]')).to_have_text(words)
    expect(piece.locator("[data-line=seat]")).to_have_count(0)
    body = previewed(page, piece)
    assert "seat" not in body and "project_preset" not in body, body
    assert body["values"].get("identity") != "ops", body


@pytest.mark.parametrize("address", ["seat/north", "preset/crew"])
def test_a_presets_file_that_cannot_be_read_says_that_in_the_box(page, shell, address):
    presets.path(env=shell.env).write_text("[seat.north\nharness = \n")
    piece = opened(page, f"/m/ui/box/{address}")
    line = piece.locator('[data-line="address"]')
    expect(line).to_contain_text("The presets could not be read: ")
    expect(line).not_to_contain_text("No ")
    body = previewed(page, piece)
    assert "seat" not in body and "project_preset" not in body, body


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
    expect(piece.locator('.where [data-item="seat-preset"] button.pre')).to_be_visible()
    wait_for(lambda: page.wait_for_timeout(20) or len(held) >= 1, PROC_WAIT_S, what="the catalog read")
    expect(piece.locator("aside.panel")).to_have_count(0)
    for route in held:
        route.continue_()
    page.unroute(f"**{CATALOG}")
    return piece


@pytest.mark.parametrize(("address", "title", "cwd"), [
    ("edit-seat/north", "Seat preset north", "north"),
    ("edit-preset/crew", "Project preset crew", None),
])
def test_an_edit_address_opens_that_presets_sheet_with_its_values(page, seats, address, title, cwd):
    piece = opened_after_presets(page, f"/m/ui/box/{address}")
    sheet = piece.locator('[data-sheet=""]')
    expect(sheet.locator(".ph b")).to_have_text(title)
    expect(sheet.get_by_role("button", name="Save preset")).to_be_enabled()
    expect(sheet.locator('[data-row="name"] input')).to_have_value(title.split()[-1])
    if cwd is not None:
        expect(sheet.locator('[data-row="cwd"] input')).to_have_value(seats[cwd].as_posix())
    else:
        expect(sheet.locator('[data-row="project"] [data-control="project"]')).to_have_value("billing-export")
    # The box beside the sheet applies no preset.
    expect(piece.locator('.where [data-item="seat-preset"] button.pre')).to_contain_text("none")
    expect(piece.locator("[data-line=seat]")).to_have_count(0)
    sheet.get_by_role("button", name="Close").click()
    expect(sheet).to_have_count(0)
    expect(piece.locator("textarea")).to_be_focused()
    assert page.url.endswith(f"/m/ui/box/{address}")


def test_a_new_project_preset_address_opens_an_empty_sheet(page, seats):
    piece = opened_after_presets(page, "/m/ui/box/new/project-preset")
    sheet = piece.locator('[data-sheet=""]')
    expect(sheet.locator(".ph b")).to_have_text("New project preset")
    expect(sheet.locator('[data-row="name"] input')).to_have_value("")
    page.keyboard.press("Escape")
    expect(sheet).to_have_count(0)


@pytest.mark.parametrize(("address", "words"), [
    ("edit-seat/crew", "No seat preset is named crew."),
    ("edit-preset/gone", "No project preset is named gone."),
])
def test_an_edit_address_whose_preset_is_gone_says_so_and_opens_no_sheet(page, seats, address, words):
    piece = opened_after_presets(page, f"/m/ui/box/{address}")
    expect(piece.locator('[data-line="address"]')).to_have_text(words)
    expect(piece.locator("aside.panel")).to_have_count(0)


def test_an_edit_address_with_a_presets_file_that_cannot_be_read_says_that(page, shell):
    presets.path(env=shell.env).write_text("[seat.north\nharness = \n")
    page.goto("/m/ui/box/edit-seat/north")
    piece = kit.home_prompt(page)
    expect(piece.locator('[data-line="address"]')).to_contain_text("The presets could not be read: ")
    expect(piece.locator("aside.panel")).to_have_count(0)


# --- an earlier launch's address ---------------------------------------------------------

RECENT = "**/m/launcher/api/recent?*"
#: How long `/api/recent`'s answer is used for a press, in seconds, and a little more.
STALE_S = 5.5
BRIEF = "Read the design and start the build of the addresses"


def headless_launch(page, shell, piece, brief: str, *, harm: bool = False) -> str:
    """A headless launch of `brief` from the box, followed until it starts, with the
    permission mode a value that can do harm when `harm`; returns its request id."""
    if harm:
        piece.get_by_role("button", name=re.compile(r"^Options")).click()
        panel = piece.get_by_role("complementary", name="Options")
        panel.locator('button[data-group="access"]').click()
        panel.locator('button[data-sub="access/Mode"]').click()
        panel.locator('[data-row="permission_mode"] [data-control="permission_mode"]').select_option(
            "bypassPermissions")
        panel.locator('[data-ask="permission_mode"]').get_by_role("button", name="Turn on").click()
        panel.get_by_role("button", name="Close").click()
    piece.locator(".more").click()
    piece.locator('[data-menu="run"] button[data-run="Headless"]').click()
    piece.locator("textarea").fill(brief)
    go = piece.locator(".go")
    expect(go).to_have_text("Launch headless")
    expect(go).to_be_enabled()
    go.click()
    expect(piece.locator(".said")).to_contain_text("Started", timeout=20_000)
    row = kit.newest_launch(shell)
    assert row.brief == brief, row
    return row.request_id


def seat_picked(page, shell, name: str):
    """Home opened with the seat `name`, one that sets no comms name, added to the presets
    and picked in its palette, so its launch runs under no comms name; returns the box."""
    presets.path(env=shell.env).write_text(SEATS + f'\n[seat.{name}]\nharness = "claude"\nmodel = "opus"\n')
    piece = kit.open_home(page)
    piece.locator('[data-item="seat-preset"] .pre').click()
    piece.locator(f'[data-menu="seats"] .pr[data-preset="seat:{name}"]').click()
    expect(piece.locator('[data-item="seat-preset"] .pre')).to_have_text(f"{name}▾")
    return piece


def all_posts(page) -> list[str]:
    """Every post this page makes from here on, by its address."""
    sent: list[str] = []
    page.on("request", lambda request: sent.append(request.url) if request.method == "POST" else None)
    return sent


def test_an_earlier_launchs_address_shows_what_runs_and_sends_nothing_before_the_press(
        page, shell, fake, work_dir, ui_times):
    kit.wait_for_day(ui_times.zone)
    piece = seat_picked(page, shell, "plain")
    request_id = headless_launch(page, shell, piece, BRIEF, harm=True)
    sent = all_posts(page)
    piece = opened(page, f"/m/ui/box/again/{request_id}")
    expect(piece.locator("[data-box=again]")).to_be_visible()
    expect(piece.locator('.box [data-line="past"]')).to_have_text(
        re.compile(rf"^Run again\s*claude · headless · .*{re.escape(ran(shell, request_id, ui_times, page))}$"))
    ui_times.check(piece)
    runs = piece.locator("[data-again]")
    expect(runs.locator("[data-prompt]")).to_have_text(BRIEF)
    expect(runs.locator("[data-runs]")).to_contain_text("opus")
    expect(runs.locator("[data-preset]")).to_have_text("preset plain")
    expect(runs.locator("[data-ran]")).to_have_text("Ran headless")
    harm = runs.locator('[data-posture="off"] b').first
    expect(harm).to_have_text("Permission mode bypassPermissions")
    kit.assert_colour(harm, "danger")
    # The place is the launch's, and what the press doesn't send is off or not drawn.
    expect(piece.locator(".where .face")).to_contain_text(work_dir.name)
    for control in (".where .face", ".opt", ".plus", "textarea"):
        expect(piece.locator(control)).to_be_disabled()
    for absent in ("[data-title]", ".chip", ".pchip", ".tchip", ".more", '[data-line="changed"]', "[data-line=seat]"):
        expect(piece.locator(absent)).to_have_count(0)
    go = piece.locator(".go")
    expect(go).to_have_text("Run again in slot 3")
    expect(go).to_be_enabled()
    assert sent == []
    before = len(fake.starts())
    with page.expect_request(lambda request: request.url.endswith(PREVIEW)) as posted:
        go.click()
    body = json.loads(posted.value.post_data)
    assert body["seat"] == "plain" and body["off_posture"] is True, body
    values = body["values"]
    assert (values["brief"], values["permission_mode"], values["target"], values["slot"]) == (
        BRIEF, "bypassPermissions", "slot", "3"), body
    expect(piece.locator('.said [data-line="started"]')).to_have_text(re.compile(r"^Started in slot 3 · "),
                                                                       timeout=20_000)
    wait_for(lambda: len(fake.starts()) >= before + 1, PROC_WAIT_S, what="the start run again")
    assert fake.starts()[before]["cwd"] == str(work_dir), fake.starts()[before]


def test_run_again_on_a_launches_row_opens_the_box_and_one_press_runs_that_launch(
        page, shell, fake, work_dir):
    piece = kit.open_home(page)
    request_id = headless_launch(page, shell, piece, BRIEF)
    kit.end(shell, request_id)
    page.goto("/m/ui/")
    row = page.locator(f"moxi-launcher-launches li[data-request='{request_id}']")
    link = row.locator("button.line + .act [data-act='again']")
    expect(link).to_be_visible(timeout=20_000)
    expect(link).to_have_attribute("href", f"/m/ui/box/again/{request_id}")
    sent = all_posts(page)
    link.click()
    # Getting there posts nothing; the box shows what will run.
    expect(page).to_have_url(re.compile(rf"/m/ui/box/again/{re.escape(request_id)}$"))
    piece = kit.home_prompt(page)
    expect(piece.locator("[data-box=again]")).to_be_visible()
    expect(piece.locator("[data-again] [data-prompt]")).to_have_text(BRIEF)
    go = piece.locator(".go")
    expect(go).to_be_enabled()
    assert sent == []
    before = len(fake.starts())
    with page.expect_request(lambda request: request.url.endswith(PREVIEW)) as posted:
        go.click()
    values = json.loads(posted.value.post_data)["values"]
    assert values["brief"] == BRIEF, values
    expect(piece.locator('.said [data-line="started"]')).to_have_text(re.compile(r"^Started"),
                                                                       timeout=20_000)
    wait_for(lambda: len(fake.starts()) >= before + 1, PROC_WAIT_S, what="the start run again")
    assert fake.starts()[before]["cwd"] == str(work_dir), fake.starts()[before]
    assert kit.newest_launch(shell).brief == BRIEF


def test_an_answer_that_changed_since_it_was_drawn_is_drawn_and_not_launched(page, shell, work_dir):
    piece = kit.open_home(page)
    request_id = headless_launch(page, shell, piece, "say the word drawn")
    changed = {"on": False}

    def answer(route) -> None:
        response = fetch_read(route)
        body = response.json()
        if changed["on"] and body.get("shows"):
            body["shows"]["prompt"] = "say the word changed"
            for row in body["request"]["values"]:
                if row["name"] == "brief":
                    row["value"] = "say the word changed"
        route.fulfill(response=response, json=body)

    page.route(RECENT, answer)
    sent = all_posts(page)
    piece = opened(page, f"/m/ui/box/again/{request_id}")
    prompt = piece.locator("[data-again] [data-prompt]")
    expect(prompt).to_have_text("say the word drawn")
    go = piece.locator(".go")
    expect(go).to_be_enabled()
    page.wait_for_timeout(STALE_S * 1000)
    changed["on"] = True
    with page.expect_response(lambda read: "/api/recent?" in read.url):
        go.click()
    expect(prompt).to_have_text("say the word changed")
    expect(go).to_be_enabled()
    assert sent == []
    # The next press runs what is drawn now.
    with page.expect_request(lambda request: request.url.endswith(PREVIEW)) as posted:
        go.click()
    assert json.loads(posted.value.post_data)["values"]["brief"] == "say the word changed"
    page.unroute(RECENT)


@pytest.mark.parametrize("shell", ["without-comms"], indirect=True)
@pytest.mark.parametrize("changed_at", ["preview", "launch"])
@pytest.mark.parametrize("layer", ["preset", "defaults"])
@pytest.mark.parametrize("address", ["again", "preset"])
def test_a_press_waits_for_confirmation_when_its_launch_changes(
        page, shell, work_dir, address, layer, changed_at):
    file = presets.path(env=shell.env)
    preset = f'[project.crew]\nharness = "claude"\ncwd = "{work_dir.as_posix()}"\n'
    if address == "again":
        preset = '[seat.plain]\nharness = "claude"\n'
    model = 'model = "opus"\n'
    file.write_text(f"[defaults]\n{model}\n{preset}" if layer == "defaults" else f"{preset}{model}")
    if address == "again":
        # The setup launch uses the saved model so Run again inherits it.
        piece = kit.open_home(page)
        piece.locator('[data-item="seat-preset"] .pre').click()
        piece.locator('[data-menu="seats"] .pr[data-preset="seat:plain"]').click()
        request_id = headless_launch(page, shell, piece, BRIEF)
        piece = opened(page, f"/m/ui/box/again/{request_id}")
        display = piece.locator("[data-again] [data-runs]")
    else:
        piece = opened(page, "/m/ui/box/preset/crew")
        piece.locator("textarea").fill(BRIEF)
        display = piece.get_by_role("button", name="Harness and model")

    go = piece.locator(".go")
    expect(go).to_be_enabled()
    expect(display).to_contain_text("opus")
    sent = all_posts(page)
    with kit.launch_log(shell) as conn:
        before = store.log(conn, limit=1, before=kit.AHEAD)
    endpoint = f"**/m/launcher/api/{changed_at}"

    def change(route) -> None:
        file.write_text(file.read_text().replace('model = "opus"', 'model = "sonnet"'))
        route.continue_()

    page.route(endpoint, change, times=1)
    go.click()
    expect(display).to_contain_text("sonnet")
    expect(piece.get_by_role("status").filter(has_text="What will run has changed")).to_be_visible()
    expect(go).to_be_enabled()
    with kit.launch_log(shell) as conn:
        assert store.log(conn, limit=1, before=kit.AHEAD) == before
    assert [url.rsplit("/", 1)[-1] for url in sent] == (
        ["preview"] if changed_at == "preview" else ["preview", "launch"])

    expect(go).to_contain_text("slot 3")
    with page.expect_request(lambda request: request.url.endswith(PREVIEW)) as posted:
        go.click()
    assert posted.value.post_data_json["values"]["slot"] == "3"
    expect(piece.locator('.said [data-line="started"]')).to_contain_text("Started in slot 3", timeout=20_000)
    launched = kit.newest_launch(shell)
    assert launched.values["model"] == "sonnet", launched



@pytest.mark.parametrize("kind", ["unknown", "resume"])
def test_a_launch_that_cant_run_again_says_why_and_its_button_is_off(page, shell, work_dir, kind):
    request_id = "no-such-launch"
    if kind == "resume":
        request_id = "a-resume"
        kit.seed(shell, request_id, target="slot", cwd=str(work_dir), by=kit.actor(shell), resume_of="earlier")
    sent = all_posts(page)
    piece = opened(page, f"/m/ui/box/again/{request_id}")
    expect(piece.locator("[data-again] [data-act]")).to_have_text(
        re.compile(rf"^Can't run again: launch {request_id} is not one of your launches"))
    kit.assert_colour(piece.locator("[data-again] [data-act]"), "text")
    expect(piece.locator("[data-again] [data-prompt]")).to_have_count(0)
    past = piece.locator('.box [data-line="past"]')
    if kind == "unknown":
        expect(past).to_have_text(re.compile(r"^Run again\s*no-such-launch$"))
    else:
        expect(past).to_have_text(re.compile(r"^Run again\s*claude · slot 3 · "))
    go = piece.locator(".go")
    expect(go).to_have_text("Run again")
    expect(go).to_be_disabled()
    expect(piece.locator(".more")).to_have_count(0)
    assert sent == []


#: A seat whose name is 120 characters with no space.
LONG_SEAT = "s" + "x" * 119
LONG_BRIEF = " ".join(["Read the whole design and every build report before you start"] * 8)


def test_an_earlier_launchs_address_fits_a_narrow_window(page, shell):
    piece = seat_picked(page, shell, LONG_SEAT)
    request_id = headless_launch(page, shell, piece, LONG_BRIEF, harm=True)
    page.set_viewport_size({"width": 390, "height": 844})
    piece = opened(page, f"/m/ui/box/again/{request_id}")
    expect(piece.locator("[data-again] [data-preset]")).to_have_text(f"preset {LONG_SEAT}")
    expect(piece.locator("[data-again] [data-prompt]")).to_have_text(LONG_BRIEF)
    go = piece.locator(".go")
    expect(go).to_be_enabled()
    assert page.evaluate("() => document.documentElement.scrollWidth") <= 390
    _copying.check_clipped(page, widths=(390,))
    for control in piece.locator("[data-again] ~ .boxrow button:not([disabled])").all():
        control.scroll_into_view_if_needed()
        assert control.is_visible()
    go.click(trial=True)


@pytest.mark.parametrize("address", [f"edit-seat/{LONG_SEAT}", "edit-preset/crew", "new/project-preset"])
def test_each_presets_sheet_opened_by_its_address_fits_a_narrow_window(page, shell, seats, address):
    presets.path(env=shell.env).write_text(
        presets.path(env=shell.env).read_text() + f'\n[seat.{LONG_SEAT}]\nharness = "claude"\nmodel = "opus"\n')
    page.set_viewport_size({"width": 390, "height": 844})
    piece = opened_after_presets(page, f"/m/ui/box/{address}")
    sheet = piece.locator("aside.panel")
    expect(sheet).to_be_visible()
    if address.startswith("edit-seat"):
        expect(sheet.locator('[data-row="name"] input')).to_have_value(LONG_SEAT)
    kit.fits_narrow(page, sheet, covered=True)


# --- the render test ------------------------------------------------------------------------

@pytest.mark.render
def test_run_again_renders_a_launch_whose_request_left_out_a_row(page, shell, work_dir, ui_render):
    presets.path(env=shell.env).write_text(
        '[defaults]\npermission_mode = "plan"\nrecycle_at_limit = "relaunch"\n'
        '[seat.plain]\nharness = "claude"\nmodel = "opus"\neffort = ""\n'
        f'notes_dir = "{work_dir.as_posix()}"\n')
    request_id = "left-out-by-request"
    kit.seed(shell, request_id, target="terminal", cwd=str(work_dir), by=kit.actor(shell),
             preset_kind="seat", preset_name="plain",
             values={"permission_mode": "default", "recycle_at_limit": "off", "effort": "",
                     "sources": {"cwd": "typed", "model": "preset", "effort": "preset",
                                 "permission_mode": "left-out", "recycle_at_limit": "left-out"},
                     "requested_left_out": ["permission_mode"]})

    route = f"box/again/{request_id}"
    with page.expect_response(lambda response: f"/api/recent?request={request_id}&" in response.url) as recent:
        piece = opened(page, f"/m/ui/{route}")
    request = recent.value.json()["request"]
    assert request["leave_out"] == ["permission_mode"]
    runs = piece.locator("[data-again]")
    expect(runs.locator('[data-posture="off"]')).to_have_text("Off your defaults Permission mode")
    expect(runs.locator("[data-runs]")).to_have_text("claude · opus")
    expect(runs.locator("[data-preset]")).to_have_text("preset plain")
    expect(runs.locator("[data-ran]")).to_have_text("Ran in your terminal")
    expect(piece.get_by_role("button", name="Run again in slot 3")).to_be_enabled()
    ui_render(page, module="ui", route=route, fixed_text=True)


#: The id the render test's earlier launch is given, so its page has one name in every run.
EARLIER_LAUNCH = "earlier-launch"


def with_fixed_id(shell, request_id: str, fixed: str) -> str:
    """The launch `request_id` given the id `fixed` in each column of the launch log that
    names a launch, so the page that shows it is named the same in every run; returns
    `fixed`."""
    with kit.launch_log(shell) as conn:
        conn.execute("PRAGMA foreign_keys = OFF")
        tables = [row[0] for row in conn.execute(
            "SELECT name FROM sqlite_master WHERE type = 'table'")]
        with conn:
            for table in tables:
                for column in [row[1] for row in conn.execute(f'PRAGMA table_info("{table}")')]:
                    if column.endswith("request_id") or column in ("relaunch_of", "resume_of"):
                        conn.execute(f'UPDATE "{table}" SET "{column}" = ? WHERE "{column}" = ?',
                                     (fixed, request_id))
    return fixed


@pytest.mark.render
@pytest.mark.timeout(600, method="thread")
def test_the_box_on_an_earlier_launch_and_on_a_gone_preset_renders_whole(
        shell, fake, work_dir, ui_contexts, ui_render, tmp_path):
    first = ui_contexts(shell).pages[0]
    launched = headless_launch(first, shell, seat_picked(first, shell, "plain"), LONG_BRIEF, harm=True)
    first.close()
    request_id = with_fixed_id(shell, launched, EARLIER_LAUNCH)
    assert kit.launched(shell, request_id).brief == LONG_BRIEF
    shots: list[str] = []

    def shoot(page, state: str, width: int, scheme: str) -> None:
        page.wait_for_timeout(150)
        shot = tmp_path / f"box-{state}-{width}-{scheme}.png"
        page.screenshot(path=str(shot), full_page=True)
        shots.append(str(shot))

    for scheme in ("light", "dark"):
        for width in (390, 1280, 1440, 1920):
            page = ui_contexts(shell, viewport={"width": width, "height": 900}, color_scheme=scheme).pages[0]
            piece = opened(page, f"/m/ui/box/again/{request_id}")
            expect(piece.locator(".go")).to_be_enabled()
            expect(piece.locator('[data-again] [data-posture="off"] b').first).to_have_text(
                "Permission mode bypassPermissions")
            shoot(page, "again", width, scheme)
            if scheme == "light" and width == 1280:
                ui_render(page, module="ui", route=f"box/again/{request_id}", fixed_text=True)
            piece = opened(page, "/m/ui/box/again/no-such-launch")
            expect(piece.locator("[data-again] [data-act]")).to_contain_text("Can't run again: ")
            shoot(page, "refused", width, scheme)
            piece = opened(page, "/m/ui/box/seat/gone")
            expect(piece.locator('[data-line="address"]')).to_have_text("No seat preset is named gone.")
            shoot(page, "gone", width, scheme)
            page.close()
    assert len(shots) == 24
