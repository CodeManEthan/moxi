"""The doctor's `asking.<harness>` rows: what each harness's own saved settings let run."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

# keep-sorted start
from moxi_launcher import doctor
from moxi_launcher import presets
# keep-sorted end

SAVED = {saved.harness: saved for saved in doctor.SAVED}
#: Each harness's variable and its file under that variable's folder.
BY_VARIABLE = {"claude": ("CLAUDE_CONFIG_DIR", "settings.json"),
               "codex": ("CODEX_HOME", "config.toml"),
               "grok": ("GROK_HOME", "config.toml"),
               "muse": ("XDG_CONFIG_HOME", "muse/settings.json")}
#: Each harness's file under the home folder when no variable is set.
BY_DEFAULT = {"claude": ".claude/settings.json", "codex": ".codex/config.toml",
              "grok": ".grok/config.toml", "muse": ".config/muse/settings.json"}
WARNS = [("claude", "acceptEdits"), ("claude", "auto"), ("claude", "bypassPermissions"),
         ("codex", "danger-full-access"), ("codex", "workspace-write"),
         ("grok", "always-approve"), ("grok", "auto"), ("grok", "bypassPermissions"),
         ("muse", ":unrestricted")]
ASKS = [("claude", "default"), ("claude", "dontAsk"), ("claude", "manual"),
        ("claude", "plan"), ("codex", "read-only"), ("grok", "ask"), ("grok", "default"),
        ("muse", ":ask-me"), ("muse", ":auto-review"), ("muse", ":read-only")]
HARNESSES = sorted(SAVED)


def holding(harness: str, value: object) -> str:
    """The harness's file with its key set to `value`, beside a setting of its own."""
    shown = json.dumps(value)
    return {"claude": f'{{"model": "opus", "permissions": {{"defaultMode": {shown}}}}}',
            "codex": f'model = "m"\napproval_policy = "never"\nsandbox_mode = {shown}\n',
            "grok": f"[ui]\npermission_mode = {shown}\n",
            "muse": f'{{"permissions": {{"schema_version": 1, "default_profile": {shown}}}}}',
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


def test_every_value_the_doctor_knows_is_tested_here():
    assert sorted(WARNS) == sorted((s.harness, v) for s in doctor.SAVED for v in s.unasked)
    assert sorted(ASKS) == sorted((s.harness, v) for s in doctor.SAVED for v in s.asks)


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
    assert key in row.fix and str(file) in row.fix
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
    file.write_bytes(b"\xff\xfe\x00")
    assert row_of(tmp_path, harness).state == "warn"
    file.unlink()
    file.mkdir()
    assert row_of(tmp_path, harness).state == "warn"


@pytest.mark.parametrize(("harness", "text"), [
    ("claude", "[]"), ("claude", '{"permissions": []}'), ("grok", "ui = 3"),
    ("muse", '{"permissions": "x"}')])
def test_a_file_of_another_shape_is_not_read_as_asking(tmp_path, harness, text):
    saved_file(tmp_path, harness, text)
    row = row_of(tmp_path, harness)
    assert row.state == "warn" and "still asks is not known" in row.detail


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


def test_muse_on_macos_says_it_was_not_looked_at(tmp_path):
    saved_file(tmp_path, "muse", holding("muse", ":unrestricted"))
    row = row_of(tmp_path, "muse", system="darwin")
    assert row.state == "off" and "not looked at" in row.detail
