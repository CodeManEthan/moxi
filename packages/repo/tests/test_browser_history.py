"""The Git hooks page draws kept history and reads earlier days on request."""

from __future__ import annotations

import json
import re
import sys
from datetime import UTC, datetime, time, timedelta

import pytest
import repo_page_kit as kit
from playwright.sync_api import expect

from moxi_repo import _history

pytestmark = kit.MARKS

PIECE = "repo/commit-rules"
SPEC = "notes/snapshot"
NOW = datetime(2026, 12, 6, 23, 59, 58, tzinfo=UTC)

DOCTOR = """import sys
from moxi_repo import _records
git_dir, kind, name, text = sys.argv[1:]
if kind == "piece":
    key, subject = _records.piece_key(git_dir, name), {"piece": name}
else:
    key, subject = _records.commit_key(git_dir, name), {"spec": name}
_records.open_record(key, cgd=git_dir, kind=kind, subject=subject, text=text)
"""


def put(repo, day, *rows, full: bool = False):
    path = _history.history_dir(repo / ".git") / f"{day.isoformat()}.jsonl"
    path.parent.mkdir(parents=True, exist_ok=True)
    content = b"".join(json.dumps(row).encode() + b"\n" for row in rows)
    if full:
        content = content.ljust(_history.FULL_BYTES, b" ") + b"\n"
    path.write_bytes(content)


def row(day, hour, minute, *, ended="refused", **fields):
    at = datetime.combine(day, time(hour, minute), UTC).timestamp()
    return _history.record(at=at, event="commit-msg", piece=PIECE, ended=ended, **fields)


@pytest.fixture(scope="module")
def ui_shell_options(tmp_path_factory, hook_env):
    options = kit.shell_options(tmp_path_factory, hook_env)
    options["env"]["DEMO_NOW"] = str(NOW.timestamp())
    return options


@pytest.fixture(scope="module")
def history_repos(ui_shell):
    kit.moxi(ui_shell, "config", "set", "moxi", "time.zone", "UTC")
    kit.moxi(ui_shell, "config", "set", "moxi", "time.clock", "24-hour")
    repos = {name: kit.make_repo(ui_shell, f"code/{name}") for name in
             ("atlas-api", "broken-docs", "full-catalog", "quiet-app", "snapshot-notes")}
    for root in repos.values():
        kit.moxi(ui_shell, "repo", "git-hooks", "add", str(root), PIECE)

    today = NOW.date()
    yesterday = today - timedelta(days=1)
    atlas = repos["atlas-api"]
    put(atlas, today, row(today, 11, 24, line="Use an approved trailer for a release."),
        row(today, 15, 47, line="Say what changed in plain words."))
    put(atlas, yesterday, row(yesterday, 14, 30, reason="trailer-shape", file="notes/plan.md"))
    broken = repos["broken-docs"]
    kit.run(ui_shell, sys.executable, "-P", "-c", DOCTOR, str(broken / ".git"), "piece", PIECE,
            "commit-rules broke while reading the repo\nRefresh its hook configuration.")
    put(broken, today, row(today, 16, 40, ended="broke", error="OSError"))

    full = repos["full-catalog"]
    put(full, today, row(today, 8, 0), row(today, 14, 30, ended="broke", error="ValueError"),
        full=True)
    put(full, yesterday, row(yesterday, 18, 45), full=True)

    snapshot = repos["snapshot-notes"]
    git_dir = snapshot / ".git"
    kit.run(ui_shell, sys.executable, "-P", "-c", DOCTOR, str(git_dir), "commit", SPEC,
            "The auto-commit was refused\nThe message needs a release trailer.")
    refused = row(today, 18, 45, committer=SPEC)
    state = {"specs": {SPEC: {"refused_since": refused["at"], "refused_passes": 1,
                             "last": {"status": "refused", "time": refused["at"]}}}}
    (git_dir / "moxi-repo" / "state.json").write_text(json.dumps(state), encoding="utf-8")
    put(snapshot, today, refused)
    return repos


def open_history(panel, root, ui_press):
    opened = kit.opened(panel, root)
    ui_press(opened.get_by_role("button", name="30 days"))
    expect(opened.locator("[data-part=earlier-history]")).to_be_visible()
    ui_press(opened.get_by_role("button", name="Turn off", exact=True))
    return opened


@pytest.mark.render
def test_today_earlier_days_and_turn_off(history_repos, ui_shell, ui_contexts, ui_render, ui_press,
                                       pytestconfig, tmp_path):
    atlas = history_repos["atlas-api"]
    full = history_repos["full-catalog"]
    page = ui_contexts(ui_shell, viewport={"width": 1280, "height": 900}).pages[0]
    page.clock.set_fixed_time(NOW)
    reads = []
    page.on("request", lambda request: reads.append(request.url) if "/api/history?" in request.url else None)
    panel = kit.open_page(page)
    expect(kit.cell(kit.row(panel, atlas), "latest")).to_have_text(
        "2 refused today: commit-rules 11:24, 15:47")
    expect(kit.cell(kit.row(panel, full), "latest")).to_have_text(
        "1+ refused today: commit-rules · 1+ broke today: commit-rules · the list was full at 14:30")
    quiet = kit.row(panel, history_repos["quiet-app"])
    expect(kit.cell(quiet, "latest")).to_be_empty()
    quiet_open = kit.opened(panel, history_repos["quiet-app"])
    expect(quiet_open.get_by_text("Today", exact=True)).to_have_count(0)
    expect(quiet_open.get_by_text("30 days", exact=True)).to_have_count(0)
    assert reads == []

    opened = open_history(panel, atlas, ui_press)
    today = opened.locator("[data-part=today] > .f")
    expect(today.get_by_text("Say what changed in plain words.")).to_be_visible()
    expect(today.get_by_text("Use an approved trailer for a release.")).to_be_visible()
    expect(opened.locator("[data-part=earlier-history]")).to_contain_text("notes/plan.md")
    expect(opened.locator("[data-part=turn-off]")).to_contain_text("it refused 2 today, last at 15:47")
    assert len(reads) == 1

    opened = open_history(panel, full, ui_press)
    expect(opened.locator("[data-part=turn-off]")).to_contain_text("it refused at least 1 today")
    expect(opened.locator("[data-part=earlier-history]")).to_contain_text("at least 1 time")

    broken = history_repos["broken-docs"]
    expect(kit.row(panel, broken)).to_have_attribute("note", re.compile("commit-rules broke"))
    opened = kit.opened(panel, broken)
    broke = opened.locator("[data-part=today] [data-line=today]")
    expect(broke).to_have_count(1)
    expect(broke).to_contain_text("commit-rules broke, 1 time")
    ui_press(broke.get_by_role("button", name="Show"))
    expect(broke).to_contain_text("Refresh its hook configuration.")

    snapshot = history_repos["snapshot-notes"]
    expect(kit.cell(kit.row(panel, snapshot), "latest")).to_be_empty()
    opened = kit.opened(panel, snapshot)
    expect(opened.locator("[data-part=today] [data-line=today]")).to_contain_text(
        "refused the auto-commit notes/snapshot, 1 time")

    # The regular render opens by address. Capture the two interactive states too.
    if pytestconfig.getoption("--ui-shots"):
        for theme in ("light", "dark"):
            page.emulate_media(color_scheme=theme)
            for width in (390, 1280, 1440):
                page.set_viewport_size({"width": width, "height": 844 if width < 768 else 900})
                for name in ("atlas-api", "full-catalog"):
                    panel = kit.open_page(page)
                    open_history(panel, history_repos[name], ui_press)
                    page.screenshot(path=tmp_path / f"{name}-{width}-{theme}.png", full_page=True)
    ui_render(page, module="repo", route="repo/~!2Fcode!2Fatlas-api", fixed_text=True)


def test_today_shows_when_older_lines_are_left_out(history_repos, ui_shell, ui_contexts):
    page = ui_contexts(ui_shell).pages[0]
    page.clock.set_fixed_time(NOW)
    atlas = history_repos["atlas-api"]

    def answer(route):
        body = route.fetch().json()
        for item in body["repos"]:
            if item["root"] == str(atlas):
                item["history"]["more"] = True
        route.fulfill(json=body)

    page.route("**/m/repo/api/repos", answer)
    panel = kit.open_page(page)
    opened = kit.opened(panel, atlas)
    expect(opened.locator("[data-part=today]")).to_contain_text("Older ones aren't shown")
