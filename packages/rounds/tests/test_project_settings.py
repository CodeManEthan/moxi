"""A project's own settings: what a project table may hold, each table the config check
refuses, and a setting read for a round or for a build."""

from __future__ import annotations

import json

import pytest
from moxi_dev.testing import toml_string
from moxi import config

from moxi_rounds import settings


def refusal(text: str) -> config.ConfigError:
    """The error the module's check raises for config text `text`."""
    with pytest.raises(config.ConfigError) as caught:
        settings.check_text(text)
    assert caught.value.exit_code == 2
    assert caught.value.problem and caught.value.fix
    return caught.value


def project(body: str) -> str:
    """A config text with one project table, `proj-a`, holding `body`."""
    return f"[projects.proj-a]\n{body}\n"


# -- what a stranger gets ----------------------------------------------------------------

def test_an_empty_config_gives_a_round_the_defaults():
    read = settings.load()
    assert {key: settings.round_setting(read, "proj-a", key)
            for key in settings.ROUND_KEYS} == {
        "flow": "full", "dir": "rounds", "ratify": "majors", "trace": False,
        "exists_check": True,
        "idle_days": 14, "dormant_days": 30, "slice_minutes": 45, "sitting_at": 10,
        "stall_notice_minutes": 60, "ready_notice_days": 7,
        "later_again_days": 7,
        "hurry_words": ["urgent", "urgently", "asap", "right away", "immediately",
                        "hurry", "rush", "top priority"],
        "small_fixes": "any",
        "small_fixes_days": 7,
        "small_fixes_files": 15,
        "small_fixes_least": 3,
        "small_fixes_most": 10,
        "stage_files": 0, "stage_packages": 0,
        "start_kind": "work",
        "start_when_ready": False,
        "drive": False, "drive_fix_passes": 2, "drive_load_line": "",
        "drive_rounds": [], "land_command": [],
        "widening_words": ["standing", "always", "never", "every time", "each time",
                           "from now on", "without asking", "on its own", "permanently",
                           "for good"]}


def test_a_project_can_set_its_reminder_interval_to_zero():
    read = settings.check(config.check_text(settings.MODULE, settings.schema(),
                                            project("later_again_days = 0")))
    assert settings.round_setting(read, "proj-a", "later_again_days") == 0
    assert settings.round_setting(read, "proj-b", "later_again_days") == 7


@pytest.mark.parametrize("table", ["defaults", "projects.proj-a"])
def test_a_reminder_interval_cannot_be_negative(table):
    assert refusal(f"[{table}]\nlater_again_days = -1\n").key == f"{table}.later_again_days"


def test_an_empty_config_gives_a_build_a_local_merge_and_no_check():
    read = settings.load()
    assert {key: settings.build_setting(read, "proj-a", key)
            for key in settings.BUILD_KEYS} == {
        "into": None, "land": "finish", "check": None, "check_by": "local",
        "check_places": None, "cloud_build": None, "cloud_check": None, "ci": None,
        "finish": [{"do": "merge", "id": "merge"}],
        "check_on": "merged", "shared_paths": [], "drift_ignore": [], "drift_merge": "always",
        "keep_branch": False,
        "landed_to": [],
        "manual_install": False,
        "lock_ref": None, "brief": [], "director": "", "private_files": [],
        "generated_files": None, "settled_files": None,
        "batches_at_once": 1, "ci_server_error_minutes": 15,
        "let_finish_minutes": 10,
        "role_brief": {"build": [], "fix": [], "merge": [], "check": []},
        "bookkeeping": None,
        "disposable": [".venv", "__pycache__", "*.pyc", ".pytest_cache", ".ruff_cache",
                       ".mypy_cache", "node_modules", "*.egg-info"]}


def test_an_empty_config_passes_the_check_and_ranks_the_built_in_flows():
    assert settings.check_text("") is None
    assert settings.load()["tiers"] == ["track", "fix", "small", "full"]


# -- a setting for a round or for a build ------------------------------------------------

BOTH = """\
    [defaults]
    flow = "small"
    trace = true
    check_on = "tip"
    sitting_at = 4

    [projects.proj-a]
    flow = "fix"
    dir = "/srv/rounds"
    ratify = "off"
    idle_days = 3
    check_on = "merged"
    into = "main"
    check = { command = "make check", timeout_s = 600 }
    finish = [ { do = "merge" }, { do = "push", remote = "origin" } ]
    shared_paths = ["*.lock"]
    drift_ignore = ["docs/ledger.tsv", "*.rows"]
    keep_branch = true
    lock_ref = "refs/locks/finish"
    brief = ["Run only your own tests."]
    private_files = ["AGENTS.md", "notes/local.md"]
"""


def test_a_projects_own_value_is_read_over_the_default(write_config):
    write_config(BOTH)
    read = settings.load()
    assert [settings.round_setting(read, "proj-a", key)
            for key in ("flow", "dir", "ratify", "idle_days")] == [
        "fix", "/srv/rounds", "off", 3]
    assert settings.build_setting(read, "proj-a", "check_on") == "merged"
    assert settings.build_setting(read, "proj-a", "into") == "main"
    assert settings.build_setting(read, "proj-a", "check") == {"command": "make check",
                                                              "timeout_s": 600}
    assert settings.build_setting(read, "proj-a", "shared_paths") == ["*.lock"]
    assert settings.build_setting(read, "proj-a", "drift_ignore") == [
        "docs/ledger.tsv", "*.rows"]
    assert settings.build_setting(read, "proj-a", "keep_branch") is True
    assert settings.build_setting(read, "proj-a", "lock_ref") == "refs/locks/finish"
    assert settings.build_setting(read, "proj-a", "brief") == ["Run only your own tests."]
    assert settings.build_setting(read, "proj-a", "private_files") == [
        "AGENTS.md", "notes/local.md"]


def test_a_key_the_project_leaves_out_reads_the_defaults_table(write_config):
    write_config(BOTH)
    read = settings.load()
    assert settings.round_setting(read, "proj-a", "trace") is True
    assert settings.round_setting(read, "proj-a", "sitting_at") == 4
    assert settings.round_setting(read, "proj-a", "dormant_days") == 30


def test_a_project_with_no_table_reads_the_defaults_table(write_config):
    write_config(BOTH)
    read = settings.load()
    assert settings.round_setting(read, "proj-b", "flow") == "small"
    assert settings.build_setting(read, "proj-b", "check_on") == "tip"
    assert settings.build_setting(read, "proj-b", "finish") == [{"do": "merge",
                                                                 "id": "merge"}]


@pytest.mark.parametrize("minutes", [10, 1440])
def test_a_project_stall_notice_accepts_each_boundary(minutes):
    assert settings.check_text(project(f"stall_notice_minutes = {minutes}")) is None


@pytest.mark.parametrize("minutes", [9, 1441])
def test_a_project_stall_notice_refuses_a_value_outside_the_range(minutes):
    error = refusal(project(f"stall_notice_minutes = {minutes}"))
    assert "10 through 1440" in error.problem


@pytest.mark.parametrize("days", [0, 7, 90])
def test_a_project_ready_notice_takes_each_whole_number_from_0_through_90(days):
    assert settings.check_text(project(f"ready_notice_days = {days}")) is None


@pytest.mark.parametrize("value", ["-1", "91", "true", '"7"'])
def test_a_project_ready_notice_refuses_any_other_value(value):
    error = refusal(project(f"ready_notice_days = {value}"))
    assert error.key == "projects.proj-a.ready_notice_days"
    if value.lstrip("-").isdigit():
        assert "from 0 through 90" in error.problem


def test_a_round_reads_its_home_project_and_a_build_its_repo(write_config):
    write_config("""\
        [projects.proj-a]
        trace = true
        check_on = "tip"

        [projects.proj-b]
        into = "release"
    """)
    read = settings.load()
    assert settings.round_setting(read, "proj-a", "trace") is True
    assert settings.build_setting(read, "proj-b", "check_on") == "merged"
    assert settings.build_setting(read, "proj-b", "into") == "release"
    assert settings.build_setting(read, "proj-a", "into") is None


def test_a_project_table_is_found_ignoring_case_as_the_projects_list_finds_a_key(
        write_config):
    write_config("""\
        [projects.PROJ-A]
        flow = "fix"
        into = "release"
    """)
    read = settings.load()
    assert settings.round_setting(read, "proj-a", "flow") == "fix"
    assert settings.build_setting(read, "Proj-A", "into") == "release"
    assert settings.project_table(read, "proj-b") == {}


def test_two_tables_that_name_one_project_in_two_cases_are_refused():
    error = refusal('[projects.proj-a]\nflow = "fix"\n\n[projects.PROJ-A]\n'
                    'flow = "small"\n')
    assert error.key == "projects.PROJ-A"
    assert "names the project that [projects.proj-a] names" in error.problem
    assert "[projects.proj-a]" in error.fix


def test_the_keys_for_a_round_and_for_a_build_share_none():
    assert not set(settings.ROUND_KEYS) & set(settings.BUILD_KEYS)
    assert set(settings.ROUND_KEYS) | {
        "check_on", "disposable", "director", "brief", "batches_at_once",
        "landed_to",
        "ci_server_error_minutes",
        "let_finish_minutes",
        "role_brief"} | {
        f"{settings.RENDER_KEY}.{key}" for key in settings.RENDER_KEYS} >= {
        key.name.removeprefix("defaults.") for key in settings.schema().live()
        if key.name.startswith("defaults.")}


@pytest.mark.parametrize("key", settings.BUILD_KEYS)
def test_a_builds_key_is_not_read_for_a_round(key):
    with pytest.raises(KeyError):
        settings.round_setting(settings.load(), "proj-a", key)


@pytest.mark.parametrize("key", settings.ROUND_KEYS)
def test_a_rounds_key_is_not_read_for_a_build(key):
    with pytest.raises(KeyError):
        settings.build_setting(settings.load(), "proj-a", key)


def test_a_projects_brief_adds_to_the_default_lines_and_does_not_replace_them(
        write_config):
    write_config('''\
        [defaults]
        brief = ["Leave nothing running.", "Run tests in place."]

        [projects.proj-a]
        brief = ["Run only your own tests."]
        ''')
    read = settings.load()
    assert settings.build_setting(read, "proj-a", "brief") == [
        "Leave nothing running.", "Run tests in place.", "Run only your own tests."]
    assert settings.build_setting(read, "proj-b", "brief") == [
        "Leave nothing running.", "Run tests in place."]
    settings.build_setting(read, "proj-a", "brief").append("changed")
    assert settings.build_setting(read, "proj-a", "brief")[-1] == "Run only your own tests."


@pytest.mark.parametrize("value", ['"Leave nothing running."', "[1]",
                                   '["Leave nothing running.", 2]'])
def test_a_default_brief_that_is_not_a_list_of_strings_is_refused(value):
    error = refusal(f"[defaults]\nbrief = {value}\n")
    assert error.key == "defaults.brief"


def test_a_projects_role_lines_add_to_the_default_ones_role_by_role(write_config):
    write_config('''\
        [defaults.role_brief]
        build = ["Run the whole suite."]
        check = ["Past about 300k, stop."]

        [projects.proj-a]
        role_brief = { build = ["Run the browser tests too."], fix = ["One test a finding."] }
        ''')
    read = settings.load()
    assert settings.build_setting(read, "proj-a", "role_brief") == {
        "build": ["Run the whole suite.", "Run the browser tests too."],
        "fix": ["One test a finding."], "merge": [], "check": ["Past about 300k, stop."]}
    assert settings.build_setting(read, "proj-b", "role_brief")["build"] == [
        "Run the whole suite."]


@pytest.mark.parametrize("text, key", [
    ('[defaults]\nrole_brief = ["a line"]\n', "defaults.role_brief"),
    ('[defaults.role_brief]\nreview = ["a line"]\n', "defaults.role_brief.review"),
    ('[defaults.role_brief]\nbuild = "a line"\n', "defaults.role_brief.build"),
    ('[projects.proj-a]\nrole_brief = { merge = [1] }\n', "projects.proj-a.role_brief.merge"),
    ('[projects.proj-a]\nrole_brief = "a line"\n', "projects.proj-a.role_brief"),
])
def test_role_lines_that_are_not_lists_of_strings_by_role_are_refused(text, key):
    assert refusal(text).key == key


def test_a_value_as_read_is_the_callers_own_copy(write_config):
    write_config(BOTH)
    settings.build_setting(settings.load(), "proj-a", "finish").clear()
    settings.build_setting(settings.load(), "proj-b", "finish")[0]["id"] = "changed"
    settings.build_setting(settings.load(), "proj-b", "brief").append("changed")
    read = settings.load()
    assert len(settings.build_setting(read, "proj-a", "finish")) == 2
    assert settings.build_setting(read, "proj-b", "finish") == [{"do": "merge",
                                                                 "id": "merge"}]
    assert settings.build_setting(read, "proj-b", "brief") == []


# -- finish actions and their ids --------------------------------------------------------

def test_a_merge_and_a_push_take_their_kind_as_their_id(write_config):
    write_config(project(
        'finish = [ { do = "merge" }, { do = "push", remote = "origin" } ]'))
    assert settings.build_setting(settings.load(), "proj-a", "finish") == [
        {"do": "merge", "id": "merge"},
        {"do": "push", "remote": "origin", "id": "push"}]


def test_an_action_keeps_the_id_it_names(write_config):
    write_config(project(
        'finish = [ { do = "push", id = "upstream", remote = "origin" }, '
        '{ do = "command", id = "pr", argv = ["gh", "pr", "create", "--head", '
        '"{branch}", "--fill"] }, '
        '{ do = "command", id = "deploy", argv = ["./deploy.sh", "{tip}"], '
        'timeout_s = 900, repeat = true } ]'))
    actions = settings.build_setting(settings.load(), "proj-a", "finish")
    assert [action["id"] for action in actions] == ["upstream", "pr", "deploy"]
    assert actions[2] == {"do": "command", "id": "deploy",
                          "argv": ["./deploy.sh", "{tip}"], "timeout_s": 900,
                          "repeat": True}


def test_two_pushes_are_told_apart_by_their_ids():
    assert settings.check_text(project(
        'finish = [ { do = "push", remote = "origin" }, '
        '{ do = "push", id = "mirror", remote = "mirror" } ]')) is None


def test_a_command_action_with_no_id_is_refused():
    error = refusal(project('finish = [ { do = "merge" }, '
                            '{ do = "command", argv = ["./deploy.sh"] } ]'))
    assert error.key == "projects.proj-a.finish[1].id"
    assert "is missing" in error.problem and 'id = "deploy"' in error.fix


@pytest.mark.parametrize("actions, key", [
    ('{ do = "merge" }, { do = "merge" }', "projects.proj-a.finish[1]"),
    ('{ do = "push", remote = "origin" }, { do = "push", remote = "mirror" }',
     "projects.proj-a.finish[1]"),
    ('{ do = "command", id = "pr", argv = ["a"] }, '
     '{ do = "command", id = "pr", argv = ["b"] }', "projects.proj-a.finish[1].id"),
    ('{ do = "merge" }, { do = "command", id = "merge", argv = ["a"] }',
     "projects.proj-a.finish[1].id"),
    ('{ do = "push", id = "merge", remote = "origin" }, { do = "merge" }',
     "projects.proj-a.finish[1]"),
])
def test_two_finish_actions_with_one_id_are_refused(actions, key):
    error = refusal(project(f"finish = [ {actions} ]"))
    assert error.key == key
    assert "the id of the action at projects.proj-a.finish[0] too" in error.problem
    assert error.fix == "give each action an `id` of its own"


@pytest.mark.parametrize("value, key, words", [
    ('"merge"', "finish", "is a string, not a list"),
    ('[ "merge" ]', "finish[0]", "is a string, not a table"),
    ('[ { id = "merge" } ]', "finish[0].do", "is missing"),
    ('[ { do = "rebase" } ]', "finish[0].do", "which it cannot be"),
    ('[ { do = "merge", remote = "origin" } ]', "finish[0].remote",
     "is not a key of a merge action"),
    ('[ { do = "push", remote = "origin", repeat = true } ]', "finish[0].repeat",
     "is not a key of a push action"),
    ('[ { do = "push" } ]', "finish[0].remote", "is missing"),
    ('[ { do = "merge", id = "" } ]', "finish[0].id", "is empty"),
    ('[ { do = "command", id = "pr" } ]', "finish[0].argv", "is missing"),
    ('[ { do = "command", id = "pr", argv = [] } ]', "finish[0].argv",
     "is not a command"),
    ('[ { do = "command", id = "pr", argv = ["a"], timeout_s = -1 } ]',
     "finish[0].timeout_s", "is not a number of seconds"),
    ('[ { do = "command", id = "pr", argv = ["a"], repeat = "yes" } ]',
     "finish[0].repeat", "is a string, not a boolean"),
])
def test_a_malformed_finish_action_is_refused(value, key, words):
    error = refusal(project(f"finish = {value}"))
    assert error.key == f"projects.proj-a.{key}" and words in error.problem


@pytest.mark.parametrize("body, key, problem, fix", [
    ('finish = [ { do = "push" } ]', "finish[0].remote", "is missing",
     "give a remote's name"),
    ('finish = [ { do = "push", remote = "" } ]', "finish[0].remote", "is empty",
     "give a remote's name"),
    ('finish = [ { do = "merge", id = "" } ]', "finish[0].id", "is empty",
     "give an id, or leave the key out"),
    ('finish = [ { do = "command", id = "", argv = ["a"] } ]', "finish[0].id",
     "is empty", "give an id"),
    ('into = ""', "into", "is empty", "give a branch's name, or leave the key out"),
    ('lock_ref = ""', "lock_ref", "is empty", "give a git ref, or leave the key out"),
])
def test_a_name_left_empty_or_missing_is_refused_with_the_name_it_wants(
        body, key, problem, fix):
    error = refusal(project(body))
    assert (error.key, error.problem, error.fix) == (f"projects.proj-a.{key}", problem, fix)


# -- each project table the check refuses ------------------------------------------------

def test_an_unknown_key_in_a_project_table_is_refused():
    error = refusal(project('branch = "main"'))
    assert error.key == "projects.proj-a.branch"
    assert error.problem == "is not a key of a project table"
    assert "into" in error.fix and "sitting_at" in error.fix


def test_a_key_of_the_file_that_is_not_a_projects_is_refused_in_its_table():
    assert refusal(project("tiers = []")).key == "projects.proj-a.tiers"
    assert refusal(project("worktree_dir = \"/srv/trees\"")).key == (
        "projects.proj-a.worktree_dir")


@pytest.mark.parametrize("command, words", [
    ("make 'check", "does not split into a command and its arguments"),
    ('uv run \\"pytest', "does not split into a command and its arguments"),
    ("", "splits into no command"),
    ("   ", "splits into no command"),
])
def test_a_check_command_that_does_not_split_is_refused(command, words):
    error = refusal(project(f'check = {{ command = "{command}", timeout_s = 60 }}'))
    assert error.key == "projects.proj-a.check.command"
    assert words in error.problem


def test_a_check_command_that_splits_is_accepted():
    assert settings.check_text(project(
        'check = { command = "uv run --locked pytest -k \'not slow\'" }')) is None


@pytest.mark.parametrize("value, key, words", [
    ('"make check"', "check", "is a string, not a table"),
    ("{ timeout_s = 60 }", "check.command", "is missing"),
    ('{ command = ["make"] }', "check.command", "is not a command line"),
    ('{ command = "make", timeout_s = 0 }', "check.timeout_s",
     "is not a number of seconds"),
    ('{ command = "make", timeout = 60 }', "check.timeout", "is not a key of a check"),
])
def test_a_malformed_check_is_refused(value, key, words):
    error = refusal(project(f"check = {value}"))
    assert error.key == f"projects.proj-a.{key}" and words in error.problem


#: A check's `workers` in each table that takes it: the check, `ci.local` and a lane's.
WORKERS_TABLES = {
    "check.workers": 'check = {{ command = "make", workers = {value} }}',
    "ci.local.workers": ('check = {{ command = "make" }}\nci = {{ workflows = ["a.yml"], '
                         'local = {{ command = "run-local", workers = {value} }} }}'),
    "lanes.far.workers": ('check = {{ command = "make" }}\n\n'
                          "[projects.proj-a.lanes.far]\nworkers = {value}"),
}


def workers_text(key: str, value: str) -> str:
    """A config whose project `proj-a` declares `workers = value` at `key`."""
    return '[lanes.far]\nshared_lock = "/var/lock/far.lock"\n\n' + project(WORKERS_TABLES[key].format(value=value))


@pytest.mark.parametrize("key", list(WORKERS_TABLES))
@pytest.mark.parametrize("value", ["0", "-2", "2.5", '"8"', "true"])
def test_workers_that_is_not_a_whole_number_of_at_least_1_is_refused(key, value):
    error = refusal(workers_text(key, value))
    assert error.key == f"projects.proj-a.{key}"
    assert error.problem.endswith(", not a whole number of at least 1")
    assert "{workers}" in error.fix


@pytest.mark.parametrize("key", list(WORKERS_TABLES))
def test_workers_of_1_is_taken_in_each_table(key):
    assert settings.check_text(workers_text(key, "1")) is None


#: A check's `alone` in each table that takes it: the check and `ci.local`.
ALONE_TABLES = {
    "check.alone": 'check = {{ command = "make", alone = {value} }}',
    "ci.local.alone": ('check = {{ command = "make" }}\nci = {{ workflows = ["a.yml"], '
                       'local = {{ command = "run-local", alone = {value} }} }}'),
}


@pytest.mark.parametrize("key", list(ALONE_TABLES))
@pytest.mark.parametrize("value", ["1", '"yes"', "0"])
def test_alone_that_is_not_a_bool_is_refused(key, value):
    error = refusal(project(ALONE_TABLES[key].format(value=value)))
    assert error.key == f"projects.proj-a.{key}"
    assert error.problem.endswith(", not true or false")


@pytest.mark.parametrize("value", ["true", "false"])
def test_alone_is_read_from_the_check_and_ci_local(value, write_config):
    from moxi_rounds import ci

    for key in ALONE_TABLES:
        assert settings.check_text(project(ALONE_TABLES[key].format(value=value))) is None
    assert settings.alone({"command": "make", "alone": value == "true"}) is (value == "true")
    assert settings.alone({"command": "make"}) is False
    write_config(project(ALONE_TABLES["ci.local.alone"].format(value=value)))
    assert ci.declared(settings.load(), "proj-a").local_alone is (value == "true")
    write_config(project('check = { command = "make" }\nci = { workflows = ["a.yml"], '
                         'local = "none" }'))
    assert ci.declared(settings.load(), "proj-a").local_alone is False


def test_a_lane_table_takes_no_alone():
    error = refusal('[lanes.far]\nshared_lock = "/var/lock/far.lock"\n\n' + project(
        'check = { command = "make" }\n\n[projects.proj-a.lanes.far]\nalone = true'))
    assert error.key == "projects.proj-a.lanes.far.alone"


@pytest.mark.parametrize("pick, key, words", [
    ('{ timeout_s = 30 }', "pick.command", "is missing"),
    ('{ command = "pick", timeout_s = 0 }', "pick.timeout_s", "above 0"),
    ('{ command = "pick", extra = 1 }', "pick.extra", "is not a key of pick"),
    ('{ command = "pick", folder = "packages" }', "pick.folder", "does not hold"),
    ('{ command = "pick", folder = 3 }', "pick.folder", "is not a string"),
])
def test_a_malformed_check_pick_is_refused(pick, key, words):
    error = refusal(project(f'check = {{ command = "make", pick = {pick} }}'))
    assert error.key == f"projects.proj-a.check.{key}" and words in error.problem


def test_a_check_pick_s_unknown_key_is_refused_in_the_pick_s_own_words():
    error = refusal(project('check = { command = "make", '
                            'pick = { command = "pick", extra = 1 } }'))
    assert error.problem == "is not a key of pick"
    assert error.fix == "remove it; pick takes `command`, `folder` and `timeout_s`"


@pytest.mark.parametrize("pick_dir", [
    "/packages/{name}",
    "~/packages/{name}",
    "packages\\{name}",
    "C:/packages/{name}",
    "C:{name}",
    "packages//{name}",
    "packages/{name}/",
    "./packages/{name}",
    "packages/./{name}",
    "../{name}",
    "packages/../{name}",
])
def test_a_check_pick_dir_outside_the_run_s_root_is_refused(pick_dir):
    error = refusal(project(
        f'check = {{ command = "make", pick = {{ command = "pick", '
        f'folder = {json.dumps(pick_dir)} }} }}'))
    assert error.key == "projects.proj-a.check.pick.folder"
    assert error.problem == "is not a relative folder"


@pytest.mark.parametrize("pick_dir", ["{name}", "packages/{name}", "src/{name}/pkg"])
def test_a_check_pick_dir_relative_to_the_run_s_root_is_accepted(pick_dir):
    assert settings.check_text(project(
        f'check = {{ command = "make", pick = {{ command = "pick", '
        f'folder = {json.dumps(pick_dir)} }} }}')) is None


def test_a_check_pick_may_leave_its_optional_keys_out(write_config):
    write_config(project('check = { command = "make", '
                         'pick = { command = "pick {base}" } }'))
    table = settings.build_setting(settings.load(), "proj-a", "check")["pick"]
    assert table == {"command": "pick {base}"}


def test_a_sitting_count_below_zero_is_refused_in_the_defaults():
    error = refusal("[defaults]\nsitting_at = -1\n")
    assert error.key == "defaults.sitting_at"
    assert error.problem == "is -1, below 0" and "or 0" in error.fix


def test_a_sitting_count_below_zero_is_refused_in_a_project_table():
    error = refusal(project("sitting_at = -3"))
    assert error.key == "projects.proj-a.sitting_at"
    assert error.problem == "is -3, below 0"


def test_a_sitting_count_of_zero_is_accepted():
    assert settings.check_text("[defaults]\nsitting_at = 0\n"
                               + project("sitting_at = 0")) is None


@pytest.mark.parametrize("cap", settings.STAGE_CAPS)
def test_a_stage_cap_below_zero_is_refused_and_zero_is_no_cap(cap):
    error = refusal(f"[defaults]\n{cap} = -1\n")
    assert error.key == f"defaults.{cap}"
    assert error.problem == "is -1, below 0" and "0 for no cap" in error.fix
    error = refusal(project(f"{cap} = -2"))
    assert error.key == f"projects.proj-a.{cap}"
    assert settings.check_text(f"[defaults]\n{cap} = 0\n" + project(f"{cap} = 15")) is None


@pytest.mark.parametrize("body, key, words", [
    ('ratify = "all"', "ratify", "which it cannot be"),
    ('check_on = "branch"', "check_on", "which it cannot be"),
    ('trace = "yes"', "trace", "is a string, not a boolean"),
    ("idle_days = true", "idle_days", "is a boolean, not an int"),
    ('slice_minutes = "45"', "slice_minutes", "is a string, not an int"),
    ("flow = 3", "flow", "is an int, not a string"),
    ("dir = 3", "dir", "is not a folder"),
    ("into = 3", "into", "is an int, not a name"),
    ('keep_branch = "yes"', "keep_branch", "is a string, not a boolean"),
    ('shared_paths = "*.lock"', "shared_paths", "is not a list of strings"),
    ("brief = [1]", "brief", "is not a list of strings"),
    ("lock_ref = false", "lock_ref", "is a boolean, not a name"),
    ('private_files = "AGENTS.md"', "private_files", "is not a list of strings"),
    ("private_files = [1]", "private_files", "is not a list of strings"),
    ('drift_ignore = "docs/ledger.tsv"', "drift_ignore", "is not a list of strings"),
    ("drift_ignore = [1]", "drift_ignore", "is not a list of strings"),
])
def test_a_project_value_of_the_wrong_type_is_refused(body, key, words):
    error = refusal(project(body))
    assert error.key == f"projects.proj-a.{key}" and words in error.problem


@pytest.mark.parametrize("entry, words", [
    ("", "which is empty"),
    ("notes\\local.md", "write / between the parts"),
    ("/etc/AGENTS.md", "not relative"),
    ("~/AGENTS.md", "not relative"),
    ("C:/AGENTS.md", "not relative"),
    ("C:AGENTS.md", "not relative"),
    ("notes/", "an empty, . or .. part"),
    ("notes//local.md", "an empty, . or .. part"),
    ("./AGENTS.md", "an empty, . or .. part"),
    ("notes/../AGENTS.md", "an empty, . or .. part"),
    (".git/info/exclude", "a .git part"),
    ("sub/.GIT/x", "a .git part"),
    ("*.md", "not a glob"),
    ("AGENTS?.md", "not a glob"),
    ("[A]GENTS.md", "not a glob"),
    (":AGENTS.md", "pathspec magic"),
    ("AGENTS.md\n", "a control character"),
    ("AGENTS\t.md", "a control character"),
])
def test_a_private_file_that_is_no_literal_relative_path_is_refused(entry, words):
    error = refusal(project(f"private_files = [{json.dumps(entry)}]"))
    assert error.key == "projects.proj-a.private_files"
    assert repr(entry) in error.problem and words in error.problem
    assert "relative to the project's root" in error.fix


def test_a_private_file_given_twice_is_refused():
    error = refusal(project('private_files = ["AGENTS.md", "notes/x", "AGENTS.md"]'))
    assert error.key == "projects.proj-a.private_files"
    assert error.problem == "holds 'AGENTS.md' twice"


def test_a_private_file_that_is_missing_from_the_repo_passes_the_check():
    assert settings.check_text(project(
        'private_files = ["AGENTS.md", "notes/local.md", "é.md"]')) is None


def test_private_files_is_a_projects_own_key_with_no_default():
    error = refusal('[defaults]\nprivate_files = ["AGENTS.md"]\n')
    assert error.key == "defaults.private_files"


@pytest.mark.parametrize("entry, words", [
    ("", "which is empty"),
    ("docs\\ledger.tsv", "holds a \\"),
    ("/docs/ledger.tsv", "not relative"),
    ("./docs/ledger.tsv", "not relative"),
    ("*", "matches every path"),
    ("**", "matches every path"),
    ("*/*", "matches every path"),
    ("[!a]*/?", "matches every path"),
])
def test_a_drift_ignore_entry_that_is_no_relative_glob_or_matches_everything_is_refused(
        entry, words):
    error = refusal(project(f"drift_ignore = [{json.dumps(entry)}]"))
    assert error.key == "projects.proj-a.drift_ignore"
    assert repr(entry) in error.problem and words in error.problem
    assert error.fix.startswith("write paths relative to the repo's root, with /")


def test_drift_ignore_globs_that_name_a_path_pass_the_check():
    assert settings.check_text(project(
        'drift_ignore = ["docs/ledger.tsv", "*.rows", "pkg/*/renames.tsv"]')) is None


def test_drift_ignore_is_a_projects_own_key_with_no_default():
    error = refusal('[defaults]\ndrift_ignore = ["docs/ledger.tsv"]\n')
    assert error.key == "defaults.drift_ignore"


# -- generated_files ---------------------------------------------------------------------

GENERATED = ('generated_files = { paths = ["pkg/*/out/*", "tools/*.d.ts"], '
             'commands = ["tool install", "tool build --all"] }')


def test_generated_files_passes_the_check_and_reads_with_its_default_time_limit(
        write_config):
    assert settings.check_text(project(GENERATED)) is None
    write_config(project(GENERATED))
    assert settings.generated_files(settings.load(), "proj-a") == {
        "paths": ["pkg/*/out/*", "tools/*.d.ts"],
        "commands": ["tool install", "tool build --all"], "timeout_s": 300}


def test_generated_files_keeps_its_own_time_limit_and_reads_none_where_unset(
        write_config):
    write_config(project('generated_files = { paths = ["out/*"], commands = ["make"], '
                         "timeout_s = 30 }"))
    read = settings.load()
    assert settings.generated_files(read, "proj-a")["timeout_s"] == 30
    assert settings.generated_files(read, "proj-b") is None


@pytest.mark.parametrize("value, key, words", [
    ('"out/*"', "", "is a string, not a table"),
    ('{ commands = ["make"] }', ".paths", "is missing"),
    ('{ paths = [], commands = ["make"] }', ".paths", "is not a non-empty list"),
    ('{ paths = "out/*", commands = ["make"] }', ".paths", "is not a non-empty list"),
    ('{ paths = [1], commands = ["make"] }', ".paths", "is not a list of strings"),
    ('{ paths = ["*"], commands = ["make"] }', ".paths",
     "so every conflict would read as generated"),
    ('{ paths = ["/out/*"], commands = ["make"] }', ".paths", "not relative"),
    ('{ paths = ["out/*"] }', ".commands", "is missing"),
    ('{ paths = ["out/*"], commands = [] }', ".commands", "is not a non-empty list"),
    ('{ paths = ["out/*"], commands = "make" }', ".commands", "is not a non-empty list"),
    ('{ paths = ["out/*"], commands = [""] }', ".commands", "is not a command line"),
    ('{ paths = ["out/*"], commands = [3] }', ".commands", "is not a command line"),
    ('{ paths = ["out/*"], commands = ["make \'all"] }', ".commands",
     "does not split into a command"),
    ('{ paths = ["out/*"], commands = ["make"], timeout_s = 0 }', ".timeout_s",
     "is not a number of seconds"),
    ('{ paths = ["out/*"], commands = ["make"], shell = true }', ".shell",
     "is not a key of generated_files"),
])
def test_a_generated_files_table_that_is_not_paths_and_commands_is_refused(value, key,
                                                                           words):
    error = refusal(project(f"generated_files = {value}"))
    assert error.key == f"projects.proj-a.generated_files{key}"
    assert words in error.problem


def test_generated_files_is_a_projects_own_key_with_no_default():
    error = refusal('[defaults]\ngenerated_files = { paths = ["out/*"], '
                    'commands = ["make"] }\n')
    assert error.key == "defaults.generated_files"


# -- settled_files ------------------------------------------------------------------------

def test_settled_files_passes_the_check_and_reads_with_its_default_time_limit(write_config):
    text = project('settled_files = { paths = ["NEWS"], commands = ["sort {target} {tip}"] }')
    assert settings.check_text(text) is None
    write_config(text)
    read = settings.load()
    assert settings.settled_files(read, "proj-a") == {
        "paths": ["NEWS"], "commands": ["sort {target} {tip}"], "timeout_s": 60}
    assert settings.settled_files(read, "proj-b") is None
    assert settings.generated_files(read, "proj-a") is None
    assert settings.has_merge_target(read, "proj-a")
    assert not settings.has_merge_target(read, "proj-b")


@pytest.mark.parametrize("value, key, words", [
    ('["NEWS"]', "", "is a list, not a table"),
    ('{ paths = ["NEWS"] }', ".commands", "is missing"),
    ('{ paths = ["*"], commands = ["sort"] }', ".paths",
     "so the commands would run at every merge"),
    ('{ paths = ["NEWS"], commands = ["sort"], timeout_s = 0 }', ".timeout_s",
     "is not a number of seconds"),
    ('{ paths = ["NEWS"], commands = ["sort"], when = "always" }', ".when",
     "is not a key of settled_files"),
])
def test_a_settled_files_table_that_is_not_paths_and_commands_is_refused(value, key, words):
    error = refusal(project(f"settled_files = {value}"))
    assert error.key == f"projects.proj-a.settled_files{key}"
    assert words in error.problem


# -- bookkeeping -------------------------------------------------------------------------

BOOKKEEPING = ('bookkeeping = { paths = ["packages/*/CHANGELOG.md", ".residue-allow"], '
               'version_only = ["uv.lock"], checked_lockfiles = ["uv.lock", "Cargo.lock"] }')


def test_a_bookkeeping_table_passes_the_check_and_reads_as_written(write_config):
    assert settings.check_text(project(BOOKKEEPING)) is None
    assert settings.check_text(project("bookkeeping = {}")) is None
    write_config(project(BOOKKEEPING))
    assert settings.build_setting(settings.load(), "proj-a", "bookkeeping") == {
        "paths": ["packages/*/CHANGELOG.md", ".residue-allow"],
        "version_only": ["uv.lock"], "checked_lockfiles": ["uv.lock", "Cargo.lock"]}
    assert settings.build_setting(settings.load(), "proj-b", "bookkeeping") is None


@pytest.mark.parametrize("value, key, words", [
    ('["CHANGELOG.md"]', "", "is a list, not a table"),
    ('{ paths = "CHANGELOG.md" }', ".paths", "is not a list of strings"),
    ('{ paths = [""] }', ".paths", "which is empty"),
    ('{ paths = ["*"] }', ".paths", "so every change would read as bookkeeping"),
    ('{ paths = ["/CHANGELOG.md"] }', ".paths", "not relative"),
    ('{ version_only = "uv.lock" }', ".version_only", "is not a list of strings"),
    ('{ version_only = [""] }', ".version_only", "which is empty"),
    ('{ checked_lockfiles = "uv.lock" }', ".checked_lockfiles", "is not a list of strings"),
    ('{ checked_lockfiles = [""] }', ".checked_lockfiles", "which is not a lockfile"),
    ('{ checked_lockfiles = ["requirements.txt"] }', ".checked_lockfiles",
     "'requirements.txt', which is not a lockfile rounds knows"),
    ('{ paths = ["README.md"], ignore = ["x"] }', ".ignore", "is not a key of bookkeeping"),
])
def test_a_bookkeeping_table_that_is_not_lists_of_its_keys_is_refused(value, key, words):
    error = refusal(project(f"bookkeeping = {value}"))
    assert error.key == f"projects.proj-a.bookkeeping{key}"
    assert words in error.problem


def test_bookkeeping_is_a_projects_own_key_with_no_default():
    error = refusal('[defaults]\nbookkeeping = { paths = ["README.md"] }\n')
    assert error.key == "defaults.bookkeeping"


def test_a_project_that_is_not_a_table_is_refused():
    error = refusal("[projects]\nproj-a = \"main\"\n")
    assert error.key == "projects.proj-a" and "is a string, not a table" in error.problem


# -- a relative rounds folder ------------------------------------------------------------

def test_a_relative_dir_is_refused_for_a_project_with_no_notes_dir(
        add_project, without_notes):
    add_project("proj-a")
    error = refusal(project('dir = "designs"'))
    assert error.key == "projects.proj-a.dir"
    assert "is the relative path 'designs'" in error.problem
    assert "has no notes folder" in error.problem
    assert "absolute" in error.fix
    assert "moxi projects set proj-a --notes-root" in error.fix


def test_a_relative_dir_is_accepted_when_the_projects_record_names_a_notes_dir(
        add_project, without_notes, tmp_path):
    add_project("proj-a", notes_root=tmp_path / "notes" / "proj-a")
    assert settings.has_notes_dir("proj-a") is True
    assert settings.check_text(project('dir = "designs"')) is None


def test_a_relative_dir_is_accepted_when_notes_gives_the_project_a_dir(add_project):
    add_project("proj-a")
    assert settings.has_notes_dir("proj-a") is True
    assert settings.check_text(project('dir = "designs"')) is None


def test_an_absolute_dir_is_accepted_for_a_project_with_no_notes_dir(
        add_project, without_notes, tmp_path):
    add_project("proj-a")
    assert settings.has_notes_dir("proj-a") is False
    assert settings.check_text(project(f'dir = {toml_string(tmp_path / "rounds")}')) is None
    assert settings.check_text(project('dir = "~/rounds"')) is None


def test_a_relative_dir_is_not_judged_for_a_project_the_list_does_not_hold(
        without_notes):
    assert settings.has_notes_dir("proj-a") is None
    assert settings.check_text(project('dir = "designs"')) is None


@pytest.mark.usefixtures("needs_symlinks")
def test_two_tables_whose_dirs_reach_one_dir_are_refused(tmp_path):
    (tmp_path / "rounds").mkdir()
    (tmp_path / "link").symlink_to(tmp_path / "rounds")
    error = refusal(f'[projects.proj-a]\ndir = {toml_string(tmp_path / "rounds")}\n\n'
                    f'[projects.proj-b]\ndir = {toml_string(tmp_path / "link")}\n')
    assert error.key == "projects.proj-b.dir"
    assert "projects.proj-a.dir is that folder too" in error.problem
    assert str(tmp_path / "rounds") in error.problem
    assert "proj-a" in error.fix and "proj-b" in error.fix


def test_two_relative_dirs_in_one_notes_dir_are_refused(
        add_project, without_notes, tmp_path):
    add_project("proj-a", notes_root=tmp_path / "notes")
    add_project("proj-b", notes_root=tmp_path / "notes")
    error = refusal('[projects.proj-a]\ndir = "designs"\n\n'
                    '[projects.proj-b]\ndir = "designs"\n')
    assert error.key == "projects.proj-b.dir"


def test_two_tables_with_a_dir_each_pass_the_check(tmp_path):
    assert settings.check_text(f'[projects.proj-a]\ndir = {toml_string(tmp_path / "one")}\n\n'
                               f'[projects.proj-b]\ndir = {toml_string(tmp_path / "two")}\n'
                               ) is None


def test_the_default_relative_dir_alone_refuses_no_config(add_project, without_notes):
    add_project("proj-a")
    assert settings.check_text(project('into = "main"')) is None
    assert settings.check_text("") is None


def test_loading_a_refused_file_raises_and_names_it(write_config, add_project,
                                                    without_notes):
    add_project("proj-a")
    path = write_config(project('dir = "designs"'))
    with pytest.raises(config.ConfigError) as caught:
        settings.load()
    assert caught.value.file == str(path)
    assert caught.value.key == "projects.proj-a.dir"


def test_moxi_config_check_names_the_key_a_project_table_is_refused_for(
        write_config, capsys):
    from moxi import cli

    path = write_config(project('finish = [ { do = "command", argv = ["./deploy.sh"] } ]'))
    assert cli.main(["config", "rounds", "check"]) == 1
    err = capsys.readouterr().err
    assert str(path) in err and "key 'projects.proj-a.finish[0].id'" in err
    assert "fix: name the action" in err


def test_moxi_config_rounds_check_refuses_a_default_brief_line_by_its_key(write_config,
                                                                         capsys):
    from moxi import cli

    path = write_config("[defaults]\nbrief = [1]\n")
    assert cli.main(["config", "rounds", "check"]) == 1
    err = capsys.readouterr().err
    assert str(path) in err and "key 'defaults.brief'" in err


def test_a_legacy_drift_ignore_is_warned_by_the_config_check_and_never_refused(capsys):
    # With the render judge off, the config check warns of nothing else.
    off = "\nrender = { enabled = false }"
    assert settings.check_text(project('drift_ignore = ["docs/ledger.tsv"]' + off)) is None
    assert capsys.readouterr().err.splitlines() == [
        "warning: [projects.proj-a] sets drift_ignore, which is read as more globs of "
        "bookkeeping.paths; fix: move its globs to bookkeeping.paths and remove "
        "drift_ignore"]
    assert settings.check_text(project('bookkeeping = { paths = ["docs/*"] }' + off)) is None
    assert capsys.readouterr().err == ""
