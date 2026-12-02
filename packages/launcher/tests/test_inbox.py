"""The `inbox` place row: a launch in a new notes inbox one-off, its folder notes' for the
slug and made at launch, and the slug cases the box and notes' rule share."""

from __future__ import annotations

import json
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest
from moxi import exit as exits
from moxi import modules
from moxi.paths import Layout

import launcher_fake_turns as fake_turns
from launcher_fake_harness import Harness
from moxi_launcher import api, catalog, pagehandlers, presets, slots, store, targets
from moxi_launcher.api import LaunchRequest, ReplayRequest

TESTS = Path(__file__).resolve().parent
#: The slug cases the box's web test reads too.
SLUG_CASES = TESTS.parent / "web" / "test" / "inbox-slugs.json"
BRIEF = "Compare home insurance quotes for next year."
SLUG = "2026-11-26-compare-home-insurance"
POSIX = pytest.mark.skipif(sys.platform == "win32",
                           reason="the fake harness is a script run by its #! line")


@pytest.fixture(autouse=True)
def no_turns(monkeypatch):
    fake_turns.hide(monkeypatch)


@pytest.fixture
def harness(tmp_path, monkeypatch) -> Harness:
    return Harness.on_path(tmp_path, monkeypatch)


@pytest.fixture
def inbox(tmp_path) -> Path:
    """notes' inbox folder, under a notes root of the test's own."""
    root = tmp_path / "notes"
    config = Path(Layout("notes").config_file())
    config.parent.mkdir(parents=True, exist_ok=True)
    config.write_text(f"root = {json.dumps(str(root))}\n")
    return root / "inbox"


def request(tmp_path: Path, rid: str = "r1", **typed) -> LaunchRequest:
    return LaunchRequest(typed={"harness": "codex", "target": "headless", "brief": BRIEF,
                                **typed}, cwd=str(tmp_path), request_id=rid, actor="ann")


def row(rid: str = "r1") -> store.LaunchRow | None:
    if not store.path().exists():
        return None
    conn = store.connect(create=False)
    try:
        return store.get(conn, rid)
    finally:
        conn.close()


# --- the slug rule the box and notes share ------------------------------------------------

def notes_api():
    """notes' public api, reached as launcher reaches it; the test skips without notes."""
    found = modules.load("notes", interface=1)
    if found.state != modules.PRESENT:
        pytest.skip(f"notes is not installed: {found.reason}")
    return found.api


def test_the_shared_slug_cases_hold_under_notes_rule(inbox):
    notes = notes_api()
    cases = json.loads(SLUG_CASES.read_text(encoding="utf-8"))
    for slug in cases["valid"]:
        assert notes.inbox_dir(slug) == inbox / slug
    for slug in cases["invalid"]:
        with pytest.raises(notes.BadSlug):
            notes.inbox_dir(slug)
    for one in cases["made"]:
        assert notes.inbox_dir(one["slug"]) == inbox / one["slug"], one["brief"]
        assert one["slug"] not in one["taken"]


# --- the row ------------------------------------------------------------------------------

def test_the_inbox_row_is_a_place_that_needs_notes():
    row_ = catalog.launcher()["inbox"]
    assert (row_.type, row_.default, row_.required, row_.carry) == ("string", "", ("notes",),
                                                                     False)
    assert "inbox" in presets.PLACE_ROWS
    assert catalog.launcher()["inbox"].unoffered(lambda name: name != "notes") is not None


def test_a_preview_starts_in_notes_inbox_dir_for_the_slug_and_makes_nothing(tmp_path, inbox):
    got = presets.resolve(request(tmp_path, inbox=SLUG))
    assert got.cwd == str(inbox / SLUG) and got.project_key is None and not got.scratch
    assert (got.values["inbox"], got.values["project"]) == (SLUG, "")
    assert got.sources["inbox"] == got.sources["cwd"] == presets.TYPED
    assert "notes" in got.links
    shown = api.preview(request(tmp_path, inbox=SLUG))
    assert shown.values["cwd"] == str(inbox / SLUG)
    assert not inbox.exists()
    assert api.check(request(tmp_path, inbox=SLUG)) == []


def test_without_notes_the_inbox_row_is_refused(tmp_path, monkeypatch):
    real = modules.available
    monkeypatch.setattr(modules, "available", lambda name: name != "notes" and real(name))
    with pytest.raises(catalog.NeedsModule) as caught:
        api.preview(request(tmp_path, inbox=SLUG))
    assert caught.value.row == "inbox"


def test_a_bad_slug_is_refused_at_preview_in_notes_words(tmp_path, inbox):
    notes = notes_api()
    with pytest.raises(notes.BadSlug) as said:
        notes.inbox_dir("Tax Forms")

    with pytest.raises(catalog.BadValue) as caught:
        api.preview(request(tmp_path, inbox="Tax Forms"))
    assert caught.value.row == "inbox"
    assert caught.value.problem == "'Tax Forms' is not an inbox slug" == said.value.reason
    assert caught.value.hint == said.value.fix and said.value.fix
    with pytest.raises(catalog.BadValue):
        api.launch(request(tmp_path, inbox="Tax Forms"))
    assert row() is None and not inbox.exists()


def test_an_inbox_and_a_cwd_are_two_places(tmp_path, inbox):
    with pytest.raises(catalog.BadValue) as caught:
        api.preview(request(tmp_path, inbox=SLUG, cwd=str(tmp_path)))
    assert "each name where the session starts" in caught.value.problem


def test_a_notes_that_does_not_load_refuses_the_inbox(tmp_path, monkeypatch):
    real = modules.load
    broken = SimpleNamespace(ok=False, state="broken", reason="its import failed", api=None)
    monkeypatch.setattr(modules, "load", lambda name, interface=None:
                        broken if name == "notes" else real(name, interface=interface))
    with pytest.raises(presets.NotesUnreadable) as caught:
        api.preview(request(tmp_path, inbox=SLUG))
    assert caught.value.code == "notes-unreadable"
    assert caught.value.problem == "notes can't be read: its import failed"


@POSIX
def test_a_launch_makes_the_inbox_dir_after_the_row_and_starts_there(harness, tmp_path, inbox,
                                                                  monkeypatch):
    rows_when_made = []
    real = presets.make_inbox

    def make_inbox(slug):
        rows_when_made.append(row() is not None)
        return real(slug)

    monkeypatch.setattr(presets, "make_inbox", make_inbox)
    result = api.launch(request(tmp_path, inbox=SLUG))
    assert result.exit_code == exits.OK and rows_when_made == [True]
    assert (inbox / SLUG).is_dir()
    assert row().cwd == str(inbox / SLUG) and row().values["inbox"] == SLUG
    assert row().project_key is None
    assert harness.one()["cwd"] == str(inbox / SLUG)


@POSIX
def test_a_refused_launch_makes_no_inbox_dir(harness, tmp_path, inbox):
    # A go launch with no first turn is refused before the row.
    req = LaunchRequest(typed={"harness": "codex", "target": "headless", "posture": "go",
                               "inbox": SLUG}, cwd=str(tmp_path), request_id="r1")
    with pytest.raises(presets.PostureBrief):
        api.launch(req)
    assert row() is None and not inbox.exists()


@POSIX
def test_an_inbox_dir_there_already_is_used_as_it_is(harness, tmp_path, inbox):
    kept = inbox / SLUG
    kept.mkdir(parents=True)
    (kept / "notes.md").write_text("kept\n")
    assert api.launch(request(tmp_path, inbox=SLUG)).exit_code == exits.OK
    assert (kept / "notes.md").read_text() == "kept\n"
    assert row().cwd == str(kept)


@POSIX
def test_a_file_where_the_inbox_dir_goes_fails_the_row(harness, tmp_path, inbox):
    inbox.mkdir(parents=True)
    (inbox / SLUG).write_text("not a folder\n")
    result = api.launch(request(tmp_path, inbox=SLUG))
    assert result.state == "failed" and result.reason == targets.SPAWN_FAILED
    assert "exists and is not a folder" in result.line
    assert harness.runs() == []


@POSIX
def test_a_relaunch_keeps_the_inbox_dir_and_takes_no_new_slug(harness, tmp_path, inbox):
    api.launch(request(tmp_path, inbox=SLUG))
    where = row().cwd
    handoff = tmp_path / "handoff.md"
    handoff.write_text("where the work stands\n")
    got = api.launch(ReplayRequest(row(), relaunch_of="r1", request_id="r2", actor="ann",
                                   handoff=str(handoff)))
    assert got.exit_code == exits.OK
    assert row("r2").cwd == where and not row("r2").values.get("inbox")
    assert sorted(path.name for path in inbox.iterdir()) == [SLUG]


@POSIX
def test_run_again_names_the_inbox_dir_not_the_slug(harness, tmp_path, inbox):
    # What an earlier launch was asked for gives its folder, so a launch made again
    # starts there and makes no second one-off.
    api.launch(request(tmp_path, inbox=SLUG))
    asked = pagehandlers.request_of(row(), slots.links)
    assert asked["values"]["cwd"] == str(inbox / SLUG) and "inbox" not in asked["values"]
