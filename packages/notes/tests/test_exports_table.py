"""The exports table: a row set and removed through `moxi config`, and its checks."""

from __future__ import annotations

import json

import pytest
from moxi.config import ConfigError

from moxi_notes import exports, settings

from notes_kit import add_project, configure, git_env, home, moxi_cmd, no_projects, repo


@pytest.fixture(autouse=True)
def _git(tmp_path, monkeypatch):
    git_env(tmp_path, monkeypatch)


@pytest.fixture
def clone(tmp_path):
    return repo(tmp_path / "exports" / "api-notes")


def q(path) -> str:
    """`path` as a TOML basic string, its backslashes escaped."""
    return json.dumps(str(path))


def set_row(name: str, value: str):
    return moxi_cmd("config", "set", "notes", f"exports.{name}", value)


def test_a_row_is_set_listed_and_removed(clone):
    code, out, err = set_row("api", f'{{ folder = "work/api", clone = {q(clone)} }}')
    assert code == 0, out + err
    row = exports.find("api")
    assert (row.folder, row.clone, row.problem) == ("work/api", str(clone), None)
    assert row.include_binaries is None and row.listed is True
    code, out, _ = moxi_cmd("config", "notes", "show", "--json")
    item = {k["name"]: k for k in json.loads(out)}["exports.api"]
    assert item["value"] == {"folder": "work/api", "clone": str(clone)}
    assert item["refused"] is None
    code, out, err = moxi_cmd("config", "unset", "notes", "exports.api")
    assert code == 0, out + err
    assert exports.find("api") is None


def test_a_clone_spelled_with_a_tilde_is_expanded(tmp_path):
    clone = repo(home() / "exports" / "api")
    code, out, err = set_row("api", '{ folder = "work/api", clone = "~/exports/api" }')
    assert code == 0, out + err
    assert exports.find("api").clone == str(clone)


@pytest.mark.parametrize("name, why", [("API", "not a row name"), ("list", "a word of"),
                                       ("land", "a word of"), ("waiting", "a word of"),
                                       ("-x", "not a row name")])
def test_a_bad_name_is_refused(clone, name, why):
    code, _, err = set_row(name, f'{{ folder = "work/api", clone = {q(clone)} }}')
    assert code != 0 and why in err


@pytest.mark.parametrize("rel_dir, why", [
    ("", "holds the notes root"), (".", "holds the notes root"),
    ("work", "is the base"), ("work/topics", "is topics"), ("work/inbox", "is the inbox"),
    ("../elsewhere", "climbs out"), ("/abs/path", "absolute"),
])
def test_a_dir_that_breaks_the_rule_is_refused(clone, rel_dir, why, monkeypatch):
    configure(prefix="work")
    no_projects(monkeypatch)
    if rel_dir in ("", "."):
        # An empty folder means a projects key's folder; spell the root another way.
        rel_dir = "./"
        why = "no project names it"
    code, _, err = set_row("api", f'{{ folder = "{rel_dir}", clone = {q(clone)} }}')
    assert code != 0 and why in err, err


def test_a_dir_holding_the_base_is_refused(clone):
    configure(prefix="work/main")
    code, _, err = set_row("api", f'{{ folder = "work", clone = {q(clone)} }}')
    assert code != 0 and "holds the base" in err


def test_a_topic_dir_is_a_dir_a_row_may_take(clone):
    configure(prefix="work")
    code, out, err = set_row("t", f'{{ folder = "work/topics/t", clone = {q(clone)} }}')
    assert code == 0, out + err


def test_a_clone_that_breaks_a_rule_is_refused(tmp_path, clone):
    inside = repo(home() / "notes" / "x")
    plain = tmp_path / "plain"
    plain.mkdir()
    for where, why in ((inside, "inside the notes root"), (plain, "not the top of a git"),
                       (tmp_path / "missing", "not a folder"),
                       (clone / "sub", "not a folder")):
        code, _, err = set_row("api", f'{{ folder = "a", clone = {q(where)} }}')
        assert code != 0 and why in err, (where, err)
    sub = clone / "sub"
    sub.mkdir()
    code, _, err = set_row("api", f'{{ folder = "a", clone = {q(sub)} }}')
    assert code != 0 and "not the top of a git" in err


def test_two_rows_never_share_a_clone(clone):
    assert set_row("api", f'{{ folder = "a", clone = {q(clone)} }}')[0] == 0
    code, _, err = set_row("web", f'{{ folder = "b", clone = {q(clone)} }}')
    assert code != 0 and "already row api's clone" in err


@pytest.mark.parametrize("value, why", [
    ('{ folder = "a" }', "clone is required"),
    ('{ folder = "a", clone = "C", url = "http://x/y.git" }', "not an https:// URL"),
    ('{ folder = "a", clone = "C", include_binaries = "yes" }', "true or false"),
    ('{ folder = "a", clone = "C", max_file_mib = "1" }', "whole number of MiB"),
    ('{ folder = "a", clone = "C", max_file_mib = -1 }', "whole number of MiB"),
    ('{ folder = "a", clone = "C", max_file_mib = true }', "whole number of MiB"),
    ('{ folder = "a", clone = "C", max_file_mib = 1.5 }', "whole number of MiB"),
    ('{ folder = "a", clone = "C", exclude = "x/**" }', "list of globs"),
    ('{ folder = "a", clone = "C", colour = "red" }', "not a row key"),
    ('"just text"', "a row is a table"),
    ('{ folder = ', "not a TOML inline table"),
])
def test_a_row_of_the_wrong_shape_is_refused(clone, value, why):
    code, _, err = set_row("api", value.replace('"C"', q(clone)))
    assert code != 0 and why in err, err


def test_an_empty_dir_takes_the_projects_keys_notes_dir(tmp_path, clone):
    code_root = repo(home() / "code" / "api")
    add_project("api", code_root)
    code, out, err = set_row("api", f'{{ clone = {q(clone)} }}')
    assert code == 0, out + err
    row = exports.find("api")
    places = settings.read()
    row_dir, why = exports.notes_dir_of(row, places)
    assert why is None
    assert exports.relative(row_dir, places) == "code/api"


def test_an_empty_dir_with_no_such_project_is_refused(clone):
    code, _, err = set_row("web", f'{{ clone = {q(clone)} }}')
    assert code != 0 and "no projects key is 'web'" in err


def test_a_row_that_breaks_a_rule_later_is_read_with_its_problem(tmp_path, clone):
    assert set_row("api", f'{{ folder = "a", clone = {q(clone)} }}')[0] == 0
    (clone / ".git").rename(clone / "moved")
    row = exports.find("api")
    assert row.problem and "not the top of a git" in row.problem
    code, out, _ = moxi_cmd("config", "notes", "show", "--json")
    item = {k["name"]: k for k in json.loads(out)}["exports.api"]
    assert "not the top of a git" in item["refused"]


def test_the_binaries_default_is_the_module_key(clone):
    assert set_row("api", f'{{ folder = "a", clone = {q(clone)} }}')[0] == 0
    row = exports.find("api")
    assert exports.takes_binaries(row) is False
    configure(export__include_binaries=True)
    assert exports.takes_binaries(row) is True
    assert set_row("api", f'{{ folder = "a", clone = {q(clone)}, include_binaries = false }}'
                   )[0] == 0
    assert exports.takes_binaries(exports.find("api")) is False


def test_the_size_limit_default_is_the_module_key_and_zero_sets_none(clone):
    mib = 1024 * 1024
    assert set_row("api", f'{{ folder = "a", clone = {q(clone)} }}')[0] == 0
    row = exports.find("api")
    assert row.max_file_mib is None and exports.max_file_bytes(row) is None
    configure(export__max_file_mib=2)
    assert exports.max_file_bytes(row) == 2 * mib
    assert set_row("api", f'{{ folder = "a", clone = {q(clone)}, max_file_mib = 1 }}'
                   )[0] == 0
    assert exports.max_file_bytes(exports.find("api")) == mib
    assert set_row("api", f'{{ folder = "a", clone = {q(clone)}, max_file_mib = 0 }}'
                   )[0] == 0
    row = exports.find("api")
    assert row.max_file_mib == 0 and exports.max_file_bytes(row) is None


def test_a_size_limit_below_zero_is_refused_as_a_module_key():
    settings.check_text("[export]\nmax_file_mib = 3\n")
    with pytest.raises(ConfigError) as caught:
        settings.check_text("[export]\nmax_file_mib = -1\n")
    assert caught.value.key == "export.max_file_mib"


def test_the_module_keys_have_their_defaults():
    s = settings.read().settings
    assert (s["export.include_binaries"], s["export.after_snapshot"],
            s["export.inline_files"], s["export.max_file_mib"]) == (False, True, 500, 0)
