"""The start line: its text for the record's test machines, no line without one, the row
turns asks, and the preview turns' start count asks."""

from __future__ import annotations

import importlib
import json
import logging
import os
import subprocess
import sys
from pathlib import Path

import pytest
from moxi import modules, paths
from moxi_machines import api

from moxi_remote import listeners, start

moxi_turns = modules.load("turns").api
turns_listeners = importlib.import_module("moxi_turns.listeners")
turns_startcost = importlib.import_module("moxi_turns.startcost")

RECORD = ('[machines.nas]\nos = "linux"\nroles = ["backup"]\n'
          '[machines.box-a]\nos = "linux"\nroles = ["test"]\n'
          '[machines.lab-pc]\nreach = "none"\nos = "windows"\nroles = ["test"]\n'
          '[machines.win-test]\nhost = "tester@win-test.example"\nos = "windows"\n'
          'shell = "powershell"\nroles = ["test"]\n')


def write_record(text: str) -> Path:
    path = paths.Layout("machines").config_file()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


def test_the_line_names_run_and_the_test_machines_reached_by_ssh():
    write_record(RECORD)
    line = start.start_line()
    assert line == start.LINE.format(names="box-a, win-test")
    assert "moxi remote run NAME -- <command>" in line
    assert "\n" not in line and len(line) < 520


def test_no_test_machine_reached_by_ssh_means_no_line():
    write_record("")
    assert start.start_line() is None
    write_record('[machines.nas]\nos = "linux"\nroles = ["backup"]\n'
                 '[machines.lab-pc]\nreach = "none"\nos = "windows"\nroles = ["test"]\n')
    assert start.start_line() is None


def test_an_unreadable_record_gives_no_line():
    write_record('[machines.box-a]\nos = "plan9"\n')
    assert start.start_line() is None


def test_past_the_most_named_the_rest_are_counted():
    write_record("".join(f'[machines.t-{index:02}]\nos = "linux"\nroles = ["test"]\n'
                         for index in range(start.MOST_NAMED + 3)))
    line = start.text(api.machines())
    assert f"t-{start.MOST_NAMED - 1:02} and 3 more)" in line
    assert f"t-{start.MOST_NAMED:02}" not in line


def test_the_row_is_registered_with_turns_and_answers_a_start():
    assert listeners.LISTENERS == ((("start",), "moxi_remote.start:answer"),)
    write_record(RECORD)
    registry = turns_listeners.load(order=("remote",), limit=0)
    assert [ls.module for ls in registry.listeners if ls.module == "remote"] == ["remote"]
    event = moxi_turns.SessionEvent("start", "claude", "me", env=dict(os.environ))
    assert turns_listeners.ask(registry, event, 10.0) == start.start_line()
    assert start.answer(moxi_turns.SessionEvent("start", "claude", "me", env={})) == (
        start.start_line())


# -- the preview turns' start count asks -------------------------------------------------

MANY_RECORD = "".join(f'[machines.t-{index:02}]\nos = "linux"\nroles = ["test"]\n'
                      for index in range(start.MOST_NAMED + 3))
NO_TEST_RECORD = ('[machines.nas]\nos = "linux"\nroles = ["backup"]\n'
                  '[machines.lab-pc]\nreach = "none"\nos = "windows"\nroles = ["test"]\n')
UNREADABLE_RECORD = '[machines.box-a]\nos = "plan9"\n'


def _request(env=None, cwd=None):
    return moxi_turns.PreviewRequest("claude", cwd or os.getcwd(),
                                     env=dict(os.environ) if env is None else env)


def _answered(env=None):
    """What the `start` row gives a start in `env` (this process's when None)."""
    return start.answer(moxi_turns.SessionEvent(
        "start", "claude", "me", env=dict(os.environ) if env is None else env))


@pytest.mark.parametrize("text", [RECORD, MANY_RECORD], ids=["tests", "past-named"])
def test_the_preview_gives_the_line_answer_gives(text):
    write_record(text)
    parts = start.preview(_request())
    assert len(parts) == 1
    part = parts[0]
    assert isinstance(part, moxi_turns.StartPart)
    assert part.text == _answered() == start.start_line()
    assert (part.kind, part.route, part.kept, part.most_chars, part.later_text) == (
        "text", "start-list", False, None, "")
    assert part.note == "how to run a check on a test machine"
    assert part.if_off == ("it won't know that moxi remote run does a check on a test "
                           "machine")


@pytest.mark.parametrize("text", ["", NO_TEST_RECORD, UNREADABLE_RECORD],
                         ids=["empty", "no-test-by-ssh", "unreadable"])
def test_where_the_row_gives_no_line_the_preview_gives_none(text):
    write_record(text)
    assert start.preview(_request()) is None
    assert _answered() is None


def test_the_preview_reads_the_record_of_the_requests_env(tmp_path):
    write_record(RECORD)
    other = {**os.environ, "MOXI_MACHINES_HOME": str(tmp_path / "elsewhere" / "machines")}
    path = paths.Layout("machines").config_file(other)
    path.parent.mkdir(parents=True)
    path.write_text('[machines.far-test]\nos = "macos"\nroles = ["test"]\n',
                    encoding="utf-8")
    part = start.preview(_request(other))[0]
    assert part.text == _answered(other) == start.LINE.format(names="far-test")
    # An empty environment reads this process's, as the row does.
    assert start.preview(_request({}))[0].text == _answered({}) == start.start_line()


def test_a_cwd_that_does_not_exist_gives_the_same_preview(tmp_path):
    write_record(RECORD)
    there = start.preview(_request())
    missing = start.preview(_request(cwd=str(tmp_path / "no" / "such" / "folder")))
    assert [(p.text, p.note, p.if_off) for p in missing] == [
        (p.text, p.note, p.if_off) for p in there]


def _tree(*roots: Path) -> dict[str, bytes | None]:
    """Every folder (None) and file (its bytes) under `roots`."""
    out: dict[str, bytes | None] = {}
    for root in roots:
        for path in [root, *root.rglob("*")] if root.exists() else []:
            out[str(path)] = None if path.is_dir() else path.read_bytes()
    return out


@pytest.fixture
def no_start(monkeypatch):
    """Starting a process raises."""
    def refused(*_args, **_kwargs):
        raise AssertionError("the preview started a process")

    monkeypatch.setattr(subprocess, "Popen", refused)
    for name in ("system", "popen", "posix_spawn", "posix_spawnp", "spawnv", "startfile"):
        if hasattr(os, name):
            monkeypatch.setattr(os, name, refused)


@pytest.mark.parametrize("text", [RECORD, UNREADABLE_RECORD, ""],
                         ids=["record", "unreadable", "empty"])
def test_the_preview_changes_nothing_logs_nothing_and_starts_nothing(
        no_start, caplog, tmp_path, text):
    write_record(text)
    roots = [tmp_path, Path(os.environ["MOXI_MACHINES_HOME"]),
             Path(os.environ["MOXI_REMOTE_HOME"])]
    before = _tree(*roots)
    with caplog.at_level(logging.DEBUG):
        found = start.preview(_request())
    assert (found is None) == (text != RECORD)
    assert caplog.records == []
    assert _tree(*roots) == before


def test_a_home_without_moxi_stays_empty(no_start, caplog, tmp_path):
    old = str(tmp_path / "home")
    bare = tmp_path / "bare"
    bare.mkdir()
    env = {}
    for key, value in os.environ.items():
        if value.startswith(old):
            env[key] = str(bare) + value[len(old):]
        elif not (key.startswith(("MOXI_", "XDG_")) and key.endswith(("_HOME", "_DIR"))):
            env[key] = value
    assert str(paths.Layout("machines").config_file(env)).startswith(str(bare))
    with caplog.at_level(logging.DEBUG):
        assert start.preview(_request(env)) is None
    assert caplog.records == []
    assert list(bare.iterdir()) == []


@pytest.mark.parametrize("name, interface", [
    ("nosuchmodule", 16),  # turns missing
    ("turns", 10 ** 6),  # a turns without the interface asked
])
def test_without_turns_at_its_interface_the_preview_gives_none(monkeypatch, name,
                                                               interface):
    write_record(RECORD)
    found = modules.load(name, interface=interface)
    assert not found.ok
    asked = []

    def load(module, *, interface=None):
        asked.append((module, interface))
        return found

    monkeypatch.setattr(modules, "load", load)
    assert start.preview(_request()) is None
    assert asked == [("turns", 16)]


def test_importing_start_loads_only_its_own_modules_and_the_standard_library():
    script = ("import json, sys\nbefore = set(sys.modules)\nimport moxi_remote.start\n"
              "print(json.dumps(sorted(set(sys.modules) - before)))\n")
    done = subprocess.run([sys.executable, "-I", "-c", script], capture_output=True,
                          text=True, timeout=60, check=True)
    loaded = json.loads(done.stdout)
    own = [name for name in loaded if name.split(".")[0] not in sys.stdlib_module_names]
    assert own == ["moxi_remote", "moxi_remote.start"]


@pytest.fixture
def only_remote(monkeypatch):
    """turns' listener and preview groups hold remote's own entries alone."""
    real = modules.extensions

    def extensions(group, **kwargs):
        found = real(group, **kwargs)
        if group in (turns_listeners.GROUP, turns_startcost.GROUP):
            return [ep for ep in found if ep.name == "remote"]
        return found

    monkeypatch.setattr(modules, "extensions", extensions)


def _turns_order(order):
    path = paths.Layout("turns").config_file()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(f"[start]\norder = {json.dumps(order)}\nlimit_chars = 0\n",
                    encoding="utf-8")


def test_the_installed_entry_is_in_turns_preview_group():
    ours = [ep for ep in modules.extensions(turns_startcost.GROUP) if ep.name == "remote"]
    assert [ep.target for ep in ours] == ["moxi_remote.start:preview"]
    assert ours[0].load() is start.preview


def test_turns_counts_the_line_on_the_start_list_and_none_off_it(only_remote):
    write_record(RECORD)
    _turns_order(["remote"])
    parts = moxi_turns.start_parts(_request())
    cost = moxi_turns.start_cost(parts)
    assert [(r.name, r.kind, r.route) for r in cost.rows] == [
        ("remote", "text", "start-list")]
    row = cost.rows[0]
    assert row.is_known and not row.is_off
    assert row.chars == len(_answered())
    assert row.note == start.NOTE
    assert row.if_off == start.IF_OFF
    off = moxi_turns.start_cost(parts, off=("remote",)).rows
    assert [(r.name, r.is_off, r.chars, r.uncut_chars) for r in off] == [
        ("remote", True, 0, len(_answered()))]


def test_turns_shipped_start_list_leaves_remote_out(only_remote):
    write_record(RECORD)
    assert "remote" not in turns_listeners.default_order()
    assert start.preview(_request()) is not None
    cost = moxi_turns.start_cost(moxi_turns.start_parts(_request()))
    assert [r.name for r in cost.rows if r.name == "remote"] == []
    assert "remote" in cost.unlisted
