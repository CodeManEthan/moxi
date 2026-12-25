"""Home's box opened through an address, through a real shell that starts the launcher's
real page server. `/m/ui/box/resume/<id>` opens the box on that one past session, its text
the brief a press sends, and resumes it only when the button is pressed. `/m/ui/box/name/<id>`
fills the box with that comms name, or opens the seat whose comms name it is, with its
preset, or, when no seat's comms name is the name, the seat that sets none by its preset's
name, with the name as its comms name. `/m/ui/box/project/<id>` puts the box on that
project. Only a seat's name applies a preset.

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
from moxi_launcher import presets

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
def shell(ui_shells, module_fake, on_path):
    module_fake.script(placed=3, slots=kit.free(3))
    with kit.for_the_test(ui_shells(**module_fake.options())) as shell:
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


def ran(shell, request_id: str, times) -> str:
    """When the launch `request_id` ran, as the past session's line says it under `times`."""
    return f"ran {kit.clock_text(kit.launched(shell, request_id).created_at, times)}"


def opened(page, path: str):
    """The box, once the address `path` has opened Home and the button has settled."""
    page.goto(path)
    piece = kit.home_prompt(page)
    expect(piece.locator(".box")).to_be_visible()
    return piece


def test_a_resume_address_opens_the_box_on_that_session_and_resumes_on_the_button(
        page, shell, fake, work_dir, ui_times):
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
        re.compile(rf"^Session\s*claude · slot 3 · .*picked-up · {re.escape(ran(shell, 'picked-up', ui_times))}$"))
    ui_times.check(piece)
    for control in (".where .face", ".chip", ".opt"):
        expect(piece.locator(control)).to_be_disabled()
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
    sid = kit.seed(shell, "ran-headless", target="headless", cwd=str(work_dir), by=kit.actor(shell))
    sent = posts(page)
    piece = opened(page, f"/m/ui/box/resume/{sid}")
    expect(piece.locator(".go")).to_be_disabled()
    expect(piece.locator("[data-line=resume]")).to_contain_text("headless")
    expect(piece.locator('.box [data-line="past"]')).to_contain_text(ran(shell, "ran-headless", ui_times))
    ui_times.check(piece)
    assert sent == []


def test_a_terminal_session_copies_the_resume_and_sends_the_box(context, shell, work_dir, ui_times):
    _copying.ready_copying(context)
    page = context.pages[0]
    sid = kit.seed(shell, "in-a-terminal", target="terminal", cwd=str(work_dir), by=kit.actor(shell))
    sent = posts(page)
    piece = opened(page, f"/m/ui/box/resume/{sid}")
    expect(piece.locator(".go")).to_have_text("Copy resume")
    expect(piece.locator(".more")).to_have_count(0)
    expect(piece.locator('.box [data-line="past"]')).to_contain_text(ran(shell, "in-a-terminal", ui_times))
    ui_times.check(piece)
    assert sent == []
    piece.locator("textarea").fill("Carry the notes.")
    with page.expect_request(lambda request: request.url.endswith(RESUME)) as posted:
        piece.locator(".go").click()
    assert json.loads(posted.value.post_data) == {"session": sid, "brief": "Carry the notes."}
    expect(piece.locator('.said [data-line="copied"]')).to_have_text(COPIED)
    ui_times.check(piece)


def test_a_name_address_followed_in_the_document_fills_that_name_and_applies_no_preset(page):
    kit.open_home(page)
    page.evaluate("""(route) => {
      const link = document.createElement("a");
      link.href = "/m/ui/" + route;
      link.dataset.module = "ui";
      link.dataset.route = route;
      link.textContent = "Open the box";
      document.getElementById("moxi-shell").append(link);
      link.click();
    }""", "box/name/planner")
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
    expect(panel.locator('[data-row="identity"] [data-control="identity"]')).to_have_value("planner")
    panel.get_by_role("button", name="Close").click()
    with page.expect_request(lambda request: request.url.endswith(PREVIEW)) as posted:
        piece.locator(".go").click()
    body = json.loads(posted.value.post_data)
    assert body["values"]["identity"] == "planner", body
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
