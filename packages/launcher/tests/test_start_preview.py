"""The launcher's start preview (`start_preview`): for each launch its parts' texts are
what the real start gives, the run file the launch writes or the `start` row's answer,
its handoff lines read from a launch log it never changes, its helpers' lines and its
skill's line."""

from __future__ import annotations

import json
import os
import sqlite3
import subprocess
import sys
import time
from contextlib import closing
from dataclasses import replace
from functools import partial
from pathlib import Path
from types import SimpleNamespace

import pytest
from moxi import modules, place
from moxi import store as core_store
from moxi_dev.testing import toml_string

import launcher_starts as starts
from launcher_fake_harness import Harness
from moxi_launcher import (api, children, cli, compose, first, handoffs, listen_children, listen_codex,
                           listen_handoff, listeners, named_terminal, presets, skills, start_count,
                           start_preview, store)
from moxi_launcher.start_preview import LaunchStart

turns = first.turns_api(quiet=True)
SID = "5f0c3a1e-7f43-4c8e-9e0a-1d2b3c4d5e6f"
TESTS = Path(__file__).resolve().parent


@pytest.fixture(autouse=True)
def without_notes(monkeypatch):
    """notes not installed, whatever this environment holds: the handoffs go in the
    launcher's own folder."""
    real = modules.available
    monkeypatch.setattr(modules, "available", lambda name: name != "notes" and real(name))


def write_presets(text: str) -> None:
    path = presets.path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


@pytest.fixture
def rig(tmp_path, monkeypatch):
    """The fake harnesses on PATH, comms' names free and its wrapper stood in for, the
    ACP host, turns' Codex and OpenCode hosts and Grok's terminal stood in for; a work
    folder."""
    Harness.on_path(tmp_path, monkeypatch)
    monkeypatch.setattr(api, "_identity_taken", lambda name, scope, replacing=None: None)
    monkeypatch.setattr(compose, "moxi_command", lambda: "moxi-comms-fake")
    monkeypatch.setattr(presets, "acp_host", lambda: "/bin/acp-host")
    monkeypatch.setattr(presets, "acp_command", lambda harness, env=None: ("agent-acp",))
    monkeypatch.setattr(presets, "_host_installed", lambda: True)
    monkeypatch.setattr(presets, "codex_host", lambda: "/bin/codex-host")
    monkeypatch.setattr(presets, "_opencode_host_installed", lambda: True)
    monkeypatch.setattr(presets, "opencode_host", lambda: "/bin/opencode-host")
    monkeypatch.setattr(named_terminal, "run_version", lambda argv, env: (0, "9.9.9"))
    monkeypatch.setattr(named_terminal, "turns_reason", lambda: None)
    work = tmp_path / "work"
    work.mkdir()
    return SimpleNamespace(work=work, tmp=tmp_path)


def launch_request(rig, harness: str, request_id: str = "r1", **typed):
    typed = {"harness": harness, "brief": "Go.", **typed}
    return api.LaunchRequest(typed=typed, cwd=str(rig.work), request_id=request_id,
                             session_id=SID if harness in ("claude", "pi") else None,
                             actor="ann", off_posture=True)


def parts_of(request, composition) -> dict[str, object]:
    """The launcher's parts for `composition`, by note."""
    asked = start_count.preview_request(turns, request, composition)
    found = start_preview.preview(asked) or []
    by_note = {part.note: part for part in found}
    assert len(by_note) == len(found)
    return by_note


def row_of(composition, conn, *, request_id: str = "r1", handoff_key=None):
    """The launch row a launch of `composition` writes, as `api.launch` writes it."""
    start = composition.launch_start
    return store.insert(
        conn, request_id=request_id, by="ann", harness=composition.harness,
        target=composition.target, cwd=str(composition.values["cwd"]),
        values=composition.values, argv=composition.argv, env=composition.env,
        posture=start.posture, preset_kind=start.preset_kind,
        preset_name=start.preset_name, project_key=start.project_key,
        identity=start.identity, scope=start.scope,
        handoff_path=str(composition.values.get("handoff") or "") or None,
        handoff_key=handoff_key).row


def start_event(row, *, session_id=start_preview.NO_SESSION_ID, **env):
    return SimpleNamespace(event="start", harness=row.harness, session_id=session_id,
                           env={listeners.REQUEST_ENV: row.request_id, **env},
                           source="startup", cwd=row.cwd)


@pytest.fixture
def held(monkeypatch):
    """Every `start` row holds the launch its event names, without the claim."""
    monkeypatch.setattr(listeners, "claim",
                        lambda event, conn: store.get(conn, event.env[listeners.REQUEST_ENV]))


# -- the preview is the start ----------------------------------------------------------


SEATS = {
    "plain": "",
    "named": 'identity = "lead"\nscope = "acme"\n',
    "inline": 'instructions = "Lead the build."\n',
    "file": "instructions_file = {file}\n",
    "posture": 'posture = "go"\n',
}


@pytest.mark.parametrize("seat", sorted(SEATS))
@pytest.mark.parametrize("harness", ["claude", "pi"])
def test_a_claude_or_pi_seat_text_is_the_run_file_the_launch_writes(rig, harness, seat):
    brief = rig.tmp / "seat.md"
    brief.write_text("Lead from the file.\n", encoding="utf-8")
    write_presets(f'[seat.lead]\nharness = "{harness}"\ncwd = {toml_string(rig.work)}\n'
                  'brief = "Go."\n' + SEATS[seat].format(file=toml_string(brief)))
    request = SimpleNamespace(**vars(presets.Request(seat="lead", off_posture=True)),
                              request_id="r1", session_id=SID, actor="ann")
    composition = api.preview(request)
    api._make_files(composition)
    written = Path(composition.prompt_file.path).read_text(encoding="utf-8")
    part = parts_of(request, composition)["its name and instructions"]
    assert (part.kind, part.route, part.text, part.kept) == ("text", "launch", written,
                                                               False)
    assert "Lead from the file." in written if seat == "file" else True
    assert "lead@acme" in written if (seat, harness) == ("named", "claude") else True


@pytest.mark.parametrize("typed", [{}, {"identity": "worker", "scope": "acme"},
                                   {"instructions": "Build it.", "posture": "go"}])
def test_a_codex_host_seat_text_is_the_start_rows(rig, held, typed):
    """The start row's part is what the row gives. A seat with instructions gave them
    to the host, so they are a part of their own on the `launch` route, never cut."""
    request = launch_request(rig, "codex", **typed)
    composition = api.preview(request)
    assert composition.mode == "host"
    parts = parts_of(request, composition)
    hosted = "instructions" in typed
    part = parts[start_preview.NAME_NOTE if hosted else start_preview.SEAT_NOTE]
    conn = store.connect()
    try:
        row = row_of(composition, conn)
    finally:
        conn.close()
    assert part.route == "start-list"
    assert part.text == listen_codex.answer(start_event(row))
    if hosted:
        own = parts[start_preview.HOSTED_NOTE]
        assert (own.route, own.text) == ("launch", "Build it.\n")
        assert "Build it." not in part.text
    else:
        assert start_preview.HOSTED_NOTE not in parts


def test_a_codex_seat_with_a_file_of_instructions_reads_it_at_the_launch(rig, held):
    brief = rig.tmp / "seat.md"
    brief.write_text("From the file.\n", encoding="utf-8")
    request = launch_request(rig, "codex", instructions_file=str(brief))
    composition = api.preview(request)
    parts = parts_of(request, composition)
    conn = store.connect()
    try:
        row = row_of(composition, conn)
    finally:
        conn.close()
    assert parts[start_preview.HOSTED_NOTE].text == "From the file.\n"
    assert parts[start_preview.NAME_NOTE].text == listen_codex.answer(start_event(row))
    assert "From the file." not in parts[start_preview.NAME_NOTE].text


def test_a_codex_seat_whose_comms_takes_no_file_reads_it_as_the_start_does(
        rig, held, monkeypatch):
    monkeypatch.setattr(presets, "comms_codex_instructions", lambda: False)
    brief = rig.tmp / "seat.md"
    brief.write_text("From the file.\n", encoding="utf-8")
    request = launch_request(rig, "codex", instructions_file=str(brief),
                             identity="worker", scope="acme")
    composition = api.preview(request)
    parts = parts_of(request, composition)
    part = parts[start_preview.SEAT_NOTE]
    conn = store.connect()
    try:
        row = row_of(composition, conn)
    finally:
        conn.close()
    assert start_preview.HOSTED_NOTE not in parts and start_preview.NAME_NOTE not in parts
    assert part.text.endswith("From the file.") and part.text == listen_codex.answer(
        start_event(row))


@pytest.fixture
def named_writing_terminal(monkeypatch):
    """Exercise the named terminal route on every test machine with Linux's launch rules."""
    monkeypatch.setattr(named_terminal, "refuse", partial(named_terminal.refuse, platform="linux"))


@pytest.mark.parametrize(("harness", "target", "named"), [
    ("antigravity", "acp", False),
    ("claude", "terminal", False),
    ("codex", "acp", False),
    ("copilot", "acp", False),
    ("grok", "acp", False),
    ("grok", "terminal", True),
    ("muse", "acp", False),
    ("muse", "terminal", True),
    ("opencode", "acp", False),
    ("opencode", "terminal", False),
    ("pi", "terminal", False),
])
def test_the_writing_skill_follows_the_seats_instructions_in_its_run_file(
        rig, monkeypatch, named_writing_terminal, harness, target, *, named):
    notes_dir = rig.tmp / "notes"
    monkeypatch.setattr(handoffs, "notes_home", lambda cwd, **kw: notes_dir)
    main = writing_skill(rig.tmp, "Use short sentences.")
    asked = {"identity": "writer"} if named else {}
    request = launch_request(rig, harness, target=target, writing_skill=str(main.parent),
                             instructions="Follow the brief.", **asked)
    got = api.preview(request)
    file = got.prompt_file or got.instructions_file
    assert "Follow the brief.\n\nUse short sentences." in file.text
    assert "You may write in the person's name. Their main rules are above." in file.text
    assert str(notes_dir / "drafts" / "<page>") in file.text
    assert "The pages: applications." in file.text
    assert "On a website nothing stops you, so see to that yourself." in file.text
    assert "Helpers only look things up." in file.text
    assert json.loads(got.env[skills.WRITING_SKILL_ENV]) == {
        "skill_dir": str(main.parent), "drafts_dir": str(notes_dir / "drafts")}
    assert got.values[skills.WRITING_GIVEN] is True


def writing_skill(root, text):
    skill_dir = root / "write-as-anna"
    skill_dir.mkdir()
    main = skill_dir / skills.SKILL_FILE
    main.write_text(text, encoding="utf-8")
    (skill_dir / "applications.md").write_text("---\nplace: drafts\n---\n", encoding="utf-8")
    return main


@pytest.mark.parametrize("size", [6_000, 6_001])
def test_the_writing_skill_page_has_a_whole_page_limit(rig, size):
    body = "é" * size
    main = writing_skill(rig.tmp, body)
    got = api.preview(launch_request(rig, "claude", writing_skill=str(main.parent)))
    out = got.prompt_file.text
    assert got.values[skills.WRITING_GIVEN] is (size == 6_000)
    assert ("é" in out) is (size == 6_000)
    assert (str(main) in out) is (size == 6_001)
    if size == 6_000:
        assert body in out
    assert "Save drafts" not in out
    assert json.loads(got.env[skills.WRITING_SKILL_ENV])["drafts_dir"] is None
    page_warnings = [line for line in got.warnings if str(main) in line]
    if size == 6_001:
        assert len(page_warnings) == 1 and "6,000 characters" in page_warnings[0]
    else:
        assert page_warnings == []


def test_writing_warnings_go_to_both_preview_and_launch(rig, monkeypatch, capsys):
    main = writing_skill(rig.tmp, "Use short sentences.")
    invalid = main.with_name("old.md")
    invalid.write_text("---\nplace: typoo\n---\n", encoding="utf-8")
    notes_dir = rig.tmp / "notes"
    drafts_dir = notes_dir / "drafts"
    for name in ("old", "blogs", "applications"):
        (drafts_dir / name).mkdir(parents=True)
    (drafts_dir / "loose.md").touch()
    monkeypatch.setattr(handoffs, "notes_home", lambda cwd, **kw: notes_dir)
    monkeypatch.setenv("MOXI_LAUNCHER_CACHE_HOME", str(rig.tmp / "cache"))
    starts.stand_in(monkeypatch, starts.ignored)
    args = ["--harness", "claude", "--target", "terminal", "--cwd", str(rig.work),
            "--off-posture", "--writing-skill", str(main.parent)]
    for verb in ("preview", "run"):
        code = cli.main([verb, *args])
        warnings = capsys.readouterr().err.splitlines()
        assert code == 0, warnings
        assert f"warning: writes in my name: can't read the place line in {invalid}" in warnings
        assert "warning: writes in my name: no page covers drafts/blogs, drafts/old" in warnings
    assert cli.main(["preview", *args[:-2]]) == 0
    assert "writes in my name" not in capsys.readouterr().err


@pytest.mark.parametrize("harness", ["codex", "opencode"])
def test_a_launch_without_the_host_names_the_main_page(rig, monkeypatch, harness):
    monkeypatch.setattr(presets, "_host_installed", lambda: False)
    monkeypatch.setattr(presets, "_opencode_host_installed", lambda: False)
    main = writing_skill(rig.tmp, "Use short sentences.")
    got = api.preview(launch_request(rig, harness, writing_skill=str(main.parent)))
    assert not got.expects_writing_main
    assert any("need turns' host" in line and str(main) in line for line in got.warnings)


@pytest.mark.parametrize("harness", ["grok", "muse", "pi"])
def test_terminal_launches_that_only_give_the_main_page_say_so(
        rig, monkeypatch, named_writing_terminal, harness):
    main = writing_skill(rig.tmp, "Use short sentences.")
    real = compose.context
    monkeypatch.setattr(compose, "context", lambda *args, **kw: replace(
        real(*args, **kw), windows=True))
    asked = {"identity": "writer"} if harness != "pi" else {}
    got = api.preview(launch_request(rig, harness, target="terminal",
                                     writing_skill=str(main.parent), **asked))
    assert got.expects_writing_main
    assert any("writing rules at startup only" in line for line in got.warnings)


def test_codex_previews_the_kept_answer_and_records_what_it_gives_at_each_start(rig, held):
    main = writing_skill(rig.tmp, "Whole writing page.")
    request = launch_request(rig, "codex", writing_skill=str(main.parent),
                             instructions="Follow the brief.")
    composition = api.preview(request)
    parts = parts_of(request, composition)
    part = parts[start_preview.NAME_NOTE]
    assert part.kept
    # The instructions went to the host; the row keeps the block and the writing page.
    assert parts[start_preview.HOSTED_NOTE].text == "Follow the brief.\n"
    assert "Follow the brief." not in part.text and "Whole writing page." in part.text
    with closing(store.connect()) as conn:
        row = row_of(composition, conn)
        assert row.values[skills.WRITING_GIVEN] is False
        assert listen_codex.answer(start_event(row)) == [turns.KeptText(part.text)]
        assert store.get(conn, row.request_id).values[skills.WRITING_GIVEN] is True
        main.write_text("x" * 6_001, encoding="utf-8")
        [answer] = listen_codex.answer(start_event(row))
        assert "Follow the brief." not in answer.text and str(main) in answer.text
        assert "xx" not in answer.text
        assert store.get(conn, row.request_id).values[skills.WRITING_GIVEN] is False


def test_codex_preserves_the_childs_kept_text_and_the_seats_share(rig, monkeypatch):
    config_dir = rig.tmp / "turns-conf"
    (config_dir / "turns").mkdir(parents=True)
    other = rig.tmp / "other.md"
    other.write_text("Another start entry.", encoding="utf-8")
    (config_dir / "turns" / "config.toml").write_text(
        f'[start]\norder = [{toml_string(other)}, "launcher"]\nlimit_chars = 3300\n',
        encoding="utf-8")
    monkeypatch.setenv("MOXI_TURNS_CONFIG_HOME", str(config_dir))
    main = writing_skill(rig.tmp, "w" * 1_800)
    request = launch_request(rig, "codex", writing_skill=str(main.parent),
                             instructions="s" * 240)
    got = api.preview(request)
    assert "w" * 1_800 in got.writing_start
    other_chars = sum(entry.share for entry in got.start_plan.entries if entry.name != "launcher")
    assert f"writes in my name: Codex has {other_chars:,} characters for other start entries." \
        in got.warnings
    # The seat's 240 characters are no longer in the row, so the child's text is that
    # much longer (with the blank line that joined them) for the page still not to fit.
    child_text = "c" * 942
    child = children.Child("helper", {"name": "helper", "parent_instructions": child_text},
                           children.USER)
    monkeypatch.setattr(presets, "_children_on", lambda *args, **kw: (child,))
    got = api.preview(request)
    # The seat's instructions went to the host; the row keeps the block and the rules.
    assert got.instructions_file.text == "s" * 240 + "\n"
    assert "s" * 240 not in got.writing_start and str(main) in got.writing_start
    assert "w" * 1_800 not in got.writing_start
    assert any("doesn't fit" in line and str(main) in line for line in got.warnings)
    entry = next(entry for entry in got.start_plan.entries if entry.name == "launcher")
    assert entry.kept_chars == len(got.writing_start) + 2 + len(child_text)


@pytest.mark.parametrize("harness", ["codex", "copilot"])
def test_an_acp_seat_is_its_instructions_file_and_its_start_row(rig, held, harness):
    request = launch_request(rig, harness, target="acp", instructions="Look around.",
                             posture="go")
    composition = api.preview(request)
    api._make_files(composition)
    parts = parts_of(request, composition)
    written = Path(composition.instructions_file.path).read_text(encoding="utf-8")
    assert parts["its name and instructions"].text == written
    conn = store.connect()
    try:
        row = row_of(composition, conn)
    finally:
        conn.close()
    lines = parts["its session id"]
    assert (lines.route, lines.text) == ("start-list", listen_codex.answer(start_event(row)))
    assert start_preview.NO_SESSION_ID in lines.text


def test_an_opencode_seat(rig):
    # A short name: its folder is in the options file's path, which Windows holds to 260.
    request = launch_request(rig, "opencode", target="terminal", instructions="Be brief.",
                             posture="go")
    composition = api.preview(request)
    assert composition.mode == "host" and composition.options_file is not None
    api._make_files(composition)
    written = Path(composition.instructions_file.path).read_text(encoding="utf-8")
    assert parts_of(request, composition)["its name and instructions"].text == written


def test_a_tool_behind_comms_terminal_wrapper_reads_its_instructions_file(
        rig, monkeypatch):
    # A named session is refused on a system it was never tried on; the text is the same.
    monkeypatch.setitem(named_terminal.SEEN_ON, "grok", (sys.platform,))
    request = launch_request(rig, "grok", target="terminal", identity="gk",
                             instructions="Be brief.")
    composition = api.preview(request)
    assert named_terminal.runs_named("grok", composition.values)
    api._make_files(composition)
    written = Path(composition.instructions_file.path).read_text(encoding="utf-8")
    parts = parts_of(request, composition)
    assert parts["its name and instructions"].text == written
    assert "its session id" not in parts


def test_a_first_turn_file_is_no_start_text(rig):
    request = launch_request(rig, "pi")
    composition = api.preview(request)
    assert composition.launch_start.seat_text == composition.prompt_file.text
    assert "Go." not in composition.launch_start.seat_text
    assert "seat_text" not in repr(composition.launch_start)
    assert "launch_start" not in repr(composition)


# -- the handoff lines -------------------------------------------------------------------


def launch_start(**over) -> LaunchStart:
    fields = {"seat_text": "", "identity": None, "scope": None, "project_key": None,
              "preset_kind": "seat", "preset_name": "lead", "posture": "",
              "composed_mode": "interactive", "is_fork": False, "start_list_reached": True}
    return LaunchStart(**{**fields, **over})


def preview_of(start: LaunchStart, *, harness="claude", cwd="/work", env=None, **settings):
    settings = {"cwd": cwd, "target": "terminal", **settings,
                start_preview.SETTING: start}
    return start_preview.preview(turns.PreviewRequest(
        harness, cwd, settings=settings, env=dict(os.environ if env is None else env)))


def note_text(parts, note: str) -> str | None:
    return next((p.text for p in parts or () if p.note == note), None)


def write_handoff(key: str, date: str) -> Path:
    where = handoffs.own_handoffs_dir()
    path = where / handoffs.file_name(key, date)
    path.write_text(f"# {key}\n", encoding="utf-8")
    return path


def real_lines(start: LaunchStart, *, target="terminal", fork_of=None, handoff=None,
               **env) -> str | None:
    """`listen_handoff.answer` for a launch of `start`, its row written as a launch writes
    it."""
    conn = store.connect()
    try:
        row = store.insert(
            conn, request_id="h1", by="ann", harness="claude", target=target, cwd="/work",
            values={"mode": "interactive"}, argv=["claude"],
            env={listeners.REQUEST_ENV: "h1"}, posture="", preset_kind=start.preset_kind,
            preset_name=start.preset_name, project_key=start.project_key,
            identity=start.identity, scope=start.scope, fork_of=fork_of, session_id=SID,
            handoff_path=handoff, handoff_key=handoffs.key_of_row(start)).row
    finally:
        conn.close()
    return listen_handoff.answer(start_event(row, session_id=SID, **env))


def test_the_pointer_to_a_waiting_handoff_is_the_starts(held):
    path = write_handoff("lead", "2026-11-07")
    shown = note_text(preview_of(launch_start()), "waiting handoffs")
    assert shown == real_lines(launch_start()) and str(path) in shown


def test_no_handoff_gives_no_lines(held):
    assert note_text(preview_of(launch_start()), "waiting handoffs") is None
    assert real_lines(launch_start()) is None


def test_a_taken_handoff_is_not_pointed_to(held):
    path = write_handoff("lead", "2026-11-07")
    handoffs.take(path, key="lead")
    assert note_text(preview_of(launch_start()), "waiting handoffs") is None
    assert real_lines(launch_start()) is None


def test_the_handoff_given_to_this_launch_counts_as_picked(held):
    older = write_handoff("lead", "2026-11-06")
    given = write_handoff("lead", "2026-11-07")
    handoffs.take(older, key="lead")
    # Not given, it waits.
    assert str(given) in note_text(preview_of(launch_start()), "waiting handoffs")
    shown = note_text(preview_of(launch_start(), handoff=str(given)), "waiting handoffs")
    assert shown is None and real_lines(launch_start(), handoff=str(given)) is None


def test_the_start_count_shows_only_the_seats_own_pointer(held):
    date = "2026-11-07"
    own = write_handoff("lead", date)
    write_handoff("planner", date)
    expected = handoffs.pointer(handoffs.Handoff(own, date, 1))
    assert note_text(preview_of(launch_start()), "waiting handoffs") == expected
    assert real_lines(launch_start()) == expected


@pytest.mark.parametrize("start", [launch_start(), launch_start(preset_kind=None,
                                                               preset_name=None)])
def test_the_start_count_leaves_out_handoffs_waiting_for_other_seats(held, start):
    write_handoff("planner", "2026-11-07")
    assert note_text(preview_of(start), "waiting handoffs") is None
    assert real_lines(start) is None


@pytest.mark.parametrize("how", ["headless", "fork", "relaunch"])
def test_a_headless_launch_a_fork_and_a_relaunch_get_no_lines(held, how):
    write_handoff("lead", "2026-11-07")
    start = launch_start(is_fork=how == "fork")
    env = {**os.environ, **({listeners.RELAUNCH_ENV: "run-1"} if how == "relaunch" else {})}
    target = "headless" if how == "headless" else "terminal"
    assert note_text(preview_of(start, env=env, target=target), "waiting handoffs") is None
    assert real_lines(start, target=target, fork_of=SID if how == "fork" else None,
                      **({listeners.RELAUNCH_ENV: "run-1"} if how == "relaunch" else {})) \
        is None


def test_a_bad_key_is_not_logged_again(held, caplog):
    write_handoff("lead", "2026-11-07")
    caplog.set_level("DEBUG")
    parts = preview_of(launch_start(identity="no good"))
    assert note_text(parts, "waiting handoffs") is None
    assert not [r for r in caplog.records if r.name.startswith("moxi.launcher")]


# -- the launch log ---------------------------------------------------------------------


def test_with_no_launch_log_nothing_was_picked_and_none_is_made():
    path = write_handoff("lead", "2026-11-07")
    assert str(path) in note_text(preview_of(launch_start()), "waiting handoffs")
    assert not store.path().exists()


@pytest.mark.parametrize("is_empty", [True, False])
def test_an_empty_or_unversioned_log_picked_nothing(is_empty):
    path = write_handoff("lead", "2026-11-07")
    db = store.path()
    db.parent.mkdir(parents=True, exist_ok=True)
    if is_empty:
        db.touch()
    else:
        with closing(sqlite3.connect(db)) as conn:
            conn.execute("CREATE TABLE earlier (entry TEXT)")
    before = db.read_bytes()
    assert str(path) in note_text(preview_of(launch_start()), "waiting handoffs")
    assert db.read_bytes() == before


def test_an_older_log_is_read_as_it_is_and_keeps_its_version_and_bytes():
    path = write_handoff("lead", "2026-11-07")
    db = store.path()
    db.parent.mkdir(parents=True, exist_ok=True)
    old_conn = sqlite3.connect(db)
    old_conn.executescript((TESTS / "launcher_v1.sql").read_text(encoding="utf-8"))
    old_conn.execute("INSERT INTO picks (path, key, how, at) VALUES (?, 'lead', 'shown', ?)",
                (str(path), "2026-11-07T10:00:00.000000Z"))
    old_conn.commit()
    old_conn.close()
    before = db.read_bytes()
    version = sqlite3.connect(db).execute("PRAGMA user_version").fetchone()[0]
    assert version == 1
    assert note_text(preview_of(launch_start()), "waiting handoffs") is None
    assert db.read_bytes() == before
    assert sqlite3.connect(db).execute("PRAGMA user_version").fetchone()[0] == 1


def test_a_log_of_a_newer_launcher_raises():
    write_handoff("lead", "2026-11-07")
    store.connect().close()
    newer_conn = sqlite3.connect(store.path())
    newer_conn.execute(f"PRAGMA user_version = {len(store.STEPS) + 1}")
    newer_conn.commit()
    newer_conn.close()
    with pytest.raises(core_store.StoreTooNew):
        preview_of(launch_start())


def test_a_broken_log_raises():
    write_handoff("lead", "2026-11-07")
    store.path().parent.mkdir(parents=True, exist_ok=True)
    store.path().write_bytes(b"not a database, " * 64)
    with pytest.raises(sqlite3.DatabaseError):
        preview_of(launch_start())


@pytest.mark.parametrize("version", [1, len(store.STEPS)])
@pytest.mark.parametrize("missing", ["launches", "picks"])
def test_a_versioned_log_missing_a_required_table_has_an_unknown_count(
        rig, real_start_count, version, missing):
    write_handoff("lead", "2026-11-07")
    db = store.path()
    db.parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(db)) as conn:
        conn.executescript((TESTS / "launcher_v1.sql").read_text(encoding="utf-8"))
        conn.execute(f"DROP TABLE {missing}")
        conn.execute(f"PRAGMA user_version = {version}")
    before = db.read_bytes()
    request = launch_request(rig, "claude", target="terminal")
    cost = api.start_count(request, api.preview(request)).cost()
    assert cost.reached
    [row] = [row for row in cost.rows
             if row.name == "launcher" and row.route == "start-list"]
    assert not row.is_known and row.reason == "its preview raised DatabaseError"
    assert db.read_bytes() == before


def test_a_log_locked_past_a_second_raises_busy():
    write_handoff("lead", "2026-11-07")
    store.connect().close()
    holder_conn = sqlite3.connect(store.path(), isolation_level=None)
    holder_conn.execute("PRAGMA journal_mode = DELETE")
    holder_conn.execute("BEGIN EXCLUSIVE")
    try:
        started = time.monotonic()
        with pytest.raises(store.Busy):
            preview_of(launch_start())
        waited_s = time.monotonic() - started
    finally:
        holder_conn.execute("ROLLBACK")
        holder_conn.close()
    assert start_preview.LOG_WAIT_S * 0.9 <= waited_s < start_preview.LOG_WAIT_S + 5


# -- the helpers -------------------------------------------------------------------------


class Closed:
    def close(self):
        pass


def real_children_start(monkeypatch, kids):
    row = SimpleNamespace(values={"children": kids})
    monkeypatch.setattr(listeners, "open_store", lambda: Closed())
    monkeypatch.setattr(listeners, "claim", lambda _event, _conn: row)
    return listen_children.start(SimpleNamespace(event="start", env={}))


KIDS = {
    "instructions": [{"name": "sub", "trigger": "prompt-submit",
                      "parent_instructions": "Answer now."},
                     {"name": "two", "parent_instructions": "Use recall."}],
    "lines": [{"name": "manual", "trigger": "none"},
              {"name": "asked", "trigger": "none", "report": {"to": "parent"}}],
    "both": [{"name": "sub", "parent_instructions": "Answer now."},
             {"name": "manual", "trigger": "none"}],
    "neither": [{"name": "sub", "trigger": "prompt-submit"}],
}


@pytest.mark.parametrize("case", sorted(KIDS))
def test_the_helpers_parts_are_the_start_rows(monkeypatch, case):
    kids = KIDS[case]
    parts = preview_of(launch_start(preset_kind=None, preset_name=None), children=kids)
    kept = next((p for p in parts or () if p.note == "its helpers' instructions"), None)
    lines = note_text(parts, "the helpers it can start")
    real = real_children_start(monkeypatch, kids)
    if real is None:
        assert kept is None and lines is None
        return
    real = real if isinstance(real, list) else [real]
    if kept is not None:
        assert kept.kept and real[0] == turns.KeptText(kept.text)
        real = real[1:]
    assert real == ([lines] if lines is not None else [])


# -- the skill ---------------------------------------------------------------------------


SKILL = ("---\nname: moxi-handoff\ndescription: Write a handoff for the next session.\n"
         "---\n\n# Handoff\n")


def place_skill(skills_dir: Path, text: str = SKILL) -> Path:
    path = skills_dir / start_preview.SKILL / start_preview.SKILL_FILE
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


def skills_dir_of(harness: str) -> Path:
    table, _ = place.harnesses(env=dict(os.environ))
    return table[harness].skills


def skill_of(harness="claude", env=None, **settings) -> str | None:
    return note_text(preview_of(launch_start(), harness=harness, env=env, **settings),
                     "a skill's name and line")


@pytest.mark.parametrize("harness", ["claude", "codex"])
def test_the_skill_placed_for_the_tool_gives_its_line(harness):
    assert skill_of(harness) is None
    place_skill(skills_dir_of(harness))
    assert skill_of(harness) == "- moxi-handoff: Write a handoff for the next session."
    [part] = [p for p in preview_of(launch_start(), harness=harness) if p.kind == "skill"]
    assert part.route == "start-list" and part.if_off == ""


def test_the_skill_placed_for_another_tool_gives_nothing():
    place_skill(skills_dir_of("codex"))
    assert skill_of("claude") is None


def test_standalone_codex_counts_its_skill_with_a_broken_launch_log(
        rig, real_start_count, monkeypatch):
    monkeypatch.setattr(presets, "_host_installed", lambda: False)
    place_skill(skills_dir_of("codex"))
    write_handoff("lead", "2026-11-07")
    store.path().parent.mkdir(parents=True, exist_ok=True)
    store.path().write_bytes(b"not a database, " * 64)
    request = launch_request(rig, "codex", target="terminal")
    cost = api.start_count(request, api.preview(request)).cost()
    assert not cost.reached
    [row] = [row for row in cost.rows if row.name == "launcher" and row.kind == "skill"]
    assert row.is_known and row.tokens > 0


def test_the_placed_files_own_words_are_read():
    place_skill(skills_dir_of("claude"), "---\nname: moxi-handoff\ndescription: Other "
                                         "words.\nlicense: MIT\n---\n")
    assert skill_of("claude") == "- moxi-handoff: Other words."


def test_the_packages_own_skill_reads_as_one_line_each():
    shipped = (Path(start_preview.__file__).parent / "skills" / start_preview.SKILL
               / start_preview.SKILL_FILE).read_text(encoding="utf-8")
    line = start_preview.skill_line(shipped)
    assert line.startswith("- moxi-handoff: Write a handoff, the short file")


@pytest.mark.parametrize("switch", [None, "OPENCODE_DISABLE_CLAUDE_CODE",
                                    "OPENCODE_DISABLE_CLAUDE_CODE_SKILLS",
                                    "OPENCODE_DISABLE_EXTERNAL_SKILLS"])
@pytest.mark.parametrize("value", ["1", "true", "0"])
def test_opencode_reads_claude_codes_skills_dir_unless_switched_off(switch, value):
    place_skill(Path(os.environ["HOME"]) / ".claude" / "skills")
    env = {**os.environ, **({switch: value} if switch else {})}
    off = switch is not None and value != "0"
    assert (skill_of("opencode", env=env) is None) == off


@pytest.mark.parametrize("skills, kept", [(["moxi-handoff"], True), (["other"], False),
                                          ("moxi-handoff", True), ([], True)])
def test_the_skills_setting_keeps_the_skill_or_not(skills, kept):
    place_skill(skills_dir_of("claude"))
    assert (skill_of("claude", skills=skills) is not None) == kept


@pytest.mark.parametrize("text", [
    "no front matter\n",
    "---\nname: moxi-handoff\n",
    "---\nname: moxi-handoff\n---\n",
    "---\nname: moxi-handoff\ndescription: >\n  folded words\n---\n",
    "---\nname: moxi-handoff\ndescription: \"quoted\"\n---\n",
    "---\nname: moxi-handoff\ndescription: two\n  lines\n---\n",
    "---\nname: moxi-handoff\ndescription: a # comment\n---\n",
])
def test_a_broken_skill_file_raises(text):
    place_skill(skills_dir_of("claude"), text)
    with pytest.raises(ValueError):
        preview_of(launch_start())


# -- what the preview needs --------------------------------------------------------------


def test_without_a_launch_start_the_preview_raises_lookup_error():
    with pytest.raises(LookupError):
        start_preview.preview(turns.PreviewRequest("claude", "/work", settings={}))


def test_with_no_text_the_preview_gives_none():
    assert preview_of(launch_start(preset_kind=None, preset_name=None)) is None


def test_with_a_turns_too_old_the_preview_gives_none(monkeypatch):
    real = modules.load
    monkeypatch.setattr(modules, "load", lambda name, *, interface=None: (
        SimpleNamespace(ok=False, api=None) if name == "turns" and interface == 17
        else real(name, interface=interface)))
    assert preview_of(launch_start(seat_text="x")) is None


def test_the_entry_is_installed_and_turns_finds_it(rig):
    entries = {ep.name: ep.target for ep in modules.extensions("moxi.turns.start_previews")}
    assert entries.get("launcher") == "moxi_launcher.start_preview:preview"
    request = launch_request(rig, "claude", instructions="Lead.")
    composition = api.preview(request)
    found = turns.start_parts(start_count.preview_request(turns, request, composition))
    cost = turns.start_cost(found)
    rows = [row for row in cost.rows if row.name == "launcher"]
    assert rows and all(row.is_known for row in rows)
    # Without a LaunchStart the launcher's row is unknown and the others are as before.
    asked = start_count.preview_request(turns, request, composition)
    bare = replace(asked, settings={k: v for k, v in asked.settings.items()
                                    if k != start_preview.SETTING})
    without = turns.start_cost(turns.start_parts(bare))
    [unknown] = [row for row in without.rows if row.name == "launcher"]
    assert not unknown.is_known and unknown.reason == "its preview raised LookupError"
    assert [row for row in without.rows if row.name != "launcher"] == [
        row for row in cost.rows if row.name != "launcher"]


def test_the_module_imports_the_standard_library_alone():
    code = ("import sys; before = set(sys.modules); import moxi_launcher.start_preview; "
            "import json; print(json.dumps(sorted(set(sys.modules) - before)))")
    done = subprocess.run([sys.executable, "-I", "-c", code], capture_output=True,
                          text=True, timeout=60, check=True)
    loaded = json.loads(done.stdout)
    outside = [name for name in loaded
               if name.split(".")[0] not in sys.stdlib_module_names
               and name not in ("moxi_launcher", "moxi_launcher.start_preview")]
    assert outside == []


def test_a_launch_starts_with_the_same_parts_after_a_count(rig, real_start_count):
    """The count leaves the composition as it was: the same request composes the same
    run file after a count."""
    request = launch_request(rig, "claude", instructions="Lead.")
    composition = api.preview(request)
    assert api.start_count(request, composition).cost() is not None
    again = api.preview(request)
    assert again.prompt_file == composition.prompt_file
    assert replace(again, launch_start=None) == replace(composition, launch_start=None)
