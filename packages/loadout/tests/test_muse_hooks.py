"""Muse's hook entries in its settings.json and its lines in the runner's table."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import loadout_kit as kit
import pytest

from moxi import paths
from moxi_dev.testing import toml_string
from moxi_loadout import harness, hook_files, install, stores, teardown

GUARD = '[hook.guard]\nevent = "PreToolUse"\nmatcher = "Read"\ncommand = "guard"\n'
ONLY_MUSE = GUARD + 'harnesses = ["muse"]\n'
SERVER = f'[mcp.srv]\ncommand = {toml_string(sys.executable)}\nharnesses = ["muse"]\n'


@pytest.fixture
def loadout(loadout_dir):
    kit.configure(loadout_dir)
    return loadout_dir


def _settings(data=None) -> Path:
    path = harness.settings_file("muse")
    path.parent.mkdir(parents=True, exist_ok=True)
    if data is not None:
        path.write_text(json.dumps(data, indent=2), encoding="utf-8")
    return path


def _use_muse() -> None:
    """A file of Muse's own in its folder, so Muse is there with no settings file."""
    home = harness.home("muse")
    home.mkdir(parents=True, exist_ok=True)
    (home / "state.json").write_text("{}", encoding="utf-8")


def _json(path: Path) -> dict:
    return json.loads(path.read_bytes())


def _rows(outcome, name: str = "muse") -> dict:
    return {(r.kind, r.name): r for r in outcome.rows if r.harness == name}


def _guard(loadout: Path, hook: str = GUARD, extra: str = "") -> None:
    kit.manifest(loadout, f'[user]\nhooks = ["guard"]\n{extra}{hook}')


def _command(name: str = "guard") -> str:
    return hook_files.muse_command(name, windows=sys.platform == "win32")


def test_a_hook_goes_to_muse_as_one_string_and_a_line_in_the_table(loadout):
    _settings({"schema_version": 1, "model": "m"})
    _guard(loadout)
    outcome = install.install()
    assert outcome.code == 0, outcome.text()
    settings = _json(harness.settings_file("muse"))
    assert settings["model"] == "m" and settings["schema_version"] == 1
    assert settings["hooks"] == {"PreToolUse": [
        {"matcher": "read_file", "hooks": [{"type": "command", "command": _command(),
                                            "timeout": 601}]}]}
    table = _json(stores.hooks_path())
    assert table["muse"] == {"guard": {"command": "guard", "event": "PreToolUse",
                                       "matcher": "Read", "timeout": 600}}
    assert table["hooks"] == {} and table["rules"] == {}
    assert _rows(outcome)["hook", "guard"].state == "ok"
    assert _rows(install.status())["hook", "guard"].state == "ok"


#: The 16 hard folder names a Windows entry was tried on, by cmd.exe itself.
HARD_NAMES = ["two  spaces", "a & b&c", "Program Files (x86)", "50% off", "x %PATH% y",
              "x %NOSUCH% y", "hey! you!x!", "O'Brien d'x", "é ü 漢字 ñ", "n" * 173, "a^b ^c",
              "a,b;c=d e", "[a] {b} @c #d $e ~f `g +h", "-a .b", "a&b",
              "a & (x86) 50% é^b,c!"]


def test_caret_escapes_what_cmd_reads():
    assert hook_files.caret("C:\\First Last\\a&b") == "C:\\First^ Last\\a^&b"
    assert hook_files.caret("50%PATH%") == "50^%^PATH^%"
    assert hook_files.caret("é (x86)") == "é^ ^(x86^)"


@pytest.mark.skipif(os.name != "nt", reason="cmd.exe runs the Windows form")
@pytest.mark.parametrize("name", HARD_NAMES)
def test_the_windows_entry_starts_the_runner_in_each_hard_dir(tmp_path, name):
    runner_dir = tmp_path / name[:120]
    runner_dir.mkdir()
    program = Path(shutil.copy2(paths.script(hook_files.SCRIPT), runner_dir / "moxi-loadout-hook.exe"))
    table = tmp_path / "täble.json"
    table.write_text(json.dumps({"muse": {"guard": {"event": "PreToolUse", "command": "exit 2",
                                                    "matcher": "", "timeout": 5}}}),
                     encoding="utf-8")
    command = hook_files.muse_command("guard", windows=True, script=program, table=table)
    body = json.dumps({"hook_event_name": "PreToolUse", "tool_name": "read_file",
                       "tool_input": {"path": "x"}, "cwd": str(tmp_path),
                       "permission_mode": "default", "session_id": "s"})
    proc = subprocess.run(f'"{os.environ.get("COMSPEC", "cmd.exe")}" /C "{command}"',
                          input=body.encode(), capture_output=True, timeout=60)
    assert json.loads(proc.stdout)["hookSpecificOutput"]["permissionDecision"] == "deny"


def _shells() -> list[str]:
    return [shell for shell in ("sh", "bash", "zsh", "fish") if shutil.which(shell)]


@pytest.mark.skipif(os.name == "nt", reason="the person's $SHELL runs it on Linux and macOS")
@pytest.mark.parametrize("text", ["plain", "with space", "O'Brien d'x", "é ü 漢字", "a\\b",
                                  "$HOME `x` *", "50% off", ""])
def test_a_posix_word_reads_back_the_same_in_every_shell(text):
    for shell in _shells():
        proc = subprocess.run([shell, "-c", f"printf '%s|' {hook_files.posix_word(text)}"],
                              capture_output=True, timeout=30)
        assert proc.stdout.decode() == text + "|", shell


@pytest.mark.skipif(os.name == "nt", reason="the person's $SHELL runs it on Linux and macOS")
def test_the_posix_entry_starts_the_runner_from_hard_paths_in_every_shell(tmp_path):
    runner_dir = tmp_path / "hörk O'Brien d'x"
    runner_dir.mkdir()
    program = Path(shutil.copy2(paths.script(hook_files.SCRIPT), runner_dir / "moxi-loadout-hook"))
    table = tmp_path / "täble with space.json"
    table.write_text(json.dumps({"muse": {"guard": {"event": "PreToolUse", "command": "exit 2",
                                                    "matcher": "", "timeout": 5}}}),
                     encoding="utf-8")
    cwd = tmp_path / "wörk hére"
    cwd.mkdir()
    command = hook_files.muse_command("guard", windows=False, script=program, table=table)
    body = json.dumps({"hook_event_name": "PreToolUse", "tool_name": "read_file",
                       "tool_input": {"path": "x"}, "cwd": str(cwd),
                       "permission_mode": "default", "session_id": "s"})
    for shell in _shells():
        proc = subprocess.run([shell, "-c", command], input=body.encode(), capture_output=True,
                              timeout=60)
        answer = json.loads(proc.stdout)["hookSpecificOutput"]
        assert answer["permissionDecision"] == "deny", (shell, proc.stderr)


@pytest.mark.parametrize("event, matcher, written", [
    ("PreToolUse", "Read", "read_file"),
    ("PreToolUse", "Write|Edit", "edit_file|write_file"),
    ("PreToolUse", "Grep", "search"),
    ("PreToolUse", "Bash", ""),
    ("PreToolUse", "Monitor", ""),
    ("PreToolUse", "mcp__srv__ping", ""),
    ("PreToolUse", "Edit.*", ""),
    ("PreToolUse", "", ""),
    ("PreToolUse", "Read|TodoWrite", ""),
    ("PostToolUse", "Write", "write_file"),
    ("Stop", "", ""),
    ("UserPromptSubmit", "x", ""),
    ("SessionStart", "startup", ""),
])
def test_the_entry_names_muses_own_tools_only_where_each_was_shown_to_hit(event, matcher,
                                                                         written):
    assert hook_files.muse_matcher(event, matcher, windows=False) == written


@pytest.mark.parametrize("event", ["SubagentStart", "SubagentStop"])
def test_a_subagent_entry_takes_the_shape_of_a_real_subagents_id(event):
    assert hook_files.muse_matcher(event, "", windows=False).startswith("[0-9a-f]{8}-")


def test_the_windows_entry_names_powershell_and_takes_monitor_too():
    assert hook_files.muse_matcher("PreToolUse", "Bash", windows=True) == ""
    assert hook_files.muse_matcher("PreToolUse", "Read", windows=True) == "read_file"


def test_a_file_loadout_made_gets_its_schema_and_goes_at_the_last_removal(loadout):
    _use_muse()
    _guard(loadout, ONLY_MUSE)
    assert install.install().code == 0
    path = harness.settings_file("muse")
    assert _json(path)["schema_version"] == 1
    kit.manifest(loadout, "[user]\n")
    assert install.install().code == 0
    assert not path.exists()
    assert not stores.hooks_path().exists()


@pytest.mark.parametrize("last", ["hook", "server"])
def test_a_made_file_with_a_hook_and_a_server_goes_whichever_leaves_last(loadout, last):
    _use_muse()
    both = '[user]\nhooks = ["guard"]\nmcp = ["srv"]\n' + SERVER + ONLY_MUSE
    kit.manifest(loadout, both)
    assert install.install().code == 0, install.status().text()
    path = harness.settings_file("muse")
    assert set(_json(path)) == {"schema_version", "hooks", "mcpServers"}
    keep = ONLY_MUSE if last == "hook" else SERVER
    listed = 'hooks = ["guard"]' if last == "hook" else 'mcp = ["srv"]'
    kit.manifest(loadout, f"[user]\n{listed}\n{keep}")
    assert install.install().code == 0
    assert path.exists()
    kit.manifest(loadout, "[user]\n")
    assert install.install().code == 0
    assert not path.exists()


def test_a_file_the_person_had_stays_with_their_keys(loadout):
    path = _settings({"schema_version": 1, "model": "m"})
    _guard(loadout)
    assert install.install().code == 0
    kit.manifest(loadout, "[user]\n")
    assert install.install().code == 0
    assert _json(path) == {"schema_version": 1, "model": "m"}


def test_a_file_that_is_not_strict_json_is_refused(loadout):
    path = _settings()
    path.write_text('{"schema_version": 1, "x": NaN}', encoding="utf-8")
    _guard(loadout)
    outcome = install.install()
    assert _rows(outcome)["hook", "guard"].state == "blocked"
    assert path.read_text(encoding="utf-8") == '{"schema_version": 1, "x": NaN}'


def test_status_reads_ok_after_muse_rewrites_the_file_and_uninstall_keeps_its_keys(loadout):
    path = _settings({"schema_version": 1})
    _guard(loadout)
    assert install.install().code == 0
    data = _json(path)
    rewritten = {"model": "m", "hooks": data["hooks"], "schema_version": 1, "skills": {}}
    path.write_text(json.dumps(rewritten, ensure_ascii=False, indent=4), encoding="utf-8")
    assert _rows(install.status())["hook", "guard"].state == "ok"
    assert teardown.teardown() == 0
    assert _json(path) == {"model": "m", "schema_version": 1, "skills": {}}


def test_two_installs_in_a_row_write_nothing(loadout):
    path = _settings({"schema_version": 1})
    _guard(loadout)
    assert install.install().code == 0
    before = path.read_bytes(), stores.hooks_path().read_bytes()
    assert install.install().code == 0
    assert (path.read_bytes(), stores.hooks_path().read_bytes()) == before


def test_a_changed_matcher_keeps_the_old_pair_in_the_table_until_the_last_write(loadout):
    _settings({"schema_version": 1})
    _guard(loadout)
    assert install.install().code == 0
    data = json.loads((stores.state_dir() / "ledger.json").read_bytes()) if (
        stores.state_dir() / "ledger.json").exists() else None
    new = {"event": "PreToolUse", "matcher": "Write", "command": "guard", "timeout": 600}
    hook_files.prepare_table(data or {"entries": []}, {}, {"guard": new})
    line = _json(stores.hooks_path())["muse"]["guard"]
    assert line["matcher"] == "Write" and ["PreToolUse", "Read"] in line["previous"]
    _guard(loadout, GUARD.replace('"Read"', '"Write"'))
    assert install.install().code == 0
    assert "previous" not in _json(stores.hooks_path())["muse"]["guard"]
    group, = _json(harness.settings_file("muse"))["hooks"]["PreToolUse"]
    assert group["matcher"] == "write_file"


def test_a_table_that_is_gone_reads_missing(loadout):
    _settings({"schema_version": 1})
    _guard(loadout)
    assert install.install().code == 0
    stores.hooks_path().unlink()
    row = _rows(install.status())["hook", "guard"]
    assert row.state == "missing" and "table" in row.reason
    from moxi_loadout import doctor

    hooks = next(r for r in doctor.rows() if r.name == "hooks")
    assert hooks.state == "warn" and hooks.problem.startswith("A Muse hook is missing")
    assert hooks.fix_command == "moxi loadout install"
    assert install.install().code == 0
    assert _rows(install.status())["hook", "guard"].state == "ok"


def test_a_runner_that_is_gone_reads_missing(loadout, monkeypatch):
    _settings({"schema_version": 1})
    _guard(loadout)

    def gone(name):
        raise FileNotFoundError(name)

    monkeypatch.setattr(hook_files.paths, "script", gone)
    outcome = install.install()
    row = _rows(outcome)["hook", "guard"]
    assert row.state == "missing" and row.reason == hook_files.RUNNER_MISSING
    assert "hooks" not in _json(harness.settings_file("muse"))


def test_without_muse_no_file_changes(loadout):
    _guard(loadout)
    outcome = install.install()
    assert not _rows(outcome)
    assert not harness.home("muse").exists()


def _files(*names: str) -> dict:
    found = {}
    for name in names:
        for path in (harness.settings_file(name), harness.home(name) / hook_files.GROK_FILE):
            if path.exists():
                found[str(path)] = path.read_bytes()
    return found


def test_claudes_and_groks_files_and_rows_do_not_change_when_muse_gets_a_hook(loadout):
    kit.use_grok()
    _guard(loadout)
    assert install.install().code == 0
    before, rows = _files("claude", "codex", "grok"), {
        key: (r.state, r.reason) for key, r in _rows(install.status(), "grok").items()}
    grok_line = _json(stores.hooks_path())["hooks"]
    _settings({"schema_version": 1})
    assert install.install().code == 0
    assert _files("claude", "codex", "grok") == before
    assert _json(stores.hooks_path())["hooks"] == grok_line
    assert {key: (r.state, r.reason) for key, r in _rows(install.status(), "grok").items()} == rows
    assert "guard" in _json(stores.hooks_path())["muse"]


def test_disable_for_muse_leaves_groks_line_and_entry(loadout):
    from moxi_loadout import writes

    kit.use_grok()
    _settings({"schema_version": 1})
    _guard(loadout)
    assert install.install().code == 0
    grok = _files("grok"), _json(stores.hooks_path())["hooks"]
    writes.disable("hook:guard@muse")
    assert install.install().code == 0
    assert (_files("grok"), _json(stores.hooks_path())["hooks"]) == grok
    assert "muse" not in _json(stores.hooks_path())
    assert "hooks" not in _json(harness.settings_file("muse"))
    assert _rows(install.status())["hook", "guard"].state == "off"


def test_uninstall_takes_muses_entry_and_line_out(loadout):
    path = _settings({"schema_version": 1, "model": "m"})
    _guard(loadout)
    assert install.install().code == 0
    assert teardown.teardown() == 0
    assert _json(path) == {"schema_version": 1, "model": "m"}
    assert not stores.hooks_path().exists()


def test_the_table_maps_muses_server_names_to_the_persons(loadout):
    _settings({"schema_version": 1, "mcpServers": {
        "two-b": {"command": "x"}, "a-b": {"command": "y"}, "a_b": {"command": "z"}}})
    _guard(loadout)
    assert install.install().code == 0
    assert _json(stores.hooks_path())["muse_servers"] == {"two_b": "two-b"}
