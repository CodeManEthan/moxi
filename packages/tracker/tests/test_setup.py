"""The first install's start-list step: tracker put at the end of a turns start list the
person set, once per home, with turns' settings in the test's config root."""

from __future__ import annotations

import json
import subprocess
import sys
import types

from moxi import config, modules, paths
from moxi_tracker import module, setup


def turns_file():
    return paths.Layout("turns").config_file()


def write_order(order) -> None:
    path = turns_file()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(f"[start]\norder = {json.dumps(order)}\n", encoding="utf-8")


def order_now():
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
    assert module.SETUP == "moxi_tracker.setup:setup"
    store = module.STORES[setup.MARKER_STORE]
    assert store["path"] == setup.MARKER_FILE and store["root"] == "state"
    assert store["rebuildable"] is False
    assert setup.marker_path().parent == paths.Layout("tracker").state_dir()


def test_turns_ships_tracker_last_on_its_list():
    assert order_now()[-1] == "tracker"


def test_a_set_list_gains_tracker_at_its_end_once_and_says_how_to_take_it_off():
    write_order(["comms", "memory", "/home/you/notes.md"])
    assert run() == (0, ["tracker: " + setup.ADDED_LINE])
    assert "moxi config set turns start.order --remove tracker" in setup.ADDED_LINE
    assert order_now() == ["comms", "memory", "/home/you/notes.md", "tracker"]
    assert marker()["added"] is True
    # The list is the person's now: taking tracker off keeps it off.
    write_order(["comms", "memory"])
    assert run() == (0, [])
    assert order_now() == ["comms", "memory"]


def test_a_default_list_or_one_naming_tracker_changes_nothing_and_writes_the_marker():
    assert run() == (0, [])
    assert not turns_file().exists() and marker()["added"] is False
    setup.marker_path().unlink()
    write_order(["tracker", "comms"])
    before = turns_file().read_bytes()
    assert run() == (0, [])
    assert turns_file().read_bytes() == before and marker()["added"] is False


def test_a_list_the_person_emptied_stays_empty():
    write_order([])
    before = turns_file().read_bytes()
    assert run() == (0, [])
    assert turns_file().read_bytes() == before and order_now() == []
    assert marker()["added"] is False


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


def test_turns_that_does_not_load_is_left_alone_and_tried_again(monkeypatch):
    write_order(["comms"])
    real = modules.load
    with monkeypatch.context() as patch:
        patch.setattr(modules, "load", lambda name, **kw: (
            types.SimpleNamespace(state=modules.BROKEN, reason="its announcement fails")
            if name == "turns" else real(name, **kw)))
        code, said = run()
    assert code == 0 and len(said) == 1 and "its announcement fails" in said[0]
    assert marker() is None and order_now() == ["comms"]
    assert run()[0] == 0 and order_now() == ["comms", "tracker"]


def test_an_old_turns_with_its_default_list_is_left_alone_and_tried_again(monkeypatch):
    old = ["launcher", "comms", "notes", "directories", "memory", "machines", "fleet"]
    with monkeypatch.context() as patch:
        patch.setattr(setup, "_turns_order", lambda: (config.DEFAULT, old, None))
        assert run() == (0, ["tracker: " + setup.OLD_TURNS_LINE])
    assert "update turns" in setup.OLD_TURNS_LINE
    assert not turns_file().exists() and marker() is None
    # With turns updated, the next install finishes the step and changes nothing.
    assert run() == (0, [])
    assert not turns_file().exists() and marker()["added"] is False


def test_turns_config_failing_its_check_is_left_alone_and_tried_again():
    path = turns_file()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("[start]\norder = 5\n", encoding="utf-8")
    code, said = run()
    assert code == 0 and len(said) == 1
    assert "turns' config doesn't read" in said[0] and "moxi doctor turns" in said[0]
    assert path.read_text() == "[start]\norder = 5\n" and marker() is None
    write_order(["comms"])
    assert run()[0] == 0 and order_now() == ["comms", "tracker"]


HOLD = ("import sys, time\nfrom moxi import files\n"
        "with files.lock(sys.argv[1]):\n    print('held', flush=True)\n    time.sleep(30)\n")


def test_a_write_that_fails_fails_setup_and_the_next_run_adds_it(monkeypatch):
    write_order(["comms"])
    monkeypatch.setattr(config, "LOCK_TIMEOUT", 0.2)
    holder = subprocess.Popen([sys.executable, "-c", HOLD, f"{turns_file()}.lock"],
                              stdout=subprocess.PIPE, text=True)
    try:
        assert holder.stdout.readline() == "held\n"
        code, said = run()
    finally:
        holder.kill()
        holder.wait()
        holder.stdout.close()
    assert code == 1 and "was not changed" in said[0] and marker() is None
    assert order_now() == ["comms"]
    assert run()[0] == 0 and order_now() == ["comms", "tracker"]


def test_each_home_runs_the_step_once(tmp_path, monkeypatch):
    write_order(["comms"])
    assert run()[0] == 0
    home_a_marker = setup.marker_path()
    assert home_a_marker.exists()
    # The fence gives each module a home of its own; home B moves both modules'.
    for name in ("tracker", "turns"):
        monkeypatch.setenv(f"MOXI_{name.upper()}_HOME", str(tmp_path / "home-b" / name))
    assert setup.marker_path() != home_a_marker and not setup.marker_path().exists()
    write_order(["comms"])
    assert run() == (0, ["tracker: " + setup.ADDED_LINE])
    assert setup.marker_path().exists() and home_a_marker.exists()
    assert order_now() == ["comms", "tracker"]
