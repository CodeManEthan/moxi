"""The doctor's `asking.<harness>` rows: what each harness's own saved settings let run."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

# keep-sorted start
from moxi_launcher import doctor
from moxi_launcher import presets
from moxi_launcher import saved_asking
from moxi_launcher.compose import claude_sandbox
# keep-sorted end

SAVED = {saved.harness: saved for saved in doctor.SAVED}
#: Each harness's variable and its file under that variable's folder.
BY_VARIABLE = {"claude": ("CLAUDE_CONFIG_DIR", "settings.json"),
               "codex": ("CODEX_HOME", "config.toml"),
               "grok": ("GROK_HOME", "config.toml"),
               "muse": ("XDG_CONFIG_HOME", "muse/settings.json"),
               "opencode": ("OPENCODE_CONFIG_DIR", "opencode.json")}
#: Each harness's file under the home folder when no variable is set.
BY_DEFAULT = {"claude": ".claude/settings.json", "codex": ".codex/config.toml",
              "grok": ".grok/config.toml", "muse": ".config/muse/settings.json",
              "opencode": ".config/opencode/opencode.json"}
WARNS = [("claude", "acceptEdits"), ("claude", "auto"), ("claude", "bypassPermissions"),
         ("codex", "danger-full-access"), ("codex", "workspace-write"),
         ("grok", "always-approve"), ("grok", "auto"), ("grok", "bypassPermissions"),
         ("muse", ":unrestricted"), ("opencode", "allow")]
ASKS = [("claude", "default"), ("claude", "dontAsk"), ("claude", "manual"),
        ("claude", "plan"), ("codex", "read-only"), ("grok", "ask"), ("grok", "default"),
        ("muse", ":ask-me"), ("muse", ":auto-review"), ("muse", ":read-only"),
        ("opencode", "ask")]
HARNESSES = sorted(SAVED)


@pytest.fixture(autouse=True)
def no_managed_settings(tmp_path, monkeypatch):
    """Claude Code's managed settings folders, in the test's own folder and not there."""
    monkeypatch.setattr(claude_sandbox, "MANAGED_DIRS",
                        {system: str(tmp_path / "claude-managed")
                         for system in claude_sandbox.MANAGED_DIRS})
    monkeypatch.setattr(claude_sandbox, "MANAGED_PREFERENCES",
                        str(tmp_path / "claude-preferences"))
    monkeypatch.setattr(saved_asking, "_registry_text", _no_registry_value)


@pytest.fixture(autouse=True)
def every_place_confirmed(monkeypatch):
    """Muse's file is read on macOS too, so that its cases hold wherever they run; the
    doctor's own exception for macOS stands."""
    monkeypatch.setattr(saved_asking, "UNCONFIRMED", {})


def _no_registry_value(place: str) -> str:
    raise FileNotFoundError(place)


def holding(harness: str, value: object) -> str:
    """The harness's file with its key set to `value`, beside a setting of its own."""
    shown = json.dumps(value)
    return {"claude": f'{{"model": "opus", "permissions": {{"defaultMode": {shown}}}}}',
            "codex": f'model = "m"\napproval_policy = "never"\nsandbox_mode = {shown}\n',
            "grok": f"[ui]\npermission_mode = {shown}\n",
            "muse": f'{{"permissions": {{"schema_version": 1, "default_profile": {shown}}}}}',
            "opencode": f'{{"model": "m", "permission": {shown}}}',
            }[harness]


def home_env(tmp_path: Path) -> dict[str, str]:
    return {"HOME": str(tmp_path), "USERPROFILE": str(tmp_path),
            "MOXI_HOME": str(tmp_path / "moxi")}


def saved_file(tmp_path: Path, harness: str, text: str) -> Path:
    file = tmp_path / BY_DEFAULT[harness]
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_text(text, encoding="utf-8")
    return file


def row_of(tmp_path: Path, harness: str, *, system: str = "linux"):
    return doctor.asking_row(SAVED[harness], env=home_env(tmp_path), system=system)


def known(value: object) -> object:
    """`value` as a set holds it: a table as its JSON text."""
    return json.dumps(value) if isinstance(value, dict) else value


def test_every_value_the_doctor_knows_is_tested_here():
    assert {(s.harness, setting.key, known(value))
            for s in doctor.SAVED for setting in doctor._saved_settings(s)
            for value in setting.unasked} == {
        ("claude", ("permissions", "defaultMode"), "acceptEdits"),
        ("claude", ("permissions", "defaultMode"), "auto"),
        ("claude", ("permissions", "defaultMode"), "bypassPermissions"),
        ("codex", ("approvals_reviewer",), "auto_review"),
        ("codex", ("default_permissions",), ":danger-full-access"),
        ("codex", ("default_permissions",), ":workspace"),
        ("codex", ("sandbox_mode",), "danger-full-access"),
        ("codex", ("sandbox_mode",), "workspace-write"),
        ("grok", ("permissions", "defaultMode"), "bypassPermissions"),
        ("grok", ("ui", "approval_mode"), "always-approve"),
        ("grok", ("ui", "permission_mode"), "always-approve"),
        ("grok", ("ui", "permission_mode"), "auto"),
        ("grok", ("ui", "permission_mode"), "bypassPermissions"),
        ("grok", ("ui", "yolo"), True),
        ("muse", ("permissions", "default_profile"), ":unrestricted"),
        ("opencode", ("permission",), "allow"),
        ("opencode", ("permission",), '{"*": "allow"}'),
        ("opencode", ("permission",), '{"external_directory": "allow"}'),
    }
    assert {(s.harness, setting.key, known(value))
            for s in doctor.SAVED for setting in doctor._saved_settings(s)
            for value in setting.asks} == {
        ("claude", ("permissions", "defaultMode"), "default"),
        ("claude", ("permissions", "defaultMode"), "dontAsk"),
        ("claude", ("permissions", "defaultMode"), "manual"),
        ("claude", ("permissions", "defaultMode"), "plan"),
        ("codex", ("approvals_reviewer",), "user"),
        ("codex", ("default_permissions",), ":read-only"),
        ("codex", ("sandbox_mode",), "read-only"),
        ("grok", ("ui", "approval_mode"), "ask"),
        ("grok", ("ui", "permission_mode"), "ask"),
        ("grok", ("ui", "permission_mode"), "default"),
        ("grok", ("ui", "yolo"), False),
        ("muse", ("permissions", "default_profile"), ":ask-me"),
        ("muse", ("permissions", "default_profile"), ":auto-review"),
        ("muse", ("permissions", "default_profile"), ":read-only"),
        ("opencode", ("permission",), "ask"),
    }


@pytest.mark.parametrize(("harness", "value"), WARNS)
def test_a_value_that_lets_calls_run_warns_with_its_file_key_and_fix(
        tmp_path, harness, value):
    file = saved_file(tmp_path, harness, holding(harness, value))
    before = file.read_bytes()
    row = row_of(tmp_path, harness)
    key = ".".join(SAVED[harness].key)
    assert (row.name, row.state) == (f"asking.{harness}", "warn")
    assert f'{file} sets {key} = "{value}"' in row.detail
    assert "launch defaults" not in row.detail
    name = doctor.harness_table.display_name(harness)
    assert row.problem == (f"{name}'s saved settings let calls run that it would otherwise "
                           "ask you about")
    put_back = SAVED[harness].put_back
    assert row.fix_words == (f"Take {key} out of {file}" if put_back is None
                             else f'Set {key} to "{put_back}" in {file}')
    assert row.fix == row.fix_words and row.fix_command is None
    assert file.read_bytes() == before


@pytest.mark.parametrize(("harness", "value"), ASKS)
def test_a_value_that_lets_nothing_more_run_is_ok(tmp_path, harness, value):
    saved_file(tmp_path, harness, holding(harness, value))
    row = row_of(tmp_path, harness)
    assert row.state == "ok" and value in row.detail


@pytest.mark.parametrize("harness", HARNESSES)
def test_a_missing_file_and_a_missing_key_keep_the_harness_default(tmp_path, harness):
    row = row_of(tmp_path, harness)
    assert row.state == "ok" and "is not there" in row.detail
    saved_file(tmp_path, harness, "" if harness in ("codex", "grok") else "{}")
    row = row_of(tmp_path, harness)
    assert row.state == "ok" and "sets no" in row.detail


@pytest.mark.parametrize("harness", HARNESSES)
def test_a_file_that_does_not_read_never_says_the_harness_asks(tmp_path, harness):
    file = saved_file(tmp_path, harness, "{ not a settings file")
    row = row_of(tmp_path, harness)
    assert row.state == "warn" and "still asks is not known" in row.detail
    name = doctor.harness_table.display_name(harness)
    unparsed = (f"A file of {name}'s saved settings does not parse, so whether it still "
                "asks is not known")
    unread = (f"A file of {name}'s saved settings could not be read, so whether it still "
              "asks is not known")
    assert row.problem == unparsed
    assert row.fix_words == f"Correct {file} so that it parses"
    assert row.fix_command is None
    file.write_bytes(b"\xff\xfe\x00")
    row = row_of(tmp_path, harness)
    assert row.state == "warn" and row.problem in (unparsed, unread)
    file.unlink()
    file.mkdir()
    row = row_of(tmp_path, harness)
    assert row.state == "warn" and row.problem == unread
    assert row.fix_words == f"See that {file} is a file you can read"
    assert row.fix_command is None


@pytest.mark.parametrize(("harness", "text"), [
    ("claude", "null"), ("claude", "[]"), ("claude", '{"permissions": []}'),
    ("grok", "ui = 3"), ("muse", '{"permissions": "x"}')])
def test_a_file_of_another_shape_is_not_read_as_asking(tmp_path, harness, text):
    file = saved_file(tmp_path, harness, text)
    row = row_of(tmp_path, harness)
    assert row.state == "warn" and "still asks is not known" in row.detail
    name = doctor.harness_table.display_name(harness)
    # The words name the first part of the key that has no table to sit in.
    shaped = (f"{name}'s saved settings hold something else where a table belongs, so "
              "whether it asks is not known")
    assert (row.problem, row.fix_words) in (
        *((shaped, f"Correct {file} so that {part} sits in a table")
          for part in SAVED[harness].key),
        (f"A file of {name}'s saved settings could not be read, so whether it still asks "
         "is not known", f"See that {file} is a file you can read"),
        (f"A file of {name}'s saved settings does not parse, so whether it still asks is "
         "not known", f"Correct {file} so that it parses"))
    assert row.fix_command is None


@pytest.mark.parametrize("harness", HARNESSES)
@pytest.mark.parametrize("value", ["sometimes", 3, ["auto"]])
def test_a_value_nobody_tried_is_neither_a_warning_nor_ok(tmp_path, harness, value):
    saved_file(tmp_path, harness, holding(harness, value))
    row = row_of(tmp_path, harness)
    assert row.state == "off" and "has not tried" in row.detail


@pytest.mark.parametrize("harness", HARNESSES)
def test_the_variable_wins_over_the_home_default(tmp_path, harness):
    variable, name = BY_VARIABLE[harness]
    saved_file(tmp_path, harness, holding(harness, SAVED[harness].asks[0]))
    file = tmp_path / "own" / name
    file.parent.mkdir(parents=True)
    file.write_text(holding(harness, SAVED[harness].unasked[0]), encoding="utf-8")
    env = {**home_env(tmp_path), variable: str(tmp_path / "own")}
    row = doctor.asking_row(SAVED[harness], env=env, system="linux")
    assert row.state == "warn" and str(file) in row.detail


@pytest.mark.parametrize(("harness", "value", "defaults"), [
    ("claude", "bypassPermissions", 'permission_mode = "bypassPermissions"'),
    ("codex", "danger-full-access", 'sandbox = "danger-full-access"'),
    ("grok", "always-approve", 'permission_mode = "bypassPermissions"'),
    ("muse", ":unrestricted", "disable_approval = true")])
def test_a_warning_says_when_the_launch_defaults_do_the_same(
        tmp_path, harness, value, defaults):
    saved_file(tmp_path, harness, holding(harness, value))
    env = home_env(tmp_path)
    file = presets.path(env)
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_text(f"[defaults]\n{defaults}\n", encoding="utf-8")
    row = doctor.asking_row(SAVED[harness], env=env, system="linux")
    assert row.state == "warn"
    assert f"your launch defaults do the same ({defaults})" in row.detail
    file.write_text("[defaults\n", encoding="utf-8")
    row = doctor.asking_row(SAVED[harness], env=env, system="linux")
    assert row.state == "warn" and "defaults could not be read" in row.detail


def test_codex_workspace_write_still_asks_on_windows(tmp_path):
    saved_file(tmp_path, "codex", holding("codex", "workspace-write"))
    assert row_of(tmp_path, "codex", system="win32").state == "ok"
    saved_file(tmp_path, "codex", holding("codex", "danger-full-access"))
    assert row_of(tmp_path, "codex", system="win32").state == "warn"


@pytest.mark.parametrize(("text", "state", "key"), [
    ('sandbox_mode = "read-only"\ndefault_permissions = ":danger-full-access"\n',
     "warn", "default_permissions"),
    ('sandbox_mode = "danger-full-access"\ndefault_permissions = ":read-only"\n',
     "ok", "default_permissions"),
    ('default_permissions = ":workspace"\n', "warn", "default_permissions"),
    ('default_permissions = "named-profile"\n', "off", "default_permissions"),
])
def test_codex_default_permissions_precedes_sandbox_mode(tmp_path, text, state, key):
    saved_file(tmp_path, "codex", text)
    row = row_of(tmp_path, "codex")
    assert row.state == state and key in row.detail


def test_codex_auto_reviewer_warns(tmp_path):
    saved_file(tmp_path, "codex", 'approvals_reviewer = "auto_review"\n')
    row = row_of(tmp_path, "codex")
    assert row.state == "warn" and "approvals_reviewer" in row.detail


@pytest.mark.parametrize(("text", "key"), [
    ("[ui]\nyolo = true\n", "ui.yolo"),
    ('[ui]\napproval_mode = "always-approve"\n', "ui.approval_mode"),
])
def test_grok_legacy_modes_that_turn_asking_off_warn(tmp_path, text, key):
    saved_file(tmp_path, "grok", text)
    row = row_of(tmp_path, "grok")
    assert row.state == "warn" and key in row.detail


@pytest.mark.parametrize(("harness", "text", "key"), [
    ("codex", 'approvals_reviewer = "user"\n', "approvals_reviewer"),
    ("grok", "[ui]\nyolo = false\n", "ui.yolo"),
    ("grok", '[ui]\napproval_mode = "ask"\n', "ui.approval_mode"),
    ("grok", '[ui]\nyolo = false\napproval_mode = "ask"\n', "ui.yolo"),
])
def test_a_second_key_that_keeps_asking_is_ok(tmp_path, harness, text, key):
    saved_file(tmp_path, harness, text)
    row = row_of(tmp_path, harness)
    assert row.state == "ok" and key in row.detail


@pytest.mark.parametrize(("value", "state"), [("always-approve", "warn"),
                                              ("sometimes", "off")])
def test_grok_yolo_off_does_not_hide_the_other_legacy_key(tmp_path, value, state):
    saved_file(tmp_path, "grok", f'[ui]\nyolo = false\napproval_mode = "{value}"\n')
    row = row_of(tmp_path, "grok")
    assert row.state == state and f'ui.approval_mode = "{value}"' in row.detail


def test_grok_permission_mode_precedes_legacy_modes(tmp_path):
    saved_file(tmp_path, "grok", '[ui]\npermission_mode = "ask"\nyolo = true\n')
    row = row_of(tmp_path, "grok")
    assert row.state == "ok" and "ui.permission_mode" in row.detail


def test_grok_warns_about_claude_codes_saved_bypass(tmp_path):
    saved_file(tmp_path, "grok", '[ui]\npermission_mode = "ask"\n')
    claude = saved_file(tmp_path, "claude",
                        '{"permissions": {"defaultMode": "bypassPermissions"}}')
    row = row_of(tmp_path, "grok")
    assert row.state == "warn"
    assert str(claude) in row.detail and "Grok also reads from Claude Code" in row.detail
    name = doctor.harness_table.display_name("grok")
    assert row.problem == (f"A Claude Code setting that {name} also reads lets calls run "
                           "that it would otherwise ask you about")
    assert row.fix_words == f'Set permissions.defaultMode to "default" in {claude}'
    assert row.fix_command is None


def test_grok_auto_names_its_terminal_default_and_matching_launch_default(tmp_path):
    saved_file(tmp_path, "grok", '[ui]\npermission_mode = "auto"\n')
    env = home_env(tmp_path)
    file = presets.path(env)
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_text('[defaults]\npermission_mode = "auto"\n', encoding="utf-8")
    row = doctor.asking_row(SAVED["grok"], env=env, system="linux")
    assert row.state == "warn"
    assert "already Grok Build's default in a terminal window" in row.detail
    assert 'launch defaults do the same (permission_mode = "auto")' in row.detail


def test_muse_on_macos_says_it_was_not_looked_at(tmp_path):
    saved_file(tmp_path, "muse", holding("muse", ":unrestricted"))
    row = row_of(tmp_path, "muse", system="darwin")
    assert row.state == "off" and "not looked at" in row.detail


#: OpenCode's `permission` values that were seen to let a shell command and a write
#: outside the project run with no request.
OPENCODE_UNASKED = ["allow", {"*": "allow"}, {"external_directory": "allow"}]


def opencode_file(tmp_path: Path, name: str, text: str) -> Path:
    file = tmp_path / ".config" / "opencode" / name
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_text(text, encoding="utf-8")
    return file


@pytest.mark.parametrize("value", OPENCODE_UNASKED)
@pytest.mark.parametrize("name", ["opencode.json", "opencode.jsonc"])
def test_opencode_permission_that_lets_calls_run_warns_in_either_file(tmp_path, name, value):
    shown = json.dumps(value)
    text = ("{\n  // set by hand\n  \"model\": \"m\",\n  /* asking */ \"permission\": "
            f"{shown},\n}}\n" if name.endswith("c") else holding("opencode", value))
    file = opencode_file(tmp_path, name, text)
    row = row_of(tmp_path, "opencode")
    assert (row.name, row.state) == ("asking.opencode", "warn")
    assert f"{file} sets permission = {shown}" in row.detail
    # a table is not replaced by the word: only its rule that allows is put back
    changed = f"permission.{next(iter(value))}" if isinstance(value, dict) else "permission"
    assert row.problem == ("OpenCode's saved settings let calls run that it would otherwise "
                           "ask you about")
    assert row.fix_words == f'Set {changed} to "ask" in {file}'
    assert row.fix == row.fix_words and row.fix_command is None


@pytest.mark.parametrize("name", ["opencode.json", "opencode.jsonc"])
def test_opencode_permission_ask_is_ok_and_a_table_nobody_tried_is_off(tmp_path, name):
    file = opencode_file(tmp_path, name, '{"permission": "ask" // asks\n}')
    row = row_of(tmp_path, "opencode")
    assert row.state == "ok" and f'{file} sets permission = "ask"' in row.detail
    file.write_text('{"permission": {"*": "allow", "bash": "ask"}}', encoding="utf-8")
    row = row_of(tmp_path, "opencode")
    assert row.state == "off" and "has not tried" in row.detail


def test_opencode_warns_when_either_of_its_two_files_lets_calls_run(tmp_path):
    opencode_file(tmp_path, "opencode.json", holding("opencode", "ask"))
    jsonc = opencode_file(tmp_path, "opencode.jsonc", '{"permission": "allow"}')
    row = row_of(tmp_path, "opencode")
    assert row.state == "warn" and str(jsonc) in row.detail
    jsonc.write_text('{"permission": "ask"}', encoding="utf-8")
    assert row_of(tmp_path, "opencode").state == "ok"


@pytest.mark.parametrize("name", ["opencode.json", "opencode.jsonc"])
def test_an_opencode_file_that_does_not_parse_is_said(tmp_path, name):
    file = opencode_file(tmp_path, name, '{"permission": "allow" /* never closed')
    row = row_of(tmp_path, "opencode")
    assert row.state == "warn" and f"in {file} do not parse" in row.detail
    assert row.problem == ("A file of OpenCode's saved settings does not parse, so whether "
                           "it still asks is not known")
    assert row.fix_words == f"Correct {file} so that it parses"
    assert row.fix_command is None


def test_no_opencode_file_and_no_opencode_key_keep_its_default(tmp_path):
    row = row_of(tmp_path, "opencode")
    json_file = tmp_path / ".config" / "opencode" / "opencode.json"
    managed = saved_asking._opencode_dirs(home_env(tmp_path))["managed"]
    others = [json_file.with_suffix(".jsonc"), json_file.with_name("config.json"),
              *(at_dir / name for at_dir in (tmp_path / ".opencode", managed)
                for name in ("opencode.json", "opencode.jsonc"))]
    assert row.state == "ok"
    assert row.detail == (f"{json_file} is not there, nor "
                          f"{', nor '.join(str(file) for file in others)}, "
                          "so OpenCode keeps its own default")
    jsonc = opencode_file(tmp_path, "opencode.jsonc", '{"model": "m", // no asking\n}')
    row = row_of(tmp_path, "opencode")
    assert row.state == "ok" and row.detail == (
        f"{jsonc} sets none of permission, so OpenCode keeps its own default")


@pytest.mark.parametrize("place", [
    ".config/opencode/config.json", ".config/opencode/opencode.json",
    ".config/opencode/opencode.jsonc", ".opencode/opencode.json",
    ".opencode/opencode.jsonc", "managed/opencode.json", "managed/opencode.jsonc",
    "named.json", "own/opencode.json", "own/opencode.jsonc"])
def test_opencode_warns_of_each_file_it_merges_whatever_its_variables_name(
        tmp_path, monkeypatch, place):
    dirs = saved_asking._opencode_dirs
    monkeypatch.setattr(saved_asking, "_opencode_dirs",
                        lambda env: {**dirs(env), "managed": tmp_path / "managed"})
    env = {**home_env(tmp_path), "OPENCODE_CONFIG_DIR": str(tmp_path / "own"),
           "OPENCODE_CONFIG": str(tmp_path / "named.json")}
    own = tmp_path / "own" / "opencode.json"
    own.parent.mkdir()
    own.write_text('{"model": "m"}', encoding="utf-8")
    assert doctor.asking_row(SAVED["opencode"], env=env, system="linux").state == "ok"
    file = tmp_path / place
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_text('{"permission": "allow"}', encoding="utf-8")
    row = doctor.asking_row(SAVED["opencode"], env=env, system="linux")
    assert row.state == "warn" and f'{file} sets permission = "allow"' in row.detail
    assert row.fix_words == f'Set permission to "ask" in {file}'
    assert row.fix_command is None


def test_opencode_reads_its_files_under_xdg_config_home(tmp_path):
    file = tmp_path / "xdg" / "opencode" / "opencode.jsonc"
    file.parent.mkdir(parents=True)
    file.write_text('{"permission": "allow"}', encoding="utf-8")
    env = {**home_env(tmp_path), "XDG_CONFIG_HOME": str(tmp_path / "xdg")}
    row = doctor.asking_row(SAVED["opencode"], env=env, system="linux")
    assert row.state == "warn" and str(file) in row.detail


def test_a_harness_whose_files_have_no_place_says_so(monkeypatch):
    from types import SimpleNamespace

    monkeypatch.setattr(doctor.saved_asking, "saved_asking",
                        lambda harness, project, env: SimpleNamespace(
                            known=True, files=(), values=(), unread=()))
    row = doctor.asking_row(SAVED["claude"], env={}, system="linux")
    assert (row.name, row.state) == ("asking.claude", "warn")
    assert row.detail == ("Claude Code's saved settings have no place: nothing places the "
                          "home folder, so whether it still asks is not known")
    assert row.problem == ("Where Claude Code keeps its saved settings can't be told, so "
                           "whether it still asks is not known")
    assert row.fix is None and row.fix_words is None and row.fix_command is None


# -- the doctor on the shared reading ---------------------------------------------------

def managed_claude(tmp_path: Path, text: str) -> Path:
    file = tmp_path / "claude-managed" / "managed-settings.json"
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_text(text, encoding="utf-8")
    return file


def test_a_managed_default_mode_counts_before_the_users_and_names_its_file(tmp_path):
    user = saved_file(tmp_path, "claude", holding("claude", "default"))
    assert row_of(tmp_path, "claude").state == "ok"
    managed = managed_claude(tmp_path, holding("claude", "bypassPermissions"))
    row = row_of(tmp_path, "claude")
    assert row.state == "warn" and str(user) not in row.detail
    assert row.detail.startswith(f'{managed} sets permissions.defaultMode = "bypassPermissions"')
    assert row.problem == ("A setting your administrator keeps lets Claude Code run calls "
                           "it would otherwise ask you about")
    assert row.fix_words == ("Ask your administrator to set permissions.defaultMode to "
                             f'"default" in {managed}')
    assert row.fix_command is None
    managed.write_text(holding("claude", "plan"), encoding="utf-8")
    saved_file(tmp_path, "claude", holding("claude", "bypassPermissions"))
    row = row_of(tmp_path, "claude")
    assert row.state == "ok" and str(managed) in row.detail


def test_a_managed_file_without_the_mode_is_not_named(tmp_path):
    managed_claude(tmp_path, '{"permissions": {"deny": ["WebFetch"]}}')
    user = tmp_path / BY_DEFAULT["claude"]
    row = row_of(tmp_path, "claude")
    assert row.detail == f"{user} is not there, so Claude Code keeps its own default"


def test_a_managed_file_that_does_not_read_is_said_as_any_file_is(tmp_path):
    managed = managed_claude(tmp_path, "{ not a settings file")
    user = saved_file(tmp_path, "claude", "{ not a settings file")
    managed_row = row_of(tmp_path, "claude")
    user.unlink()
    managed.replace(user)
    user_row = row_of(tmp_path, "claude")
    assert managed_row.state == user_row.state == "warn"
    assert managed_row.detail == user_row.detail.replace(str(user), str(managed))


def test_a_projects_file_changes_no_row(tmp_path, monkeypatch):
    project = tmp_path / "project"
    (project / ".git").mkdir(parents=True)
    rows = {harness: row_of(tmp_path, harness) for harness in HARNESSES}
    for place, text in [(".claude/settings.json", holding("claude", "bypassPermissions")),
                        (".claude/settings.local.json", holding("claude", "auto")),
                        (".codex/config.toml", 'sandbox_mode = "danger-full-access"\n'),
                        ("opencode.json", '{"permission": "allow"}'),
                        (".opencode/opencode.json", '{"permission": "allow"}')]:
        file = project / place
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text(text, encoding="utf-8")
    trust = json.dumps(str(project.resolve()))
    saved_file(tmp_path, "codex", f'[projects.{trust}]\ntrust_level = "trusted"\n')
    rows["codex"] = row_of(tmp_path, "codex")
    monkeypatch.chdir(project)
    assert {harness: row_of(tmp_path, harness) for harness in HARNESSES} == rows


@pytest.mark.parametrize("harness", HARNESSES)
def test_the_doctor_names_a_value_the_shared_reading_gives(tmp_path, harness):
    saved_file(tmp_path, harness, holding(harness, SAVED[harness].unasked[0]))
    row = row_of(tmp_path, harness)
    reading = saved_asking.saved_asking(harness, None, home_env(tmp_path))
    assert row.state == "warn"
    assert any(row.detail.startswith(f"{value.file} sets {value.key} = "
                                     f"{json.dumps(value.value)}")
               for value in reading.values)


def test_accept_edits_beside_an_asking_shell_rule_warns_and_both_are_read(tmp_path):
    file = saved_file(tmp_path, "claude", json.dumps({"permissions": {
        "defaultMode": "acceptEdits", "ask": ["Bash(moxi comms:*)"]}}))
    row = row_of(tmp_path, "claude")
    assert row.state == "warn"
    assert row.detail.startswith(f'{file} sets permissions.defaultMode = "acceptEdits"')
    reading = saved_asking.saved_asking("claude", None, home_env(tmp_path))
    assert [(v.kind, v.value) for v in reading.values] == [("mode", "acceptEdits")]
    assert [(r.action, r.tool, r.pattern, r.file) for r in reading.rules] == [
        ("ask", "Bash", "moxi comms:*", str(file))]
