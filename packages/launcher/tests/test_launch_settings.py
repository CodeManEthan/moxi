"""A launch's settings are read once, in one place, and what was read is judged, written
and used everywhere (`catalog.read_settings`). One table of cases runs through every place
that judges them: a launch, the page, `presets check`, a rotation entry, `queue add`, the
tick and a replay."""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

import pytest

import launcher_starts as starts
from launcher_fake_harness import Harness
from moxi import exit as codes
from moxi_dev.testing import toml_string
from moxi_launcher import (api, catalog, cli, pagehandlers, presets, queue_store, rotation,
                           store, tick)
from moxi_launcher.compose import claude, common
from moxi_launcher.api import LaunchRequest, ReplayRequest

SID = "0b6ff4a1-8f5e-4a8e-9c55-3d8f5a0f7b11"
KNOWN = {"apiKeyHelper": "helper"}
UNKNOWN = {"hooks": {}}
OFF = {"permissions": {"defaultMode": "plan"}}
CONTENTS = {"known": KNOWN, "unknown": UNKNOWN, "off": OFF}
SOURCES = ("typed", "preset", "defaults", "passed")
PATHS = ("absolute", "home", "relative", "missing")
CASES = [(source, path, content) for source in SOURCES for path in PATHS
         for content in (CONTENTS if path != "missing" else ("known",))]
#: The same cases where there is no launch yet, so nothing is typed.
EARLY = [case for case in CASES if case[0] != "typed"]


@pytest.fixture
def work(tmp_path, monkeypatch) -> Path:
    """The launch's folder. This process stands in another, whose file of the same name
    holds settings that would be judged otherwise."""
    home, work_dir, here = (tmp_path / name for name in ("home", "work", "here"))
    for made in (home, work_dir, here):
        made.mkdir(exist_ok=True)
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("USERPROFILE", str(home))
    monkeypatch.chdir(here)
    return work_dir


@pytest.fixture
def harness(tmp_path, monkeypatch) -> Harness:
    return Harness.on_path(tmp_path, monkeypatch)


def given(work: Path, path: str, content: str) -> str:
    """The settings file of one case, written where its name leads, as it is named."""
    other = OFF if content == "known" else KNOWN
    Path("given.json").write_text(json.dumps(other), encoding="utf-8")
    file = {"absolute": work.parent / "given.json", "home": Path.home() / "given.json",
            "relative": work / "given.json"}.get(path)
    if file is None:
        return str(work.parent / "nowhere.json")
    file.write_text(json.dumps(CONTENTS[content]), encoding="utf-8")
    return {"absolute": str(file), "home": "~/given.json", "relative": "given.json"}[path]


def write(source: str, value: str) -> None:
    """A presets file whose `project.p` a rotation entry runs, with `value` in `source`."""
    row = f"settings = {toml_string(value)}\n"
    passed = f'extra_flags = ["--settings", {toml_string(value)}]\n'
    file = presets.path()
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_text(
        "[defaults]\n" + (row if source == "defaults" else "")
        + '[project.p]\nharness = "claude"\n'
        + {"preset": row, "passed": passed}.get(source, "")
        + '[rotation.r]\nharness = "claude"\n', encoding="utf-8")


def request(work: Path, source: str, value: str, **more) -> LaunchRequest:
    write(source if source != "passed" else "", value)
    typed = {"brief": "Go.", **({"settings": value} if source == "typed" else {})}
    return LaunchRequest(project_preset="p", typed=typed, cwd=str(work), actor="ann",
                         extra=("--settings", value) if source == "passed" else (),
                         left_out=("identity",),
                         request_id="r1", session_id=SID, **more)


def launched(path: str, content: str) -> bool:
    return path != "missing" and content == "known"


@pytest.mark.parametrize(("source", "path", "content"), CASES)
def test_a_launch_judges_the_file_in_its_own_folder(work, source, path, content):
    asked = request(work, source, given(work, path, content))
    if launched(path, content):
        got = api.preview(asked)
        assert json.loads(got.settings_file.text)["apiKeyHelper"] == "helper"
        assert got.settings_file.path in got.argv
        return
    with pytest.raises(catalog.Refused) as caught:
        api.preview(asked)
    assert isinstance(caught.value, catalog.PostureKey) == (content == "off")


@pytest.mark.parametrize(("source", "path", "content"), CASES)
def test_the_page_gives_a_launchs_answer(work, harness, source, path, content):
    value = given(work, path, content)
    write(source if source != "passed" else "", value)
    # A seat, since a project preset draws a comms name.
    file = presets.path()
    file.write_text(file.read_text(encoding="utf-8").replace("[project.p]", "[seat.p]"),
                    encoding="utf-8")
    values = {"target": "headless", "cwd": str(work), "brief": "Go.",
              **({"settings": value} if source == "typed" else {}),
              **({"extra_flags": ["--settings", value]} if source == "passed" else {})}
    said = pagehandlers.previewed({"seat": "p", "values": values})
    assert bool(said["refused"]) != launched(path, content), said["refused"]


def early(path: str, content: str) -> str:
    """The answer where there is no launch yet."""
    if path in ("relative", "missing"):
        return "later"
    return "pass" if content == "known" else "refused"


@pytest.mark.parametrize(("source", "path", "content"), EARLY)
def test_the_check_of_the_file_judges_what_it_can_place(work, source, path, content):
    write(source, given(work, path, content))
    found = presets.check()
    levels = {"pass": [], "later": [presets.WARNING], "refused": [presets.ERROR]}
    assert [p.level for p in found] == levels[early(path, content)]
    if early(path, content) == "later":
        assert "judged at the launch" in found[0].problem


@pytest.mark.parametrize(("source", "path", "content"), EARLY)
def test_an_entry_the_queue_and_the_tick_agree(work, capsys, source, path, content):
    write(source, given(work, path, content))
    found = presets.read()
    [entry] = rotation.entries(found)
    expected = early(path, content)
    rows = rotation.off_posture_rows(found.projects["p"], found.defaults, "claude")
    assert bool(rows) == (expected == "refused")

    brief = work / "brief.md"
    brief.write_text("Fix the typo.\n", encoding="utf-8")
    add = ["queue", "add", "--brief-file", str(brief), "--harness", "claude",
           "--preset", "project.p", "--notify", "ann", "--id", "j"]
    code = cli.main(add)
    said = capsys.readouterr()
    assert (code == codes.OK) == (expected != "refused"), said.err
    assert ("judged at the launch" in said.out + said.err) == (expected == "later")
    if expected == "refused":
        # A job queued before its preset changed meets the same answer at the tick.
        write("", "")
        assert cli.main(add) == codes.OK
    conn = store.connect()
    try:
        [job] = queue_store.jobs(conn)
    finally:
        conn.close()
    assert tick.row_refused(job, entry, found) == (
        "preset" if expected == "refused" else None)


@pytest.mark.parametrize("kind", ["relaunch", "resume", "fork"])
@pytest.mark.parametrize(("source", "path", "content"), CASES)
def test_a_replay_reads_the_file_from_the_launchs_folder(
        work, harness, monkeypatch, kind, source, path, content):
    starts.stand_in(monkeypatch, lambda *args: None)
    here = os.getcwd()
    value = given(work, path if path != "missing" else "absolute", "known")
    api.launch(request(work, source, value, off_posture=False))
    os.chdir(here)
    if path == "missing":
        (work.parent / "given.json").unlink()
    else:
        given(work, path, content)
    conn = store.connect(create=False)
    try:
        row = store.get(conn, "r1")
    finally:
        conn.close()
    asked = ReplayRequest(row, request_id="r2", actor="ann", **{
        "relaunch": {"relaunch_of": "r1"}, "resume": {"resume_of": "r1", "session_id": SID},
        "fork": {"fork_of": SID, "target": "terminal"}}[kind])
    if path == "missing":
        with pytest.raises(common.Unreadable, match=r"given\.json"):
            api.preview(asked)
        return
    got = api.preview(asked)
    held = {} if got.settings_file is None else json.loads(got.settings_file.text)
    assert all(held.get(key) == value for key, value in CONTENTS[content].items()) == (
        content != "off")
    assert "permissions" not in held
    assert any("is kept as" in line for line in got.warnings) == (content == "unknown")
    assert any("left out" in line for line in got.warnings) == (content == "off")


# -- read once ----------------------------------------------------------------------------

#: The file whose opens `_count` counts, and the count.
_watched: dict[str, int] = {}


def _count(event: str, args: tuple) -> None:
    if event == "open" and _watched and str(args[0]) in _watched:
        _watched[str(args[0])] += 1


@pytest.fixture
def opens():
    """Counts every open of a named file in this process."""
    if not getattr(sys, "_moxi_settings_opens", False):
        sys.addaudithook(_count)
        sys._moxi_settings_opens = True
    yield _watched
    _watched.clear()


@pytest.mark.parametrize("source", SOURCES)
def test_a_launch_opens_its_settings_file_once(work, harness, monkeypatch, opens, source):
    starts.stand_in(monkeypatch, lambda *args: None)
    value = given(work, "absolute", "known")
    asked = request(work, source, value)
    opens[value] = 0
    api.launch(asked)
    assert opens[value] == 1


#: Every step of a launch after its settings are read, as (owner, name).
STEPS = [(presets, "_check_posture_rows"), (api, "_refuse_passed_words"), (api, "_check"),
         (api, "_named"), (api.compose, "build"), (api.compose, "context"),
         (claude, "compose"), (catalog, "refuse_passthrough"), (common, "settings_file"),
         (api, "_make_files"), (common, "write_settings"), (api, "_warnings")]


@pytest.mark.parametrize(("owner", "name"), STEPS, ids=[name for _, name in STEPS])
@pytest.mark.parametrize("source", SOURCES)
def test_a_file_changed_after_it_was_read_changes_nothing(
        work, harness, monkeypatch, source, owner, name):
    starts.stand_in(monkeypatch, lambda *args: None)
    value = given(work, "absolute", "known")
    asked = request(work, source, value)
    real_read, real_step = catalog.read_settings, getattr(owner, name)
    state = {"read": False, "swapped": False}

    def read(*args, **kw):
        found = real_read(*args, **kw)
        state["read"] = state["read"] or (found is not None and found.content is not None)
        return found

    def step(*args, **kw):
        if state["read"]:
            state["swapped"] = True
            Path(value).write_text(json.dumps(OFF), encoding="utf-8")
        return real_step(*args, **kw)

    monkeypatch.setattr(catalog, "read_settings", read)
    monkeypatch.setattr(owner, name, step)
    api.launch(asked)
    assert state["swapped"]
    conn = store.connect(create=False)
    try:
        argv = list(store.get(conn, "r1").argv)
    finally:
        conn.close()
    run_file = Path(argv[argv.index("--settings") + 1])
    written = json.loads(run_file.read_text(encoding="utf-8"))
    assert written["apiKeyHelper"] == "helper" and "permissions" not in written


# -- what the launch's word opens ---------------------------------------------------------


@pytest.mark.parametrize("source", SOURCES)
def test_the_launchs_word_opens_a_key_moxi_does_not_know_and_names_it(work, source):
    got = api.preview(request(work, source, given(work, "absolute", "unknown"),
                              off_posture=True))
    assert json.loads(got.settings_file.text)["hooks"] == {}
    assert any("hooks" in line for line in got.warnings)
    with pytest.raises(catalog.PostureKey):
        api.preview(request(work, source, given(work, "absolute", "off"),
                            off_posture=True))


def test_the_launchs_word_opens_a_presets_unknown_flag(work):
    file = presets.path()
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_text('[project.p]\nextra_flags = ["--brand-new"]\n', encoding="utf-8")
    asked = {"project_preset": "p", "cwd": str(work), "left_out": ("identity",)}
    with pytest.raises(catalog.UnjudgedFlag) as caught:
        api.preview(LaunchRequest(**asked))
    assert "preset project.p" in caught.value.problem
    got = api.preview(LaunchRequest(**asked, off_posture=True))
    assert "--brand-new" in got.argv
    assert any("--brand-new" in line for line in got.warnings)


@pytest.mark.parametrize("content", [None, "{not json", "[1, 2]"])
@pytest.mark.parametrize("source", SOURCES)
def test_settings_that_cannot_be_read_are_never_offered_the_launchs_word(
        work, source, content):
    path = work / "unread.json"
    if content is not None:
        path.write_text(content, encoding="utf-8")
    for word in (False, True):
        with pytest.raises(catalog.Refused) as caught:
            api.preview(request(work, source, str(path), off_posture=word))
        assert "unread.json" in caught.value.problem
        assert caught.value.hint == "fix the file, or leave --settings out"


@pytest.mark.parametrize("content", ["{not json", "[1, 2]"])
@pytest.mark.parametrize("source", ["preset", "defaults", "passed"])
def test_an_entry_and_the_queue_never_offer_the_word_for_settings_that_cannot_be_read(
        work, capsys, source, content):
    path = work / "unread.json"
    path.write_text(content, encoding="utf-8")
    for word in ("", "off_posture = true\n"):
        write(source, str(path))
        with presets.path().open("a", encoding="utf-8") as file:
            file.write('preset = "project.p"\n' + word)
        found = presets.read()
        [entry] = rotation.entries(found)
        [problem] = [one for one in rotation.check_entry(entry, found)
                     if one.level == presets.ERROR]
        assert problem.code == "settings-unread" and "unread.json" in problem.problem
        assert problem.hint == "fix the file, or leave --settings out"

    write(source, str(path))
    brief = work / "brief.md"
    brief.write_text("Fix the typo.\n", encoding="utf-8")
    assert cli.main(["queue", "add", "--brief-file", str(brief), "--harness", "claude",
                     "--preset", "project.p", "--notify", "ann"]) != codes.OK
    said = capsys.readouterr().err
    assert "unread.json" in said and "fix the file" in said and "posture" not in said
