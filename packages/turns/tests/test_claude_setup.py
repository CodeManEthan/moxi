"""turns' SETUP and TEARDOWN, the placed copy of the marketplace, the plugin folders for
one launch, and the Claude doctor rows.
`claude` is a stand-in on PATH; no test runs the real one, and none reads or writes the
package's own folder (conftest's `claude_root`). The placed copy goes to turns' data dir
in the test's own home."""

from __future__ import annotations

import json
import logging
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

import moxi_turns as turns
from conftest import write_config
from moxi import paths, place
from moxi_dev.testing import PROC_WAIT_S, toml_string
from moxi_turns import claude_setup

@pytest.fixture
def fake_claude(stub_claude):
    """The stand-in `claude` every test has on PATH (conftest's `stub_claude`): the folder
    of its files and log."""
    return stub_claude


def _log(state: Path) -> list[str]:
    try:
        return (state / "log").read_text().splitlines()
    except OSError:
        return []


#: A reach that kills a shell stand-in's process group. Windows ends the job instead,
#: in test_the_reach_is_none_past_its_bound_and_ends_a_hanging_claude_and_its_child.
ASKS_CLAUDE = pytest.mark.skipif(
    os.name != "posix",
    reason="the stand-in is a shell script and the child is read from /proc")

@pytest.fixture
def placed(turns_env, claude_root):
    """The marketplace placed at turns' data dir, as SETUP's first part places it."""
    root, _ = claude_setup.place_copy()
    return root


def _status():
    from moxi import place

    return [(p.path, p.state) for p in place.status("turns")]


def _read_only(root: Path) -> list[tuple[Path, int]]:
    """Make every folder and file under `root` read-only; returns what to put back."""
    saved = []
    for path in [root, *root.rglob("*")]:
        saved.append((path, path.stat().st_mode))
        path.chmod(0o555 if path.is_dir() else 0o444)
    return saved


def _put_back(saved: list[tuple[Path, int]]) -> None:
    for path, mode in saved:
        path.chmod(mode)


def test_no_test_sees_the_package_dir(claude_root):
    from moxi.paths import Layout

    package = Path(claude_setup.__file__).resolve().parent / "claude"
    assert claude_setup.claude_root() == claude_root != package
    assert claude_setup.placed_root() == Layout("turns").data_dir() / "claude"
    assert not claude_setup.placed_root().is_relative_to(package.parent)


def test_the_volatile_paths_are_each_plugins_loader_files_and_endpoint_json(claude_root):
    assert claude_setup.volatile_paths() == (
        "moxi-turns/endpoint.json", "moxi-turns/tsconfig.json",
        "moxi-turns/.claude-plugin/types", "moxi-turns-gate/tsconfig.json",
        "moxi-turns-gate/.claude-plugin/types", "moxi-turns-previous/tsconfig.json",
        "moxi-turns-previous/.claude-plugin/types")


def test_endpoint_json_names_this_env_script(placed):
    from moxi_turns.endpoint import package_version

    path = claude_setup.write_endpoint_file()
    assert path == placed / "moxi-turns" / "endpoint.json"
    data = json.loads(path.read_text())
    assert data["command"] == str(paths.script("moxi-turns-endpoint"))
    assert Path(data["command"]).is_absolute()
    assert data["version"] == package_version()
    from moxi_turns.guards import seen

    assert data["guards_seen"] == str(seen.record_path())
    assert Path(data["guards_seen"]).is_absolute()


def test_the_config_key_wins_and_must_be_absolute(turns_env, placed):
    elsewhere = os.path.abspath("/opt/elsewhere/moxi-turns-endpoint")
    write_config(turns_env, f'[claude]\nendpoint = {toml_string(elsewhere)}\n')
    claude_setup.write_endpoint_file()
    assert claude_setup.read_endpoint_file()["command"] == elsewhere
    write_config(turns_env, '[claude]\nendpoint = "relative/endpoint"\n')
    with pytest.raises(claude_setup.SetupError):
        claude_setup.write_endpoint_file()


def test_claude_plugin_dirs_returns_both_dirs_and_writes_nothing(turns_env, claude_root):
    before = sorted(claude_root.rglob("*"))
    runner, gate = claude_setup.claude_plugin_dirs()
    assert (runner, gate) == ((claude_root / "moxi-turns").resolve(),
                              (claude_root / "moxi-turns-gate").resolve())
    assert sorted(claude_root.rglob("*")) == before
    assert not claude_setup.placed_root().exists()


@pytest.mark.parametrize(("version", "loaded"), [
    ("2.1.351", True), ("2.1.350", False), ("unknown", False)])
def test_claude_plugin_dirs_adds_the_previous_plugin_for_a_claude_code_with_panes(
        turns_env, claude_root, monkeypatch, version, loaded):
    monkeypatch.setenv("FAKE_CLAUDE_VERSION", version)
    both = ((claude_root / "moxi-turns").resolve(), (claude_root / "moxi-turns-gate").resolve())
    previous = (claude_root / "moxi-turns-previous").resolve()
    claude = shutil.which("claude")
    assert claude_setup.claude_plugin_dirs(claude) == ((*both, previous) if loaded else both)
    assert claude_setup.claude_plugin_dirs() == both, "no program named: the two"


def test_claude_plugin_dirs_on_a_copy_without_the_previous_plugin_loads_the_two(
        turns_env, claude_root, monkeypatch):
    monkeypatch.setenv("FAKE_CLAUDE_VERSION", "2.1.358")
    shutil.rmtree(claude_root / "moxi-turns-previous")
    assert claude_setup.claude_plugin_dirs(shutil.which("claude")) == (
        (claude_root / "moxi-turns").resolve(), (claude_root / "moxi-turns-gate").resolve())


def test_claude_has_panes_is_false_for_a_program_that_cant_run(tmp_path):
    assert claude_setup.claude_has_panes(str(tmp_path / "no-such-claude")) is False


#: A `claude` that prints a version with panes, then leaves a child that keeps the output
#: open, as the node behind an npm `.cmd` shim can.
HELD_NEW_CLAUDE = 'import sys\nsys.stdout.write("2.1.358 (Claude Code)\\n")\nsys.stdout.flush()\n'


@pytest.mark.parametrize("hangs", [pytest.param(False, id="its-child-holds-the-output"),
                                   pytest.param(True, id="claude-hangs")])
def test_the_version_read_keeps_its_bound_when_a_child_holds_the_output(
        turns_env, claude_root, fake_claude, monkeypatch, hangs):
    """Past `PANES_WAIT_S` the read ends the program and its child and counts the
    version as unknown, so the launch loads the two plugins, on every system."""
    import time

    from moxi_dev.testing import console_script

    monkeypatch.setattr(claude_setup, "PANES_WAIT_S", 2.0)
    source = HELD_NEW_CLAUDE + (HANGING_CLAUDE_WINDOWS if hangs else HELD_CLAUDE_WINDOWS)
    exe = console_script(Path(shutil.which("claude")).parent, "claude", source)
    began = time.monotonic()
    assert claude_setup.claude_plugin_dirs(str(exe)) == (
        (claude_root / "moxi-turns").resolve(), (claude_root / "moxi-turns-gate").resolve())
    assert time.monotonic() - began < 12.0, "the bound held"
    child = int((fake_claude / "child").read_text())
    deadline = time.monotonic() + PROC_WAIT_S
    while _alive(child) and time.monotonic() < deadline:
        time.sleep(0.05)
    assert not _alive(child)


def _temps(placed: Path) -> list[str]:
    return [p.name for p in placed.parent.iterdir() if p.name.startswith(".")]


def test_two_setups_at_once_both_write_and_leave_no_temp_file(placed):
    from concurrent.futures import ThreadPoolExecutor

    with ThreadPoolExecutor(max_workers=8) as pool:
        written = list(pool.map(lambda _: claude_setup.write_endpoint_file(), range(32)))
    runner = placed / "moxi-turns"
    assert set(written) == {runner / "endpoint.json"}
    assert claude_setup.read_endpoint_file()["command"] == str(paths.script("moxi-turns-endpoint"))
    assert [p.name for p in runner.iterdir() if "endpoint" in p.name] == ["endpoint.json"]
    if os.name != "nt":                 # mode bits are POSIX's
        assert (runner / "endpoint.json").stat().st_mode & 0o777 == 0o644
    assert _temps(placed) == []
    assert _status() == [(placed, "ok")]


def test_a_failed_write_leaves_no_temp_file(placed, monkeypatch):
    def refuse(src, dst):
        raise OSError("no room")

    monkeypatch.setattr(claude_setup.os, "replace", refuse)
    with pytest.raises(claude_setup.SetupError, match="no room"):
        claude_setup.write_endpoint_file()
    assert [p.name for p in (placed / "moxi-turns").iterdir()] == [".claude-plugin"]
    assert _temps(placed) == []


def test_the_write_goes_through_the_cores_retrying_replace(placed, monkeypatch):
    """The core's replace is the one that waits out a replace Windows refuses for a
    moment (another write of the same file at once)."""
    from moxi import files

    moves = []
    real = files.replace

    def spy(src, dst):
        moves.append(Path(dst).name)
        real(src, dst)

    monkeypatch.setattr(files, "replace", spy)
    claude_setup.write_endpoint_file()
    assert moves == ["endpoint.json"]


@pytest.mark.skipif(os.name == "nt", reason="a read-only folder is made by mode bits, "
                    "which Windows doesn't read")
def test_a_read_only_runner_dir_is_a_setup_error(placed):
    runner = placed / "moxi-turns"
    runner.chmod(0o555)
    try:
        with pytest.raises(claude_setup.SetupError, match="cannot write"):
            claude_setup.write_endpoint_file()
    finally:
        runner.chmod(0o755)


def test_claude_plugin_dirs_raises_when_it_cannot_set_up(turns_env, claude_root):
    shutil.rmtree(claude_root / "moxi-turns")
    with pytest.raises(turns.TurnsError):
        claude_setup.claude_plugin_dirs()


# -- SETUP -------------------------------------------------------------------------------


def test_setup_places_the_copy_and_writes_endpoint_json_there_never_into_the_package(
        turns_env, claude_root, fake_claude, capsys):
    saved = _read_only(claude_root)
    try:
        assert claude_setup.setup() == 0, capsys.readouterr()
    finally:
        _put_back(saved)
    placed = claude_setup.placed_root()
    assert (placed / "moxi-turns" / "endpoint.json").is_file()
    assert not list(claude_root.rglob("endpoint.json"))
    assert _status() == [(placed, "ok")]
    mark = json.loads((placed / ".moxi-placed").read_text())
    assert mark["volatile"] == list(claude_setup.volatile_paths())
    ledger = json.loads((paths.core().state_dir() / "placed.json").read_text())
    assert ledger["turns"]["placed"][str(placed)]["dest"] is True
    out = capsys.readouterr().out
    assert f"turns: placed the Claude plugin at {placed}" in out
    assert f"plugin marketplace add {placed.resolve()}" in _log(fake_claude)


def test_setup_adds_the_marketplace_and_both_plugins_then_skips(turns_env, claude_root,
                                                                 fake_claude, capsys):
    assert claude_setup.setup() == 0
    placed = claude_setup.placed_root()
    log = _log(fake_claude)
    assert f"plugin marketplace add {placed.resolve()}" in log
    assert "plugin install moxi-turns@moxi-turns" in log
    assert "plugin install moxi-turns-gate@moxi-turns" in log
    # Done once: the second run skips each step but still rewrites endpoint.json.
    (fake_claude / "markets.json").write_text(json.dumps(
        [{"name": "moxi-turns", "source": "directory", "path": str(placed)}]))
    (fake_claude / "plugins.json").write_text(json.dumps(
        [{"id": "moxi-turns@moxi-turns", "scope": "user"},
         {"id": "moxi-turns-gate@moxi-turns", "scope": "user"}]))
    (fake_claude / "log").unlink()
    (placed / "moxi-turns" / "endpoint.json").unlink()
    capsys.readouterr()
    assert claude_setup.setup() == 0
    assert not [line for line in _log(fake_claude) if "add" in line or "install" in line]
    assert (placed / "moxi-turns" / "endpoint.json").is_file()
    assert "placed the Claude plugin" not in capsys.readouterr().out
    assert _status() == [(placed, "ok")]


def test_setup_again_keeps_every_placed_file_but_rewrites_endpoint_json(
        turns_env, claude_root, fake_claude, monkeypatch, capsys):
    assert claude_setup.setup() == 0
    placed = claude_setup.placed_root()
    endpoint = placed / "moxi-turns" / "endpoint.json"
    ledger = paths.core().state_dir() / "placed.json"
    before = _tree(placed, ledger)
    real = claude_setup.place_copy
    placed_results = []

    def place():
        result = real()
        placed_results.append(result)
        return result

    monkeypatch.setattr(claude_setup, "place_copy", place)
    capsys.readouterr()
    assert claude_setup.setup() == 0
    assert placed_results == [(placed, [])]
    after = _tree(placed, ledger)
    assert {path: value for path, value in after.items()
            if path != endpoint and path.is_file()} == \
        {path: value for path, value in before.items()
         if path != endpoint and path.is_file()}
    assert after[endpoint] != before[endpoint]
    assert "placed the Claude plugin" not in capsys.readouterr().out


def test_setup_refuses_a_marketplace_of_the_same_name_elsewhere(turns_env, claude_root,
                                                                fake_claude, capsys):
    (fake_claude / "markets.json").write_text(json.dumps(
        [{"name": "moxi-turns", "source": "directory", "path": "/somewhere/else"}]))
    assert claude_setup.setup() == 1
    assert "/somewhere/else" in capsys.readouterr().err
    placed = claude_setup.placed_root()
    assert (placed / "moxi-turns" / "endpoint.json").is_file()   # the first parts stand
    assert not [line for line in _log(fake_claude) if "remove" in line]


def test_setup_moves_a_marketplace_added_from_a_package_dir(turns_env, claude_root,
                                                               fake_claude, capsys):
    old = "/opt/env/lib/python3.12/site-packages/moxi_turns/claude"
    (fake_claude / "markets.json").write_text(json.dumps(
        [{"name": "moxi-turns", "source": "directory", "path": old}]))
    _install_runner_at(fake_claude, "user")
    assert claude_setup.setup() == 0, capsys.readouterr()
    placed = claude_setup.placed_root().resolve()
    calls = [line for line in _log(fake_claude) if "--json" not in line and line != "--version"]
    assert calls == ["plugin marketplace remove moxi-turns",
                     f"plugin marketplace add {placed}",
                     "plugin install moxi-turns@moxi-turns",
                     "plugin install moxi-turns-gate@moxi-turns"]
    assert f"turns: moved the marketplace moxi-turns from {old} to {placed}" \
        in capsys.readouterr().out


def test_setup_installs_the_previous_plugin_only_on_a_claude_code_with_panes(
        turns_env, claude_root, fake_claude, monkeypatch, capsys):
    assert claude_setup.setup() == 0
    log = _log(fake_claude)
    assert "plugin install moxi-turns@moxi-turns" in log
    assert "plugin install moxi-turns-gate@moxi-turns" in log
    assert not [line for line in log if "moxi-turns-previous" in line]
    assert ("turns: skipped moxi-turns-previous@moxi-turns: this Claude Code has no panes "
            "(they need 2.1.351), so /previous is left out") in capsys.readouterr().out
    for version in ("unknown", ""):
        monkeypatch.setenv("FAKE_CLAUDE_VERSION", version)
        (fake_claude / "log").unlink()
        assert claude_setup.setup() == 0
        assert not [line for line in _log(fake_claude) if "moxi-turns-previous" in line]
    monkeypatch.setenv("FAKE_CLAUDE_VERSION", "2.1.351")
    (fake_claude / "log").unlink()
    assert claude_setup.setup() == 0
    calls = [line for line in _log(fake_claude) if "--json" not in line and line != "--version"]
    placed = claude_setup.placed_root().resolve()
    assert calls == [f"plugin marketplace add {placed}",
                     "plugin install moxi-turns@moxi-turns",
                     "plugin install moxi-turns-gate@moxi-turns",
                     "plugin install moxi-turns-previous@moxi-turns"]


@pytest.mark.parametrize(("text", "has"), [
    ("2.1.351 (Claude Code)", True), ("2.1.358 (Claude Code)", True), ("2.10.0", True),
    ("3.0.0", True), ("2.1.350 (Claude Code)", False), ("2.1.296 (Claude Code)", False),
    ("2.1 (Claude Code)", False), ("Claude Code", False), ("", False), (None, False)])
def test_the_version_rule_counts_one_that_cant_be_read_as_older(text, has):
    assert claude_setup.has_panes(text) is has


def test_setup_updates_a_plugin_installed_at_another_version(turns_env, claude_root,
                                                             fake_claude, capsys):
    assert claude_setup.setup() == 0
    placed = claude_setup.placed_root()
    (fake_claude / "markets.json").write_text(json.dumps(
        [{"name": "moxi-turns", "source": "directory", "path": str(placed)}]))
    # The runner's cache is behind the placed manifest (0.1.0 in the test marketplace);
    # the gate's is current, and an entry with no version is left as it is.
    (fake_claude / "plugins.json").write_text(json.dumps(
        [{"id": "moxi-turns@moxi-turns", "scope": "user", "version": "0.0.9"},
         {"id": "moxi-turns-gate@moxi-turns", "scope": "user", "version": "0.1.0"}]))
    (fake_claude / "log").unlink()
    capsys.readouterr()
    assert claude_setup.setup() == 0
    calls = [line for line in _log(fake_claude) if "--json" not in line and line != "--version"]
    assert calls == ["plugin update moxi-turns@moxi-turns --scope user"]
    out = capsys.readouterr().out
    assert "turns: updated moxi-turns@moxi-turns from 0.0.9 to 0.1.0" in out
    assert "turns: moxi-turns-gate@moxi-turns is already installed" in out
    (fake_claude / "plugins.json").write_text(json.dumps(
        [{"id": "moxi-turns@moxi-turns", "scope": "user"},
         {"id": "moxi-turns-gate@moxi-turns", "scope": "user", "version": "0.1.0"}]))
    (fake_claude / "log").unlink()
    assert claude_setup.setup() == 0
    assert [line for line in _log(fake_claude) if "--json" not in line and line != "--version"] == []


def test_install_plugins_updates_a_user_cache_holding_the_previous_runner_version(
        turns_env, claude_root, fake_claude):
    gate_version = claude_setup._manifest_version(
        claude_setup.plugin_dir(claude_setup.GATE, claude_root))
    runner_version = claude_setup._manifest_version(
        claude_setup.plugin_dir(claude_setup.RUNNER, claude_root))
    (fake_claude / "markets.json").write_text(json.dumps(
        [{"name": "moxi-turns", "source": "directory", "path": str(claude_root)}]))
    (fake_claude / "plugins.json").write_text(json.dumps([
        {"id": "moxi-turns@moxi-turns", "scope": "user", "version": "0.3.4"},
        {"id": "moxi-turns-gate@moxi-turns", "scope": "user", "version": gate_version},
    ]))
    lines = claude_setup.install_plugins(claude_root)
    calls = [line for line in _log(fake_claude) if "--json" not in line and line != "--version"]
    assert calls == ["plugin update moxi-turns@moxi-turns --scope user"]
    assert f"updated moxi-turns@moxi-turns from 0.3.4 to {runner_version}" in lines
    assert "moxi-turns-gate@moxi-turns is already installed" in lines


def test_setup_refreshes_a_user_cache_holding_the_previous_runner_version(
        turns_env, claude_root, fake_claude, capsys):
    assert claude_setup.setup() == 0
    placed = claude_setup.placed_root()
    manifest = placed / "moxi-turns" / ".claude-plugin" / "plugin.json"
    data = json.loads(manifest.read_text())
    manifest.write_text(json.dumps({**data, "version": "0.3.7"}))
    (fake_claude / "markets.json").write_text(json.dumps(
        [{"name": "moxi-turns", "source": "directory", "path": str(placed)}]))
    (fake_claude / "plugins.json").write_text(json.dumps([
        {"id": "moxi-turns@moxi-turns", "scope": "user", "version": "0.3.6"},
        {"id": "moxi-turns-gate@moxi-turns", "scope": "user", "version": "0.1.0"},
    ]))
    (fake_claude / "log").unlink()
    capsys.readouterr()
    lines = claude_setup.install_plugins()
    calls = [line for line in _log(fake_claude) if "--json" not in line and line != "--version"]
    assert calls == ["plugin update moxi-turns@moxi-turns --scope user"]
    assert any("from 0.3.6 to 0.3.7" in line for line in lines)


SKIPPED_LINE = ("turns: Claude Code not found; skipped its plugin. Run moxi install turns "
                "again after installing it.")


def test_setup_without_claude_skips_the_step_and_succeeds(turns_env, claude_root,
                                                          monkeypatch, capsys):
    monkeypatch.setattr(claude_setup, "_claude", lambda: None)
    assert claude_setup.setup() == 0
    assert capsys.readouterr().out.splitlines() == [SKIPPED_LINE]
    assert _status() == []
    assert not claude_setup.placed_root().exists()
    assert not list(claude_root.rglob("endpoint.json"))
    assert claude_setup.install_plugins() == [SKIPPED_LINE.removeprefix("turns: ")]


def test_setup_run_again_once_claude_is_on_path_places_writes_and_registers(
        turns_env, claude_root, fake_claude, monkeypatch, capsys):
    found = claude_setup._claude
    monkeypatch.setattr(claude_setup, "_claude", lambda: None)
    assert claude_setup.setup() == 0
    assert _status() == [] and _log(fake_claude) == []
    monkeypatch.setattr(claude_setup, "_claude", found)
    assert claude_setup.setup() == 0
    placed = claude_setup.placed_root()
    assert _status() == [(placed, "ok")]
    assert (placed / "moxi-turns" / "endpoint.json").is_file()
    assert f"plugin marketplace add {placed.resolve()}" in _log(fake_claude)


def test_a_failed_registration_still_fails_setup(turns_env, claude_root, fake_claude,
                                                 capsys):
    (fake_claude / "plugins.json").write_text("not json")
    assert claude_setup.setup() == 1
    assert "not installed at user scope" in capsys.readouterr().err


# -- the placed copy and launches --------------------------------------------------------


def test_the_volatile_paths_never_count_as_a_change(placed, claude_root, capsys):
    claude_setup.write_endpoint_file()
    for root in (placed, claude_root):
        for plugin in ("moxi-turns", "moxi-turns-gate"):
            (root / plugin / "tsconfig.json").write_text("{}")
            (root / plugin / ".claude-plugin" / "types").mkdir()
            (root / plugin / ".claude-plugin" / "types" / "index.d.ts").write_text("x")
    assert _status() == [(placed, "ok")]
    assert claude_setup.placed_copy()[0] == "current"
    root, lines = claude_setup.place_copy()
    assert root == placed and lines == []          # kept, not placed again
    assert (placed / "moxi-turns" / "tsconfig.json").is_file()
    assert claude_setup.claude_plugin_dirs()[0] == (placed / "moxi-turns").resolve()


def test_launch_uses_the_current_copy_and_writes_nothing(placed, claude_root):
    claude_setup.write_endpoint_file()
    roots = (placed, paths.core().state_dir(), claude_root)
    before = _tree(*roots)
    assert claude_setup.claude_plugin_dirs() == ((placed / "moxi-turns").resolve(),
                                                 (placed / "moxi-turns-gate").resolve())
    assert _tree(*roots) == before


def test_two_installs_launch_alternately_without_replacing_each_others_copy(
        placed, claude_root, tmp_path, monkeypatch, caplog):
    owner_env = tmp_path / "owner-env"
    other_env = tmp_path / "other-env"
    claude_setup.write_endpoint_file()
    endpoint = placed / "moxi-turns" / "endpoint.json"
    endpoint.write_text(json.dumps({**json.loads(endpoint.read_text()),
                                    "environment": str(owner_env)}))
    ledger = paths.core().state_dir() / "placed.json"
    other_source = tmp_path / "other-source"
    shutil.copytree(claude_root, other_source)
    (other_source / "moxi-turns" / "other-install.txt").write_text("other")

    def use(source, prefix):
        monkeypatch.setattr(claude_setup, "claude_root", lambda: source)
        monkeypatch.setattr(claude_setup.sys, "prefix", str(prefix))

    original = _tree(placed, ledger)
    endpoint_bytes = endpoint.read_bytes()
    use(other_source, other_env)
    state, detail = claude_setup.placed_copy()
    assert state == "foreign" and str(owner_env) in detail
    other_dirs = ((other_source / "moxi-turns").resolve(),
                  (other_source / "moxi-turns-gate").resolve())
    with caplog.at_level(logging.WARNING, logger="moxi.turns.claude"):
        assert claude_setup.claude_plugin_dirs() == other_dirs
    assert _tree(placed, ledger) == original
    assert endpoint.read_bytes() == endpoint_bytes
    with pytest.raises(claude_setup.SetupError, match=re.escape(str(owner_env))):
        claude_setup.place_copy(lock_timeout_s=0)
    assert _tree(placed, ledger) == original

    use(claude_root, owner_env)
    assert claude_setup.claude_plugin_dirs() == (
        (placed / "moxi-turns").resolve(), (placed / "moxi-turns-gate").resolve())
    assert _tree(placed, ledger) == original
    assert endpoint.read_bytes() == endpoint_bytes

    use(other_source, other_env)
    with caplog.at_level(logging.WARNING, logger="moxi.turns.claude"):
        assert claude_setup.claude_plugin_dirs() == other_dirs
    assert _tree(placed, ledger) == original
    assert endpoint.read_bytes() == endpoint_bytes
    messages = [record.getMessage() for record in caplog.records
                if record.name == "moxi.turns.claude"]
    assert len(messages) == 2
    assert all(str(owner_env) in message and "without changing" in message
               for message in messages)


@pytest.mark.parametrize("kind", ["source", "endpoint"])
def test_launch_refreshes_a_behind_copy_and_uses_it(placed, claude_root, kind):
    package = ((claude_root / "moxi-turns").resolve(),
               (claude_root / "moxi-turns-gate").resolve())
    claude_setup.write_endpoint_file()
    if kind == "source":
        (claude_root / "moxi-turns" / "hooks.json").write_text("{}")
        assert _status() == [(placed, "stale")]
    else:
        endpoint = placed / "moxi-turns" / "endpoint.json"
        data = json.loads(endpoint.read_text())
        endpoint.write_text(json.dumps({**data, "version": "0.0.1"}))
    state, why = claude_setup.placed_copy()
    assert state == "behind", why
    assert claude_setup.claude_plugin_dirs() == ((placed / "moxi-turns").resolve(),
                                                 (placed / "moxi-turns-gate").resolve())
    assert claude_setup.placed_copy()[0] == "current"
    if kind == "source":
        assert (placed / "moxi-turns" / "hooks.json").is_file()
    from moxi_turns.endpoint import package_version

    assert claude_setup.read_endpoint_file()["version"] == package_version()
    assert claude_setup.claude_plugin_dirs() != package


def test_launch_does_not_wait_for_the_core_lock(placed, claude_root, caplog):
    from concurrent.futures import ThreadPoolExecutor

    claude_setup.write_endpoint_file()
    (claude_root / "moxi-turns" / "hooks.json").write_text("{}")
    package = ((claude_root / "moxi-turns").resolve(),
               (claude_root / "moxi-turns-gate").resolve())
    holder = subprocess.Popen(
        [sys.executable, "-c",
         "import sys\nfrom moxi import files\n"
         "with files.lock(sys.argv[1], timeout_s=5):\n"
         "    print('held', flush=True)\n    sys.stdin.read()\n",
         str(paths.core_lock())],
        stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
    pool = ThreadPoolExecutor(max_workers=1)
    timed_out = False
    try:
        assert holder.stdout.readline().strip() == "held"
        with caplog.at_level(logging.WARNING, logger="moxi.turns.claude"):
            launched = pool.submit(claude_setup.claude_plugin_dirs)
            try:
                result = launched.result(timeout=2)
            except TimeoutError:
                timed_out = True
                result = None
    finally:
        holder.stdin.close()
        holder.wait(PROC_WAIT_S)
    if timed_out:
        launched.result(timeout=PROC_WAIT_S)
    pool.shutdown(wait=True)
    assert not timed_out, "the launch waited for the held core lock"
    assert result == package
    messages = [record.getMessage() for record in caplog.records
                if record.name == "moxi.turns.claude"]
    assert len(messages) == 1 and "could not be placed again" in messages[0]


@pytest.mark.parametrize("failure", ["raises", "stays-behind"])
def test_launch_warns_once_and_uses_the_package_when_refresh_fails(
        placed, claude_root, monkeypatch, caplog, failure):
    claude_setup.write_endpoint_file()
    endpoint = placed / "moxi-turns" / "endpoint.json"
    data = json.loads(endpoint.read_text())
    endpoint.write_text(json.dumps({**data, "version": "0.0.1"}))
    package = ((claude_root / "moxi-turns").resolve(),
               (claude_root / "moxi-turns-gate").resolve())
    if failure == "raises":
        def fail():
            raise claude_setup.SetupError("no room")

        monkeypatch.setattr(claude_setup, "refresh_copy", fail)
    else:
        monkeypatch.setattr(claude_setup, "refresh_copy", lambda: placed)
    with caplog.at_level(logging.WARNING, logger="moxi.turns.claude"):
        assert claude_setup.claude_plugin_dirs() == package
    messages = [record.getMessage() for record in caplog.records
                if record.name == "moxi.turns.claude"]
    assert len(messages) == 1
    assert messages[0].startswith(
        f"turns: the placed Claude plugin at {placed} is behind and could not be placed "
        "again (")
    assert messages[0].endswith(
        "); this launch loads the package's folder, which a reinstall rewrites")


def test_a_launch_through_launch_additions_names_the_placed_dirs(placed):
    claude_setup.write_endpoint_file()
    adds = turns.launch_additions("claude", cwd=placed.parent, env={})
    assert str((placed / "moxi-turns").resolve()) in adds.argv
    assert str((placed / "moxi-turns-gate").resolve()) in adds.argv


def test_a_changed_copy_is_moved_aside_and_placed_again(placed, fake_claude, capsys):
    claude_setup.write_endpoint_file()
    (placed / "moxi-turns" / "notes.txt").write_text("mine")
    assert _status() == [(placed, "modified")]
    assert claude_setup.placed_copy()[0] == "behind"
    assert claude_setup.setup() == 0, capsys.readouterr()
    assert _status() == [(placed, "ok")]
    assert not (placed / "moxi-turns" / "notes.txt").exists()
    kept = list((paths.core().data_dir() / "displaced").rglob("notes.txt"))
    assert [p.read_text() for p in kept] == ["mine"]


# -- a whole settle ----------------------------------------------------------------------


def test_a_whole_settle_of_turns_keeps_the_copy_and_its_endpoint_json(
        turns_env, fake_claude):
    """The settle step runs turns' SETUP, its units (none) and its skills (none): the
    skills step finds the copy in turns' ledger and leaves it, the first time and the
    next. It runs in the child `moxi install` starts, in this test's home, so its copy's
    source is the package's own folder, which it only reads."""
    import subprocess
    import sys

    from moxi import modules

    placed = claude_setup.placed_root()
    package = Path(claude_setup.__file__).resolve().parent / "claude"
    for _ in range(2):
        done = subprocess.run([sys.executable, "-m", "moxi._settle", "turns"],
                              check=False, capture_output=True, text=True, timeout=120,
                              stdin=subprocess.DEVNULL)
        assert done.returncode == 0, done.stdout + done.stderr
        assert "setup turns: done" in done.stdout
        assert "removed" not in done.stdout + done.stderr
        assert _status() == [(placed, "ok")]
        assert claude_setup.read_endpoint_file()["command"] == \
            str(paths.script("moxi-turns-endpoint"))
        [(key, entry)] = _ledger_entries()
        assert key == str(placed) and entry["source"] == str(package)
    assert modules.setup_ran("turns")


def _ledger_entries():
    ledger = json.loads((paths.core().state_dir() / "placed.json").read_text())
    return list(ledger["turns"]["placed"].items())


# -- TEARDOWN ----------------------------------------------------------------------------


def test_teardown_removes_the_marketplace_and_the_copy(turns_env, claude_root,
                                                       fake_claude, capsys):
    assert claude_setup.setup() == 0
    placed = claude_setup.placed_root()
    (fake_claude / "markets.json").write_text(json.dumps(
        [{"name": "moxi-turns", "source": "directory", "path": str(placed)}]))
    (fake_claude / "log").unlink()
    assert claude_setup.teardown() == 0
    assert "plugin marketplace remove moxi-turns" in _log(fake_claude)
    assert not placed.exists() and _status() == []


def test_teardown_leaves_a_marketplace_added_from_elsewhere(placed, fake_claude, capsys):
    (fake_claude / "markets.json").write_text(json.dumps(
        [{"name": "moxi-turns", "source": "directory", "path": "/somewhere/else"}]))
    assert claude_setup.teardown() == 0
    assert not [line for line in _log(fake_claude) if "remove" in line]
    assert not placed.exists() and _status() == []


def test_teardown_that_cannot_read_claude_code_stops_and_keeps_the_copy(
        placed, fake_claude, capsys):
    (fake_claude / "markets.json").write_text("not json")
    assert claude_setup.teardown() == 1
    assert "--skip-teardown" in capsys.readouterr().err
    assert _status() == [(placed, "ok")]


def test_teardown_without_claude_removes_the_copy(placed, monkeypatch, capsys):
    monkeypatch.setattr(claude_setup, "_claude", lambda: None)
    assert claude_setup.teardown() == 0
    assert not placed.exists() and _status() == []
    assert "claude plugin marketplace remove moxi-turns" in capsys.readouterr().out


# -- doctor rows -------------------------------------------------------------------------


def _rows():
    return {row.name: row for row in claude_setup.rows()}


def test_rows_name_the_plugins_endpoint_json_and_the_version(turns_env, placed,
                                                             fake_claude):
    rows = _rows()
    assert rows["claude plugin moxi-turns"].state == "ok"
    assert rows["claude plugin moxi-turns-gate"].state == "ok"
    previous = rows["claude plugin moxi-turns-previous"]
    assert previous.state == "ok"
    assert previous.detail.endswith("; loaded only on Claude Code 2.1.351 or newer")
    row = rows["claude endpoint.json"]
    # No user-scope install reads it, so a missing file only warns.
    assert row.state == "warn" and "missing" in row.detail
    assert "MOXI_TURNS_ENDPOINT" in row.detail and "user-scope" in row.detail
    assert row.problem == "Turns' endpoint file for Claude Code is missing"
    assert row.fix_words == "Reinstall turns" and row.fix_command == "moxi install turns"
    assert row.fix == "Reinstall turns. Run: moxi install turns"
    assert rows["claude code"].state == "ok"
    claude_setup.write_endpoint_file()
    assert _rows()["claude endpoint.json"].state == "ok"
    moved = os.path.abspath("/opt/moved/moxi-turns-endpoint")
    write_config(turns_env, f'[claude]\nendpoint = {toml_string(moved)}\n')
    row = _rows()["claude endpoint.json"]
    assert row.state == "warn"
    assert row.problem == "Turns' endpoint file for Claude Code names the wrong command"
    assert row.fix_words == "Reinstall turns" and row.fix_command == "moxi install turns"
    os.environ["FAKE_CLAUDE_VERSION"] = "9.9.9"
    row = _rows()["claude code"]
    assert row.state == "warn" and "9.9.9" in row.detail


def _install_runner_at(fake_claude, scope):
    (fake_claude / "plugins.json").write_text(json.dumps(
        [{"id": "moxi-turns@moxi-turns", "scope": scope},
         {"id": "moxi-turns-gate@moxi-turns", "scope": scope}]))


def test_a_missing_or_stale_endpoint_json_fails_with_a_user_scope_install(
        turns_env, placed, fake_claude):
    _install_runner_at(fake_claude, "user")
    row = _rows()["claude endpoint.json"]
    assert row.state == "fail" and "missing" in row.detail and "user scope" in row.detail
    assert row.problem == "Turns' endpoint file for Claude Code is missing"
    assert row.fix == "Reinstall turns. Run: moxi install turns"
    claude_setup.write_endpoint_file()
    assert _rows()["claude endpoint.json"].state == "ok"
    moved = os.path.abspath("/opt/moved/moxi-turns-endpoint")
    write_config(turns_env, f'[claude]\nendpoint = {toml_string(moved)}\n')
    row = _rows()["claude endpoint.json"]
    assert row.state == "fail" and repr(moved) in row.detail
    assert row.problem == "Turns' endpoint file for Claude Code names the wrong command"
    assert row.fix_words == "Reinstall turns" and row.fix_command == "moxi install turns"


@pytest.mark.parametrize(("contents", "sentence"), [
    ("{", "Turns could not read its endpoint file for Claude Code"),
    ("[]", "Turns could not read its endpoint file for Claude Code"),
    ("{}", "Turns' endpoint file for Claude Code names no command"),
])
def test_an_invalid_endpoint_file_has_its_own_sentence(placed, fake_claude, contents, sentence):
    (placed / "moxi-turns" / "endpoint.json").write_text(contents, encoding="utf-8")
    row = _rows()["claude endpoint.json"]
    assert row.state == "warn" and row.problem == sentence
    assert row.fix_words == "Reinstall turns" and row.fix_command == "moxi install turns"


def test_a_missing_endpoint_command_has_its_own_sentence(placed, fake_claude, monkeypatch):
    def unavailable():
        raise claude_setup.SetupError("no executable found")

    monkeypatch.setattr(claude_setup, "endpoint_command", unavailable)
    row = _rows()["claude endpoint.json"]
    assert row.state == "fail"
    assert row.detail == "no endpoint command: no executable found"
    assert row.problem == "Turns found no command that starts its Claude Code endpoint"
    assert row.fix_words is None and row.fix_command is None


def test_a_project_scope_install_only_warns(turns_env, claude_root, fake_claude):
    _install_runner_at(fake_claude, "project")
    assert _rows()["claude endpoint.json"].state == "warn"


def test_a_missing_endpoint_json_warns_when_the_plugin_list_fails(turns_env, claude_root,
                                                                   fake_claude):
    (fake_claude / "plugins.json").write_text("not json")
    row = _rows()["claude endpoint.json"]
    assert row.state == "warn" and "could not say" in row.detail
    assert row.problem == "Turns' endpoint file for Claude Code is missing"
    assert row.fix_words == "Reinstall turns" and row.fix_command == "moxi install turns"


CLAUDE_ROWS = ("claude plugin moxi-turns", "claude plugin moxi-turns-gate",
               "claude plugin moxi-turns-previous", claude_setup.PLACED_ROW, claude_setup.ENDPOINT_ROW)


@pytest.mark.parametrize("left", [False, True], ids=["nothing placed", "left from before"])
def test_with_no_claude_the_claude_rows_read_off_not_installed(turns_env, claude_root,
                                                               fake_claude, monkeypatch,
                                                               left):
    """With `claude` not on PATH, the test SETUP skips by, the plugin, placed copy and
    endpoint.json rows read `off` in one wording and offer no fix, a copy left from before
    included; no `claude` command runs."""
    if left:
        claude_setup.place_copy()
    monkeypatch.setattr(claude_setup, "_claude", lambda: None)
    assert claude_setup.installed() is False
    rows = _rows()
    assert set(rows) == {*CLAUDE_ROWS, "claude code"}
    if left:
        want = (f"{claude_setup.NOT_INSTALLED}; turns' plugin copy from before is still "
                f"in {claude_setup.placed_root()}, unchecked until Claude Code is installed")
    else:
        want = (f"{claude_setup.NOT_INSTALLED}, so turns places no plugin for it; moxi "
                "install turns places it once Claude Code is installed")
    for name in CLAUDE_ROWS:
        assert (rows[name].state, rows[name].detail, rows[name].fix) == ("off", want, None)
    assert (rows["claude code"].state, rows["claude code"].detail) == (
        "off", "`claude` is not on PATH")
    assert all(row.module == "turns" for row in rows.values())
    assert _log(fake_claude) == []


def test_with_no_placed_copy_no_row_fails(turns_env, claude_root, fake_claude):
    """An install whose Claude step never ran reads its plugin rows from the package and
    fails none."""
    assert claude_setup.installed() is True
    rows = _rows()
    assert [r.name for r in rows.values() if r.state == "fail"] == []
    for plugin in ("moxi-turns", "moxi-turns-gate", "moxi-turns-previous"):
        assert str(claude_root.resolve() / plugin) in rows[f"claude plugin {plugin}"].detail
    row = rows["claude placed copy"]
    assert (row.state, row.detail, row.fix) == (
        "off", "no placed copy; launches use the package's folders", None)
    assert row.problem is None and row.fix_command is None
    assert rows["claude endpoint.json"].state == "warn"
    assert rows["claude code"].state == "ok"


def test_the_placed_copy_row_compares_versions(placed, fake_claude):
    claude_setup.write_endpoint_file()
    rows = _rows()
    row = rows["claude placed copy"]
    assert row.state == "ok" and row.problem is None and row.fix_command is None
    assert str((placed / "moxi-turns").resolve()) in rows["claude plugin moxi-turns"].detail
    endpoint = placed / "moxi-turns" / "endpoint.json"
    endpoint.write_text(json.dumps({**json.loads(endpoint.read_text()), "version": "0.0.1"}))
    rows = _rows()
    row = rows["claude placed copy"]
    assert row.state == "warn" and "0.0.1" in row.detail
    assert row.problem == "The placed copy of turns' plugins does not match this version of turns"
    assert row.fix_words == "Reinstall turns" and row.fix_command == "moxi install turns"
    assert row.fix == "Reinstall turns. Run: moxi install turns"
    assert str(placed) not in rows["claude plugin moxi-turns"].detail


@pytest.mark.parametrize("known_owner", [True, False], ids=["foreign", "unknown owner"])
def test_a_placed_copy_that_is_not_ours_warns_without_a_fix(
        placed, fake_claude, tmp_path, known_owner):
    endpoint = claude_setup.write_endpoint_file()
    written = json.loads(endpoint.read_text())
    if known_owner:
        written["environment"] = str(tmp_path / "other-install")
    else:
        written.pop("environment")
        (placed / place.MARK).unlink()
    endpoint.write_text(json.dumps(written), encoding="utf-8")
    row = _rows()["claude placed copy"]
    assert row.state == "warn" and "belongs to" in row.detail
    assert row.problem == ("The placed copy of turns' plugins is not marked as "
                           "belonging to this Moxi installation")
    assert row.fix_words is None and row.fix_command is None


def test_a_placed_copy_that_cannot_be_read_warns_with_a_fix(
        placed, fake_claude, monkeypatch):
    def unreadable():
        raise OSError("the place ledger cannot be read")

    monkeypatch.setattr(claude_setup, "placed_copy", unreadable)
    row = _rows()["claude placed copy"]
    assert row.state == "warn"
    assert row.detail == "the placed copy could not be read: the place ledger cannot be read"
    assert row.problem == "Moxi could not read the placed copy of turns' plugins"
    assert row.fix_words == "Reinstall turns" and row.fix_command == "moxi install turns"


def _cached_runner(tmp_path, fake_claude, leg_line):
    """A user-scope runner in Claude Code's cache whose source has `leg_line`."""
    cache = tmp_path / "cache" / "moxi-turns" / "moxi-turns" / "0.1.0"
    (cache / "hooks").mkdir(parents=True, exist_ok=True)
    (cache / "hooks" / "register.ts").write_text(f"const MOD_VERSION = '0.1.0'\n{leg_line}\n")
    (fake_claude / "plugins.json").write_text(json.dumps(
        [{"id": "moxi-turns@moxi-turns", "scope": "user", "version": "0.1.0",
          "installPath": str(cache)}]))
    return cache


def test_the_installed_runner_row_compares_the_cached_leg_with_the_endpoints(
        turns_env, claude_root, fake_claude, tmp_path):
    from moxi_turns.claude_leg import LEG

    cache = _cached_runner(tmp_path, fake_claude, f"const LEG = {LEG}")
    row = _rows()["claude installed runner"]
    assert row.state == "ok" and str(cache) in row.detail and f"leg {LEG}" in row.detail
    cache = _cached_runner(tmp_path, fake_claude, f"const LEG = {LEG - 1}")
    row = _rows()["claude installed runner"]
    assert row.state == "fail"
    assert row.problem == ("Turns' runner plugin in Claude Code does not match, so its "
                           "sessions run without turns")
    assert row.fix_words == "Reinstall turns" and row.fix_command == "moxi install turns"
    assert row.fix == "Reinstall turns. Run: moxi install turns"
    assert f"speaks leg {LEG - 1}, the endpoint leg {LEG}" in row.detail
    _cached_runner(tmp_path, fake_claude, "// no leg here")
    row = _rows()["claude installed runner"]
    assert row.state == "warn" and "names no leg" in row.detail
    assert row.problem == ("The protocol version of turns' runner plugin in Claude Code "
                           "could not be read")
    assert row.fix_words is None and row.fix_command is None
    (fake_claude / "plugins.json").write_text(json.dumps(
        [{"id": "moxi-turns@moxi-turns", "scope": "user"}]))
    row = _rows()["claude installed runner"]
    assert row.state == "warn" and "names no folder" in row.detail
    assert row.problem == "Claude Code names no folder for turns' runner plugin"
    assert row.fix_words is None and row.fix_command is None


@pytest.mark.parametrize("listed", ["[]", "not json", "project"])
def test_no_installed_runner_row_without_a_user_scope_install(turns_env, claude_root,
                                                              fake_claude, listed):
    if listed == "project":
        _install_runner_at(fake_claude, "project")
    else:
        (fake_claude / "plugins.json").write_text(listed)
    assert "claude installed runner" not in _rows()


def test_check_carries_the_claude_rows(turns_env, fake_claude):
    from moxi_turns import doctor

    names = [row.name for row in doctor.check()]
    assert "claude endpoint.json" in names and "claude code" in names
    assert "claude placed copy" in names


def _v2_children(turns_env) -> list[str]:
    from moxi_turns import protocol

    root = protocol.v2_root(turns_env)
    return sorted(p.name for p in root.iterdir()) if root.is_dir() else []


def test_no_windows_row_where_the_endpoint_listens(turns_env, placed, fake_claude):
    """Where a trial listen works the doctor shows no socket row and no guards row, on
    every system. The trial leaves nothing in version 2's root."""
    rows = _rows()
    assert claude_setup.SOCKET_ROW not in rows
    assert "claude guards" not in rows
    assert _v2_children(turns_env) == []


def test_the_trial_listen_finds_nothing_wrong_and_leaves_nothing(turns_env):
    assert claude_setup.socket_problem() is None
    assert _v2_children(turns_env) == []


@pytest.mark.parametrize("where", ["endpoint_socket", "serve_private"])
def test_a_trial_listen_that_fails_gives_the_reason_and_leaves_nothing(
        turns_env, monkeypatch, where):
    """A socket path too long, or a socket that can't be made private, is the socket row's
    reason, and the trial's folder is gone after it."""
    from moxi_turns import claude_endpoint, protocol

    def too_long(*_):
        raise OSError(36, "both of mod.sock's paths are too long")

    def shared(*_):
        raise PermissionError("mod.sock grants access to others than this user")

    if where == "endpoint_socket":
        monkeypatch.setattr(protocol, "endpoint_socket", too_long)
        want = "both of mod.sock's paths are too long"
    else:
        monkeypatch.setattr(claude_endpoint, "serve_private", shared)
        want = "mod.sock grants access to others than this user"
    problem = claude_setup.socket_problem()
    assert problem is not None and problem.startswith("the endpoint can't listen: ")
    assert want in problem
    assert _v2_children(turns_env) == []
    from moxi.doctor import Row

    rows = claude_setup._windows_rows(Row, "turns")
    assert [(r.name, r.state) for r in rows] == [(claude_setup.SOCKET_ROW, "fail")]
    assert want in rows[0].detail
    assert rows[0].problem == "Turns cannot open the socket its Claude Code sessions need"
    assert rows[0].fix_words is None and rows[0].fix_command is None


@pytest.mark.skipif(sys.platform != "win32", reason="Winsock is asked on Windows alone")
def test_a_windows_with_no_unix_sockets_says_so(turns_env, monkeypatch):
    from moxi_turns import unix_link

    monkeypatch.setattr(unix_link, "has_unix_sockets", lambda: False)
    assert "opens no Unix sockets" in claude_setup.socket_problem()
    assert _v2_children(turns_env) == []


# -- the reach ---------------------------------------------------------------------------


def _runner_listed(fake_claude, scope="user", **extra):
    (fake_claude / "plugins.json").write_text(json.dumps(
        [{"id": "moxi-turns@moxi-turns", "scope": scope, **extra},
         {"id": "moxi-turns-gate@moxi-turns", "scope": scope, **extra}]))


def _name_in_endpoint_file(placed: Path, command: str) -> None:
    (placed / "moxi-turns" / "endpoint.json").write_text(json.dumps({"command": command}))


def test_the_reach_is_start_with_the_runner_and_a_current_endpoint_json(placed, fake_claude):
    _runner_listed(fake_claude, enabled=True)
    claude_setup.write_endpoint_file()
    assert claude_setup.reach() == "start"
    assert "plugin list --json" in _log(fake_claude)
    # An entry that says nothing of `enabled` is enabled.
    _runner_listed(fake_claude)
    assert claude_setup.reach() == "start"


def test_the_reach_is_setup_when_the_install_would_fix_it(placed, fake_claude):
    claude_setup.write_endpoint_file()
    _runner_listed(fake_claude, scope="project")
    assert claude_setup.reach() == "setup"          # the runner not at user scope
    _runner_listed(fake_claude)
    (placed / "moxi-turns" / "endpoint.json").unlink()
    assert claude_setup.reach() == "setup"          # endpoint.json missing
    _name_in_endpoint_file(placed, str(placed / "no-such-endpoint"))
    assert claude_setup.reach() == "setup"          # names no executable file


def test_the_reach_is_absent_with_no_claude_and_nothing_placed(turns_env, claude_root,
                                                               monkeypatch):
    monkeypatch.setattr(claude_setup, "_claude", lambda: None)
    assert claude_setup.reach() == "absent"


def test_the_reach_is_none_with_no_claude_and_a_copy_placed(placed, monkeypatch):
    monkeypatch.setattr(claude_setup, "_claude", lambda: None)
    assert claude_setup.reach() is None


@pytest.mark.parametrize("listed", ["not json", '{"a": 1}'])
def test_the_reach_is_none_when_the_plugin_list_fails(placed, fake_claude, listed):
    claude_setup.write_endpoint_file()
    (fake_claude / "plugins.json").write_text(listed)
    assert claude_setup.reach() is None


HELD_CLAUDE = """#!/bin/sh
sleep 30 &
echo $! > "$FAKE_CLAUDE_DIR/child"
echo '[]'
exit 0
"""


@ASKS_CLAUDE
def test_the_reach_is_none_past_its_bound_and_kills_a_child_holding_the_pipes(
        placed, fake_claude):
    import time

    exe = Path(shutil.which("claude"))
    exe.write_text(HELD_CLAUDE)
    claude_setup.write_endpoint_file()
    began = time.monotonic()
    assert claude_setup.reach(timeout_s=0.5) is None
    assert time.monotonic() - began < 5.0
    child = int((fake_claude / "child").read_text())
    deadline = time.monotonic() + PROC_WAIT_S
    while _alive(child) and time.monotonic() < deadline:
        time.sleep(0.05)
    assert not _alive(child)


HELD_CLAUDE_WINDOWS = """\
import os, subprocess, sys
state = os.environ["FAKE_CLAUDE_DIR"]
subprocess.Popen(
    [sys.executable, "-c",
     "import os, time; p = os.path.join(os.environ['FAKE_CLAUDE_DIR'], 'child');"
     "open(p, 'w', encoding='utf-8').write(str(os.getpid())); time.sleep(60)"],
    close_fds=False)
with open(os.path.join(state, "self"), "w", encoding="utf-8") as fh:
    fh.write(str(os.getpid()))
"""
#: The same, and the stand-in itself never answers within a bound either.
HANGING_CLAUDE_WINDOWS = HELD_CLAUDE_WINDOWS + "import time\ntime.sleep(60)\n"


def _alive(pid: int) -> bool:
    if os.name == "nt":
        import psutil

        try:
            return psutil.Process(pid).is_running()
        except psutil.Error:
            return False
    try:
        stat_line = Path(f"/proc/{pid}/stat").read_text()
    except OSError:
        return False
    return stat_line.rsplit(")", 1)[1].split()[0] != "Z"


def test_the_reach_is_none_with_no_endpoint_command(turns_env, placed, fake_claude):
    _runner_listed(fake_claude)
    claude_setup.write_endpoint_file()
    write_config(turns_env, '[claude]\nendpoint = "relative/endpoint"\n')
    assert claude_setup.reach() is None


def test_the_reach_is_none_for_a_runner_listed_disabled(placed, fake_claude):
    _runner_listed(fake_claude, enabled=False)
    claude_setup.write_endpoint_file()
    assert claude_setup.reach() is None


def test_the_reach_is_none_when_endpoint_json_names_another_executable(placed, fake_claude):
    import sys

    _runner_listed(fake_claude)
    _name_in_endpoint_file(placed, sys.executable)
    assert claude_setup.reach() is None


@pytest.mark.skipif(os.name == "nt", reason="Windows asks claude through the core's run")
def test_the_reach_is_none_without_posix_process_groups(placed, fake_claude, monkeypatch):
    _runner_listed(fake_claude)
    claude_setup.write_endpoint_file()
    monkeypatch.delattr(os, "killpg", raising=False)
    assert claude_setup.reach() is None
    assert "plugin list --json" not in _log(fake_claude)


@pytest.mark.skipif(os.name != "nt", reason="the job that ends a hanging claude is Windows")
@pytest.mark.parametrize("source", [
    pytest.param(HANGING_CLAUDE_WINDOWS, id="claude-hangs"),
    pytest.param(HELD_CLAUDE_WINDOWS, id="its-child-holds-the-output")])
def test_the_reach_is_none_past_its_bound_and_ends_a_hanging_claude_and_its_child(
        placed, fake_claude, source):
    """A `claude` that sleeps, or one that has ended, and a child of it that keeps the
    output open are both gone once the bound passes, and the reach has an answer."""
    import time

    from moxi_dev.testing import console_script

    exe = Path(shutil.which("claude"))
    console_script(exe.parent, "claude", source)
    claude_setup.write_endpoint_file()
    began = time.monotonic()
    assert claude_setup.reach(timeout_s=3.0) is None
    elapsed = time.monotonic() - began
    assert 2.5 <= elapsed < 12.0
    self_pid = int((fake_claude / "self").read_text())
    child = int((fake_claude / "child").read_text())
    deadline = time.monotonic() + PROC_WAIT_S
    while (_alive(self_pid) or _alive(child)) and time.monotonic() < deadline:
        time.sleep(0.05)
    assert not _alive(self_pid)
    assert not _alive(child)


def test_the_reach_is_none_when_the_named_claude_is_not_there(placed, monkeypatch, tmp_path):
    """A `claude` the reach was told about, which is not on disk, answers at once."""
    import time

    missing = tmp_path / ("claude.exe" if os.name == "nt" else "claude")
    monkeypatch.setattr(claude_setup, "_claude", lambda: str(missing))
    claude_setup.write_endpoint_file()
    began = time.monotonic()
    assert claude_setup.reach(timeout_s=5.0) is None
    assert time.monotonic() - began < 2.0


def _tree(*roots: Path) -> dict:
    out = {}
    for root in roots:
        for path in [root, *root.rglob("*")] if root.exists() else []:
            info = path.lstat()
            out[path] = (info.st_mtime_ns, info.st_size, info.st_mode)
    return out


def test_the_reach_writes_nothing(turns_env, placed, fake_claude, claude_root):
    from moxi.paths import Layout

    _runner_listed(fake_claude)
    claude_setup.write_endpoint_file()
    layout = Layout("turns")
    roots = (turns_env, claude_root, layout.data_dir(), layout.state_dir(),
             layout.config_dir())
    before = _tree(*roots)
    assert claude_setup.reach() == "start"
    assert _tree(*roots) == before


def test_claude_is_started_with_a_copy_of_this_env(monkeypatch):
    """`_run` gives its command a mapping, a copy of this process's env."""
    seen = []
    real = subprocess.run

    def run(*args, **kwargs):
        seen.append(kwargs.get("env", None))
        return real(*args, **kwargs)

    monkeypatch.setattr(subprocess, "run", run)
    monkeypatch.setenv("MOXI_START_MARK", "from-this-process")
    done = claude_setup._run([sys.executable, "-c",
                              "import os; print(os.environ.get('MOXI_START_MARK', ''))"])
    assert done.returncode == 0
    assert done.stdout.strip() == "from-this-process"
    assert len(seen) == 1
    env = seen[0]
    assert isinstance(env, dict) and env is not os.environ
    assert env == dict(os.environ)
    assert env["MOXI_START_MARK"] == "from-this-process"
