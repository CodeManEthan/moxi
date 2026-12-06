"""The launcher's page and components in a browser, through a real shell that starts the
launcher's real page server: the contract check on the panel and both components, a red
session in the error colour, a session's state followed through a clear, the sessions
block on the panel, the 360 px width check, the launch form filled from a preset and what
an emptied field leaves out, a plain harness's rows it can't carry drawn off, what a
launch takes out of the harness's environment, a headless launch whose row arrives by
push, a refusal met before a launch's row, a past terminal session's command to resume,
with the brief typed beside it, and a press just after a topic value, which waits for the
past sessions to be read again.

The shell runs with a fake `claude` first on its `PATH`, which prints a line and exits, so
a launch from the panel runs that and nothing else. Every test seeds rows of its own in
the shell's one launch log, so a test never counts on the log being empty.
"""

from __future__ import annotations

import json
import re
import sys
from typing import Any

import pytest
from moxi_dev.testing import PROC_WAIT_S, wait_for
from playwright.sync_api import expect

import launcher_page_kit as kit
from moxi_launcher import presets, queue_store, targets

pytestmark = [pytest.mark.browser, pytest.mark.timeout(120, method="thread"),
              pytest.mark.skipif(sys.platform == "win32",
                                 reason="the fake harness is a script run by its #! line")]

BRIEF = "say the word ready"
#: A directory long enough to wrap at 360 px.
LONG_CWD = "/work/" + "/".join(["a-directory-with-a-long-name"] * 6)


@pytest.fixture(scope="module")
def harness(tmp_path_factory):
    return kit.Harness(tmp_path_factory.mktemp("fake-harness"))


@pytest.fixture(scope="module")
def ui_shell_options(harness):
    """The shell's options, given once the fake harness is first on `PATH`, so the shell,
    which copies `PATH` as it starts, hands it to its page servers."""
    with kit.first_on_path(harness.bin):
        yield {}


def red_session(shell, request_id: str) -> str:
    """A live launch whose last relaunch failed, as the `sessions` topic holds it once
    published; returns its session id."""
    sid = kit.seed(shell, request_id, live=True)
    kit.failed_run(shell, request_id)
    kit.published(shell, "sessions", kit.holding_session(sid, red=True))
    return sid


def fill_launch(panel, **values: str) -> None:
    """Set each of `values` on the launch form, then preview."""
    form = panel.locator("moxi-ui-form")
    for name, value in values.items():
        found = kit.control(form, name)
        if name == "target":
            found.select_option(value)
        else:
            found.fill(value)
    form.locator("button.submit").click()


def seed_command(shell, job_id: str) -> None:
    """One waiting command job in the page server's isolated launch log."""
    with kit.launch_log(shell) as conn:
        job = queue_store.add(conn, job_id=job_id, by="ann", work="command",
                              harness="command", chain=job_id, notify="lead",
                              cwd="/work/page", brief="", settings={
                                  "command": True,
                                  "argv": [sys.executable, "command.py", "check"],
                                  "cwd": "/work/page", "one_per": "repo"})
        queue_store.add_event(conn, job, "notice", {"kind": "terminal", "text": "done"},
                              once_key=f"terminal:{job_id}")
        [notice] = queue_store.untold(conn, job.seq)
        queue_store.set_told(conn, notice.id, {
            "state": "incomplete", "resolved": False,
            "owner": {"name": "owner-a", "state": "error"},
            "copies": [{"name": "lead", "state": "live"}]})


# --- the contract ---------------------------------------------------------------------------

def test_the_panel_keeps_the_contract(ui_shell, ui_page, ui_component_check):
    check = ui_component_check(ui_page, "launcher", "page", allow=("usage",))
    assert check.element == "moxi-launcher-page"
    assert any(url.endswith("/m/launcher/api/catalog") for url in check.requests), check.requests


def test_command_jobs_show_as_command_on_the_page_and_home_component(
        ui_shell, ui_page, ui_component_check):
    seed_command(ui_shell, "page-command")
    panel = kit.open_panel(ui_page)
    row = panel.locator('[data-part="queue"] moxi-launcher-queue li[data-job="page-command"]')
    expect(row).to_have_attribute("data-harness", "command")
    expect(row.locator(".kind")).to_contain_text("command")
    expect(row.locator(".kind")).to_contain_text("command.py")
    expect(row.locator('[data-notice="terminal"]')).to_have_text(
        "terminal: owner owner-a error; copies lead live; unresolved")
    check = ui_component_check(ui_page, "launcher", "queue", keep=True)
    home_row = check.locator.locator('li[data-job="page-command"]')
    expect(home_row).to_have_attribute("data-harness", "command")
    expect(home_row.locator(".kind")).to_contain_text("command")
    expect(home_row.locator('[data-notice="terminal"]')).to_contain_text("owner-a error")


def test_the_sessions_block_keeps_the_contract_and_shows_red_in_the_error_colour(
        ui_shell, ui_page, ui_component_check):
    sid = red_session(ui_shell, "red-block")
    check = ui_component_check(ui_page, "launcher", "sessions", keep=True)
    assert check.element == "moxi-launcher-sessions"
    row = check.locator.locator(f'li[data-session="{sid}"]')
    expect(row).to_have_attribute("data-red", "true")
    expect(row).to_have_attribute("data-word", "failed")
    word = row.locator('[data-field="word"]')
    expect(word).to_have_text("failed")
    expect(row.locator('[data-field="head"]')).to_contain_text("the new session did not start")
    kit.assert_colour(word, "error")


def test_the_state_component_keeps_the_contract_and_shows_red_in_the_error_colour(
        ui_shell, ui_page, ui_component_check):
    sid = red_session(ui_shell, "red-state")
    check = ui_component_check(ui_page, "launcher", "state", {"session": sid}, keep=True)
    assert check.element == "moxi-launcher-state"
    assert any(f"/m/launcher/api/state?session={sid}" in url for url in check.requests)
    span = check.locator.locator("span.state")
    expect(span).to_have_attribute("data-red", "true")
    expect(span).to_have_attribute("data-word", "failed")
    expect(span).to_have_attribute("title", re.compile("the new session did not start"))
    kit.assert_colour(span, "error")


# --- a session going red, by push -----------------------------------------------------------

def test_a_live_session_whose_relaunch_fails_goes_red_in_the_launches_list(ui_shell, ui_page):
    sid = kit.seed(ui_shell, "turns-red", live=True)
    kit.published(ui_shell, "sessions", kit.holding_session(sid, red=False))
    panel = kit.open_panel(ui_page)
    row = panel.locator('section.launches li[data-request="turns-red"]')
    expect(row).to_have_attribute("data-live", "true")
    chip = row.locator(f'[data-session="{sid}"] moxi-launcher-state span.state')
    expect(chip).to_have_attribute("data-red", "false")
    kit.failed_run(ui_shell, "turns-red")
    # The poller sees the store move within a second, and the topic carries the state.
    expect(chip).to_have_attribute("data-red", "true")
    expect(chip).to_have_attribute("data-word", "failed")
    expect(chip).to_have_text("failed")
    kit.assert_colour(chip, "error")


def test_a_live_session_given_a_new_id_by_a_clear_keeps_its_state(ui_shell, ui_page):
    sid = kit.seed(ui_shell, "cleared", live=True)
    kit.published(ui_shell, "sessions", kit.holding_session(sid, red=False))
    panel = kit.open_panel(ui_page)
    row = panel.locator('section.launches li[data-request="cleared"]')
    chip = row.locator(f'[data-session="{sid}"] moxi-launcher-state span.state')
    expect(chip).to_have_attribute("data-state", "up")
    # A clear gives the session a new id; the launch row keeps the first, which the chip
    # was placed with, and the state comes under the new one.
    newer = kit.learned(ui_shell, "cleared")
    kit.published(ui_shell, "sessions", kit.holding_session(newer, red=False))
    kit.failed_run(ui_shell, "cleared")
    expect(chip).to_have_attribute("data-red", "true")
    expect(chip).to_have_attribute("data-state", "up")
    expect(chip).to_have_text("failed")


# --- 360 px ---------------------------------------------------------------------------------

def test_the_panel_with_its_sessions_block_and_the_block_alone_fit_a_phone(
        ui_shell, ui_page, ui_width_check, tmp_path):
    sid = red_session(ui_shell, "narrow-live")
    kit.seed(ui_shell, "narrow-past", target="terminal", cwd=LONG_CWD)
    ui_width_check(ui_page, module="launcher")
    panel = ui_page.locator("#moxi-panel > moxi-launcher-page")
    expect(panel.locator('section.launches li[data-request="narrow-live"] '
                         'moxi-launcher-state span.state')).to_have_attribute("data-red", "true")
    # The sessions block is on the panel too, with the session's recycle and keep-warm
    # lines in view, and its heading marks the page it is on.
    block = panel.locator('[data-part="sessions"] moxi-launcher-sessions')
    session = block.locator(f'li[data-session="{sid}"]')
    expect(session).to_be_visible()
    expect(session).to_have_attribute("data-red", "true")
    expect(session.locator(".lines")).to_contain_text("recycle: on expiry off")
    expect(session.locator(".lines")).to_contain_text("keep warm: off")
    expect(block.locator("h2 a")).to_have_attribute("aria-current", "page")
    ui_width_check(ui_page)
    # A terminal launch's preview, with its long command to copy.
    fill_launch(panel, cwd=str(tmp_path))
    expect(panel.locator('[data-part="preview"] [data-copy="preview"]')).to_be_visible()
    ui_width_check(ui_page)
    # A past terminal session's command to resume.
    past = panel.locator('section.past li[data-request="narrow-past"]')
    past.locator('button[data-action="resume"]').click()
    expect(past.locator("[data-copy]")).to_be_visible()
    ui_width_check(ui_page)
    ui_width_check(ui_page, module="launcher", name="sessions")


# --- what a preview sends -------------------------------------------------------------------

#: Types `value` into the form's `cwd` and has the panel draw again at once, which a busy
#: page does when an answer lands just then.
_TYPE_THEN_DRAW = """async (panel, value) => {
  const form = panel.shadowRoot.querySelector("moxi-ui-form");
  const cwd = form.shadowRoot.querySelector('[data-control="cwd"]');
  cwd.value = value;
  cwd.dispatchEvent(new Event("input", {bubbles: true, composed: true}));
  panel.requestUpdate();
  await panel.updateComplete;
}"""


def test_a_field_typed_as_the_panel_draws_again_is_still_sent(ui_shell, ui_page, tmp_path):
    panel = kit.open_panel(ui_page)
    form = panel.locator("moxi-ui-form")
    kit.control(form, "cwd").wait_for()
    sent: list[str] = []
    ui_page.on("request", lambda request: sent.append(request.post_data)
               if request.url.endswith("/m/launcher/api/preview") else None)
    panel.evaluate(_TYPE_THEN_DRAW, str(tmp_path))
    form.locator("button.submit").click()
    preview = panel.locator('[data-part="preview"]')
    expect(preview).to_have_attribute("data-target", "terminal")
    expect(preview.locator(".refused")).to_have_count(0)
    # The request carries the whole form; the typed cwd is among its values.
    assert len(sent) == 1, sent
    body = json.loads(sent[0])
    assert body["values"]["cwd"] == str(tmp_path), body
    assert "cwd" not in body["leave_out"], body


# --- the preset form -----------------------------------------------------------------------

#: The shell's presets file for the preset form's tests: a Claude seat that sets a model,
#: a place, a directory to add and an inline brief, which the form withholds; a Codex seat;
#: and a seat that launches headless.
PRESETS_FILE = """\
[seat.planner]
model = "opus"
cwd = "{work}"
add_dir = ["{work}"]
brief = "{brief}"

[seat.coder]
harness = "codex"
cwd = "{work}"
profile = "fast"

[seat.runner]
cwd = "{work}"
target = "headless"
brief = "{brief}"
"""


@pytest.fixture
def seats(ui_shell, tmp_path):
    """The shell's presets file, holding `PRESETS_FILE`'s seats placed in a directory of
    this test's; removed when the test ends, so no other test's form is filled from it.
    Returns the directory."""
    work = tmp_path / "work"
    work.mkdir()
    file = presets.path(env=ui_shell.env)
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_text(PRESETS_FILE.format(work=work, brief=BRIEF))
    yield work
    file.unlink()


def choose(panel, preset: str) -> Any:
    """Choose `preset` (`seat:<name>`, or "" for none) to start from, and return the form
    once it is drawn again from the preset's values."""
    panel.locator('[data-control="preset"]').select_option(preset)
    form = panel.locator("moxi-ui-form")
    kit.control(form, "harness").wait_for()
    return form


def preview(panel) -> Any:
    """Preview the form as it stands, and return the preview once it has answered."""
    panel.locator("moxi-ui-form button.submit").click()
    found = panel.locator('[data-part="preview"]')
    expect(found).to_be_visible()
    return found


def note(form, name: str) -> Any:
    """The note under the field `name`."""
    return form.locator(f'.field[data-name="{name}"] .note')


def test_choosing_a_seat_fills_its_values_and_its_harness(ui_shell, ui_page, seats):
    panel = kit.open_panel(ui_page)
    form = choose(panel, "seat:planner")
    expect(kit.control(form, "model")).to_have_value("opus")
    expect(note(form, "model")).to_contain_text("set by the seat planner")
    expect(kit.control(form, "cwd")).to_have_value(str(seats))
    expect(kit.control(form, "harness")).to_have_value("claude")
    # A form left as it was filled previews as the seat alone: nothing is left out.
    shown = preview(panel)
    expect(shown.locator(".refused")).to_have_count(0)
    expect(shown.locator('[data-field="argv"]')).to_contain_text("--model opus")
    expect(shown.locator('[data-line="left-out"]')).to_have_count(0)
    expect(shown.locator('[data-copy="preview"]')).to_have_text("moxi launcher run --seat planner")
    # The Codex seat fills the form for its harness, with its harness's rows.
    form = choose(panel, "seat:coder")
    expect(kit.control(form, "harness")).to_have_value("codex")
    expect(kit.control(form, "profile")).to_have_value("fast")
    expect(note(form, "profile")).to_contain_text("set by the seat coder")
    expect(form.locator('[data-control="model"]')).to_have_value("")


def test_emptying_a_field_the_seat_sets_leaves_it_out_of_the_launch(ui_shell, ui_page, seats):
    panel = kit.open_panel(ui_page)
    form = choose(panel, "seat:planner")
    kit.control(form, "model").fill("")
    shown = preview(panel)
    expect(shown.locator(".refused")).to_have_count(0)
    expect(shown.locator('[data-field="argv"]')).not_to_contain_text("--model")
    expect(shown.locator('[data-line="left-out"]')).to_have_text("Left out: model")
    # A terminal launch's command to copy says so too.
    expect(shown.locator('[data-copy="preview"]')).to_have_text(
        "moxi launcher run --seat planner --leave-out model")


def test_choosing_another_preset_discards_an_edit(ui_shell, ui_page, seats):
    panel = kit.open_panel(ui_page)
    form = choose(panel, "seat:planner")
    kit.control(form, "model").fill("sonnet")
    form = choose(panel, "seat:coder")
    form = choose(panel, "seat:planner")
    expect(kit.control(form, "model")).to_have_value("opus")
    form = choose(panel, "")
    expect(kit.control(form, "model")).to_have_value("")
    expect(kit.control(form, "cwd")).to_have_value("")


def test_changing_the_harness_keeps_an_edit_to_a_launcher_row(ui_shell, ui_page, seats,
                                                               tmp_path):
    other = tmp_path / "other"
    other.mkdir()
    panel = kit.open_panel(ui_page)
    form = choose(panel, "seat:planner")
    kit.control(form, "cwd").fill(str(other))
    kit.control(form, "harness").select_option("codex")
    # The form is filled for Codex with the same seat; the edited place stays.
    expect(form.locator('[data-control="profile"]')).to_be_attached()
    expect(kit.control(form, "cwd")).to_have_value(str(other))
    shown = preview(panel)
    expect(shown.locator(".refused")).to_have_count(0)
    expect(shown.locator('[data-copy="preview"]')).to_contain_text(f"--cwd={other}")
    expect(shown.locator('[data-copy="preview"]')).to_contain_text("--harness=codex")


def test_a_plain_harness_draws_the_rows_it_cant_carry_off_with_why(ui_shell, ui_page):
    panel = kit.open_panel(ui_page)
    form = panel.locator("moxi-ui-form")
    kit.control(form, "harness").select_option("grok")
    expect(form.locator('[data-control="subagents"]')).to_be_attached()
    for name in ("identity", "scope", "posture", "instructions", "instructions_file"):
        field = form.locator(f'.field[data-name="{name}"]')
        expect(field).to_have_class(re.compile(r"\boff\b"))
        expect(field.locator(".off-line")).to_have_text(re.compile("^grok launches take no "))
    # Claude takes them: its instructions are open to type in.
    kit.control(form, "harness").select_option("claude")
    instructions = form.locator('.field[data-name="instructions"]')
    expect(instructions).not_to_have_class(re.compile(r"\boff\b"))
    expect(instructions.locator(".off-line")).to_have_count(0)


def test_a_muse_slot_launch_shows_trust_cwd_fixed_on_the_form(ui_shell, ui_page, tmp_path):
    panel = kit.open_panel(ui_page)
    form = panel.locator("moxi-ui-form")
    kit.control(form, "harness").select_option("muse")
    trust = kit.control(form, "trust_cwd")
    trust_field = form.locator('.field[data-name="trust_cwd"]')
    expect(trust).to_be_attached()
    # In terminal target, trust_cwd stays unchecked and open to edit.
    expect(trust).not_to_be_checked()
    expect(trust).not_to_be_disabled()
    expect(trust_field.locator(".off-line")).to_have_count(0)
    # Even after toggling in terminal, switching to slot shows the fixed value checked and off.
    trust.check()
    trust.uncheck()
    kit.control(form, "target").select_option("slot")
    expect(trust).to_be_checked()
    expect(trust).to_be_disabled()
    expect(trust_field).to_have_class(re.compile(r"\boff\b"))
    expect(trust_field.locator(".off-line")).to_have_text("fixed for slot launches")
    kit.control(form, "cwd").fill(str(tmp_path))
    shown = preview(panel)
    expect(shown.locator('[data-field="argv"]')).to_contain_text("--trust-workspace")
    expect(shown.locator('[data-code="not-taken"]')).to_have_count(0)
    expect(trust_field.locator(".msg.error")).to_have_count(0)
    # Switching back to terminal reopens trust_cwd.
    kit.control(form, "target").select_option("terminal")
    expect(trust).not_to_be_disabled()
    expect(trust).not_to_be_checked()
    expect(trust_field.locator(".off-line")).to_have_count(0)


def test_the_preview_names_what_a_launch_takes_out_of_the_harness_env(
        ui_shell, ui_page, tmp_path):
    panel = kit.open_panel(ui_page)
    form = panel.locator("moxi-ui-form")
    kit.control(form, "harness").select_option("grok")
    expect(form.locator('[data-control="subagents"]')).to_be_attached()
    fill_launch(panel, cwd=str(tmp_path), target="terminal")
    shown = panel.locator('[data-part="preview"]')
    expect(shown.locator('[data-field="argv"]')).to_contain_text("grok")
    removes = shown.locator('[data-line="removes"]')
    expect(removes).to_have_text("Taken out of its environment: GROK_SANDBOX")
    kit.assert_colour(removes, "text-dim")
    # A Claude launch takes nothing out, and the line is not drawn.
    kit.control(form, "harness").select_option("claude")
    fill_launch(panel, cwd=str(tmp_path), target="terminal")
    expect(shown.locator('[data-field="argv"]')).to_contain_text("claude")
    expect(shown.locator('[data-line="removes"]')).to_have_count(0)


def test_a_withheld_brief_shows_its_note_and_keep_box_and_unticked_is_left_out(
        ui_shell, ui_page, seats):
    panel = kit.open_panel(ui_page)
    form = choose(panel, "seat:planner")
    brief = kit.control(form, "brief")
    expect(brief).to_have_value("")
    expect(note(form, "brief")).to_contain_text("set by the seat planner; its text is not shown here")
    keep = panel.get_by_role("checkbox", name="Keep the brief the seat planner sets")
    expect(keep).to_have_attribute("data-row", "brief")
    expect(keep).to_be_checked()
    # Kept, the seat's brief is the session's first turn.
    shown = preview(panel)
    expect(shown.locator("details", has_text="Its first turn")).to_contain_text(BRIEF)
    expect(shown.locator('[data-line="left-out"]')).to_have_count(0)
    # Unticked, it is left out.
    keep.uncheck()
    shown = preview(panel)
    expect(shown).not_to_contain_text(BRIEF)
    expect(shown.locator('[data-line="left-out"]')).to_have_text("Left out: brief")


def test_a_word_enum_left_out_launches_its_shipped_word(ui_shell, ui_page, seats):
    panel = kit.open_panel(ui_page)
    form = choose(panel, "seat:runner")
    target = kit.control(form, "target")
    expect(target).to_have_value("headless")
    expect(preview(panel)).to_have_attribute("data-target", "headless")
    target.select_option("leave out (launches terminal)")
    shown = preview(panel)
    expect(shown).to_have_attribute("data-target", "terminal")
    expect(shown.locator('[data-line="left-out"]')).to_have_text("Left out: target")
    expect(shown.locator('[data-copy="preview"]')).to_have_text(
        "moxi launcher run --seat runner --leave-out target")


# --- a launch -------------------------------------------------------------------------------

def test_a_headless_launch_runs_the_harness_and_its_row_arrives_by_push(ui_shell, ui_page,
                                                                       harness, tmp_path):
    work = tmp_path / "work"
    work.mkdir()
    reads: list[str] = []
    ui_page.on("request", lambda request: reads.append(request.url)
               if request.url.endswith(kit.LAUNCHES) else None)
    panel = kit.open_panel(ui_page)
    # The panel and its sessions block each read the launch log once as they open. The
    # page's events reach the list only while Playwright runs, hence the short waits.
    wait_for(lambda: ui_page.wait_for_timeout(20) or len(reads) == 2, 10,
             what=lambda: f"two reads of the launch log; {reads}")
    fill_launch(panel, target="headless", cwd=str(work), brief=BRIEF)
    preview = panel.locator('[data-part="preview"]')
    expect(preview).to_have_attribute("data-target", "headless")
    expect(preview.locator('[data-field="argv"]')).to_contain_text(BRIEF)
    expect(preview.locator(".refused")).to_have_count(0)
    preview.locator('button[data-action="launch"]').click()
    launched = panel.locator('[data-part="launched"]')
    expect(launched).to_have_attribute("data-request", re.compile(".+"))
    request_id = launched.get_attribute("data-request")
    row = panel.locator(f'section.launches li[data-request="{request_id}"]')
    expect(row).to_have_count(1)
    expect(row).to_have_class("mine")
    expect(row.locator('[data-field="cwd"]')).to_have_text(str(work))
    expect(launched.locator('[data-follow="row"]')).to_be_visible()
    # The launch log was read only as the panel opened: the row came by the topic.
    assert len(reads) == 2, reads
    # The job ran the fake harness found on the shell's PATH, in the directory, with the
    # brief; its output went to the launch's run log.
    [run] = wait_for(lambda: [run for run in harness.runs() if run["cwd"] == str(work)],
                     PROC_WAIT_S,
                     what="the fake harness's run in the launch's directory")
    assert run["argv"][1] == "-p" and BRIEF in run["argv"][2], run["argv"]
    log = targets.run_log(request_id, env=ui_shell.env)
    wait_for(lambda: log.is_file() and "the fake harness ran" in log.read_text(),
             PROC_WAIT_S,
             what="the fake harness's line in the launch's run log")


def test_a_refusal_met_before_the_row_shows_under_the_launch(ui_shell, ui_page, tmp_path):
    work = tmp_path / "gone-soon"
    work.mkdir()
    panel = kit.open_panel(ui_page)
    fill_launch(panel, target="headless", cwd=str(work), brief=BRIEF)
    preview = panel.locator('[data-part="preview"]')
    expect(preview.locator('button[data-action="launch"]')).to_be_visible()
    # The directory goes between the preview and the launch: the job finds it gone before
    # it writes the row, and records the refusal under the request id.
    work.rmdir()
    preview.locator('button[data-action="launch"]').click()
    launched = panel.locator('[data-part="launched"]')
    refused = launched.locator('[data-follow="refused"]')
    expect(refused).to_have_attribute("data-code", "no-cwd")
    expect(refused).to_contain_text(f"the directory {work} does not exist")
    request_id = launched.get_attribute("data-request")
    expect(panel.locator(f'section.launches li[data-request="{request_id}"]')).to_have_count(0)


# --- a resume -------------------------------------------------------------------------------

def test_a_past_terminal_session_gives_the_command_to_resume(ui_shell, ui_page):
    sid = kit.seed(ui_shell, "past-terminal", target="terminal")
    panel = kit.open_panel(ui_page)
    past = panel.locator('section.past li[data-request="past-terminal"]')
    expect(past).to_have_attribute("data-resume", "terminal")
    resume = past.locator('button[data-action="resume"]')
    expect(resume).to_have_text("Command to resume")
    resume.click()
    expect(past.locator("[data-copy]")).to_have_text(f"moxi launcher resume {sid}")
    expect(past.locator('[data-field="resumed"]')).to_contain_text(
        "Run this in a terminal of your own")


def test_a_past_go_session_resumes_only_with_a_brief_which_its_command_carries(ui_shell,
                                                                               ui_page, ui_press):
    sid = kit.seed(ui_shell, "past-go", target="terminal", posture="go")
    panel = kit.open_panel(ui_page)
    past = panel.locator('section.past li[data-request="past-go"]')
    resume = past.get_by_role("button", name="Command to resume")
    ui_press(resume)
    refused = past.locator('[data-field="resumed"] [data-code]')
    expect(refused).to_have_attribute("data-code", "posture-brief")
    expect(refused).to_contain_text("posture go needs a brief on a resume")
    past.get_by_label("Brief", exact=True).fill("Carry on.")
    ui_press(resume)
    expect(past.locator("[data-copy]")).to_have_text(
        f"moxi launcher resume {sid} --brief 'Carry on.'")


# --- a press after a topic value ------------------------------------------------------------

# Counts the answers to the past sessions' read, and notes at every click in the document
# how many had come and the page root's mark as it stood.
_PAST_READS = """(() => {
  const fetched = window.fetch.bind(window);
  window.pastReads = 0;
  window.fetch = async (input, init) => {
    const answer = await fetched(input, init);
    const url = typeof input === "string" ? input : input.url;
    if (url.includes("/m/launcher/api/sessions")) window.pastReads += 1;
    return answer;
  };
  window.clicks = [];
  document.addEventListener("click", () => {
    window.clicks.push({
      pastReads: window.pastReads,
      mark: document.getElementById("moxi-panel")?.getAttribute("data-reading") ?? null,
    });
  }, true);
})()"""

#: The past sessions' answers so far once the page has read them as it opened and again
#: after the topics' first values, and nothing is out.
_OPENED = """() => window.pastReads >= 2
  && !document.getElementById("moxi-panel")?.hasAttribute("data-reading")"""

#: The past sessions' answers so far, once the launch's row has come by the topic.
_ROW_CAME = """(request) => {
  const page = document.querySelector("#moxi-panel > moxi-launcher-page");
  const row = page?.shadowRoot?.querySelector(`section.launches li[data-request="${request}"]`);
  return row ? window.pastReads : null;
}"""


def test_a_press_just_after_a_topic_value_waits_for_the_past_sessions_read_again(
        ui_shell, ui_page, ui_press):
    ui_page.add_init_script(_PAST_READS)
    kit.seed(ui_shell, "past-pressed", target="terminal")
    panel = kit.open_panel(ui_page)
    resume = panel.locator('section.past li[data-request="past-pressed"]').get_by_role(
        "button", name="Command to resume")
    expect(resume).to_be_visible()
    ui_page.wait_for_function(_OPENED)
    # A new launch comes by the `launches` topic, and the page reads its past sessions again
    # a while after: the press must wait for that read, not land in the wait.
    kit.seed(ui_shell, "came-later", live=True)
    came = ui_page.wait_for_function(_ROW_CAME, arg="came-later", polling="raf").json_value()
    ui_press(resume)
    click = ui_page.evaluate("() => window.clicks").pop()
    assert click["pastReads"] > came, (
        f"the press landed before the past sessions were read again: {click}")
    assert click["mark"] is None, click
