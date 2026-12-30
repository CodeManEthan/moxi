"""A launch's scratch folder as its composition carries it: `MOXI_LAUNCHER_SCRATCH` for
every harness and target, Codex's `shell_environment_policy.set` item and the warning and
doctor row for an include-only policy, and the folder after a request's own `add_dir`
(Codex's host keeping the user's `writable_roots`, nothing under a read-only sandbox)."""

from __future__ import annotations

import json
import tomllib
from pathlib import Path

import pytest
from moxi import modules

import launcher_fake_turns as fake_turns
from moxi_launcher import api, catalog, doctor, scratch, skills
from moxi_launcher.api import LaunchRequest
from moxi_launcher.compose import Context, acp, codex, common
from moxi_launcher import compose

SID = "5f0c3a1e-7f43-4c8e-9e0a-1d2b3c4d5e6f"
HOST = "/env/bin/moxi-turns-codex-host"
POSIX = "/srv/cache/moxi/launcher/scratch/launch-r1"
WINDOWS = r"D:\cache\moxi\launcher\scratch\launch-r1"
QUOTED = "/srv/it's here/scratch/launch-r1"
ITEM_KEY = "shell_environment_policy.set.MOXI_LAUNCHER_SCRATCH"


@pytest.fixture(autouse=True)
def no_turns(monkeypatch):
    fake_turns.hide(monkeypatch)


@pytest.fixture
def work(tmp_path) -> Path:
    path = tmp_path / "work"
    path.mkdir()
    return path


def ctx(**fields) -> Context:
    base = {"request_id": "r1", "session_id": SID, "actor": "ann", "runs_dir": "/state/runs",
            "moxi": "moxi", "launch_scratch_dir": POSIX}
    base.update(fields)
    return Context(**base)


def codex_values(**values):
    return {"harness": "codex", "cwd": "/work", **values}


def items(argv, flag: str) -> list[str]:
    return [argv[at + 1] for at, word in enumerate(argv) if word == flag]


def parsed(item: str) -> object:
    """The value of a `key=value` item as TOML reads it."""
    return tomllib.loads(f"v = {item.partition('=')[2]}")["v"]


def codex_home(tmp_path: Path, text: str | None) -> dict[str, str]:
    home = tmp_path / "codex-home"
    home.mkdir(exist_ok=True)
    if text is not None:
        (home / "config.toml").write_text(text, encoding="utf-8")
    return {"CODEX_HOME": str(home)}


# -- the variable --------------------------------------------------------------------------


def test_every_harness_and_target_stamps_the_launchs_own_scratch_dir(work, monkeypatch):
    monkeypatch.setattr(catalog, "CONDITIONS",
                        {**catalog.CONDITIONS, "slots-here": lambda harness: None})
    composed: dict[str, list[str]] = {}
    for harness in catalog.HARNESSES:
        for target in ("terminal", "headless", "slot"):
            asked = LaunchRequest(typed={"harness": harness, "target": target,
                                         "brief": "go"},
                                  cwd=str(work), request_id="r1", session_id=SID)
            try:
                shown = api.preview(asked)
            except catalog.Refused:
                continue
            assert shown.env[scratch.SCRATCH_ENV] == str(scratch.place_of("r1"))
            composed.setdefault(harness, []).append(target)
    assert sorted(composed) == sorted(h for h in catalog.HARNESSES if catalog.load(h).command
                                      or h in compose.COMPOSERS)
    assert not scratch.scratch_root().exists()


@pytest.mark.parametrize("harness", ["claude", "codex", "grok"])
def test_an_acp_launch_carries_the_variable_alone(harness):
    got = compose.compose({"harness": harness, "cwd": "/work", "target": "acp"},
                          ctx(session_id=None, acp_host="/env/bin/acp-host",
                              codex_config=codex.UserConfig("/none")))
    assert got.env[scratch.SCRATCH_ENV] == POSIX
    assert POSIX not in got.argv and not any(ITEM_KEY in word for word in got.argv)


def test_the_outer_sessions_scratch_dir_is_replaced_by_the_launchs_own():
    got = compose.compose({"harness": "claude", "cwd": "/work"}, ctx())
    caller = {"PATH": "/usr/bin", scratch.SCRATCH_ENV: "/outer/launch-r0",
              "TMPDIR": "/tmp/own", "TEMP": "/tmp/t", "TMP": "/tmp/u"}
    child = common.child_env(caller, got, modules.session_env(), is_windows=False)
    assert child[scratch.SCRATCH_ENV] == POSIX
    assert (child["TMPDIR"], child["TEMP"], child["TMP"]) == ("/tmp/own", "/tmp/t", "/tmp/u")
    assert POSIX not in str(got.values)


# -- Codex's shell environment item ---------------------------------------------------------


@pytest.mark.parametrize("path", [POSIX, WINDOWS, QUOTED])
@pytest.mark.parametrize("mode, flag", [("interactive", "-c"), ("exec", "-c"),
                                        ("host", "--option")])
def test_codexs_item_sets_the_variable_in_every_mode_and_parses_back(path, mode, flag):
    got = codex.compose(codex_values(target="headless" if mode == "exec" else "terminal",
                                     config=["model_verbosity='low'"]),
                        ctx(mode=mode, host=HOST, brief="go", launch_scratch_dir=path,
                            modules=frozenset({"turns"}) if mode == "host" else frozenset()))
    given = items(got.argv, flag)
    scratch_item = given[given.index("model_verbosity='low'") + 1]
    assert scratch_item.partition("=")[0] == ITEM_KEY
    assert parsed(scratch_item) == path
    if path != QUOTED:
        assert scratch_item == f"{ITEM_KEY}='{path}'"
    assert got.env[scratch.SCRATCH_ENV] == path
    assert path not in str(got.values)


def test_codexs_item_comes_after_the_skills_override(monkeypatch):
    monkeypatch.setattr(skills, "codex_config", lambda listing, keep: "skills.config=[]")
    got = codex.compose(codex_values(config=["a.b=1"], skills=["one"]), ctx(mode="interactive"))
    assert items(got.argv, "-c")[1:4] == ["a.b=1", "skills.config=[]", f"{ITEM_KEY}='{POSIX}'"]


@pytest.mark.parametrize("text, where", [
    ('[shell_environment_policy]\ninclude_only = ["PATH"]\n', "include_only"),
    ('[shell_environment_policy.filters]\nPATH = "include"\n', "an include in filters"),
])
def test_an_include_only_policy_in_config_toml_warns_and_doctor_names_it(tmp_path, text,
                                                                        where):
    env = codex_home(tmp_path, text)
    found = codex.user_config(env)
    assert found.include_only == where
    got = codex.compose(codex_values(), ctx(mode="interactive", codex_config=found))
    [line] = [w for w in got.warnings if "shell_environment_policy" in w]
    assert where in line and found.path in line and POSIX in line
    assert f"{ITEM_KEY}='{POSIX}'" in items(got.argv, "-c")
    row = doctor.scratch_policy_row(env)
    assert row is not None and (row.name, row.state) == (doctor.SCRATCH_CODEX_POLICY, "warn")
    assert where in row.detail and scratch.SCRATCH_ENV in row.detail
    assert row.problem == ("Codex's shell environment policy keeps a session's scratch "
                           "folder from its tool shells")
    assert row.fix_words == (f"To let them have it, include {scratch.SCRATCH_ENV} in that "
                             "policy")
    assert row.fix == row.fix_words and row.fix_command is None


def test_an_include_only_policy_in_the_launchs_own_items_warns():
    got = codex.compose(codex_values(config=['shell_environment_policy.include_only=["PATH"]']),
                        ctx(mode="interactive", codex_config=codex.UserConfig("/none")))
    [line] = [w for w in got.warnings if "shell_environment_policy" in w]
    assert "this launch's config items" in line


@pytest.mark.parametrize("text", [
    '[shell_environment_policy]\nexclude = ["MOXI_*"]\n',
    '[shell_environment_policy.filters]\nTOKEN = "exclude"\n',
    '[shell_environment_policy]\ninclude_only = []\n',
    '[shell_environment_policy]\ninherit = "none"\n',
    None,
])
def test_no_warning_and_no_doctor_row_without_an_include_only_policy(tmp_path, text):
    env = codex_home(tmp_path, text)
    found = codex.user_config(env)
    assert found.include_only is None
    got = codex.compose(codex_values(), ctx(mode="interactive", codex_config=found))
    assert not [w for w in got.warnings if "shell_environment_policy" in w]
    assert doctor.scratch_policy_row(env) is None


POLICY = '[shell_environment_policy]\ninclude_only = ["PATH"]\n'


def policy_warnings(got) -> list[str]:
    return [w for w in got.warnings if scratch.SCRATCH_ENV in w]


def test_a_profiles_include_only_policy_warns_for_a_launch_naming_it(tmp_path):
    env = codex_home(tmp_path, "")
    work_file = Path(env["CODEX_HOME"]) / "work.config.toml"
    work_file.write_text(POLICY, encoding="utf-8")
    assert codex.user_config(env).include_only is None
    found = codex.user_config(env, profile="work")
    assert (found.include_only, found.include_from) == ("include_only", (str(work_file),))
    got = codex.compose(codex_values(profile="work"),
                        ctx(mode="interactive", codex_config=found))
    [line] = policy_warnings(got)
    assert str(work_file) in line and POSIX in line
    row = doctor.scratch_policy_row(env)
    assert row is not None and "profile work" in row.detail and str(work_file) in row.detail


def test_a_policy_beside_a_file_that_cannot_be_read_says_both(tmp_path):
    env = codex_home(tmp_path, POLICY)
    (Path(env["CODEX_HOME"]) / "work.config.toml").write_text("x = [", encoding="utf-8")
    row = doctor.scratch_policy_row(env)
    assert row is not None and row.state == "warn"
    assert "can't be told" in row.detail and "include_only" in row.detail
    assert row.problem == ("Codex's tool shells don't get their scratch folder, and a Codex "
                           "settings file can't be read")
    assert row.fix_words == (f"To let them have it, include {scratch.SCRATCH_ENV} in that "
                             "policy, and correct the file that can't be read")
    assert row.fix_command is None


def test_a_profile_that_clears_the_policy_or_another_that_keeps_it(tmp_path):
    env = codex_home(tmp_path, POLICY)
    home = Path(env["CODEX_HOME"])
    (home / "open.config.toml").write_text(
        '[shell_environment_policy]\ninclude_only = []\n', encoding="utf-8")
    assert codex.user_config(env, profile="open").include_only is None
    assert codex.user_config(env, profile="missing").include_only == "include_only"


def project(top: Path, text: str, *, sub: str = "") -> Path:
    codex_dir = (top / sub if sub else top) / ".codex"
    codex_dir.mkdir(parents=True, exist_ok=True)
    (codex_dir / "config.toml").write_text(text, encoding="utf-8")
    return codex_dir / "config.toml"


def trusting(tmp_path: Path, *dirs: Path, level: str = "trusted",
             head: str = "") -> dict[str, str]:
    return codex_home(tmp_path, head + "".join(
        f"[projects.'{one}']\ntrust_level = \"{level}\"\n" for one in dirs))


def test_a_trusted_projects_own_config_is_read_and_an_untrusted_ones_is_not(tmp_path, work):
    found_in = project(work, POLICY)
    plain = codex_home(tmp_path, "")
    assert codex.user_config(plain, cwd=str(work)).include_only is None
    by_entry = codex.user_config(trusting(tmp_path, work), cwd=str(work))
    assert by_entry.include_only == "include_only"
    assert by_entry.include_from == (str(found_in),)
    untrusted = codex.user_config(trusting(tmp_path, work, level="untrusted"), cwd=str(work))
    assert untrusted.include_only is None


def test_a_repos_configs_are_read_from_its_root_down_the_nearer_winning(tmp_path, work):
    (work / ".git").mkdir()
    (work / "sub").mkdir()
    project(work, POLICY)
    env = trusting(tmp_path, work)
    assert codex.user_config(env, cwd=str(work / "sub")).include_only == "include_only"
    project(work, '[shell_environment_policy]\ninclude_only = []\n', sub="sub")
    assert codex.user_config(env, cwd=str(work / "sub")).include_only is None
    no_root = trusting(tmp_path, work, head="project_root_markers = []\n")
    (work / "sub" / ".codex" / "config.toml").unlink()
    assert codex.user_config(no_root, cwd=str(work / "sub")).include_only is None


def test_codex_host_keeps_the_profiles_and_projects_writable_roots(tmp_path, work):
    own = '[sandbox_workspace_write]\nwritable_roots = ["/srv/own"]\n'
    env = codex_home(tmp_path, own)
    (Path(env["CODEX_HOME"]) / "work.config.toml").write_text(
        '[sandbox_workspace_write]\nwritable_roots = ["/srv/work"]\n', encoding="utf-8")
    project(work, '[sandbox_workspace_write]\nwritable_roots = ["/srv/project"]\n')
    found = codex.user_config(env, cwd=str(work), profile="work")
    assert found.writable_roots == ("/srv/work",)
    env = trusting(tmp_path, work, head=own)
    found = codex.user_config(env, cwd=str(work), profile="work")
    got = codex.compose(codex_values(cwd=str(work), profile="work"),
                        ctx(mode="host", host=HOST, modules=frozenset({"turns"}),
                            codex_config=found))
    assert host_roots(got) == ["/srv/project", POSIX]


@pytest.mark.parametrize("broken", ["config", "profile", "project"])
def test_a_layer_that_cant_be_read_is_said_never_taken_as_empty(tmp_path, work, broken):
    env = (codex_home(tmp_path, "this is [not toml") if broken == "config"
           else trusting(tmp_path, work))
    if broken == "profile":
        (Path(env["CODEX_HOME"]) / "work.config.toml").write_text("x = [", encoding="utf-8")
    if broken == "project":
        project(work, "x = [")
    found = codex.user_config(env, cwd=str(work), profile="work")
    assert found.problem is not None and "can't be read" in found.problem
    got = codex.compose(codex_values(cwd=str(work), profile="work"),
                        ctx(mode="interactive", codex_config=found))
    [line] = policy_warnings(got)
    assert "can't be told" in line and POSIX in line
    assert any("tracker's switch may not hold" in warning for warning in got.warnings)
    if broken != "project":
        row = doctor.scratch_policy_row(env)
        assert row is not None and "can't be told" in row.detail
        assert row.problem == ("A Codex settings file can't be read, so whether its tool "
                               "shells get their scratch folder isn't known")
        assert row.fix_words == "Correct the file that can't be read"
        assert row.fix_command is None


@pytest.mark.parametrize("entry", [True, False], ids=["in config.toml", "on its command line"])
def test_a_launchs_composition_reads_a_projects_policy_only_for_a_trust_codex_has_on_file(
        work, monkeypatch, tmp_path, entry):
    env = trusting(tmp_path, work) if entry else codex_home(tmp_path, "")
    monkeypatch.setenv("CODEX_HOME", env["CODEX_HOME"])
    project(work, POLICY)
    shown = api.preview(LaunchRequest(
        typed={"harness": "codex", "target": "terminal", "trust_cwd": True},
        cwd=str(work), request_id="r1", session_id=SID))
    named = any(str(work / ".codex" / "config.toml") in w for w in policy_warnings(shown))
    assert named is entry


# -- add_dir -------------------------------------------------------------------------------


def test_claudes_add_dir_takes_the_scratch_dir_after_the_requests_own():
    got = compose.compose({"harness": "claude", "cwd": "/work", "add_dir": ["/mine"]}, ctx())
    assert items(got.argv, "--add-dir") == ["/mine", POSIX]
    assert got.values["add_dir"] == ["/mine"]


def test_antigravitys_add_dir_takes_the_scratch_dir_once_after_the_reach_entries(work):
    shown = api.preview(LaunchRequest(
        typed={"harness": "antigravity", "target": "terminal", "add_dir": [str(work)],
               "handoff_to": str(work / "handoffs" / "1.md")},
        cwd=str(work), request_id="r1"))
    place = str(scratch.place_of("r1"))
    assert items(shown.argv, "--add-dir") == [str(work), str(work / "handoffs"), place]
    assert place not in str(shown.values)


@pytest.mark.parametrize("mode", ["interactive", "exec"])
def test_codexs_add_dir_takes_the_scratch_dir_after_the_requests_own(mode):
    got = codex.compose(codex_values(add_dir=["/mine"],
                                     target="headless" if mode == "exec" else "terminal"),
                        ctx(mode=mode, brief="go"))
    assert items(got.argv, "--add-dir") == ["/mine", POSIX]
    assert got.values["add_dir"] == ["/mine"]


def host_roots(got) -> list[str]:
    [roots] = [item for item in items(got.argv, "--option")
               if item.startswith("sandbox_workspace_write.writable_roots=")]
    return parsed(roots)


@pytest.mark.parametrize("asked, expected", [
    ((), ["/srv/own", POSIX]),
    (("/mine",), ["/mine", POSIX]),
])
def test_codex_host_keeps_the_users_writable_roots(tmp_path, asked, expected):
    env = codex_home(tmp_path, '[sandbox_workspace_write]\nwritable_roots = ["/srv/own"]\n')
    got = codex.compose(codex_values(add_dir=list(asked)),
                        ctx(mode="host", host=HOST, modules=frozenset({"turns"}),
                            codex_config=codex.user_config(env)))
    assert host_roots(got) == expected


def test_codex_host_with_no_users_roots_writes_the_scratch_dir_alone(tmp_path):
    env = codex_home(tmp_path, None)
    got = codex.compose(codex_values(), ctx(mode="host", host=HOST,
                                            modules=frozenset({"turns"}),
                                            codex_config=codex.user_config(env)))
    assert host_roots(got) == [POSIX]


def test_a_broken_config_toml_leaves_the_scratch_dir_out_of_the_hosts_roots(tmp_path):
    env = codex_home(tmp_path, "writable_roots = [not toml")
    got = codex.compose(codex_values(), ctx(mode="host", host=HOST,
                                            modules=frozenset({"turns"}),
                                            codex_config=codex.user_config(env)))
    assert not [item for item in items(got.argv, "--option")
                if item.startswith("sandbox_workspace_write.writable_roots=")]
    [line] = [w for w in got.warnings if "writable_roots" in w]
    assert POSIX in line and "can't be read" in line
    assert f"{ITEM_KEY}='{POSIX}'" in items(got.argv, "--option")


@pytest.mark.parametrize("mode", ["interactive", "exec", "host"])
def test_a_read_only_sandbox_adds_no_scratch_dir_but_keeps_the_variable(mode):
    got = codex.compose(codex_values(sandbox="read-only", add_dir=["/mine"],
                                     target="headless" if mode == "exec" else "terminal"),
                        ctx(mode=mode, host=HOST, brief="go",
                            modules=frozenset({"turns"}) if mode == "host" else frozenset(),
                            codex_config=codex.UserConfig("/none", ("/srv/own",))))
    assert POSIX not in " ".join(word for word in got.argv if ITEM_KEY not in word)
    assert not any(word.endswith(f"'{POSIX}'") and ITEM_KEY not in word for word in got.argv)
    assert got.env[scratch.SCRATCH_ENV] == POSIX
    assert not [w for w in got.warnings if "writable_roots" in w]


# -- turns' host reads what the launch gives it ---------------------------------------------


def test_turns_host_reads_the_item_and_the_roots(tmp_path, work):
    codex_host = pytest.importorskip("moxi_turns.codex_host")
    env = codex_home(tmp_path, '[sandbox_workspace_write]\nwritable_roots = ["/srv/own"]\n')
    got = codex.compose(codex_values(cwd=str(work)),
                        ctx(mode="host", host=HOST, modules=frozenset({"turns"}),
                            launch_scratch_dir=WINDOWS, codex_config=codex.user_config(env)))
    assert got.argv[0] == HOST
    found = codex_host.launch_args(list(got.argv[1:]))
    config = found["options"]["config"]
    shell_env = config["shell_environment_policy"]["set"]
    assert shell_env[scratch.SCRATCH_ENV] == WINDOWS
    assert shell_env["MOXI_LAUNCHER_REQUEST"] == "r1" and shell_env["MOXI_STARTED_BY"]
    assert config["sandbox_workspace_write"]["writable_roots"] == ["/srv/own", WINDOWS]


@pytest.mark.parametrize("mode, flag", [("interactive", "-c"), ("exec", "-c"),
                                        ("host", "--option")])
def test_codex_tool_shells_get_the_launch_marks_even_under_an_allowlist(
        tmp_path, tracker_announcement, mode, flag):
    tracker_announcement["MOXI_TRACKER_ACCESS"] = ""
    home = codex_home(tmp_path, POLICY)
    got = codex.compose(codex_values(target="headless" if mode == "exec" else "terminal",
                                     tracker_access=True),
                        ctx(mode=mode, host=HOST, brief="go", launch_scratch_dir=None,
                            codex_config=codex.user_config(home)))
    policy = codex.items_policy(items(got.argv, flag))
    assert policy["set"]["MOXI_STARTED_BY"]
    assert policy["set"]["MOXI_LAUNCHER_REQUEST"] == "r1"
    assert policy["set"]["MOXI_TRACKER_ACCESS"] == "on"
    assert policy["include_only"] == ["PATH", *policy["set"]]
    assert Path(home["CODEX_HOME"], "config.toml").read_text(encoding="utf-8") == POLICY


def test_codex_follows_the_last_config_override_and_extends_canonical_filters(
        tmp_path, tracker_announcement):
    tracker_announcement["MOXI_TRACKER_ACCESS"] = ""
    home = codex_home(tmp_path, '[shell_environment_policy.filters]\nPATH = "include"\n')
    tail = ['--config=shell_environment_policy.filters.CUSTOM="include"',
            '--config=shell_environment_policy.set.USER_LABEL="kept"']
    got = codex.compose(codex_values(extra_flags=tail),
                        ctx(mode="interactive", launch_scratch_dir=None,
                            codex_config=codex.user_config(home)))
    policy = codex.items_policy(codex.override_items(got.argv[1:], "interactive"))
    assert policy["set"]["MOXI_TRACKER_ACCESS"] == "off"
    assert policy["set"]["USER_LABEL"] == "kept"
    assert policy["filters"] == {"CUSTOM": "include",
                                  "MOXI_STARTED_BY": "include",
                                  "MOXI_LAUNCHER_REQUEST": "include",
                                  "MOXI_TRACKER_ACCESS": "include"}
    assert "include_only" not in policy


def test_a_codex_profile_can_replace_legacy_includes_with_exclude_filters(tmp_path):
    home = codex_home(tmp_path, POLICY)
    work_file = Path(home["CODEX_HOME"]) / "work.config.toml"
    work_file.write_text('[shell_environment_policy.filters]\nSECRET = "exclude"\n',
                         encoding="utf-8")
    user = codex.user_config(home, profile="work")
    got = codex.compose(codex_values(profile="work"),
                        ctx(mode="interactive", codex_config=user))
    policy = codex.items_policy(items(got.argv, "-c"))
    assert "include_only" not in policy and "filters" not in policy
    assert user.include_only is None
    assert got.warnings == ()


def test_codex_does_not_apply_an_allowlist_from_ignored_user_config(tmp_path):
    home = codex_home(tmp_path, POLICY)
    got = codex.compose(
        codex_values(target="headless", off_posture=True, extra_flags=["--ignore-user-config"]),
        ctx(mode="exec", brief="go", launch_scratch_dir=None, codex_config=codex.user_config(home)))
    policy = codex.items_policy(items(got.argv, "-c"))
    assert "include_only" not in policy
    assert policy["set"]["MOXI_LAUNCHER_REQUEST"] == "r1"


def test_codex_keeps_other_filters_when_adding_the_mark_to_includes(
        tracker_announcement):
    tracker_announcement["MOXI_TRACKER_ACCESS"] = ""
    given = ['shell_environment_policy.filters={PATH="include", TOKEN="exclude", '
             'moxi_tracker_access="exclude"}']
    got = codex.compose(codex_values(config=given), ctx(mode="interactive"))
    filters = codex.items_policy(items(got.argv, "-c"))["filters"]
    assert filters["moxi_tracker_access"] == "include"
    assert "MOXI_TRACKER_ACCESS" not in filters
    assert filters["PATH"] == "include" and filters["TOKEN"] == "exclude"


@pytest.mark.parametrize("filters", [
    {"include_only": ["PATH"], "exclude": ["TOKEN"]},
    {"filters": {"PATH": "include", "TOKEN": "exclude"}},
])
def test_codex_acp_layers_marks_into_the_adapters_config(tracker_announcement, filters):
    tracker_announcement["MOXI_TRACKER_ACCESS"] = ""
    source = {"CODEX_CONFIG": json.dumps({
        "shell_environment_policy": {**filters, "set": {"OTHER": "kept"}},
        "model_verbosity": "low",
    })}
    got = acp.compose(codex_values(target="acp", tracker_access=True),
                      ctx(env=source, acp_host="/host", session_id=None))
    assert "CODEX_CONFIG" not in got.env
    config = json.loads(common.child_env(source, got)["CODEX_CONFIG"])
    assert config["model_verbosity"] == "low"
    policy = config["shell_environment_policy"]
    assert policy["set"]["MOXI_STARTED_BY"]
    assert policy["set"]["MOXI_TRACKER_ACCESS"] == "on"
    assert policy["set"]["MOXI_LAUNCHER_REQUEST"] == "r1"
    assert policy["set"]["OTHER"] == "kept"
    assert policy["exclude"] == ["TOKEN"] and "filters" not in policy
    assert policy["include_only"] == ["PATH", "MOXI_STARTED_BY", "MOXI_LAUNCHER_REQUEST",
                                       "MOXI_TRACKER_ACCESS"]
