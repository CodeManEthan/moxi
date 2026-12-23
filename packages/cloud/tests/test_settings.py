"""cloud's module keys and the repos table: defaults, the checks, and one row per set."""

from __future__ import annotations

import pytest
from moxi import config
from moxi.config import ConfigError
from moxi.paths import Layout

from moxi_cloud import github, repos, settings


def write_config(text):
    path = Layout("cloud").config_file()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)
    return path


def test_the_defaults():
    found = settings.read()
    assert found.modules == ("loadout",)
    assert dict(found.extras) == {}
    assert found.install_from == found.environment == found.loadout_repo == ""
    assert dict(found.env) == {"CLAUDE_CODE_PROMPT_CACHE_TTL": "1h"}
    assert found.cli_wait_s == 120
    assert found.session_modules() == ("loadout",)


def test_loadout_is_always_first_and_modules_come_once():
    write_config('modules = ["memory", "loadout", "memory", "cloud"]\n')
    assert settings.read().session_modules() == ("loadout", "memory")


@pytest.mark.parametrize(("text", "key"), [
    ('modules = ["Memory"]\n', "modules"),
    ('extras = { memory = "x" }\n', "extras"),
    ('extras = { Memory = [] }\n', "extras"),
    ('install_from = "https://github.com/a/b"\n', "install_from"),
    ('install_from = "git+ftp://x/y"\n', "install_from"),
    ('loadout_repo = "just-a-name"\n', "loadout_repo"),
    ('env = { "1BAD" = "x" }\n', "env"),
    ('cli_wait_s = 0\n', "cli_wait_s"),
])
def test_the_check_refuses_with_the_key(text, key):
    with pytest.raises(ConfigError) as caught:
        settings.check(text)
    assert caught.value.key == key
    write_config(text)
    with pytest.raises(ConfigError):
        settings.read()


def test_the_check_takes_good_values():
    settings.check('modules = ["memory"]\nextras = { memory = ["comms"] }\n'
                   'install_from = "git+https://github.com/acme/moxi@main"\n'
                   'loadout_repo = "acme/loadout"\nenv = { A_1 = "x" }\ncli_wait_s = 5\n')


#: The fix line every refusal of a `tasks` row ends with.
TASK_FIX = ("copy the Fire URL of the task's API trigger on claude.ai/code/routines: "
            "https://.../fire")


@pytest.mark.parametrize(("url", "why"), [
    (31415926, "is no text"),
    ("https://example.invalid/v1/routines/r1 /fire", "holds a space"),
    ("http://example.invalid/v1/routines/r1/fire", "is no https:// URL"),
    ("https://[example.invalid/v1/routines/r1/fire", "is no https:// URL"),
    ("https:///v1/routines/r1/fire", "is no https:// URL"),
    ("https://example.invalid/v1/routines/r1/fire?run=1", "does not end in /fire"),
    ("https://example.invalid/v1/routines/r1", "does not end in /fire"),
])
def test_a_task_s_refusal_names_the_task_and_the_reason_and_not_the_url(url, why):
    parsed = config.check_text("cloud", settings.schema(), "")
    given = config.Settings(parsed.module, parsed.file, parsed.schema,
                            {**parsed.values, "tasks": {"nightly": url}}, parsed.sources)
    found = settings.problem(given)
    assert settings.fire_url_problem(url) == why
    assert str(found) == (f"config: key 'tasks': gives the task 'nightly' a Fire URL "
                          f"that {why}; fix: {TASK_FIX}")
    assert str(url) not in str(found) and "example.invalid" not in str(found)


@pytest.mark.parametrize(("url", "repo"), [
    ("https://github.com/acme/api.git", "acme/api"),
    ("https://user@github.com/acme/api", "acme/api"),
    ("git@github.com:acme/api.git", "acme/api"),
    ("ssh://git@github.com:22/acme/api", "acme/api"),
    ("http://local_proxy@127.0.0.1:41917/git/acme/api", "acme/api"),
    ("https://gitlab.com/acme/api", None),
    ("git@gitlab.com:acme/api", None),
    ("/srv/git/api", None),
    ("https://github.com/acme", None),
])
def test_a_remote_names_its_github_repo(url, repo):
    assert github.repo_of_remote(url) == repo


def test_a_row_is_set_whole_and_leaves_other_rows_alone():
    config.change_table("cloud", 'repos.acme/api', "set",
                        '{ memory_repo = "acme/api-memory" }', by="test")
    config.change_table("cloud", 'repos.acme/web', "set", '{ environment = "env_1" }',
                        by="test")
    assert repos.find("ACME/api").memory_repo == "acme/api-memory"
    assert repos.find("acme/web").environment == "env_1"
    config.change_table("cloud", 'repos.acme/web', "unset", by="test")
    assert [row.name for row in repos.rows()] == ["acme/api"]


@pytest.mark.parametrize(("row", "value"), [
    ("not-a-repo", '{ memory_repo = "a/b" }'),
    ("acme/api", '{ memory_repo = "nope" }'),
    ("acme/api", '{ notes_repo = "a/b" }'),
    ("acme/api", '{ environment = 3 }'),
])
def test_a_bad_row_is_refused(row, value):
    with pytest.raises(ConfigError):
        config.change_table("cloud", f"repos.{row}", "set", value, by="test")
    assert repos.rows() == []


# -- the switch that carries your guards into cloud sessions ------------------------------------

#: What the switch turns on, as the settings page asks it and the README holds it whole.
SESSION_GUARDS_TEXT = (
    "In cloud sessions your guards will decide, and what they don't refuse runs without "
    "asking you. That includes pushes to any branch of the attached repos, writes through "
    "your connectors (mail, calendar, chat), and everything in scheduled runs, where "
    "Claude's own safety check can be skipped. Two things differ from your computer. "
    "Writes to folders like .claude, .git and .vscode still ask, or are refused if you have "
    "a guard that refuses such questions. And a guard file of yours that needs a program "
    "the session doesn't have may let calls through, unless it is written to stop with an "
    "error. Change a guard later, and cloud sessions keep the old one until you print and "
    "paste the script again.")


def test_the_session_guards_switch_is_off_by_default_and_reads():
    assert settings.read().session_guards is False
    write_config("[session_guards]\nenabled = true\n")
    assert settings.read().session_guards is True
    settings.check("[session_guards]\nenabled = false\n")
    with pytest.raises(ConfigError):
        settings.check('[session_guards]\nenabled = "yes"\n')


def test_the_switch_says_what_it_turns_on():
    import pathlib

    key = settings.schema().keys[settings.SESSION_GUARDS_SWITCH]
    assert (key.type, key.default, key.read) == ("bool", False, "use")
    assert key.hurts == {"when": "on", "says": key.hurts["says"],
                         "confirm": SESSION_GUARDS_TEXT, "stays": True}
    for fact in ("pushes to any branch of the attached repos", "mail, calendar, chat",
                 "scheduled runs", "safety check can be skipped", ".claude, .git and .vscode",
                 "still ask", "refused by a guard of yours", "needs a program the session",
                 "stops with an error", "print and paste", "keep the old"):
        assert fact in key.doc, fact
    assert "print and paste" in key.line and "without asking" in key.line
    readme = pathlib.Path(__file__).parents[1] / "README.md"
    assert SESSION_GUARDS_TEXT in " ".join(readme.read_text(encoding="utf-8").split())
