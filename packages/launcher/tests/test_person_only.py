"""Agents, presets, replays and the page start Antigravity as they start any harness."""

from __future__ import annotations

import os
from pathlib import Path
from types import SimpleNamespace

import pytest
from moxi import terminal

from moxi_launcher import api, catalog, job, pagehandlers, presets, store, targets
from moxi_launcher.api import LaunchRequest, ReplayRequest
from moxi_launcher.presets import Preset, Request

from test_presets import NONE, write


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


@pytest.fixture
def an_agent(monkeypatch):
    """The launch comes from an agent's shell: no person at the keyboard."""
    monkeypatch.setattr(terminal, "keyboard", lambda: False)
    monkeypatch.setattr(terminal, "agent", lambda: "claude")


def request(work: Path, rid: str = "r1", **more) -> LaunchRequest:
    values = {"harness": "antigravity", "target": "terminal", **more.pop("typed", {})}
    return LaunchRequest(typed=values, cwd=str(work), request_id=rid, actor="ann", **more)


def row(rid: str = "r1") -> store.LaunchRow:
    conn = store.connect(create=False)
    try:
        return store.get(conn, rid)
    finally:
        conn.close()


def started(result, seen, agy: Path) -> bool:
    """Whether the launch started bare agy once, with `exec` on Linux and macOS."""
    [(kind, command, started_argv, _)] = seen
    return (result.state == "started" and result.argv == ("agy",)
            and kind == "exec" and command == str(agy) and started_argv == ("agy",))


def test_no_shipped_catalog_has_a_person_only_field():
    for harness in catalog.HARNESSES:
        assert not hasattr(catalog.load(harness), "launched_by")


def test_a_preset_naming_the_harness_passes_check_and_saves():
    preset = Preset("seat", "pilot", {"harness": "antigravity"})
    assert presets.check_preset(preset, available=NONE) == []
    presets.save("seat", "pilot", {"harness": "antigravity"}, available=NONE)
    assert presets.read().seats["pilot"].harness == "antigravity"


def test_a_default_harness_passes_check_and_resolves(work):
    assert [found for found in presets.defaults_problems(
        {"harness": "antigravity"}, available=NONE) if found.level == presets.ERROR] == []
    found = presets.read(write('[defaults]\nharness = "antigravity"\n'))
    resolved = presets.resolve(Request(cwd=str(work)), presets=found, available=NONE)
    assert resolved.harness == "antigravity"


def test_a_preset_beside_a_typed_harness_resolves(work):
    found = presets.read(write('[seat.pilot]\nharness = "claude"\n'))
    resolved = presets.resolve(
        Request(seat="pilot", typed={"harness": "antigravity"}, cwd=str(work)),
        presets=found, available=NONE)
    assert resolved.harness == "antigravity"


def test_an_agent_s_typed_launch_starts_bare_agy(work, agy, no_exec, an_agent,
                                                  monkeypatch):
    monkeypatch.setattr(targets, "WINDOWS", False)
    result = api.launch(request(work))
    assert started(result, no_exec, agy)


def test_a_filled_launch_starts(work, agy, no_exec, an_agent, monkeypatch):
    monkeypatch.setattr(targets, "WINDOWS", False)
    result = api.launch(request(work, typed={"model": "gemini-3-pro"}, filled=("model",)))
    assert result.state == "started"
    assert no_exec[0][2] == ("agy", "--model", "gemini-3-pro")


def test_a_declared_seat_launch_starts(work, agy, no_exec, an_agent, monkeypatch):
    monkeypatch.setattr(targets, "WINDOWS", False)
    write('[seat.drafter]\nharness = "antigravity"\n')
    conn = store.connect()
    try:
        mark = store.add_declaration(conn, name="drafter", by="ann", owner="none",
                                     kind="lead", seat=False, new=True).declaration_id
    finally:
        conn.close()
    result = api.launch(LaunchRequest(seat="drafter", typed={"target": "terminal"},
                                      cwd=str(work), request_id="r1", actor="ann",
                                      declaration=mark))
    assert started(result, no_exec, agy)
    assert row("r1").declaration == mark


def test_a_replay_starts_again(work, agy, no_exec, monkeypatch):
    monkeypatch.setattr(targets, "WINDOWS", False)
    monkeypatch.setattr(terminal, "keyboard", lambda: True)
    monkeypatch.setattr(terminal, "agent", lambda: None)
    api.launch(request(work))
    monkeypatch.setattr(terminal, "keyboard", lambda: False)
    monkeypatch.setattr(terminal, "agent", lambda: "claude")
    replayed = api.launch(ReplayRequest(row("r1"), relaunch_of="r1", request_id="r2",
                                        actor="alice"))
    assert replayed.state == "started" and replayed.argv == ("agy",)
    assert row("r2").harness == "antigravity"


@pytest.mark.parametrize("typed", [
    {"target": "slot"},
    {"target": "terminal", "model": "gemini-3-pro"},
])
def test_the_page_preview_accepts_the_launch_shape(work, typed, agy, monkeypatch):
    monkeypatch.setattr(pagehandlers, "_available", lambda: lambda _: True)
    monkeypatch.setattr(targets.slots, "api", lambda: SimpleNamespace(
        supported=lambda: SimpleNamespace(ok=True, why=None)))
    body = {"values": {"harness": "antigravity", "cwd": str(work), **typed}}
    said = pagehandlers.previewed(body)
    assert said["refused"] == []


@pytest.mark.parametrize("part", ["seat", "filled"])
def test_the_page_launch_handler_starts_a_job_for_a_preset_or_filled_row(
        work, part, monkeypatch):
    jobs = []
    monkeypatch.setattr(pagehandlers, "_start_job", jobs.append)
    monkeypatch.setattr(pagehandlers, "_available", lambda: lambda _: True)
    write('[seat.pilot]\nharness = "antigravity"\n')
    body = {"values": {"harness": "antigravity", "target": "slot", "slot": "3",
                       "cwd": str(work)}}
    if part == "seat":
        body["seat"] = "pilot"
    else:
        body["values"]["model"] = "gemini-3-pro"
        body["filled"] = ["model"]
    answer = pagehandlers.launched({**body, "ticket": pagehandlers.ticket(body, "r1")[0]})
    assert not isinstance(answer, dict), answer
    assert jobs == ["r1"] and targets.request_file("r1").exists()


def test_the_page_form_offers_every_row_and_takes_a_preset():
    names = {item["name"] for item in pagehandlers.fields("antigravity", lambda _: True)}
    expected = {row.name for row in (*catalog.launcher(), *catalog.load("antigravity"))
                if row.settable}
    assert names == expected
    said = pagehandlers.form(harness="antigravity")
    assert said["refused"] is None
    write('[seat.pilot]\nharness = "antigravity"\n')
    preset = pagehandlers.form(seat="pilot", harness="antigravity")
    assert preset["refused"] is None


def test_a_request_file_with_or_without_the_page_mark_is_read(work):
    data = {"typed": {"harness": "antigravity", "target": "slot", "cwd": str(work)},
            "extra": [], "left_out": [], "filled": []}
    assert job.launch_request("r1", data).typed["harness"] == "antigravity"
    assert job.launch_request("r1", {**data, "via": "page"}).typed["harness"] == \
        "antigravity"


def test_a_page_job_under_an_agent_starts(work, agy, no_exec, an_agent, monkeypatch):
    monkeypatch.setattr(targets, "WINDOWS", False)
    page_request = job.launch_request("r1", {
        "via": "page", "typed": {"harness": "antigravity", "target": "terminal",
                                    "cwd": str(work)},
        "extra": [], "left_out": [], "filled": [],
    })
    result = api.launch(page_request)
    assert started(result, no_exec, agy)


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
def test_the_page_path_starts_with_no_person_at_the_keyboard(
        work, agy, no_exec, monkeypatch, windows):
    monkeypatch.setattr(targets, "WINDOWS", windows)
    monkeypatch.setattr(terminal, "keyboard", lambda: False)
    monkeypatch.setattr(terminal, "agent", lambda: None)
    result = api.launch(request(work))
    assert result.state == "started" and result.argv == ("agy",)
    assert no_exec[0][0] == ("child" if windows else "exec")
    assert no_exec[0][2] == ((str(agy),) if windows else ("agy",))


def test_the_job_launches_the_page_request(work, monkeypatch):
    path = job.write_request("r1", {
        "act": "launch", "request_id": "r1", "via": "page",
        "typed": {"harness": "antigravity", "target": "slot", "cwd": str(work)},
        "extra": [], "left_out": [], "filled": [],
    })
    monkeypatch.setattr(job, "placed", lambda request: SimpleNamespace(target="slot"))
    seen = []

    def launch(request):
        seen.append(request.typed["harness"])
        return SimpleNamespace(state="started")

    assert job.run_request("r1", launch=launch) == "started"
    assert seen == ["antigravity"] and not path.exists()
