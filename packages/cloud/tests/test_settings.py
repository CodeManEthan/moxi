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
