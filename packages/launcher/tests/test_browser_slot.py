"""Real slots in a browser, through a real shell whose page server launches on them: a
past slot session resumed from Home (`Resume` on its row of the Launches list, the box's
button, the job it starts, and the new launch's line arriving by push in its tool box), and a launch from
the box on Home, which starts the fake harness in a slot and names that slot under the box.

The fake harness stays running in its slot, as a session must past the launcher's startup
watch (one that exits there fails its launch), and the shell runs the fake turns in turns'
place, which says each session is ready, so a launch is read as started at once.

slots runs on a tmux server of its own. The test shell's `MOXI_HOME` is under its own
temporary home, slots' socket follows `MOXI_HOME`, and the server is started here on that
socket and stopped after, so the default tmux server, and any other, is never reached.
Skipped where slots is not installed or tmux 3.2 or later is not on `PATH`.
"""

from __future__ import annotations

import importlib.util
import re
import shutil
import sys

import pytest
from moxi_dev.testing import wait_for
from playwright.sync_api import expect

import launcher_page_kit as kit
from moxi_launcher import store

pytestmark = [pytest.mark.browser, pytest.mark.timeout(120, method="thread"),
              pytest.mark.skipif(sys.platform == "win32", reason="slots needs tmux"),
              pytest.mark.skipif(importlib.util.find_spec("moxi_slots") is None,
                                 reason="slots is not installed"),
              pytest.mark.skipif(shutil.which("tmux") is None, reason="tmux is not on PATH")]


@pytest.fixture(scope="module")
def harness(tmp_path_factory):
    return kit.Harness(tmp_path_factory.mktemp("fake-harness"), stay=True)


@pytest.fixture(scope="module")
def ui_shell_options(harness, tmp_path_factory):
    """The shell's options, the fake turns in turns' place, given once the fake harness is
    first on `PATH`."""
    turns = kit.FakeTurns(tmp_path_factory.mktemp("fake-turns"))
    with kit.first_on_path(harness.bin):
        yield turns.options()


@pytest.fixture(scope="module")
def own_slots(ui_shell):
    """slots' server on the shell's own socket; yields the socket."""
    with kit.own_slots(ui_shell) as socket:
        yield socket


@pytest.fixture
def lone(ui_shells, tmp_path):
    """A shell of the test's own, with its own fake harness first on its `PATH` and slots'
    server on its own socket: every slot is empty and every run the harness records is one
    this test made. Yields the shell and the harness."""
    harness = kit.Harness(tmp_path / "fake-harness", stay=True)
    turns = kit.FakeTurns(tmp_path / "fake-turns")
    with kit.first_on_path(harness.bin):
        shell = ui_shells(**turns.options())
    with kit.for_the_test(shell), kit.own_slots(shell):
        yield shell, harness


def test_a_past_slot_session_resumes_in_its_slot_from_home_and_the_new_row_arrives_by_push(
        lone, ui_times, ui_contexts, tmp_path):
    ui_shell, harness = lone
    ui_page = ui_times.context(ui_shell).pages[0]
    work = tmp_path / "work"
    work.mkdir()
    sid = kit.seed(ui_shell, "past-slot", target="slot", cwd=str(work))
    ui_page.goto("/m/ui/#launch-past-slot")
    launches = ui_page.locator("moxi-launcher-launches")
    past = launches.locator('li[data-request="past-slot"]')
    expect(past).to_have_attribute("data-open", "true")
    past.get_by_role("link", name="Resume").click()
    expect(ui_page).to_have_url(re.compile(rf"/m/ui/box/resume/{re.escape(sid)}$"))
    piece = kit.home_prompt(ui_page)
    go = piece.locator(".go")
    expect(go).to_have_text("Resume in slot 3")
    go.click()
    started = piece.locator('.said [data-line="started"]')
    expect(started).to_have_text(re.compile(r"^Resumed in slot 3 · "), timeout=30_000)
    with kit.launch_log(ui_shell) as conn:
        [new] = [row for row in store.log(conn) if row.resume_of == "past-slot"]
    expect(started).to_have_text(re.compile(
        rf"^Resumed in slot 3 · {re.escape(kit.clock_text(new.created_at, ui_times))}(?: · .+)?$"))
    ui_times.check(piece)
    # The resumed session runs: its line arrives by push in its tool's box on the desk, and
    # the Launches list, which shows launches that ended, leaves it out.
    tools = ui_page.locator("moxi-launcher-tools")
    expect(tools.locator(f'li[data-request="{new.request_id}"]')).to_have_count(1)
    expect(launches.locator(f'li[data-request="{new.request_id}"]')).to_have_count(0)
    ui_times.check(launches)
    assert (new.target, new.slot, new.session_id) == ("slot", "3", sid)
    [run] = wait_for(lambda: [run for run in harness.runs() if run["cwd"] == str(work)], 20,
                     what="the fake harness's run in the slot")
    assert "--resume" in run["argv"] and sid in run["argv"], run["argv"]


def test_a_launch_from_home_starts_in_a_real_slot_and_names_it(ui_shell, own_slots, ui_times, ui_contexts,
                                                               harness):
    ui_page = ui_times.context(ui_shell).pages[0]
    piece = kit.open_home(ui_page)
    go = piece.locator(".go")
    expect(go).to_have_attribute("data-target", "slot")
    expect(go).to_have_text(re.compile(r"^Launch in (a new slot|slot \d+)$"))
    go.click()
    started = piece.locator('.said [data-line="started"]')
    expect(started).to_have_text(re.compile(r"^Started in slot \d+ · "), timeout=30_000)
    row = kit.newest_launch(ui_shell)
    assert row.target == "slot" and row.slot, row
    assert f"Started in slot {row.slot} " in started.inner_text()
    # The time exactly; after it, the words for a slot made because none was free, if one was.
    shown = kit.started_line(ui_shell, ui_times, f"Started in slot {row.slot}")
    expect(started).to_have_text(re.compile(rf"^{re.escape(shown)}(?: · .+)?$"))
    ui_times.check(piece)
    # The fake harness ran in the slot, in the folder the line above the box named.
    wait_for(lambda: [run for run in harness.runs() if run["cwd"] == row.cwd], 20,
             what="the fake harness's run in the slot")
