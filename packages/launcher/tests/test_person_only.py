"""Every launcher path to a person-only harness stops except the person's two paths."""

from __future__ import annotations

import os
from pathlib import Path
from types import SimpleNamespace

import pytest
from moxi import terminal

from moxi_launcher import api, catalog, fence, job, pagehandlers, presets, store, targets
from moxi_launcher.api import LaunchRequest, ReplayRequest
from moxi_launcher.presets import Preset, Request

from test_presets import NONE, write


REASON = ("only you can start Antigravity: Google's consumer terms forbid agents, queues "
          "and scripts launching agy; run moxi launcher run --harness antigravity in your "
          "own terminal, or press launch on the launcher page")


@pytest.fixture
def work(tmp_path: Path) -> Path:
    path = tmp_path / "work"
    path.mkdir()
    return path


@pytest.fixture
def agy(tmp_path: Path, monkeypatch) -> Path:
    """The command lookup result; no platform searches PATH for a real executable."""
    path = tmp_path / "bin" / "agy.exe"
    monkeypatch.setattr(targets, "find", lambda command, env: str(path))
    return path


@pytest.fixture
def no_exec(monkeypatch):
    seen = []

    def execve(command, argv, env):
        seen.append(("exec", command, tuple(argv), env))

    class Child:
        pid = 12345

        def __init__(self, argv, env, cwd):
            seen.append(("child", argv[0], tuple(argv), env))

        def wait(self):
            return 0

    monkeypatch.setattr(targets, "_execve", execve)
    monkeypatch.setattr(targets, "_popen", Child)
    here = os.getcwd()
    yield seen
    os.chdir(here)


def request(work: Path, rid: str = "r1", **more) -> LaunchRequest:
    values = {"harness": "antigravity", "target": "terminal", **more.pop("typed", {})}
    return LaunchRequest(typed=values, cwd=str(work), request_id=rid, actor="ann", **more)


def nothing_written(rid: str = "r1") -> bool:
    if not store.path().exists():
        return not targets.runs_dir().exists()
    conn = store.connect(create=False)
    try:
        return store.get(conn, rid) is None and not targets.runs_dir().exists()
    finally:
        conn.close()


def refused(call, rid: str = "r1") -> fence.PersonOnly:
    with pytest.raises(fence.PersonOnly) as caught:
        call()
    error = caught.value
    assert error.code == "person-only" and error.exit_code == 3
    assert str(error) == REASON and nothing_written(rid)
    return error


def test_the_fence_is_catalog_data_and_has_the_one_person_only_refusal():
    assert fence.person_only("antigravity") and not fence.person_only("claude")
    refused(lambda: fence.refuse_person_only("antigravity"))
    assert fence.refuse_person_only("claude") is None


def test_a_preset_naming_the_harness_is_refused_by_check_and_set():
    preset = Preset("seat", "pilot", {"harness": "antigravity"})
    [problem] = presets.check_preset(preset, available=NONE)
    assert (problem.code, problem.exit_code, problem.level) == ("person-only", 3,
                                                               presets.ERROR)
    with pytest.raises(presets.Unsaved) as caught:
        presets.save("seat", "pilot", {"harness": "antigravity"}, available=NONE)
    assert caught.value.code == "person-only" and caught.value.exit_code == 3
    assert not presets.path().exists()


def test_a_person_only_default_is_refused_by_check_and_resolve(work):
    [problem] = [found for found in presets.defaults_problems(
        {"harness": "antigravity"}, available=NONE) if found.level == presets.ERROR]
    assert (problem.code, problem.exit_code) == ("person-only", 3)
    found = presets.read(write('[defaults]\nharness = "antigravity"\n'))
    refused(lambda: presets.resolve(Request(cwd=str(work)), presets=found, available=NONE))


def test_any_preset_on_a_typed_person_only_launch_is_refused(work):
    found = presets.read(write('[seat.pilot]\nharness = "claude"\n'))
    refused(lambda: presets.resolve(
        Request(seat="pilot", typed={"harness": "antigravity"}, cwd=str(work)),
        presets=found, available=NONE))


@pytest.mark.parametrize("part", ["filled", "declaration"])
def test_a_filled_or_declared_launch_is_refused_before_it_writes(work, monkeypatch, part):
    monkeypatch.setattr(terminal, "keyboard", lambda: True)
    monkeypatch.setattr(terminal, "agent", lambda: None)
    extra = {part: ("model",) if part == "filled" else "declaration-1"}
    refused(lambda: api.launch(request(work, **extra)))


def test_a_replay_request_is_refused_before_it_writes(monkeypatch):
    replay = ReplayRequest(row=SimpleNamespace(), request_id="r1")
    resolved = SimpleNamespace(harness="antigravity", target="terminal")
    monkeypatch.setattr(api, "_resolve", lambda request, env=None: resolved)
    refused(lambda: api.launch(replay))


@pytest.mark.parametrize("typed", [
    {"target": "headless"},
    {"brief": "start"},
])
def test_the_page_preview_refuses_a_target_or_row_outside_its_person_only_form(work, typed):
    body = {"values": {"harness": "antigravity", "cwd": str(work), **typed}}
    said = pagehandlers.previewed(body)
    assert [item["code"] for item in said["refused"]] == ["person-only"]
    assert nothing_written()


@pytest.mark.parametrize("part", ["seat", "brief", "filled"])
def test_the_page_launch_handler_refuses_a_preset_brief_or_filled_row(work, part):
    body = {"values": {"harness": "antigravity", "target": "slot", "cwd": str(work)}}
    if part == "seat":
        body["seat"] = "pilot"
    elif part == "brief":
        body["values"]["brief"] = "start"
    else:
        body["values"]["model"] = "gemini-3-pro"
        body["filled"] = ["model"]
    answer = pagehandlers.launched({**body, "ticket": pagehandlers.ticket(body, "r1")[0]})
    assert answer["refused"]["code"] == "person-only"
    assert not targets.request_file("r1").exists() and nothing_written()


def test_the_page_form_lists_only_place_target_harness_and_its_own_rows():
    own = {row.name for row in catalog.load("antigravity")}
    names = {item["name"] for item in pagehandlers.fields("antigravity", lambda _: True)}
    assert names == own | fence.PAGE_ROWS
    assert not names & {"brief", "handoff", "identity", "extra_flags", "posture"}
    said = pagehandlers.form(harness="antigravity")
    assert said["refused"] is None
    assert {row["name"] for row in said["rows"]} <= names
    preset = pagehandlers.form(seat="pilot", harness="antigravity")
    assert preset["refused"]["code"] == "person-only" and preset["rows"] == []


def test_a_page_request_file_without_the_page_mark_is_refused(work):
    data = {"typed": {"harness": "antigravity", "target": "slot", "cwd": str(work)},
            "extra": [], "left_out": [], "filled": []}
    refused(lambda: job.launch_request("r1", data))
    assert job.launch_request("r1", {**data, "via": "page"}).typed["harness"] == \
        "antigravity"


def test_a_marked_page_request_file_still_refuses_extra_flags(work):
    data = {"via": "page",
            "typed": {"harness": "antigravity", "target": "slot", "cwd": str(work)},
            "extra": ["--new-flag"], "left_out": [], "filled": []}
    refused(lambda: job.launch_request("r1", data))


def test_a_page_job_under_an_agent_is_refused_before_it_writes(work, monkeypatch):
    monkeypatch.setattr(terminal, "agent", lambda: "claude")
    page_request = job.launch_request("r1", {
        "via": "page", "typed": {"harness": "antigravity", "target": "terminal",
                                    "cwd": str(work)},
        "extra": [], "left_out": [], "filled": [],
    })
    refused(lambda: api.launch(page_request, page=True))


@pytest.mark.parametrize(("keyboard", "agent"), [(False, None), (True, "codex")])
def test_a_typed_launch_without_the_person_at_the_keyboard_is_refused(
        work, monkeypatch, keyboard, agent):
    monkeypatch.setattr(terminal, "keyboard", lambda: keyboard)
    monkeypatch.setattr(terminal, "agent", lambda: agent)
    refused(lambda: api.launch(request(work)))


@pytest.mark.parametrize("windows", [False, True], ids=["exec", "windows-child"])
def test_the_persons_typed_terminal_launch_composes_bare_agy(
        work, agy, no_exec, monkeypatch, windows):
    monkeypatch.setattr(targets, "WINDOWS", windows)
    monkeypatch.setattr(terminal, "keyboard", lambda: True)
    monkeypatch.setattr(terminal, "agent", lambda: None)
    result = api.launch(request(work))
    [(kind, command, started_argv, _)] = no_exec
    assert kind == ("child" if windows else "exec") and command == str(agy)
    assert started_argv == ((str(agy),) if windows else ("agy",))
    assert result.state == "started" and result.argv == ("agy",)


@pytest.mark.parametrize("windows", [False, True], ids=["exec", "windows-child"])
def test_the_page_path_uses_the_agent_test_in_place_of_the_keyboard_test(
        work, agy, no_exec, monkeypatch, windows):
    monkeypatch.setattr(targets, "WINDOWS", windows)
    monkeypatch.setattr(terminal, "keyboard", lambda: False)
    monkeypatch.setattr(terminal, "agent", lambda: None)
    result = api.launch(request(work), page=True)
    assert result.state == "started" and result.argv == ("agy",)
    assert no_exec[0][0] == ("child" if windows else "exec")
    assert no_exec[0][2] == ((str(agy),) if windows else ("agy",))


def test_the_job_passes_the_page_mark_to_the_launch(work, monkeypatch):
    path = job.write_request("r1", {
        "act": "launch", "request_id": "r1", "via": "page",
        "typed": {"harness": "antigravity", "target": "slot", "cwd": str(work)},
        "extra": [], "left_out": [], "filled": [],
    })
    monkeypatch.setattr(job, "placed", lambda request: SimpleNamespace(target="slot"))
    seen = []

    def launch(request, *, page=False):
        seen.append(page)
        return SimpleNamespace(state="started")

    assert job.run_request("r1", launch=launch) == "started"
    assert seen == [True] and not path.exists()
