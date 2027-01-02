"""The run queue view in a browser, through real shells on a full install and on an
install without usage, at desk width and 390 px.

Verifies rotation entries in rotation order (harness, in-rotation state, running count of
max, wall-clock bound, usage's last room answer or unread, refusals and wrap_marks note),
running jobs with model/ends-by/session link, waiting jobs in queue list's exact pick
order with first badge and position, last ended jobs, opening a job to its settings,
brief, runs, hand-offs and events, usage's limits card under usage's Components where
usage is installed, and the four acts (Hold, Release, Remove, Tick now) with no add,
rotation edit or queue first controls; and Home's Queue row, which counts the running,
waiting and held jobs while the block stays on the Modules page; on the desk the row draws no
line and the count line says the jobs.
"""

from __future__ import annotations

import json
import re
import subprocess
import sys
from pathlib import Path

import pytest
from moxi_dev.testing import wait_for
from playwright.sync_api import expect

import launcher_page_kit as kit
from moxi_launcher import presets, queue_store, store, tick

WAIT_S = pytest.importorskip("moxi_ui.testing", reason="ui is not installed").WAIT_S

pytestmark = [
    pytest.mark.browser,
    pytest.mark.timeout(240, method="thread"),
    pytest.mark.skipif(not sys.platform.startswith("linux"),
                       reason="browser queue checks run on Linux"),
]

DESK = {"width": 1280, "height": 800}
NARROW = {"width": 390, "height": 844}
MODULES = "#moxi-panel moxi-ui-modules"


def _module_block(page, module: str, block: str):
    """`module.block` under the module's Components on the Modules page."""
    return page.locator(
        f"{MODULES} .item[data-module='{module}'] .blocks "
        f"section[data-block='{module}.{block}']")


SEED_USAGE_LIMITS = """
import time
from moxi_usage import readings
from moxi_usage.readings import Reading
now = time.time()
found = [
    Reading("claude", "plan", 300, "five_hour", 35.0, now + 3 * 3600, now - 120, "session-usage", "s1"),
    Reading("claude", "plan", 10080, "seven_day", 50.0, now + 5 * 86400, now - 120, "session-usage", "s1"),
]
conn = readings.open_store()
try:
    readings.store(conn, found, now=now, days=7)
finally:
    conn.close()
"""


def _write_presets(shell, text: str) -> None:
    path = presets.path(shell.env)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def _write_room(shell, answers: dict) -> None:
    path = tick.state_dir(shell.env) / tick.ROOM_NAME
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(answers), encoding="utf-8")


def _seed_full(shell, work_dir: Path) -> None:
    _write_presets(
        shell,
        """
[project.grok-q]
harness = "grok"

[rotation.z-codex]
harness = "codex"
in_rotation = true
max_running = 2
wall_clock_s = 14400

[rotation.a-grok]
harness = "grok"
preset = "project.grok-q"
in_rotation = false
max_running = 1
wall_clock_s = 10800
[rotation.a-grok.limit]
marks = [{ window = "7d", percent = 80 }]
wrap_marks = [{ window = "7d", percent = 85 }]

[rotation.b-claude]
harness = "claude"
in_rotation = true
max_running = 1
wall_clock_s = 7200

[rotation.c-anti]
harness = "antigravity"
max_running = 1
""",
    )
    _write_room(shell, {
        "z-codex": {
            "has_room": True, "wrap": False, "reason": "under",
            "why": "5h at 25%", "window": "5h", "used_percent": 25.0,
            "room_at": None, "at": "2026-12-01T10:00:00Z",
        },
        "a-grok": {
            "has_room": False, "wrap": False, "reason": "pace",
            "why": "7d above its pace line", "window": "7d", "used_percent": 45.0,
            "room_at": 1_796_000_000.0, "at": "2026-12-01T10:00:00Z",
        },
    })
    done = subprocess.run([sys.executable, "-c", SEED_USAGE_LIMITS], env=shell.env,
                          capture_output=True, text=True, timeout=60)
    assert done.returncode == 0, done.stdout + done.stderr

    with kit.launch_log(shell) as conn:
        req_run = "req-browser-run"
        store.insert(conn, request_id=req_run, by="queue", harness="codex", target="headless",
                     cwd=str(work_dir), argv=["codex"], env={}, posture="go",
                     values={"model": "gpt-5.6-sol"}, session_id="sess-browser-run")
        running = queue_store.add(
            conn, job_id="run-job", by="ann", work="build", harness="claude,codex", chain="c-run",
            notify="lead", cwd=str(work_dir), brief="Build the running feature.",
            settings={"harness": ["claude", "codex"], "cwd": str(work_dir)},
        )
        queue_store.update(
            conn, running.seq, expect=("waiting",), state="running", entry="z-codex",
            request_id=req_run,
            runs=[{"n": 1, "request_id": req_run, "entry": "z-codex", "harness": "codex",
                   "started_at": "2026-12-01T10:00:00Z", "ends_by": "2026-12-01T14:00:00Z",
                   "bound_s": 14400, "bound_from": "entry"}],
        )
        command_request = "req-browser-command"
        store.insert(conn, request_id=command_request, by="queue", harness="command",
                     target="headless", cwd=str(work_dir), argv=["python", "check.py"],
                     env={}, posture="", values={})
        command = queue_store.add(
            conn, job_id="command-job", by="ann", work="command", harness="command",
            chain="c-command", notify="lead", cwd=str(work_dir), brief="",
            settings={"command": True, "argv": ["python", "check.py"],
                      "cwd": str(work_dir)},
        )
        queue_store.update(
            conn, command.seq, expect=("waiting",), state="running", entry="command",
            request_id=command_request,
            runs=[{"n": 1, "request_id": command_request, "entry": "command",
                   "harness": "command", "started_at": "2026-12-01T10:05:00Z",
                   "ends_by": "2026-12-01T11:05:00Z", "bound_s": 3600,
                   "bound_from": "job"}],
        )
        queue_store.add(
            conn, job_id="a-plain", by="ann", work="build", harness="claude,codex",
            chain="c-plain", notify="lead", cwd=str(work_dir), brief="Plain waiting brief.",
            settings={"harness": ["claude", "codex"], "cwd": str(work_dir)},
        )
        # Update a-plain with a walk wait reason.
        plain = queue_store.find(conn, "a-plain")
        assert plain is not None
        queue_store.update(conn, plain.seq, expect=("waiting",),
                           reason="no-room b-claude: 5h at 92%; full z-codex")
        moved = queue_store.add(
            conn, job_id="z-moved", by="ann", work="build", harness="any", chain="c-moved",
            notify="lead", cwd=str(work_dir), brief="Moved first brief.",
            settings={"cwd": str(work_dir)},
        )
        cont = queue_store.add(
            conn, job_id="cont-1", by="ann", work="build", harness="codex", chain="c-cont",
            notify="lead", cwd=str(work_dir), brief="Continuing brief.",
            settings={"harness": ["codex"], "cwd": str(work_dir)},
        )
        queue_store.update(conn, cont.seq, expect=("waiting",), state="continuing",
                           reason="full z-codex")
        held = queue_store.add(
            conn, job_id="held-job", by="ann", work="build", harness="any", chain="c-held",
            notify="lead", cwd=str(work_dir), brief="Held brief.",
            settings={"cwd": str(work_dir), "held_from": "waiting"},
        )
        queue_store.update(conn, held.seq, expect=("waiting",), state="held", reason="paused")
        queue_store.write_first_ranks(conn, [moved.job_id], clear=False)

        req_done = "req-browser-done"
        store.insert(conn, request_id=req_done, by="queue", harness="claude", target="headless",
                     cwd=str(work_dir), argv=["claude"], env={}, posture="go",
                     values={"model": "opus"}, session_id="sess-browser-done")
        ended = queue_store.add(
            conn, job_id="done-job", by="ann", work="check", harness="claude", chain="c-done",
            notify="lead", cwd=str(work_dir),
            brief="Verify every view detail.\nSecond brief line.",
            settings={"harness": ["claude"], "cwd": str(work_dir), "wall_clock_s": 3600,
                      "effort": "high", "no_entry_since": "2026-11-08T13:42:30Z",
                      "waits_since": "2026-11-08T13:42:30Z"},
        )
        queue_store.update(
            conn, ended.seq, expect=("waiting",), state="done", reason="done",
            entry="b-claude", request_id=req_done,
            runs=[{"n": 1, "request_id": req_done, "entry": "b-claude", "harness": "claude",
                   "bound_s": 3600, "bound_from": "job", "ends_by": "2026-12-01T11:00:00Z",
                   "end": {"outcome": "done", "status": 0}}],
            events=[queue_store.NewEvent("launched", {"entry": "b-claude",
                                                      "request_id": req_done})],
        )
        handoff_file = tick.handoff_path(ended, {"n": 1}, env=shell.env)
        handoff_file.parent.mkdir(parents=True, exist_ok=True)
        handoff_file.write_text("state: done\nFinished cleanly.\n", encoding="utf-8")


def _seed_no_usage(shell, work_dir: Path) -> None:
    _write_presets(
        shell,
        """
[rotation.claude]
max_running = 1
wall_clock_s = 7200
[rotation.claude.limit]
marks = [{ window = "5h", percent = 90 }]
""",
    )
    with kit.launch_log(shell) as conn:
        queue_store.add(
            conn, job_id="solo-job", by="ann", work="build", harness="claude",
            chain="c-solo", notify="lead", cwd=str(work_dir), brief="Solo brief without usage.",
            settings={"harness": ["claude"], "cwd": str(work_dir)},
        )


def _assert_no_overflow(page) -> None:
    metrics = page.evaluate(
        "() => ({inner: window.innerWidth, scroll: document.documentElement.scrollWidth})")
    assert metrics["scroll"] <= metrics["inner"], metrics


def _stored_times(shell, job_id: str) -> tuple[str, str]:
    """The `created_at` and `ended_at` the store holds for the job `job_id`."""
    with kit.launch_log(shell) as conn:
        job = queue_store.find(conn, job_id)
    assert job is not None and job.ended_at, job_id
    return job.created_at, job.ended_at


def test_full_install_queue_and_usage_components_at_desk_and_390px(
        ui_shells, ui_contexts, ui_times, ui_width_check, tmp_path):
    pytest.importorskip("moxi_usage.api", reason="usage is not installed")
    shell = ui_shells()
    _seed_full(shell, tmp_path)

    # 1. Each module's block is under its own Components on the Modules page.
    ctx = ui_times.context(shell, viewport=DESK)
    page = ctx.pages[0]
    page.goto("/m/ui/modules/usage/components")
    limits_card = _module_block(page, "usage", "limits").locator("moxi-usage-limits")
    expect(limits_card).to_be_visible()
    page.goto("/m/ui/modules/launcher/components")
    queue_card = _module_block(page, "launcher", "queue").locator("moxi-launcher-queue")
    expect(queue_card).to_be_visible()

    # Rotation entries stay in exact rotation order (not alphabetical).
    entries = queue_card.locator('[data-section="entries"] li[data-entry]')
    expect(entries).to_have_count(4)
    assert entries.evaluate_all("els => els.map(el => el.dataset.entry)") == [
        "z-codex", "a-grok", "b-claude", "c-anti",
    ]
    expect(queue_card.locator('li[data-entry="z-codex"] [data-field="running"]')).to_have_text(
        "running 1 of 2")
    expect(queue_card.locator('li[data-entry="z-codex"] [data-field="wall-clock"]')).to_contain_text(
        "14400 s")
    expect(queue_card.locator('li[data-entry="a-grok"] [data-field="rotation"]')).to_have_text(
        "out of rotation")
    expect(queue_card.locator('li[data-entry="a-grok"] [data-field="room"]')).to_contain_text(
        "early clear shows after a run by hand")
    expect(queue_card.locator('li[data-entry="a-grok"] [data-field="wrap-marks"]')).to_contain_text(
        "wrap_marks can't reach its runs")
    expect(queue_card.locator('li[data-entry="b-claude"] [data-field="room"]')).to_have_text(
        "unread")
    expect(queue_card.locator('li[data-entry="c-anti"] [data-field="refused"]')).to_have_count(0)

    # Waiting jobs stay in exact queue list pick order, never sorted alphabetically.
    waiting = queue_card.locator('[data-section="waiting"] li[data-job]')
    expect(waiting).to_have_count(4)
    assert waiting.evaluate_all("els => els.map(el => el.dataset.job)") == [
        "cont-1", "z-moved", "a-plain", "held-job",
    ]
    expect(queue_card.locator('li[data-job="z-moved"] [data-badge="first"]')).to_have_text("first")
    expect(queue_card.locator('li[data-job="z-moved"] [data-field="position"]')).to_have_text(
        "position 2 of 3")
    expect(queue_card.locator('li[data-job="held-job"] [data-field="position"]')).to_have_text(
        "no position")
    expect(queue_card.locator('li[data-job="a-plain"] .kind')).to_have_text("claude, codex")
    expect(queue_card.locator('li[data-job="a-plain"] [data-field="reason"]')).to_have_text(
        "no-room b-claude: 5h at 92%; full z-codex")
    ui_times.check(queue_card)
    _assert_no_overflow(page)

    # 2. The same queue block at desk width: a job opens, and the acts work.
    # Running job shows model, ends-by with bound and source, and session link; no acts.
    run_row = queue_card.locator('[data-section="running"] li[data-job="run-job"]')
    expect(run_row).to_contain_text("gpt-5.6-sol")
    expect(run_row.locator(".kind")).to_have_text("codex")
    expect(run_row.locator('[data-field="meta"]')).to_contain_text(
        f"since {kit.moment_text('2026-12-01T10:00:00Z', ui_times)}")
    expect(run_row.locator('[data-field="ends-by"]')).to_have_text(
        f"ends by {kit.moment_text('2026-12-01T14:00:00Z', ui_times)} (4h (14400 s) from entry)")
    expect(run_row.locator('[data-link="session"]')).to_be_visible()
    expect(run_row.locator('button[data-act]')).to_have_count(0)

    # A running command keeps its command summary even though its active harness is command.
    command_row = queue_card.locator('[data-section="running"] li[data-job="command-job"]')
    expect(command_row.locator(".kind")).to_have_text("command · python check.py")

    # Opening an ended job reveals settings, brief, runs, hand-offs and events.
    done_row = queue_card.locator('[data-section="ended"] li[data-job="done-job"]')
    expect(done_row.locator('button[data-act]')).to_have_count(0)
    done_row.locator("button.toggle").click()
    detail = done_row.locator('[data-detail="done-job"]')
    added, ended = _stored_times(shell, "done-job")
    expect(done_row.locator('[data-field="meta"]')).to_contain_text(
        f"ended {kit.moment_text(ended, ui_times)}")
    added_row = detail.locator('[data-detail-part="settings"] .kv-row').filter(
        has=done_row.page.locator('.kv-k', has_text="added"))
    expect(added_row.locator(".kv-v")).to_have_text(f"{kit.moment_text(added, ui_times)} by ann")
    expect(detail.locator('[data-detail-part="settings"]')).to_contain_text("3600 s, the job's own")
    expect(detail.locator('[data-detail-part="settings"]')).to_contain_text("high")
    for name in ("no_entry_since", "waits_since"):
        row = detail.locator('[data-detail-part="settings"] .kv-row').filter(
            has=done_row.page.locator(".kv-k", has_text=name))
        expect(row.locator(".kv-v")).to_have_text(
            kit.moment_seconds_text("2026-11-08T13:42:30Z", ui_times))
    expect(detail.locator('[data-detail-part="brief"]')).to_contain_text(
        "Verify every view detail.")
    expect(detail.locator('[data-detail-part="runs"]')).to_contain_text("state: done")
    expect(detail.locator('[data-detail-part="events"]')).to_contain_text("launched")
    ui_times.check(queue_card)

    # Acts: Hold, Release, Remove on waiting job, and Tick now.
    plain_row = queue_card.locator('[data-section="waiting"] li[data-job="a-plain"]')
    plain_row.locator('button[data-act="hold"]').click()
    expect(plain_row).to_have_attribute("data-state", "held")
    expect(plain_row.locator('[data-field="position"]')).to_have_text("no position")
    expect(plain_row.locator('button[data-act="release"]')).to_be_visible()

    plain_row.locator('button[data-act="release"]').click()
    expect(plain_row).to_have_attribute("data-state", "waiting")
    expect(plain_row.locator('[data-field="position"]')).to_have_text("position 3 of 3")

    plain_row.locator('button[data-act="remove"]').click()
    expect(queue_card.locator('[data-section="waiting"] li[data-job="a-plain"]')).to_have_count(0)
    expect(queue_card.locator('[data-section="ended"] li[data-job="a-plain"]')).to_have_attribute(
        "data-state", "removed")

    queue_card.locator('button[data-act="tick"]').click()
    expect(queue_card.locator('[data-line="tick-result"]')).to_have_text(
        re.compile(r"queue\.enabled|nothing to do|ticked"))

    # Only hold, release, remove and tick acts exist: no add, rotation edit or queue first.
    acts = set(queue_card.locator("button[data-act]").evaluate_all(
        "els => els.map(el => el.dataset.act)"))
    assert acts <= {"tick", "hold", "release", "remove"}, acts
    assert queue_card.locator("form, input, textarea, select").count() == 0
    _assert_no_overflow(page)

    # 3. 390 px narrow viewport: no horizontal overflow on the Modules page.
    page.set_viewport_size(NARROW)
    _assert_no_overflow(page)
    ui_width_check(page)

    page.goto("/m/ui/modules/launcher/components")
    expect(_module_block(page, "launcher", "queue").locator("moxi-launcher-queue")).to_be_visible()
    _assert_no_overflow(page)
    ui_width_check(page)


#: Keeps in the page what Home's Queue row reports, in order.
_KEEP_QUEUE_REPORTS = """(() => {
  window.__queueReports = [];
  window.addEventListener("moxi-home-row", (event) => {
    if (event.composedPath()[0].localName === "moxi-launcher-queue-row") {
      window.__queueReports.push(event.detail);
    }
  }, true);
})()"""


def test_home_has_a_queue_row_that_counts_running_waiting_and_held_jobs(
        ui_shells, ui_contexts, ui_times, tmp_path):
    pytest.importorskip("moxi_usage.api", reason="usage is not installed")
    shell = ui_shells()
    _seed_full(shell, tmp_path)
    page = ui_times.context(shell, viewport=DESK).pages[0]
    page.add_init_script(_KEEP_QUEUE_REPORTS)
    page.goto("/m/ui/")
    home = page.locator("#moxi-panel > moxi-ui-page moxi-ui-home")
    # Two jobs run, a waiting one and a continuing one and the one moved first wait, one
    # is held; the ended one is not counted. On the desk the row is placed and draws no
    # line: the count line says the jobs, as the tool boxes count them.
    expect(home.locator(".entry[data-row='launcher.queue-row'] .row:visible")).to_have_count(0)
    expect(home.locator("moxi-ui-home-count")).to_contain_text("2 jobs running, 3 waiting, 1 held")
    wait_for(lambda: (page.evaluate("window.__queueReports") or [None])[-1] is not None, WAIT_S,
             what="the Queue row's report")
    report = page.evaluate("window.__queueReports")[-1]
    assert report["parts"][0]["text"] == "2 running · 3 waiting · 1 held", report
    # It needs nothing and opens nothing.
    assert report["needs"] == 0 and not report.get("opens"), report
    # The queue keeps its block under the launcher's Components on the Modules page.
    page.goto("/m/ui/modules/launcher/components")
    expect(_module_block(page, "launcher", "queue").locator("moxi-launcher-queue")).to_be_visible()
    expect(page.locator('section[data-block="launcher.queue-row"]')).to_have_count(0)


NO_USAGE_SITE = """
from moxi import modules as _modules

_real_load = _modules.load


def _load(name, *, interface=None):
    if name == "usage":
        return _modules.Found(name=name, state=_modules.ABSENT, reason="usage is not installed")
    return _real_load(name, interface=interface)


_modules.load = _load
"""


def test_without_usage_launcher_components_show_queue_cleanly_at_desk_and_390px(
        ui_shells, ui_contexts, ui_times, ui_width_check, tmp_path):
    site_dir = tmp_path / "no-usage-site"
    site_dir.mkdir(parents=True, exist_ok=True)
    (site_dir / "sitecustomize.py").write_text(NO_USAGE_SITE, encoding="utf-8")
    shell = ui_shells(leave_out=["usage"], site=[str(site_dir)])
    _seed_no_usage(shell, tmp_path)

    # Without usage, launcher's Components has the queue and the Modules page has no usage row.
    ctx = ui_times.context(shell, viewport=DESK)
    page = ctx.pages[0]
    page.goto("/m/ui/modules/launcher/components")
    queue_card = _module_block(page, "launcher", "queue").locator("moxi-launcher-queue")
    expect(queue_card).to_be_visible()
    expect(page.locator(f"{MODULES} .item[data-module='usage']")).to_have_count(0)
    expect(queue_card.locator('li[data-entry="claude"] [data-field="room"]')).to_have_text("unread")
    expect(queue_card.locator('li[data-entry="claude"] [data-field="warning"]')).to_contain_text(
        "usage is not installed")
    _assert_no_overflow(page)

    # The acts still work without usage.
    solo_row = queue_card.locator('[data-section="waiting"] li[data-job="solo-job"]')
    solo_row.locator('button[data-act="hold"]').click()
    expect(solo_row).to_have_attribute("data-state", "held")
    solo_row.locator('button[data-act="release"]').click()
    expect(solo_row).to_have_attribute("data-state", "waiting")
    solo_row.locator('button[data-act="remove"]').click()
    expect(queue_card.locator('[data-section="waiting"] li[data-job="solo-job"]')).to_have_count(0)
    solo_ended = queue_card.locator('[data-section="ended"] li[data-job="solo-job"]')
    expect(solo_ended).to_have_attribute("data-state", "removed")
    _, ended = _stored_times(shell, "solo-job")
    expect(solo_ended.locator('[data-field="meta"]')).to_contain_text(
        f"ended {kit.moment_text(ended, ui_times)}")
    ui_times.check(queue_card)
    queue_card.locator('button[data-act="tick"]').click()
    expect(queue_card.locator('[data-line="tick-result"]')).to_be_visible()
    _assert_no_overflow(page)

    # 390 px narrow viewport without usage: clean layout and no horizontal overflow.
    page.set_viewport_size(NARROW)
    _assert_no_overflow(page)
    ui_width_check(page)

    page.goto("/m/ui/modules/launcher/components")
    expect(_module_block(page, "launcher", "queue").locator("moxi-launcher-queue")).to_be_visible()
    expect(page.locator(f"{MODULES} .item[data-module='usage']")).to_have_count(0)
    _assert_no_overflow(page)
    ui_width_check(page)


#: Lanes on a project preset, on a seat and on no setup, and a project preset no lane uses.
LANES = """
[project.codex-queue]
harness = "codex"

[project.mine]
harness = "codex"

[seat.runner]
harness = "claude"

[rotation.codex]
harness = "codex"
preset = "project.codex-queue"
max_running = 1

[rotation.claude]
harness = "claude"
preset = "seat.runner"
max_running = 1

[rotation.plain]
harness = "codex"
max_running = 1
"""


def _queue_card(page):
    page.goto("/m/ui/modules/launcher/components")
    card = _module_block(page, "launcher", "queue").locator("moxi-launcher-queue")
    expect(card).to_be_visible()
    return card


@pytest.mark.parametrize(("lane", "route", "title"), [
    ("codex", "box/edit-preset/codex-queue", "Project preset codex-queue"),
    ("claude", "box/edit-seat/runner", "Seat preset runner"),
], ids=["project-preset", "seat"])
def test_each_lane_names_its_setup_and_edit_opens_that_setups_sheet(
        ui_shells, ui_contexts, lane, route, title):
    shell = ui_shells()
    _write_presets(shell, LANES)
    page = ui_contexts(shell, viewport=DESK).pages[0]
    card = _queue_card(page)
    expect(card.locator('[data-line="lanes-unlisted"]')).to_have_text(
        "Home doesn't list a setup a lane uses. To list one, set Listed to Yes in it.")
    expect(card.locator('li[data-entry="plain"] [data-field="setup"]')).to_have_text("no setup")
    expect(card.locator('li[data-entry="plain"] [data-field="setup"] a')).to_have_count(0)
    line = card.locator(f'li[data-entry="{lane}"] [data-field="setup"]')
    where = title.split()[0].lower() + "." + title.split()[-1]
    expect(line.locator('[data-field="setup-name"]')).to_have_text(where)
    link = line.get_by_role("link", name=f"Edit {where}")
    expect(link).to_have_text("Edit")
    expect(link).to_have_attribute("href", f"/m/ui/{route}")
    link.click()
    expect(page).to_have_url(re.compile(re.escape(f"/m/ui/{route}") + "$"))
    sheet = kit.home_prompt(page).locator('[data-sheet=""]')
    expect(sheet.locator(".ph b")).to_have_text(title)
    expect(sheet.locator('[data-row="name"] input')).to_have_value(title.split()[-1])
    # The sheet's Listed line reads Not set: the lane alone keeps the setup off Home.
    expect(sheet.locator('[data-row="listed"] select')).to_have_value("Not set")


#: The address the lanes' picture is shot at: the launcher's Components on the Modules page,
#: which a part past `components` leaves as it is, so the picture has a name of its own
#: beside the sessions block's picture of the same page.
LANES_ROUTE = "modules/launcher/components/lanes"


@pytest.mark.render
def test_the_queue_with_lanes_and_their_setups_renders_whole(ui_shells, ui_contexts, ui_render):
    shell = ui_shells()
    _write_presets(shell, LANES)
    page = ui_contexts(shell, viewport=DESK).pages[0]
    page.goto(f"/m/ui/{LANES_ROUTE}")
    card = _module_block(page, "launcher", "queue").locator("moxi-launcher-queue")
    expect(card).to_be_visible()
    expect(card.locator('[data-field="setup"]')).to_have_count(3)
    expect(card.locator('li[data-entry="codex"] [data-field="setup-name"]')).to_have_text("project.codex-queue")
    expect(card.locator('li[data-entry="plain"] [data-field="setup"]')).to_have_text("no setup")
    # The block ends inside the tiles a shot keeps of this long page.
    browser = pytest.importorskip("moxi_ui.testing.browser", reason="ui is not installed")
    box = card.bounding_box()
    bottom = box["y"] + box["height"] + page.evaluate("() => window.scrollY")
    assert bottom <= browser.SHOT_TILES * browser.shot_height(DESK["width"]), bottom
    ui_render(page, module="ui", route=LANES_ROUTE)
