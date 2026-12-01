"""The first install's start-list step: machines put on a turns start list the user set,
once per home, with turns' settings in the test's config root."""

from __future__ import annotations

import json
import subprocess
import sys
import types

from moxi import modules, paths

from machines_kit import short_lock_wait
from moxi_machines import module, setup


def turns_file():
    return paths.Layout("turns").config_file()


def write_order(order) -> None:
    path = turns_file()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(f"[start]\norder = {json.dumps(order)}\n", encoding="utf-8")


def order_now():
    from moxi import config

    found = modules.load("turns")
    return list(config.load("turns", config.schema_for(found))["start.order"])


def run():
    said = []
    code = setup.run(say=said.append)
    return code, said


def marker():
    path = setup.marker_path()
    return json.loads(path.read_text()) if path.exists() else None


def test_the_announcement_names_the_step_and_its_marker():
    assert module.SETUP == "moxi_machines.setup:setup"
    assert module.STORES["start-list"]["path"] == setup.MARKER_FILE
    assert module.STORES["start-list"]["rebuildable"] is False


def test_a_set_list_gains_machines_after_memory_once():
    write_order(["comms", "memory", "fleet"])
    assert run() == (0, ["machines: " + setup.ADDED_LINE])
    assert order_now() == ["comms", "memory", "machines", "fleet"]
    assert marker()["added"] is True
    write_order(["comms", "memory"])
    assert run() == (0, [])
    assert order_now() == ["comms", "memory"]


def test_a_set_list_without_memory_gains_machines_at_the_end():
    write_order(["comms", "/home/you/notes.md"])
    assert run()[0] == 0
    assert order_now() == ["comms", "/home/you/notes.md", "machines"]


def test_a_default_list_or_one_holding_machines_changes_nothing_and_writes_the_marker():
    assert run() == (0, [])
    assert not turns_file().exists() and marker()["added"] is False
    setup.marker_path().unlink()
    write_order(["machines", "comms"])
    before = turns_file().read_bytes()
    assert run() == (0, [])
    assert turns_file().read_bytes() == before and marker()["added"] is False


def test_turns_absent_changes_nothing_and_writes_the_marker(monkeypatch):
    write_order(["comms"])
    before = turns_file().read_bytes()
    real = modules.load
    monkeypatch.setattr(modules, "load", lambda name, **kw: (
        types.SimpleNamespace(state=modules.ABSENT, reason="not installed")
        if name == "turns" else real(name, **kw)))
    assert run() == (0, [])
    assert marker()["added"] is False
    assert turns_file().read_bytes() == before


def test_turns_config_failing_its_check_is_left_alone_and_tried_again():
    path = turns_file()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("[start]\norder = 5\n", encoding="utf-8")
    code, said = run()
    assert code == 0 and len(said) == 1
    assert "turns' config doesn't read" in said[0] and "moxi doctor turns" in said[0]
    assert path.read_text() == "[start]\norder = 5\n" and marker() is None
    write_order(["comms"])
    assert run()[0] == 0 and order_now() == ["comms", "machines"]


HOLD = ("import sys, time\nfrom moxi import files\n"
        "with files.lock(sys.argv[1]):\n    print('held', flush=True)\n    time.sleep(30)\n")


def test_a_write_that_fails_fails_setup_and_the_next_run_adds_it(monkeypatch):
    write_order(["comms"])
    short_lock_wait(monkeypatch)
    holder = subprocess.Popen([sys.executable, "-c", HOLD, f"{turns_file()}.lock"],
                              stdout=subprocess.PIPE, text=True)
    try:
        assert holder.stdout.readline() == "held\n"
        code, said = run()
    finally:
        holder.kill()
        holder.wait()
    assert code == 1 and "was not changed" in said[0] and marker() is None
    assert order_now() == ["comms"]
    assert run()[0] == 0 and order_now() == ["comms", "machines"]


def test_each_home_runs_the_step_once(tmp_path, monkeypatch):
    write_order(["comms"])
    assert run()[0] == 0
    home_a_marker = setup.marker_path()
    assert home_a_marker.exists()
    # The fence gives each module a home of its own; home B moves both modules'.
    for name in ("machines", "turns"):
        monkeypatch.setenv(f"MOXI_{name.upper()}_HOME", str(tmp_path / "home-b" / name))
    assert setup.marker_path() != home_a_marker and not setup.marker_path().exists()
    write_order(["comms"])
    assert run() == (0, ["machines: " + setup.ADDED_LINE])
    assert setup.marker_path().exists() and home_a_marker.exists()
    assert order_now() == ["comms", "machines"]
