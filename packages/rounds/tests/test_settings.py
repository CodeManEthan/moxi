"""The settings: every key and its default, the tables a config file may hold, and the
module's own check of the file."""

from __future__ import annotations

import json

import pytest
from moxi_dev.testing import toml_string
from moxi import cli, config

from moxi_rounds import settings

#: The shipped urgency levels and kinds of build.
SHIPPED_LEVELS = {
    "critical": {"order": 1, "runs": "alone", "lands_while_paused": True, "asks": True,
                 "unanswered": "below",
                 "doc": "runs through CI by itself, first; every other batch waits"},
    "priority": {"order": 2, "runs": "batched",
                 "doc": "first in the builder queue, the check line and the lander, "
                        "batched as usual"},
    "normal": {"order": 3, "runs": "batched", "plain": True, "doc": "the back of the line"},
    "low": {"order": 4, "runs": "batched",
            "doc": "behind every normal build, even ones added later"},
    "parked": {"order": 5, "runs": "never",
               "doc": "sits in every line; never builds, lands or launches until released"},
}
SHIPPED_KINDS = {
    "red-main": {"level": "critical", "doc": "a fix to a red target",
                 "needs_target_red": True},
    "lander": {"level": "critical", "doc": "a fix to the lander or the merge queue"},
    "ruled": {"level": "priority",
              "doc": "work in a round the operator ruled a priority round",
              "needs_ruling": True},
    "unblocks": {"level": "priority", "doc": "work that unblocks urgent work",
                 "names_unblocked": True, "unblocks_level": "priority"},
    "work": {"level": "normal", "doc": "anything else"},
    "low": {"level": "low", "doc": "work that can wait behind every normal build"},
    "backlog": {"level": "parked",
                "doc": "backlog and design-only work; it never builds until released"},
}

#: Every key with the value it reads when the config file sets none.
DEFAULTS = {
    "flows": {},
    "levels": SHIPPED_LEVELS,
    "kinds": SHIPPED_KINDS,
    "tiers": ["track", "fix", "small", "full"],
    "models": {},
    "worktree_dir": None,
    "tracked_projects": [],
    "defaults.flow": "full",
    "defaults.dir": "rounds",
    "defaults.ratify": "majors",
    "defaults.render.enabled": True,
    "defaults.render.paths": ["*.html", "*.css", "*.scss", "*.tsx", "*.jsx", "*.vue",
                              "*.svelte"],
    "defaults.render.widths": [390, 1280, 1440, 1920],
    "defaults.render.dark_widths": [1280],
    "defaults.render.pages": [],
    "defaults.render.max_pages": 6,
    "defaults.render.timeout_s": 900,
    "defaults.trace": False,
    "defaults.exists_check": True,
    "defaults.check_on": "merged",
    "defaults.director": "",
    "defaults.landed_to": [],
    "defaults.idle_days": 14,
    "defaults.dormant_days": 30,
    "defaults.slice_minutes": 45,
    "defaults.stall_notice_minutes": 60,
    "defaults.ready_notice_days": 7,
    "defaults.sitting_at": 10,
    "defaults.small_fixes": "any",
    "defaults.small_fixes_days": 7,
    "defaults.small_fixes_files": 15,
    "defaults.small_fixes_least": 3,
    "defaults.small_fixes_most": 10,
    "defaults.later_again_days": 7,
    "defaults.stage_files": 0,
    "defaults.stage_packages": 0,
    "defaults.start_when_ready": False,
    "defaults.start_kind": "work",
    "defaults.drive": False,
    "defaults.drive_fix_passes": 2,
    "defaults.drive_load_line": "",
    "defaults.drive_rounds": [],
    "defaults.hurry_words": ["urgent", "urgently", "asap", "right away", "immediately",
                             "hurry", "rush", "top priority"],
    "defaults.land_command": [],
    "defaults.widening_words": ["standing", "always", "never", "every time", "each time",
                                "from now on", "without asking", "on its own",
                                "permanently", "for good"],
    "defaults.disposable": [".venv", "__pycache__", "*.pyc", ".pytest_cache", ".ruff_cache",
                            ".mypy_cache", "node_modules", "*.egg-info"],
    "defaults.batches_at_once": 1,
    "defaults.ci_server_error_minutes": 15,
    "defaults.let_finish_minutes": 10,
    "defaults.brief": [],
    "defaults.role_brief": {},
    "sweep.armed": True,
    "sweep.at_start": True,
    "sweep.grace_hours": 2,
    "sweep.refs_armed": False,
    "start_lines.max": 8,
    "start_lines.rounds": 5,
    "notices.timer": False,
    "notices.tell_stalls": True,
    "notices.chat_quiet_minutes": 0,
    "drive.per_tick": 4,
    "drive.sweep_minutes": 30,
    "go.look_minutes": 10,
    "go.tries": 2,
    "check_lock.at_once": 1,
    "check_lock.need_mib": 0,
    "check_lock.stall_notice_minutes": 120,
    "check_lock.reserve_growth": False,
    "check_lock.by_package": False,
    "check_lock.reserve_mib": 0,
    "check_lock.growth_mib": 0,
    "check_lock.peak_runs": 20,
    "check_lock.peak_min_runs": 5,
    "check_lock.by_memory": False,
    "check_lock.workers_max": 0,
    "check_lock.disk_need_mib": 0,
    "check_lock.start_spacing_s": {},
    "check_lock.load_wait_max_s": 0,
    "check_lock.start_free_mib": 0,
    "check_lock.hold_spacing_max_s": 0,
    "check_lock.between_checks_s": 0,
    "check_lock.pass": True,
    "check_lock.pass_max_s": 0,
    "lanes": {},
    "watched_paths_guard.enabled": False,
    "projects": {},
    "asking.held_max": 0,
    "asking.set_aside": False,
}

TYPES = {
    "flows": "table", "levels": "table", "kinds": "table", "tiers": "list", "models": "table", "worktree_dir": "path",
    "tracked_projects": "list",
    "defaults.flow": "string", "defaults.dir": "string", "defaults.ratify": "enum",
    "defaults.render.enabled": "bool", "defaults.render.paths": "list",
    "defaults.render.widths": "list", "defaults.render.dark_widths": "list",
    "defaults.render.pages": "list", "defaults.render.max_pages": "int",
    "defaults.render.timeout_s": "int",
    "defaults.trace": "bool", "defaults.exists_check": "bool",
    "defaults.check_on": "enum", "defaults.director": "string",
    "defaults.landed_to": "list",
    "defaults.idle_days": "int",
    "defaults.dormant_days": "int", "defaults.slice_minutes": "int",
    "defaults.stall_notice_minutes": "int",
    "defaults.ready_notice_days": "int",
    "defaults.sitting_at": "int",
    "defaults.small_fixes": "enum",
    "defaults.small_fixes_days": "int",
    "defaults.small_fixes_files": "int",
    "defaults.small_fixes_least": "int",
    "defaults.small_fixes_most": "int",
    "defaults.later_again_days": "int",
    "defaults.stage_files": "int",
    "defaults.stage_packages": "int",
    "defaults.start_when_ready": "bool",
    "defaults.start_kind": "string",
    "defaults.drive": "bool",
    "defaults.drive_fix_passes": "int",
    "defaults.drive_load_line": "string",
    "defaults.drive_rounds": "list",
    "defaults.hurry_words": "list",
    "defaults.land_command": "list",
    "defaults.widening_words": "list",
    "defaults.disposable": "list",
    "defaults.batches_at_once": "int", "defaults.ci_server_error_minutes": "int",
    "defaults.let_finish_minutes": "int",
    "defaults.brief": "list",
    "defaults.role_brief": "table",
    "sweep.armed": "bool",
    "sweep.at_start": "bool", "sweep.grace_hours": "int",
    "sweep.refs_armed": "bool",
    "start_lines.max": "int", "start_lines.rounds": "int", "notices.timer": "bool",
    "notices.tell_stalls": "bool", "notices.chat_quiet_minutes": "int",
    "drive.per_tick": "int", "drive.sweep_minutes": "int",
    "go.look_minutes": "int",
    "go.tries": "int",
    "check_lock.at_once": "int", "check_lock.need_mib": "int",
    "check_lock.stall_notice_minutes": "int",
    "check_lock.reserve_growth": "bool",
    "check_lock.by_package": "bool", "check_lock.reserve_mib": "int",
    "check_lock.growth_mib": "int", "check_lock.peak_runs": "int",
    "check_lock.peak_min_runs": "int",
    "check_lock.by_memory": "bool", "check_lock.workers_max": "int",
    "check_lock.disk_need_mib": "int",
    "check_lock.start_spacing_s": "table", "check_lock.load_wait_max_s": "int",
    "check_lock.start_free_mib": "int",
    "check_lock.hold_spacing_max_s": "int",
    "check_lock.between_checks_s": "int",
    "check_lock.pass": "bool",
    "check_lock.pass_max_s": "int",
    "lanes": "table", "watched_paths_guard.enabled": "bool", "projects": "table",
    "asking.held_max": "int", "asking.set_aside": "bool",
}

FLOWS = """\
    [flows.design]
    steps = [ { step = "design", by = "lead", model = "second" },
              { step = "verify-design", by = "checker", recheck_model = "third" } ]

    [flows.fix]
    steps = [ { step = "build", by = "builder", model = "second" },
              { step = "staging", does = "command", before = "finish", argv = ["./stage.sh", "{tip}"], timeout_s = 900 },
              { step = "finish", by = "builder" } ]
"""

PROJECTS = """\
    [projects.proj-a]
    dir = "designs"
    trace = true
    check_on = "tip"
    into = "main"
    check = { command = "make check", timeout_s = 600 }
    finish = [ { do = "merge" }, { do = "push", remote = "origin" } ]
    shared_paths = ["*.lock"]
    keep_branch = true
    brief = ["Run only your own tests."]

    [projects.proj-b]
    sitting_at = 0
"""


def shown() -> dict[str, dict]:
    """What `moxi config rounds show --json` prints, parsed."""
    return {row["name"]: row for row in json.loads(_run(["config", "rounds", "--json"]))}


def _run(argv) -> str:
    import contextlib
    import io

    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        assert cli.main(argv) == 0
    return out.getvalue()


# -- the keys and their defaults ---------------------------------------------------------

def test_the_schema_declares_each_key_with_its_type():
    schema = settings.schema()
    assert {key.name: key.type for key in schema.live()} == TYPES
    assert list(schema.keys) == list(TYPES)


def test_an_empty_config_reads_every_default():
    read = settings.load()
    assert {key: read[key] for key in read} == DEFAULTS
    assert {read.source(key) for key in read} == {config.DEFAULT}


def test_moxi_config_shows_every_key_at_its_default_with_no_file():
    rows = shown()
    assert list(rows) == list(DEFAULTS)
    for name, value in DEFAULTS.items():
        assert rows[name]["value"] == value, name
        assert rows[name]["source"] == "default" and rows[name]["type"] == TYPES[name]
        assert rows[name]["doc"].strip()


def test_moxi_config_prints_one_line_per_key(config_file):
    text = _run(["config", "rounds"])
    assert text.splitlines()[0] == (f"# {config_file}  (no file: every key at its "
                                    "default)")
    for line in ('tiers = ["track", "fix", "small", "full"]    [default]',
                 "worktree_dir = (none)    [default]",
                 "tracked_projects = []    [default]",
                 'defaults.flow = "full"    [default]',
                 'defaults.dir = "rounds"    [default]',
                 'defaults.ratify = "majors"    [default]',
                 "defaults.trace = false    [default]",
                 "defaults.exists_check = true    [default]",
                 'defaults.check_on = "merged"    [default]',
                 'defaults.director = ""    [default]',
                 "defaults.landed_to = []    [default]",
                 "defaults.idle_days = 14    [default]",
                 "defaults.dormant_days = 30    [default]",
                 "defaults.slice_minutes = 45    [default]",
                 "defaults.stall_notice_minutes = 60    [default]",
                 "defaults.ready_notice_days = 7    [default]",
                 "defaults.sitting_at = 10    [default]",
                 "defaults.later_again_days = 7    [default]",
                 "defaults.stage_files = 0    [default]",
                 "defaults.stage_packages = 0    [default]"):
        assert line in text.splitlines(), line


def test_no_key_has_an_env_override_and_each_is_read_at_its_use():
    for key in settings.schema().live():
        assert key.env is None and key.read == "use", key.name


def test_the_two_enums_take_the_values_they_name():
    keys = settings.schema().keys
    assert keys["defaults.ratify"].values == ("majors", "majors+minors", "off")
    assert keys["defaults.check_on"].values == ("merged", "tip")


def test_the_three_open_tables_declare_no_item_type():
    keys = settings.schema().keys
    assert [keys[name].items for name in ("flows", "models", "projects")] == [None] * 3
    assert keys["tiers"].items == "str"


def test_moxi_config_shows_each_key_with_a_label_and_the_words_of_each_enum_value():
    rows = shown()
    assert all(row["label"] for row in rows.values())
    assert {name: row["unit"] for name, row in rows.items() if row["unit"]} == {
        "defaults.idle_days": "days", "defaults.dormant_days": "days",
        "defaults.slice_minutes": "minutes", "defaults.stall_notice_minutes": "minutes",
        "defaults.ready_notice_days": "days",
        "defaults.later_again_days": "days",
        "defaults.sitting_at": "open questions",
        "defaults.small_fixes_days": "days",
        "defaults.small_fixes_files": "files",
        "defaults.small_fixes_least": "fixes",
        "defaults.small_fixes_most": "fixes",
        "defaults.stage_files": "files",
        "defaults.stage_packages": "packages",
        "defaults.drive_fix_passes": "passes",
        "drive.per_tick": "rounds", "drive.sweep_minutes": "minutes",
        "go.look_minutes": "minutes",
        "defaults.render.max_pages": "pages", "defaults.render.timeout_s": "seconds",
        "sweep.grace_hours": "hours", "check_lock.need_mib": "MiB",
        "check_lock.reserve_mib": "MiB", "check_lock.growth_mib": "MiB",
        "check_lock.stall_notice_minutes": "minutes",
        "check_lock.workers_max": "test workers", "check_lock.disk_need_mib": "MiB",
        "check_lock.load_wait_max_s": "seconds", "check_lock.start_free_mib": "MiB",
        "check_lock.hold_spacing_max_s": "seconds",
        "check_lock.between_checks_s": "seconds",
        "check_lock.pass_max_s": "seconds",
        "notices.chat_quiet_minutes": "minutes", "asking.held_max": "questions"}
    assert [(choice["value"], choice["words"]) for choice in
            rows["defaults.ratify"]["choices"]] == [
        ("majors", "the major ones"), ("majors+minors", "major and minor"), ("off", "none")]
    assert [choice["value"] for choice in rows["defaults.check_on"]["choices"]] == [
        "merged", "tip"]
    switch = rows.pop("watched_paths_guard.enabled")
    assert switch["common"] is True and switch["hurts"]["when"] == "off"
    for row in rows.values():
        assert row["common"] is False and row["group"] is None and row["hurts"] is None
        assert row["elsewhere"] is None

# -- what the file may hold --------------------------------------------------------------

def test_the_file_sets_the_plain_keys(write_config, tmp_path):
    write_config(f"""\
        tiers = ["fix", "full"]
        worktree_dir = {toml_string(tmp_path / 'trees')}

        [models]
        second = {{ claude = "model-two", codex = "model-b" }}

        [defaults]
        flow = "small"
        dir = "designs"
        ratify = "majors+minors"
        trace = true
        check_on = "tip"
        idle_days = 7
        dormant_days = 60
        slice_minutes = 30
        sitting_at = 0
    """)
    read = settings.load()
    assert read["tiers"] == ["fix", "full"]
    assert read["worktree_dir"] == tmp_path / "trees"
    assert read["models"] == {"second": {"claude": "model-two", "codex": "model-b"}}
    assert [read[f"defaults.{name}"] for name in (
        "flow", "dir", "ratify", "trace", "check_on", "idle_days", "dormant_days",
        "slice_minutes", "sitting_at")] == ["small", "designs", "majors+minors", True,
                                            "tip", 7, 60, 30, 0]
    assert read.source("defaults.flow") == config.FILE


def test_a_project_table_reads_back_as_it_was_written(write_config):
    write_config(PROJECTS)
    read = settings.load()
    assert read.source("projects") == config.FILE
    assert read["projects"] == {
        "proj-a": {"dir": "designs", "trace": True, "check_on": "tip", "into": "main",
                   "check": {"command": "make check", "timeout_s": 600},
                   "finish": [{"do": "merge"}, {"do": "push", "remote": "origin"}],
                   "shared_paths": ["*.lock"], "keep_branch": True,
                   "brief": ["Run only your own tests."]},
        "proj-b": {"sitting_at": 0},
    }


def test_a_flows_table_reads_back_as_it_was_written(write_config):
    write_config(FLOWS)
    flows = settings.load()["flows"]
    assert list(flows) == ["design", "fix"]
    assert flows["design"]["steps"][1] == {"step": "verify-design", "by": "checker",
                                           "recheck_model": "third"}
    assert flows["fix"]["steps"][1] == {"step": "staging", "does": "command",
                                        "before": "finish",
                                        "argv": ["./stage.sh", "{tip}"], "timeout_s": 900}


def test_moxi_config_shows_the_tables_the_file_holds(write_config):
    write_config(FLOWS + PROJECTS)
    rows = shown()
    assert rows["flows"]["source"] == rows["projects"]["source"] == "file"
    assert rows["projects"]["value"]["proj-b"] == {"sitting_at": 0}
    assert len(rows["flows"]["value"]["fix"]["steps"]) == 3
    assert rows["defaults.sitting_at"]["value"] == 10


def test_two_readings_share_no_table(write_config):
    write_config(PROJECTS)
    first = settings.load()["projects"]
    first["proj-a"]["into"] = "changed"
    assert settings.load()["projects"]["proj-a"]["into"] == "main"


def test_a_table_set_through_moxi_config_reads_back(config_file):
    config.set_value("rounds", "projects", {"proj-a": {"into": "main",
                                                 "check": {"command": "make check",
                                                           "timeout_s": 600}}}, by="test")
    config.set_value("rounds", "flows",
               {"design": {"steps": [{"step": "design", "by": "lead"}]}}, by="test")
    read = settings.load()
    assert read["projects"]["proj-a"]["check"] == {"command": "make check",
                                                    "timeout_s": 600}
    assert read["flows"] == {"design": {"steps": [{"step": "design", "by": "lead"}]}}
    assert cli.main(["config", "rounds", "check"]) == 0
    assert config_file.exists()


@pytest.mark.parametrize("text, key, words", [
    ("projects = 3\n", "projects", "is an int, not a table"),
    ("flows = []\n", "flows", "is a list, not a table"),
    ("tiers = [1]\n", "tiers", "item 1 is an int, not a string"),
    ("[defaults]\nratify = \"all\"\n", "defaults.ratify", "which it cannot be"),
    ("[defaults]\nidle_days = \"14\"\n", "defaults.idle_days", "is a string, not an int"),
    ("worktree_dir = \"trees\"\n", "worktree_dir", "is the relative path"),
    ("[defaults]\ninto = \"main\"\n", "defaults.into", "is not a setting of this module"),
    ("round = 1\n", "round", "is not a setting of this module"),
])
def test_the_schema_refuses_a_value_of_the_wrong_shape(write_config, text, key, words):
    path = write_config(text)
    with pytest.raises(config.ConfigError) as caught:
        settings.load()
    assert caught.value.key == key and words in caught.value.problem
    assert caught.value.file == str(path)
    with pytest.raises(config.ConfigError):
        settings.check_text(text)


# -- the module's own check --------------------------------------------------------------

@pytest.mark.parametrize("days", [0, 7, 90])
def test_the_ready_notice_days_take_each_whole_number_from_0_through_90(days):
    assert settings.check_text(f"[defaults]\nready_notice_days = {days}\n") is None


@pytest.mark.parametrize("value", ["-1", "91", "true", '"7"'])
def test_the_ready_notice_days_refuse_any_other_value(value):
    with pytest.raises(config.ConfigError) as caught:
        settings.check_text(f"[defaults]\nready_notice_days = {value}\n")
    assert caught.value.key == "defaults.ready_notice_days"
    if value.lstrip("-").isdigit():
        assert "from 0 through 90" in caught.value.problem

def test_the_modules_check_accepts_a_valid_config():
    import textwrap

    assert settings.check_text("") is None
    assert settings.check_text(textwrap.dedent(FLOWS + PROJECTS)) is None


def test_moxi_config_check_passes_a_file_with_both_tables(write_config, capsys):
    path = write_config(FLOWS + PROJECTS)
    assert cli.main(["config", "rounds", "check"]) == 0
    assert capsys.readouterr().out == f"ok: {path}\n"


def refuse_a_marked_project(read):
    """A stand-in for a rule of the module's own: no project table may hold `refused`."""
    for name, table in read["projects"].items():
        if "refused" in table:
            raise config.ConfigError(read.file, f"projects.{name}.refused",
                                     "is not a key of a project table", "remove it")
    return read


def test_a_table_the_schema_takes_is_still_held_to_the_modules_check(
        write_config, monkeypatch, capsys):
    monkeypatch.setattr(settings, "check", refuse_a_marked_project)
    path = write_config("[projects.proj-a]\ninto = \"main\"\n")
    before = path.read_text()

    with pytest.raises(config.ConfigError) as caught:
        config.set_value("rounds", "projects", {"proj-a": {"refused": 1}}, by="test")
    assert caught.value.key == "projects.proj-a.refused"
    assert caught.value.file == str(path)
    assert path.read_text() == before and config.history("rounds") == []

    config.set_value("rounds", "projects", {"proj-a": {"into": "next"}}, by="test")
    assert settings.load()["projects"] == {"proj-a": {"into": "next"}}

    path.write_text("[projects.proj-b]\nrefused = true\n")
    assert cli.main(["config", "rounds", "check"]) == 1
    assert "key 'projects.proj-b.refused'" in capsys.readouterr().err
    with pytest.raises(config.ConfigError):
        settings.load()


# -- the render settings -----------------------------------------------------------------

#: What a project reads with no render table and no `[defaults.render]`.
SHIPPED_RENDER = {
    "enabled": True,
    "paths": ["*.html", "*.css", "*.scss", "*.tsx", "*.jsx", "*.vue", "*.svelte"],
    "widths": [390, 1280, 1440, 1920], "dark_widths": [1280], "pages": [],
    "max_pages": 6, "timeout_s": 900, "brief": [], "command": None,
    "memory_mib": None, "workers": None}


def test_an_empty_config_gives_a_project_the_shipped_render_settings_and_no_command():
    read = settings.load()
    assert settings.render_settings(read, "proj-a") == SHIPPED_RENDER
    assert settings.has_render_command(read, "proj-a") is False


def test_a_projects_render_table_wins_key_by_key_over_defaults(write_config):
    write_config("""\
        [defaults.render]
        widths = [390, 1280]
        max_pages = 3

        [projects.Proj-A.render]
        max_pages = 0
        dark_widths = []
        pages = ["rounds", "rounds:proj-a/search"]
        brief = ["Look at the band first."]
    """)
    read = settings.load()
    assert settings.render_settings(read, "proj-a") == {
        **SHIPPED_RENDER, "widths": [390, 1280], "max_pages": 0, "dark_widths": [],
        "pages": ["rounds", "rounds:proj-a/search"],
        "brief": ["Look at the band first."]}
    assert settings.render_settings(read, "proj-b") == {
        **SHIPPED_RENDER, "widths": [390, 1280], "max_pages": 3}


def test_the_render_settings_are_a_copy(write_config):
    write_config("[projects.proj-a.render]\npages = [\"rounds\"]\n")
    read = settings.load()
    settings.render_settings(read, "proj-a")["pages"].append("other")
    settings.render_settings(read, "proj-b")["widths"].append(1)
    assert settings.render_settings(read, "proj-a")["pages"] == ["rounds"]
    assert settings.render_settings(read, "proj-b")["widths"] == SHIPPED_RENDER["widths"]


@pytest.mark.parametrize("text, key, words", [
    ("[projects.proj-a.render]\ncommand = []\n", "projects.proj-a.render.command",
     "is not a list of one or more words"),
    ("[projects.proj-a.render]\ncommand = \"./shoot {shots}\"\n",
     "projects.proj-a.render.command", "is not a list of one or more words"),
    ("[projects.proj-a.render]\ncommand = [\"./shoot\", \" \"]\n",
     "projects.proj-a.render.command", "is not a list of one or more words"),
    ("[defaults.render]\ncommand = [\"./shoot\"]\n", "defaults.render.command",
     "is not a setting of this module"),
    ("[projects.proj-a.render]\nsize = 1\n", "projects.proj-a.render.size",
     "is not a key of a project's render table"),
    ("[defaults.render]\nbrief = []\n", "defaults.render.brief",
     "is not a setting of this module"),
    ("[projects.proj-a]\nrender = 3\n", "projects.proj-a.render", "not a table"),
    ("[defaults.render]\nwidths = []\n", "defaults.render.widths", "is empty"),
    ("[projects.proj-a.render]\nwidths = [0]\n", "projects.proj-a.render.widths",
     "holds 0, below 1"),
    ("[projects.proj-a.render]\nwidths = [390, 390]\n", "projects.proj-a.render.widths",
     "holds 390 twice"),
    ("[projects.proj-a.render]\nwidths = [true]\n", "projects.proj-a.render.widths",
     "not a list of whole numbers"),
    ("[defaults.render]\ndark_widths = [-1]\n", "defaults.render.dark_widths",
     "below 1"),
    ("[projects.proj-a.render]\npages = [\"a b\"]\n", "projects.proj-a.render.pages",
     "is not <module> or <module>:<route>"),
    ("[defaults.render]\npages = [\"rounds:\"]\n", "defaults.render.pages",
     "is not <module> or <module>:<route>"),
    ("[projects.proj-a.render]\npages = [\"rounds\", \"rounds\"]\n",
     "projects.proj-a.render.pages", "names rounds twice"),
    ("[projects.proj-a.render]\nmax_pages = -1\n", "projects.proj-a.render.max_pages",
     "below 0"),
    ("[projects.proj-a.render]\nmax_pages = \"6\"\n", "projects.proj-a.render.max_pages",
     "not an int"),
    ("[defaults.render]\ntimeout_s = 0\n", "defaults.render.timeout_s", "below 1"),
    ("[projects.proj-a.render]\npaths = [\"/web/*.css\"]\n", "projects.proj-a.render.paths",
     "not relative to the repo's root"),
    ("[defaults.render]\npaths = [\"**\"]\n", "defaults.render.paths",
     "matches every path"),
    ("[projects.proj-a.render]\nenabled = \"yes\"\n", "projects.proj-a.render.enabled",
     "not a boolean"),
    ("[projects.proj-a.render]\nbrief = [1]\n", "projects.proj-a.render.brief",
     "not a list of strings"),
    ("[projects.proj-a.render]\nmemory_mib = 63\n", "projects.proj-a.render.memory_mib",
     "is 63, not a whole number of at least 64"),
    ("[projects.proj-a.render]\nmemory_mib = \"2G\"\n",
     "projects.proj-a.render.memory_mib", "not a whole number of at least 64"),
    ("[projects.proj-a.render]\nmemory_mib = true\n",
     "projects.proj-a.render.memory_mib", "not a whole number of at least 64"),
    ("[projects.proj-a.render]\nworkers = 0\n", "projects.proj-a.render.workers",
     "is 0, not a whole number of at least 1"),
    ("[projects.proj-a.render]\nworkers = 1.5\n", "projects.proj-a.render.workers",
     "not a whole number of at least 1"),
    ("[defaults.render]\nmemory_mib = 512\n", "defaults.render.memory_mib",
     "is not a setting of this module"),
])
def test_the_check_refuses_a_render_value_it_cannot_read(text, key, words):
    with pytest.raises(config.ConfigError) as caught:
        settings.check_text(text)
    assert caught.value.key == key
    assert words in caught.value.problem, caught.value.problem
    assert caught.value.fix


def test_a_projects_render_command_is_read_as_its_argv(write_config):
    write_config('[projects.proj-a.render]\ncommand = ["./shoot", "--out", "{shots}"]\n')
    read = settings.load()

    assert settings.render_settings(read, "proj-a")["command"] == [
        "./shoot", "--out", "{shots}"]
    assert settings.has_render_command(read, "proj-a") is True
    assert settings.has_render_command(read, "proj-b") is False


def test_a_projects_render_table_declares_its_memory_and_workers(write_config):
    text = "[projects.proj-a.render]\nmemory_mib = 64\nworkers = 1\n"
    settings.check_text(text)
    write_config(text)

    found = settings.render_settings(settings.load(), "proj-a")
    assert (settings.memory_mib(found), settings.workers(found)) == (64, 1)


#: What the config check says of a project whose UI builds no agent looks at.
UNJUDGED = "sets no render.command: its UI builds are not judged"


def test_the_check_warns_of_each_project_whose_judge_is_on_with_no_command(capsys):
    settings.check_text('[projects.proj-a]\ninto = "main"\n'
                        '[projects.proj-b.render]\ncommand = ["./shoot"]\n'
                        '[projects.proj-c.render]\nenabled = false\n'
                        '[projects.proj-d]\ninto = "main"\n')

    said = capsys.readouterr().err.splitlines()
    assert [line for line in said if UNJUDGED in line] == [
        f"warning: projects.proj-a {UNJUDGED}", f"warning: projects.proj-d {UNJUDGED}"]


def test_the_check_warns_once_for_defaults_with_no_project_table(capsys):
    settings.check_text("")
    assert capsys.readouterr().err.count(UNJUDGED) == 1

    settings.check_text("[defaults.render]\nenabled = false\n")
    assert UNJUDGED not in capsys.readouterr().err


def test_moxi_config_check_warns_and_passes_a_project_with_no_command(write_config,
                                                                      capsys):
    path = write_config('[projects.proj-a]\ninto = "main"\n')

    assert cli.main(["config", "rounds", "check"]) == 0

    said = capsys.readouterr()
    assert said.out == f"ok: {path}\n"
    assert f"warning: projects.proj-a {UNJUDGED}" in said.err


def test_an_unknown_project_key_is_refused_with_render_among_the_keys_it_takes():
    with pytest.raises(config.ConfigError) as caught:
        settings.check_text("[projects.proj-a]\nshots = 1\n")
    assert "render" in caught.value.fix


@pytest.mark.parametrize("page", ["rounds", "rounds:proj-a/search", "my-app.v2:settings",
                                  "0:x"])
def test_a_page_is_a_module_and_an_optional_route(page):
    assert settings.page_problem(page) is None


@pytest.mark.parametrize("page", ["", ":route", "a b", "rounds:", "rounds:a b",
                                  "-rounds", "rounds:a\tb", 3, None])
def test_a_page_of_another_form_is_refused(page):
    assert settings.page_problem(page)


# -- the urgency levels and the kinds of build -------------------------------------------

def _tables(**tables) -> str:
    """`tables`, each a table of named tables, as TOML text."""
    lines = []
    for top, entries in tables.items():
        for name, entry in entries.items():
            bare = name.replace("-", "").replace("_", "").isalnum()
            lines.append(f"[{top}.{name if bare else json.dumps(name)}]")
            lines += [f"{key} = {json.dumps(value)}" for key, value in entry.items()]
    return "\n".join(lines) + "\n"


def _levels(**changes) -> dict:
    """The shipped levels with `changes`: a level's name to its new table, or None to
    drop it."""
    levels = {name: dict(entry) for name, entry in SHIPPED_LEVELS.items()}
    for name, entry in changes.items():
        if entry is None:
            levels.pop(name)
        else:
            levels[name] = entry
    return levels


def _refused(text: str) -> config.ConfigError:
    with pytest.raises(config.ConfigError) as caught:
        settings.check_text(text)
    return caught.value


def test_the_shipped_levels_and_kinds_pass_the_check():
    assert settings.check_text("") is None
    assert settings.check_text(_tables(levels=SHIPPED_LEVELS, kinds=SHIPPED_KINDS)) is None
    assert SHIPPED_LEVELS["critical"]["unanswered"] == "below"


def test_a_levels_or_kinds_table_in_the_file_replaces_the_whole_default(write_config):
    write_config(_tables(
        levels={"urgent": {"order": 1, "runs": "batched"},
                "plain": {"order": 2, "runs": "batched", "plain": True},
                "shelf": {"order": 3, "runs": "never"}},
        kinds={"any": {"level": "plain"}}))
    read = settings.load()
    assert list(read["levels"]) == ["urgent", "plain", "shelf"]
    assert read["kinds"] == {"any": {"level": "plain"}}


def test_config_rounds_init_writes_both_tables(config_file, capsys):
    assert cli.main(["config", "rounds", "init"]) == 0
    text = config_file.read_text(encoding="utf-8")
    assert "levels = " in text and "kinds = " in text
    assert "critical" in text and "red-main" in text


@pytest.mark.parametrize(("levels", "key", "says"), [
    ({}, "levels", "is empty"),
    (_levels(Bad_Name=dict(SHIPPED_LEVELS["low"], order=6)), "levels.Bad_Name",
     "not a level's name"),
    (_levels(low=dict(SHIPPED_LEVELS["low"], weight=1)), "levels.low.weight",
     "not a key of a level"),
    (_levels(low=dict(SHIPPED_LEVELS["low"], order=0)), "levels.low.order",
     "not a whole number of at least 1"),
    (_levels(low=dict(SHIPPED_LEVELS["low"], order=2.5)), "levels.low.order",
     "not a whole number of at least 1"),
    (_levels(low={"runs": "batched"}), "levels.low.order", "is missing"),
    (_levels(low=dict(SHIPPED_LEVELS["low"], order=3)), "levels.low.order",
     "the order of [levels.normal] too"),
    (_levels(low=dict(SHIPPED_LEVELS["low"], runs="sometimes")), "levels.low.runs",
     "not one of alone, batched, never"),
    (_levels(low={"order": 4}), "levels.low.runs", "is missing"),
    (_levels(low=dict(SHIPPED_LEVELS["low"], asks="yes")), "levels.low.asks",
     "not a boolean"),
    (_levels(low=dict(SHIPPED_LEVELS["low"], doc="two\nlines")), "levels.low.doc",
     "not one line"),
    (_levels(normal=dict(SHIPPED_LEVELS["normal"], plain=False)), "levels",
     "exactly one level is plain"),
    (_levels(low=dict(SHIPPED_LEVELS["low"], plain=True)), "levels",
     "exactly one level is plain"),
    (_levels(normal=dict(SHIPPED_LEVELS["normal"], plain=False),
             critical=dict(SHIPPED_LEVELS["critical"], plain=True)),
     "levels.critical.plain", "the plain level is batched"),
    (_levels(normal=dict(SHIPPED_LEVELS["normal"], asks=True)), "levels.normal.asks",
     "the plain level never asks"),
    (_levels(parked=dict(SHIPPED_LEVELS["parked"], asks=True)), "levels.parked.asks",
     "a level that never runs"),
    (_levels(parked=dict(SHIPPED_LEVELS["parked"], lands_while_paused=True)),
     "levels.parked.lands_while_paused", "a level that never runs"),
    (_levels(low=dict(SHIPPED_LEVELS["low"], unanswered="below")),
     "levels.low.unanswered", "a level that doesn't ask"),
    (_levels(critical=dict(SHIPPED_LEVELS["critical"], unanswered="later")),
     "levels.critical.unanswered", "not one of below, target-red, reason, wait"),
    (_levels(parked=None), "levels", "exactly one level runs never"),
    (_levels(shelf={"order": 6, "runs": "never"}), "levels",
     "exactly one level runs never"),
    (_levels(parked=dict(SHIPPED_LEVELS["parked"], order=2),
             priority=dict(SHIPPED_LEVELS["priority"], order=5)),
     "levels.normal.order", "the levels read alone, then batched, then never, by order"),
    (_levels(critical=dict(SHIPPED_LEVELS["critical"], order=6)),
     "levels.critical.order", "the levels read alone, then batched, then never, by order"),
])
def test_the_check_refuses_a_levels_table_that_breaks_a_rule(levels, key, says):
    refused = _refused(_tables(levels=levels) if levels else "levels = {}\n")
    assert refused.key == key
    assert says in refused.problem


def test_a_level_may_be_named_and_ordered_freely_within_the_rule():
    assert settings.check_text(_tables(levels={
        "-now--first-of-every-level-in-each-line-of-the-queue": {"order": 10,
                                                                 "runs": "alone"},
        "soon": {"order": 20, "runs": "batched", "asks": True},
        "usual": {"order": 30, "runs": "batched", "plain": True},
        "shelf": {"order": 40, "runs": "never"}}, kinds={"any": {"level": "soon"}})) is None


def _kinds(**changes) -> dict:
    kinds = {name: dict(entry) for name, entry in SHIPPED_KINDS.items()}
    kinds.update(changes)
    return kinds


@pytest.mark.parametrize(("kinds", "key", "says"), [
    ({}, "kinds", "is empty"),
    (_kinds(**{"Red Main": {"level": "critical"}}), "kinds.Red Main", "not a kind's name"),
    (_kinds(work={"level": "normal", "urgent": True}), "kinds.work.urgent",
     "not a key of a kind"),
    (_kinds(work={"doc": "anything else"}), "kinds.work.level", "is missing"),
    (_kinds(work={"level": "hotfix"}), "kinds.work.level", "names no configured level"),
    (_kinds(unblocks={"level": "priority", "names_unblocked": True,
                      "unblocks_level": "hotfix"}),
     "kinds.unblocks.unblocks_level", "names no configured level"),
    (_kinds(unblocks={"level": "priority", "unblocks_level": "priority"}),
     "kinds.unblocks.unblocks_level", "doesn't name what it unblocks"),
    (_kinds(work={"level": "normal", "rank": 100}), "kinds.work.rank",
     "not a whole number from -99 to 99"),
    (_kinds(work={"level": "normal", "rank": -100}), "kinds.work.rank",
     "not a whole number from -99 to 99"),
    (_kinds(work={"level": "normal", "rank": True}), "kinds.work.rank",
     "not a whole number from -99 to 99"),
    (_kinds(work={"level": "normal", "needs_ruling": 1}), "kinds.work.needs_ruling",
     "not a boolean"),
])
def test_the_check_refuses_a_kinds_table_that_breaks_a_rule(kinds, key, says):
    refused = _refused(_tables(kinds=kinds) if kinds else "kinds = {}\n")
    assert refused.key == key
    assert says in refused.problem


def test_a_kinds_rank_is_0_when_left_out_and_takes_the_ends_of_its_range():
    assert all("rank" not in kind for kind in SHIPPED_KINDS.values())
    assert settings.check_text(_tables(kinds=_kinds(
        work={"level": "normal", "rank": 99}, low={"level": "low", "rank": -99}))) is None


def test_a_kind_is_checked_against_the_levels_the_file_sets():
    levels = {"plain": {"order": 1, "runs": "batched", "plain": True},
              "shelf": {"order": 2, "runs": "never"}}
    refused = _refused(_tables(levels=levels))
    assert refused.key == "kinds.red-main.level"
    assert "plain, shelf" in refused.fix
    assert settings.check_text(_tables(levels=levels,
                                       kinds={"any": {"level": "plain"}})) is None


@pytest.mark.parametrize(("change", "rule"), [
    ({"parked": dict(SHIPPED_LEVELS["parked"], order=2),
      "priority": dict(SHIPPED_LEVELS["priority"], order=5)},
     "the levels read alone, then batched, then never, by order"),
    ({"parked": None}, "exactly one level runs never"),
])
def test_moxi_config_rounds_check_names_the_rule_a_levels_table_breaks(
        write_config, capsys, change, rule):
    write_config(_tables(levels=_levels(**change), kinds={"any": {"level": "normal"}}))
    assert cli.main(["config", "rounds", "check"]) != 0
    assert rule in capsys.readouterr().err
    write_config(_tables(levels=SHIPPED_LEVELS, kinds=SHIPPED_KINDS))
    assert cli.main(["config", "rounds", "check"]) == 0


def test_the_hurry_words_ship_as_a_list_a_project_may_replace(write_config, capsys):
    write_config("""
        [defaults]
        hurry_words = []

        [projects.proj-b]
        hurry_words = ["pronto"]
        """)
    read = settings.load()
    assert settings.round_setting(read, "proj-a", "hurry_words") == []
    assert settings.round_setting(read, "proj-b", "hurry_words") == ["pronto"]
    write_config("[defaults]\nhurry_words = \"asap\"\n")
    assert cli.main(["config", "rounds", "check"]) != 0
    assert "hurry_words" in capsys.readouterr().err


def test_the_widening_words_ship_as_a_list_a_project_may_replace(write_config):
    write_config("""
        [defaults]
        widening_words = []

        [projects.proj-b]
        widening_words = ["for ever"]
        """)
    read = settings.load()
    assert settings.round_setting(read, "proj-a", "widening_words") == []
    assert settings.round_setting(read, "proj-b", "widening_words") == ["for ever"]
