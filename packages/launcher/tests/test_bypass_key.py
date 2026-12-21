"""Claude's run settings file: with compaction off it carries the two compaction keys;
a `bypassPermissions` slot launch also carries `skipDangerousModePermissionPrompt`.
Those keys merge with the launch's own `--settings` (a JSON string, or a file read and
never changed), and the sweep removes the run file with the launch's others."""

from __future__ import annotations

import hashlib
import json
import os
import time
from pathlib import Path
from types import SimpleNamespace

import pytest

import launcher_fake_slots as fake
import launcher_fake_turns as fake_turns
from launcher_fake_harness import Harness
from moxi.paths import Layout
from moxi_launcher import api, catalog, cli, compose, key_helper, store, targets
from moxi_launcher.api import LaunchRequest
from moxi_launcher.compose import Context, claude, common

TESTS = Path(__file__).resolve().parent
SID = "5f0c3a1e-7f43-4c8e-9e0a-1d2b3c4d5e6f"
KEY = common.SKIP_BYPASS_WARNING
BYPASS = {"permission_mode": "bypassPermissions"}
COMPACTION_OFF = {"autoCompactEnabled": False, "idleCompaction": False}
HELPER = {"settings": '{"apiKeyHelper": "helper-command"}'}

pytestmark = pytest.mark.touches(
    "packages/launcher/src/moxi_launcher/api.py",
    "packages/launcher/src/moxi_launcher/compose/claude.py",
    "packages/launcher/src/moxi_launcher/compose/common.py",
    "packages/launcher/src/moxi_launcher/key_helper.py",
)


@pytest.fixture(autouse=True)
def no_turns(monkeypatch):
    fake_turns.hide(monkeypatch)
    for name in ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN", *common.PROVIDER_SWITCHES):
        monkeypatch.delenv(name, raising=False)


@pytest.fixture
def harness(tmp_path, monkeypatch) -> Harness:
    return Harness.on_path(tmp_path, monkeypatch)


@pytest.fixture
def work(tmp_path) -> Path:
    path = tmp_path / "work"
    path.mkdir()
    return path


@pytest.fixture
def rig(tmp_path, monkeypatch):
    slots_dir = tmp_path / "fake-slots"
    slots_dir.mkdir()
    monkeypatch.setenv("MOXI_LAUNCHER_SLOTS", "launcher_fake_slots")
    monkeypatch.setenv(fake.DIR, str(slots_dir))
    monkeypatch.syspath_prepend(str(TESTS))
    fake.reset()
    return SimpleNamespace(calls=lambda name=None: fake.calls(slots_dir, name))


def ctx(**fields) -> Context:
    return Context(**{"request_id": "r1", "session_id": SID, "actor": "ann",
                      "runs_dir": "/state/runs", "moxi": "moxi", **fields})


def values(**more):
    return {"harness": "claude", "cwd": str(Path.cwd() / "work"), "target": "slot",
            **more}


def settings_args(argv) -> list[str]:
    """Every `--settings` value on `argv`."""
    argv = list(argv)
    return [argv[i + 1] for i, token in enumerate(argv) if token == catalog.SETTINGS_FLAG]


def launch(work: Path, *, extra=(), target="slot", **typed) -> api.LaunchResult:
    """A launch of `typed`, allowed off the posture default as `--off-posture` does."""
    if target == "headless":
        typed.setdefault("brief", "Run the check.")
    return api.launch(LaunchRequest(typed={"target": target, **typed}, extra=list(extra),
                                    cwd=str(work), request_id="r1", session_id=SID,
                                    actor="ann", off_posture=True))


def run_file(rid: str = "r1") -> Path:
    return targets.runs_dir() / f"{rid}{common.SETTINGS_SUFFIX}"


# -- composed -----------------------------------------------------------------------------------


def test_a_bypass_slot_launch_passes_one_settings_naming_its_run_file():
    got = claude.compose(values(**BYPASS), ctx())
    run_file = str(Path("/state/runs") / "r1.settings.json")
    assert settings_args(got.argv) == [run_file]
    assert got.settings_file.path == run_file
    assert json.loads(got.settings_file.text) == {KEY: True}


def test_the_users_settings_string_is_merged_into_the_run_file_in_its_place():
    own = '{"env": {"A": "1"}}'
    got = claude.compose(values(**BYPASS, extra_flags=["--settings", own, "--verbose"]),
                         ctx(user_settings={"env": {"A": "1"}}))
    assert settings_args(got.argv) == [got.settings_file.path]
    assert own not in got.argv and got.argv[-1] == "--verbose"
    assert json.loads(got.settings_file.text) == {"env": {"A": "1"}, KEY: True}


def test_an_attached_settings_flag_is_replaced_too():
    own = '{"model": "opus"}'
    got = claude.compose(values(**BYPASS, extra_flags=[f"--settings={own}"]),
                         ctx(user_settings={"model": "opus"}))
    assert f"--settings={own}" not in got.argv
    assert settings_args(got.argv) == [got.settings_file.path]


def test_the_settings_row_is_merged_into_the_run_file(tmp_path):
    own = tmp_path / "role.json"
    own.write_text('{"env": {"ROLE": "builder"}}\n', encoding="utf-8")
    launch_values = values(**BYPASS, cwd=str(tmp_path), settings=str(own))
    context = compose.context(launch_values, request_id="r1", session_id=SID,
                              modules=frozenset(), env={})
    got = claude.compose(launch_values, context)
    assert settings_args(got.argv) == [got.settings_file.path]
    assert str(own) not in got.argv
    assert json.loads(got.settings_file.text) == {
        **COMPACTION_OFF, "env": {"ROLE": "builder"}, KEY: True}


@pytest.mark.parametrize("more", [
    {"target": "terminal", **BYPASS},
    {"target": "headless", **BYPASS},
    {"target": "slot", "permission_mode": "default"},
    {"target": "slot", "permission_mode": "acceptEdits"},
    {"target": "slot"},
], ids=["terminal", "headless", "slot-default", "slot-accept-edits", "slot-no-mode"])
def test_no_other_launch_passes_the_key(more):
    own = '{"env": {"A": "1"}}'
    got = claude.compose(values(**more, extra_flags=["--settings", own]),
                         ctx(brief="fix the build", user_settings={"env": {"A": "1"}}))
    assert got.settings_file is not None
    assert settings_args(got.argv) == [got.settings_file.path]
    assert KEY not in json.loads(got.settings_file.text)


def test_passed_on_settings_are_read_before_the_launch_is_composed(tmp_path):
    config = Layout("launcher").config_file()
    config.parent.mkdir(parents=True, exist_ok=True)
    config.write_text("[compaction]\nenabled = true\n", encoding="utf-8")
    missing = str(tmp_path / "nowhere.json")
    with pytest.raises(common.Unreadable, match="nowhere.json"):
        compose.context(values(extra_flags=["--settings", missing], cwd=str(tmp_path)),
                        request_id="r1", session_id=SID, modules=frozenset())
    with pytest.raises(common.Unreadable, match="nowhere.json"):
        compose.context(values(**BYPASS, extra_flags=["--settings", missing],
                               cwd=str(tmp_path)),
                        request_id="r1", session_id=SID, modules=frozenset())


def test_a_settings_row_file_under_home_is_passed_with_home_expanded(monkeypatch, tmp_path):
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("USERPROFILE", str(tmp_path))
    got = claude.compose(values(target="terminal", settings="~/agents/planner-settings.json"),
                         ctx(brief="fix the build"))
    assert settings_args(got.argv) == [str(tmp_path / "agents" / "planner-settings.json")]
    assert got.values["settings"] == "~/agents/planner-settings.json"


def test_a_settings_row_json_object_is_passed_as_written():
    own = '{"env": {"HOME_DIR": "~/x"}}'
    got = claude.compose(values(target="terminal", settings=own), ctx(brief="b"))
    assert settings_args(got.argv) == [own]


SETTINGS_PAIRS = [["--settings", "/u/s.json"], ["--settings=/u/s.json"]]


@pytest.mark.parametrize("passed", SETTINGS_PAIRS, ids=["spaced", "attached"])
@pytest.mark.parametrize("more", [
    {"target": "terminal"},
    {"target": "headless"},
    {"target": "slot", "permission_mode": "acceptEdits"},
    {"target": "slot", **BYPASS},
], ids=["terminal", "headless", "slot-accept-edits", "slot-bypass"])
def test_a_settings_row_and_a_passed_on_settings_are_refused(more, passed):
    with pytest.raises(catalog.Refused, match="/s/role.json.*/u/s.json") as caught:
        claude.compose(values(**more, settings="/s/role.json", extra_flags=passed),
                       ctx(brief="b", user_settings={}))
    assert caught.value.row == "settings"


def test_a_bypass_slot_launch_is_refused_both_settings_before_either_is_read(tmp_path):
    launch_values = values(**BYPASS, cwd=str(tmp_path), settings=str(tmp_path / "a.json"),
                           extra_flags=["--settings", str(tmp_path / "b.json")])
    with pytest.raises(catalog.Refused, match="a.json.*b.json"):
        compose.context(launch_values, request_id="r1", session_id=SID,
                        modules=frozenset(), env={})


@pytest.mark.parametrize("given", ["[1, 2]", "{not json"])
def test_settings_that_are_not_a_json_object_are_refused(tmp_path, given):
    path = tmp_path / "s.json"
    path.write_text(given)
    for value in (str(path), *([given] if given.startswith("{") else [])):
        found = catalog.read_settings("claude", {"settings": value}, cwd=str(tmp_path))
        with pytest.raises(common.Unreadable):
            common.settings_content(found)


def test_a_relative_settings_file_is_read_from_the_launch_cwd(tmp_path):
    (tmp_path / "s.json").write_text('{"model": "opus"}')
    found = catalog.read_settings("claude", {"settings": "s.json"}, cwd=str(tmp_path))
    assert common.settings_content(found) == {"model": "opus"}


# -- launched -----------------------------------------------------------------------------------


@pytest.mark.slot_target
def test_a_bypass_slot_launch_writes_its_run_file_with_the_key(work, harness, rig):
    got = launch(work, **BYPASS, **HELPER)
    assert got.state == "started"
    [start] = rig.calls("start")
    assert settings_args(start["argv"]) == [str(run_file())]
    assert json.loads(run_file().read_text()) == {
        **COMPACTION_OFF, "apiKeyHelper": "helper-command", KEY: True}
    if os.name == "posix":
        assert run_file().stat().st_mode & 0o777 == 0o600


@pytest.mark.parametrize("target", ["slot", "headless"])
@pytest.mark.parametrize("name", [
    "ANTHROPIC_API_KEY",
    "ANTHROPIC_AUTH_TOKEN",
    "CLAUDE_CODE_USE_BEDROCK",
])
def test_a_helper_launch_refuses_a_credential_in_its_env_before_writing(
        work, harness, rig, monkeypatch, target, name):
    monkeypatch.setenv(name, "credential")
    with pytest.raises(catalog.Refused, match=name) as caught:
        launch(work, target=target, **HELPER)
    assert caught.value.row == "settings"
    assert "unset" in caught.value.hint and "drop apiKeyHelper" in caught.value.hint
    assert rig.calls("start") == []
    assert not run_file().exists()
    conn = store.connect()
    try:
        assert store.log(conn) == []
    finally:
        conn.close()


@pytest.mark.parametrize("name", ["anthropic_api_key", "Claude_Code_Use_Bedrock"])
def test_a_credential_in_another_case_is_refused_only_where_names_have_no_case(name):
    composed = claude.compose(values(**HELPER), ctx())
    refused = key_helper.refusal(composed, {name: "1"}, is_windows=True)
    assert refused is not None and name in refused.problem
    assert key_helper.refusal(composed, {name: "1"}, is_windows=False) is None


@pytest.mark.parametrize("given", ["text", "file"])
def test_a_helper_in_settings_passed_on_with_no_run_file_is_refused(tmp_path, given):
    settings = HELPER["settings"]
    if given == "file":
        own = tmp_path / "own-settings.json"
        own.write_text(settings, encoding="utf-8")
        settings = str(own)
    composed = claude.compose(values(settings=settings), ctx(compaction_enabled=True))
    assert composed.settings_file is None
    assert settings_args(composed.argv) == [settings]
    refused = key_helper.refusal(composed, {"ANTHROPIC_API_KEY": "credential"})
    assert refused is not None and "ANTHROPIC_API_KEY" in refused.problem
    assert key_helper.refusal(composed, {}) is None


def test_the_command_line_preview_refuses_a_helper_launch_beside_a_credential(
        work, harness, rig, monkeypatch, capsys):
    words = ["preview", "--harness", "claude", "--target", "headless", "--cwd", str(work),
             "--brief", "Run the check.", "--settings", HELPER["settings"]]
    assert cli.main(words) == 0
    assert "argv:" in capsys.readouterr().out
    monkeypatch.setenv("ANTHROPIC_API_KEY", "credential")
    assert cli.main(words) == 3
    said = capsys.readouterr()
    assert "ANTHROPIC_API_KEY" in said.err and "apiKeyHelper" in said.err
    assert said.out == ""


@pytest.mark.parametrize("name", [
    "ANTHROPIC_API_KEY",
    "ANTHROPIC_AUTH_TOKEN",
    "CLAUDE_CODE_USE_BEDROCK",
])
def test_a_credential_in_the_env_does_not_block_a_launch_without_a_helper(
        work, harness, rig, monkeypatch, name):
    monkeypatch.setenv(name, "credential")
    got = launch(work)
    assert got.state == "started"
    assert len(rig.calls("start")) == 1


@pytest.mark.parametrize("value", ["", "0", "false"])
def test_an_off_provider_switch_does_not_block_a_helper_launch(
        work, harness, rig, monkeypatch, value):
    monkeypatch.setenv("CLAUDE_CODE_USE_BEDROCK", value)
    got = launch(work, **HELPER)
    assert got.state == "started"
    assert len(rig.calls("start")) == 1


@pytest.mark.slot_target
def test_a_users_settings_file_is_read_and_never_changed(work, harness, rig, tmp_path):
    own = tmp_path / "own-settings.json"
    own.write_text('{"env": {"A": "1"}, "model": "opus"}\n')
    before = hashlib.sha256(own.read_bytes()).hexdigest()
    launch(work, extra=["--settings", str(own)], **BYPASS)
    assert hashlib.sha256(own.read_bytes()).hexdigest() == before
    [start] = rig.calls("start")
    assert settings_args(start["argv"]) == [str(run_file())]
    assert json.loads(run_file().read_text()) == {
        **COMPACTION_OFF, "env": {"A": "1"}, "model": "opus", KEY: True}


@pytest.mark.slot_target
def test_a_users_settings_string_is_merged(work, harness, rig):
    launch(work, extra=["--settings", '{"model": "opus"}'], **BYPASS)
    [start] = rig.calls("start")
    assert settings_args(start["argv"]) == [str(run_file())]
    assert json.loads(run_file().read_text()) == {
        **COMPACTION_OFF, "model": "opus", KEY: True}


@pytest.mark.slot_target
def test_a_settings_row_is_merged_and_the_users_file_is_unchanged(
        work, harness, rig, tmp_path):
    own = tmp_path / "role.json"
    own.write_text('{"model": "opus"}\n', encoding="utf-8")
    before = own.read_bytes()
    launch(work, settings=str(own), **BYPASS)
    [start] = rig.calls("start")
    assert settings_args(start["argv"]) == [str(run_file())]
    assert json.loads(run_file().read_text()) == {**COMPACTION_OFF, "model": "opus", KEY: True}
    assert own.read_bytes() == before


@pytest.mark.slot_target
@pytest.mark.parametrize("mode", [BYPASS, {"permission_mode": "acceptEdits"}],
                         ids=["bypass", "accept-edits"])
def test_a_slot_launch_with_a_settings_row_and_a_passed_on_settings_is_refused(
        work, harness, rig, tmp_path, mode):
    row, passed = tmp_path / "role.json", tmp_path / "own.json"
    row.write_text('{"env": {"ROLE": "builder"}}\n', encoding="utf-8")
    passed.write_text('{"model": "opus"}\n', encoding="utf-8")
    with pytest.raises(catalog.Refused, match="role.json.*own.json"):
        launch(work, settings=str(row), extra=["--settings", str(passed)], **mode)
    assert rig.calls("start") == []
    assert not run_file().exists()


@pytest.mark.slot_target
def test_a_slot_launch_in_another_mode_writes_only_the_compaction_settings(
        work, harness, rig):
    launch(work, permission_mode="acceptEdits")
    [start] = rig.calls("start")
    assert settings_args(start["argv"]) == [str(run_file())]
    assert json.loads(run_file().read_text()) == COMPACTION_OFF


@pytest.mark.slot_target
def test_the_sweep_removes_the_settings_run_file(work, harness, rig):
    launch(work, **BYPASS)
    old = time.time() - 40 * 86400
    os.utime(run_file(), (old, old))
    conn = store.connect()
    try:
        swept = targets.sweep(conn, keep_days=30)
    finally:
        conn.close()
    assert run_file().name in swept.removed and not run_file().exists()
