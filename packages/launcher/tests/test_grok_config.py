"""Read the settings that keep a Grok launch's trust out of its commands."""

import json
import sys
from contextlib import closing

import pytest

from moxi_launcher import api, cli, grok_config, store, targets
from moxi_launcher.compose import common


POLICY = "shell_environment_policy"
TRUST = "GROK_FOLDER_TRUST"
CONFIG = "GROK_CONFIG"
CONFIG_PATH = "GROK_CONFIG_PATH"
MARKER = "moxi-grok-file-marker"
REMOTE_EXPERIMENTS = "experiments_remote.json"
OWN = '{"features":{"telemetry":false},"models":{"default":"user-model"}}'
LAYERS = ("GROK_CONFIG", "Grok home's config.toml", "Grok home's managed_config.toml",
          "system managed_config.toml")


@pytest.fixture
def grok_home(tmp_path, monkeypatch):
    system_dir = tmp_path / "system"
    grok_dir = tmp_path / "grok"
    system_dir.mkdir()
    grok_dir.mkdir()
    monkeypatch.setattr(grok_config, "SYSTEM_GROK_DIR", system_dir)
    return grok_dir, system_dir


def _files(grok_home):
    grok_dir, system_dir = grok_home
    return (grok_dir / "config.toml", grok_dir / "managed_config.toml",
            system_dir / "managed_config.toml")


def _env(grok_home, **own):
    return {"GROK_HOME": str(grok_home[0]), **own}


def _read(env, *, is_windows=False):
    return grok_config.read(env, is_windows=is_windows)


@pytest.mark.parametrize(("source", "use_own"), [
    (0, True), (1, False), (1, True), (2, False), (2, True), (3, False), (3, True),
])
def test_the_first_exclude_list_wins_and_only_its_names_come_from_files(
        grok_home, source, use_own):
    env = _env(grok_home)
    own = json.loads(OWN)
    if use_own:
        own[POLICY] = {"include_only": ["SHELL", "PATH"], "ignore_default_excludes": True}
        if source == 0:
            own[POLICY]["exclude"] = ["OWN_*", TRUST, TRUST]
        env[CONFIG] = json.dumps(own)
    exclude = [f"FILE_{source}_*"] if source else ["OWN_*"]
    paths = _files(grok_home)
    for index, path in enumerate(paths, 1):
        entries = json.dumps([f"FILE_{index}_*", TRUST, TRUST])
        exclude_line = f"exclude = {entries}\n" if index >= source else ""
        path.write_text(
            f'api_key = "{MARKER}"\n[{POLICY}]\n{exclude_line}'
            f'[{POLICY}.set]\nOTHER="{MARKER}"\n[env]\nALSO_OTHER="{MARKER}"\n',
            encoding="utf-8",
        )
    for path in (grok_home[0] / "requirements.toml", grok_home[1] / "requirements.toml"):
        path.write_text(f'# {MARKER}\n[features]\nremote_fetch = false\n', encoding="utf-8")
    before = {path: path.read_bytes() for base in grok_home for path in base.iterdir()}

    result = _read(env)

    assert result.line == grok_config.KEPT
    assert MARKER not in result.value
    expected = own if use_own else {}
    expected.setdefault(POLICY, {})["exclude"] = [*exclude, TRUST, *([] if use_own else [CONFIG])]
    assert json.loads(result.value) == expected
    assert {path: path.read_bytes() for base in grok_home for path in base.iterdir()} == before


@pytest.mark.parametrize("own", ({}, {CONFIG: ""}))
def test_missing_or_empty_inline_config_is_kept_from_commands(grok_home, own):
    result = _read(_env(grok_home, **own))
    assert json.loads(result.value) == {POLICY: {"exclude": [TRUST, CONFIG]}}


def test_empty_exclude_list_wins_over_managed_names(grok_home):
    config, managed, _ = _files(grok_home)
    config.write_text(f"[{POLICY}]\nexclude=[]\n", encoding="utf-8")
    managed.write_text(f'[{POLICY}]\nexclude=["MANAGED"]\n', encoding="utf-8")
    assert json.loads(_read(_env(grok_home)).value)[POLICY]["exclude"] == [TRUST, CONFIG]


def test_repeated_inline_merge_keeps_the_same_list(grok_home):
    first = _read(_env(grok_home)).value
    assert _read(_env(grok_home, **{CONFIG: first})).value == first


@pytest.mark.parametrize("own", ("", OWN))
def test_config_path_is_never_read_or_copied(grok_home, tmp_path, own):
    config_path = tmp_path / "own.toml"
    config_path.write_text(f'[{POLICY}]\nexclude=["{MARKER}"]\n', encoding="utf-8")
    before = config_path.read_bytes()
    env = _env(grok_home, **{CONFIG: own, CONFIG_PATH: str(config_path)})

    result = _read(env)

    if own:
        assert MARKER not in result.value
        assert json.loads(result.value)[POLICY]["exclude"] == [TRUST]
    else:
        assert result.value is None
        assert f"{CONFIG_PATH} is set without {CONFIG}" in result.line
        assert "will trust its folder" in result.line
    assert config_path.read_bytes() == before
    assert env[CONFIG] == own


@pytest.mark.parametrize(("own", "reason"), [
    ("{", "can't be read as JSON"),
    ("[]", "isn't a JSON object"),
    ('{"shell_environment_policy":null}', "that isn't a table"),
    ('{"shell_environment_policy":{"exclude":"name"}}', "isn't a list of strings"),
    ('{"shell_environment_policy":{"exclude":["name",3]}}', "isn't a list of strings"),
    ('{"shell_environment_policy":{"set":[]}}', "that isn't a table"),
    ('{"env":"text"}', "that isn't a table"),
    ('{"features":{"other":NaN}}', "can't be written as Grok JSON"),
    ('{"features":{"other":1e400}}', "can't be written as Grok JSON"),
    ('{"features":{"other":"\\ud800"}}', "can't be written as Grok JSON"),
])
def test_uncertain_inline_config_leaves_the_caller_value_alone(grok_home, own, reason):
    env = _env(grok_home, **{CONFIG: own})
    result = _read(env)
    assert result.value is None
    assert reason in result.line
    assert "will trust its folder" in result.line
    assert env[CONFIG] == own


@pytest.mark.parametrize("source", range(3))
@pytest.mark.parametrize(("body", "reason"), [
    (b"[", "can't be read as TOML"),
    (b"\xff", "can't be read as TOML"),
    (b'shell_environment_policy="text"', "that isn't a table"),
    (b'[shell_environment_policy]\nexclude=[17]', "isn't a list of strings"),
    (b'[shell_environment_policy]\nset=7', "that isn't a table"),
    (b'env=["name"]', "that isn't a table"),
    (None, "can't be read as TOML"),
])
def test_uncertain_file_blocks_even_with_a_caller_exclude_list(grok_home, source, body, reason):
    path = _files(grok_home)[source]
    if body is None:
        path.mkdir()
    else:
        path.write_bytes(body)
    own = '{"shell_environment_policy":{"exclude":["OWN"]}}'
    env = _env(grok_home, **{CONFIG: own})

    result = _read(env)

    assert result.value is None
    assert LAYERS[source + 1] in result.line
    assert reason in result.line
    assert "will trust its folder" in result.line
    assert env[CONFIG] == own
    if body is not None:
        assert path.read_bytes() == body


@pytest.mark.parametrize("source", range(4))
@pytest.mark.parametrize("table", ("env", f"{POLICY}.set"))
def test_a_layer_naming_trust_in_a_shell_table_holds_the_overlay(grok_home, source, table):
    own = json.loads(OWN)
    if source == 0:
        dest = own if table == "env" else own.setdefault(POLICY, {})
        dest[table.rsplit(".", 1)[-1]] = {TRUST: MARKER}
    else:
        _files(grok_home)[source - 1].write_text(
            f'[{table}]\n{TRUST}="{MARKER}"\n', encoding="utf-8")
    raw = json.dumps(own)
    env = _env(grok_home, **{CONFIG: raw})

    result = _read(env)

    assert result.value is None
    assert f"{LAYERS[source]} names {TRUST} in {table}" in result.line
    assert "will trust its folder" in result.line
    assert MARKER not in result.line
    assert env[CONFIG] == raw


@pytest.mark.parametrize("table", ("env", f"{POLICY}.set"))
def test_windows_matches_mixed_case_trust_names(grok_home, table):
    _files(grok_home)[0].write_text(
        f'[{table}]\nGrok_Folder_Trust="{MARKER}"\n', encoding="utf-8")
    env = _env(grok_home)
    assert _read(env, is_windows=True).value is None
    assert _read(env, is_windows=False).line == grok_config.KEPT


@pytest.mark.parametrize("entry", ("campaigns", "experiments", "version_overrides"))
@pytest.mark.parametrize("table", ("env", POLICY, f"{POLICY}.set"))
def test_a_patch_naming_either_table_holds_the_overlay(grok_home, entry, table):
    path = _files(grok_home)[0]
    body = f'[[{entry}]]\nid="patch"\n[{entry}.{table}]\nRESTORE="{MARKER}"\n'
    path.write_text(body, encoding="utf-8")

    result = _read(_env(grok_home))

    expected_table = "env" if table == "env" else POLICY
    assert result.value is None
    assert f"Grok home's config.toml has a {entry} entry naming {expected_table}" in result.line
    assert MARKER not in result.line
    assert path.read_text(encoding="utf-8") == body


@pytest.mark.parametrize("table", ("env", f"{POLICY}.set"))
def test_an_experiment_arm_can_name_either_table(grok_home, table):
    _files(grok_home)[0].write_text(
        f'[[experiments]]\nid="patch"\n[experiments.arms.treatment.{table}]\n'
        f'OTHER="{MARKER}"\n', encoding="utf-8")
    result = _read(_env(grok_home))
    assert result.value is None
    assert "experiments entry naming" in result.line
    assert MARKER not in result.line


@pytest.mark.parametrize("body", [
    pytest.param(None, id="absent"),
    pytest.param({"experiments": None}, id="null"),
    pytest.param({"experiments": []}, id="empty"),
    pytest.param({"experiments": [{"arms": {"treatment": {"model": MARKER}}}]},
                 id="unrelated"),
])
def test_remote_experiments_without_shell_settings_keep_the_overlay(grok_home, body):
    path = grok_home[0] / REMOTE_EXPERIMENTS
    raw = None
    if body is not None:
        raw = json.dumps({"user_id": MARKER, **body}).encode()
        path.write_bytes(raw)
    _files(grok_home)[0].write_text(f'[{POLICY}]\nexclude=["FILE_*"]\n', encoding="utf-8")

    result = _read(_env(grok_home, **{CONFIG: OWN}))

    assert result.line == grok_config.KEPT
    assert json.loads(result.value) == {**json.loads(OWN), POLICY: {"exclude": ["FILE_*", TRUST]}}
    assert (path.read_bytes() if path.exists() else None) == raw


@pytest.mark.parametrize("body", [
    pytest.param([{"arms": {"treatment": {POLICY: {"exclude": [MARKER]}}}}], id="policy-arm"),
    pytest.param([{POLICY: {"exclude": [MARKER]}}], id="policy-without-arms"),
    pytest.param([{"env": {TRUST: MARKER}}], id="env"),
    pytest.param({"other": MARKER}, id="not-a-list"),
    pytest.param(f'{{"user_id": "{MARKER}", "experiments": [', id="invalid-json"),
])
def test_uncertain_remote_experiments_keep_the_callers_config(
        grok_home, body, monkeypatch, capsys, caplog):
    path = grok_home[0] / REMOTE_EXPERIMENTS
    raw = (body if isinstance(body, str) else
           json.dumps({"user_id": MARKER, "experiments": body})).encode()
    path.write_bytes(raw)
    own = f'{{ "{POLICY}": {{ "exclude": ["OWN_*"] }} }}'
    monkeypatch.setenv("GROK_HOME", str(grok_home[0]))
    monkeypatch.setenv(CONFIG, own)
    caplog.set_level("DEBUG", logger="moxi_launcher")
    cwd = str(grok_home[0])
    typed = {"harness": "grok", "target": "headless", "brief": "hi"}
    preview_args = ["preview", "--json", "--harness", "grok", "--target", "headless",
                    "--cwd", cwd, "--brief", "hi"]
    monkeypatch.setattr(targets, "find", lambda *args, **kwargs: sys.executable)
    child = {}

    def spawn(argv, *, env, **kwargs):
        child.update(env)
        return 99

    monkeypatch.setattr(targets, "_spawn", spawn)
    assert cli.main(preview_args) == 0
    preview = capsys.readouterr()
    launched = api.launch(api.LaunchRequest(typed=typed, cwd=cwd, request_id="r1", actor="ann"))
    with closing(store.connect(create=False)) as conn:
        row = store.get(conn, "r1")

    line, = (warning for warning in launched.warnings if REMOTE_EXPERIMENTS in warning)
    assert "will trust its folder" in line
    assert line in preview.out
    assert line in row.values["trust"]["line"]
    assert child[TRUST] == "0"
    assert child[CONFIG] == own
    for output in (child, launched, preview, capsys.readouterr(), row, caplog.text):
        assert MARKER not in repr(output)
    assert path.read_bytes() == raw


@pytest.mark.parametrize("source", (0, 1))
@pytest.mark.parametrize("body", (f'[{POLICY}]\nexclude=["{MARKER}"]\n', "[broken"))
def test_requirements_that_can_override_the_policy_hold_the_overlay(grok_home, source, body):
    path = grok_home[source] / "requirements.toml"
    path.write_text(body, encoding="utf-8")
    result = _read(_env(grok_home))
    assert result.value is None
    assert ("Grok home's" if source == 0 else "system") + " requirements.toml" in result.line
    assert MARKER not in result.line
    assert path.read_text(encoding="utf-8") == body


def test_windows_uses_no_system_config(grok_home):
    _files(grok_home)[2].write_text("[broken", encoding="utf-8")
    (grok_home[1] / "requirements.toml").write_text("[broken", encoding="utf-8")
    env = _env(grok_home, grok_config=OWN)
    result = _read(env, is_windows=True)
    assert json.loads(result.value) == {**json.loads(OWN), POLICY: {"exclude": [TRUST]}}


@pytest.mark.parametrize("is_windows", (False, True))
def test_exceeding_the_launch_size_limit_holds_the_overlay(grok_home, is_windows):
    limit = common.WINDOWS_LINE if is_windows else common.WORD
    name = "x" * limit
    _files(grok_home)[0].write_text(f'[{POLICY}]\nexclude=["{name}"]', encoding="utf-8")
    env = _env(grok_home, **{CONFIG: OWN})

    result = _read(env, is_windows=is_windows)

    assert result.value is None
    assert "would exceed the launcher's size limit" in result.line
    assert name not in result.line
    assert env[CONFIG] == OWN
