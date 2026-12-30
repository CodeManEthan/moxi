"""The doctor rows: each row in each state, called through `rows()` and its row functions,
and no row's text holding an entry of the private names list."""

from __future__ import annotations

import importlib
import json
import os
import shutil
import sys

import pytest
from moxi.doctor import Row
from moxi.terminal import pasted_line

from moxi_secrets import doctor, engine, fallback

scan_module = importlib.import_module("moxi_secrets.scan")

NAMES = ("rules", "engine", "private-names", "private-names-location", "personal-data")

#: Made-up entries, each one a string no row would write by chance.
WORDS = ["Zorblax Quindle", "vexmoor-qat"]
ANYWHERE = ["plimtrox"]
EMAILS = ["yarrowfen@example.org"]
ALLOWED = ["zorblax-quindle-public"]
EVERY_ENTRY = WORDS + ANYWHERE + EMAILS + ALLOWED


def text_of(row: Row) -> str:
    return "\n".join(part or "" for part in (row.problem, row.detail, row.fix,
                                             row.fix_words, row.fix_command)).casefold()


REINSTALL = "Reinstall the moxi-secrets package so its rule files are whole again"


def assert_reinstall(row: Row, problem: str) -> None:
    """A rules row that fails: its sentence, and the reinstall in words alone."""
    assert row.problem == problem
    assert (row.fix, row.fix_words, row.fix_command) == (REINSTALL, REINSTALL, None)


def assert_no_entry(row: Row, entries) -> None:
    text = text_of(row)
    for entry in entries:
        assert entry.casefold() not in text, (row.name, row.state)


def test_rows_gives_the_five_rows_in_order():
    found = doctor.rows()
    assert [r.name for r in found] == list(NAMES)
    assert all(isinstance(r, Row) and r.module == "secrets" for r in found)


def test_the_announcement_names_rows():
    from moxi import modules

    from moxi_secrets import module

    target, _, fn = module.DOCTOR.partition(":")
    assert getattr(importlib.import_module(target), fn) is doctor.rows
    assert module.SHORT_SUMMARY == "pattern sets that find credentials in text"
    found = modules.load("secrets")
    assert found.short_summary == module.SHORT_SUMMARY
    assert dict(found.shown_on) == {}


# -- rules ----------------------------------------------------------------------------------

def test_rules_ok_counts_the_pinned_sets():
    row = doctor.rules_row()
    assert row.state == "ok"
    assert row.detail == ("credentials 237 rules (221 from gitleaks v8.30.1, 16 local), "
                          "broad 4, 0 dropped")
    assert row.fix is None


@pytest.fixture
def rules_copy(tmp_path, monkeypatch):
    """A copy of rules/ that the scan reads instead of the package's own."""
    copy = tmp_path / "rules"
    shutil.copytree(scan_module._RULES_DIR, copy)
    monkeypatch.setattr(scan_module, "_RULES_DIR", str(copy))
    monkeypatch.setattr(scan_module, "_sets", None)
    yield copy
    scan_module._sets = None


@pytest.mark.parametrize("damage", ["missing", "not json", "wrong shape"])
def test_rules_fail_when_sets_json_will_not_load(rules_copy, damage):
    target = rules_copy / "sets.json"
    if damage == "missing":
        target.unlink()
    elif damage == "not json":
        target.write_bytes(b'{"format": 1, "upstream": ')
    else:
        target.write_text(json.dumps({"format": 1, "upstream": {}, "allowlists": []}))
    row = doctor.rules_row()
    assert row.state == "fail"
    assert row.detail.startswith("sets.json will not load (")
    assert_reinstall(row, "Secrets' rule sets will not load, so no text can be scanned with "
                          "them")


def test_rules_fail_when_the_pin_differs_from_the_upstream_bytes(rules_copy):
    upstream = rules_copy / "upstream" / "gitleaks.toml"
    upstream.write_bytes(upstream.read_bytes() + b"\n# changed\n")
    row = doctor.rules_row()
    assert row.state == "fail"
    assert "does not match" in row.detail and "v8.30.1" in row.detail
    assert_reinstall(row, "The rule sets do not match the gitleaks rules they were built from")


def test_rules_fail_when_the_upstream_file_is_missing(rules_copy):
    (rules_copy / "upstream" / "gitleaks.toml").unlink()
    row = doctor.rules_row()
    assert row.state == "fail"
    assert "cannot be read" in row.detail
    assert_reinstall(row, "The pinned copy of the gitleaks rules cannot be read, so the rule "
                          "sets cannot be checked against it")


def drop_broad(rules_copy, count):
    """Drop `count` rules of the broad set from the copy's sets.json; their ids."""
    target = rules_copy / "sets.json"
    data = json.loads(target.read_bytes())
    gone = [data["sets"]["broad"]["rules"].pop() for _ in range(count)]
    data["sets"]["broad"]["dropped"] += [
        {"id": rule["id"], "source": rule["source"], "reason": "made up for the test"}
        for rule in gone]
    target.write_text(json.dumps(data))
    return [rule["id"] for rule in gone]


def test_rules_warn_when_a_rule_is_dropped(rules_copy):
    [gone] = drop_broad(rules_copy, 1)
    row = doctor.rules_row()
    assert row.state == "warn"
    assert row.detail.startswith("credentials 237 rules (221 from gitleaks v8.30.1, 16 "
                                 "local), broad 3, 1 dropped: ")
    assert f"broad/{gone}" in row.detail
    assert row.problem == "A rule is left out of this release's sets, so no scan runs it"
    assert (row.fix, row.fix_words, row.fix_command) == (None, None, None)


def test_rules_warn_names_several_dropped_rules_in_the_plural(rules_copy):
    drop_broad(rules_copy, 2)
    row = doctor.rules_row()
    assert row.state == "warn" and ", 2 dropped: " in row.detail
    assert row.problem == ("Some rules are left out of this release's sets, so no scan runs "
                           "them")
    assert (row.fix, row.fix_words, row.fix_command) == (None, None, None)


# -- engine ---------------------------------------------------------------------------------

def test_engine_ok_on_re2_names_the_binding_version():
    pytest.importorskip("re2")
    engine.reset()
    row = doctor.engine_row()
    assert row.state == "ok"
    assert row.detail.startswith("RE2 (google-re2 ") and row.detail.endswith(")")
    assert row.detail != "RE2 (google-re2 unknown)"


@pytest.fixture
def no_worker():
    fallback.shutdown()
    yield
    fallback.shutdown()


def test_engine_ok_on_the_fallback_where_no_wheel_fits(fallback_engine, no_worker,
                                                       monkeypatch):
    monkeypatch.setattr(engine, "re2_wheel_fits", lambda facts=None: False)
    row = doctor.engine_row()
    assert row == Row("secrets", "engine", "ok", "fallback: Python re with a deadline "
                      "(no google-re2 wheel for this platform)")
    assert fallback._worker is not None and fallback._worker.alive()   # it scanned


FALLBACK = ("Secrets scans with the slower fallback engine, so large or unusual texts may "
            "go unscanned")


def test_engine_warn_on_the_fallback_where_a_wheel_fits(fallback_engine, no_worker,
                                                        monkeypatch):
    monkeypatch.setattr(engine, "re2_wheel_fits", lambda facts=None: True)
    monkeypatch.setattr(doctor, "_re2_installed", lambda: False)
    row = doctor.engine_row()
    assert row == Row("secrets", "engine", "warn",
                      "fallback: large or unusual texts may come back unscanned",
                      problem=FALLBACK,
                      fix_words="Install the RE2 engine so every text is scanned",
                      fix_command=["moxi", "install", "secrets", "--with", "re2"])
    assert row.fix_command == "moxi install secrets --with re2"


def test_engine_warn_when_re2_is_installed_but_will_not_import(no_worker, monkeypatch,
                                                               tmp_path):
    # A re2 whose import raises stands for a broken install.
    (tmp_path / "re2.py").write_text("raise RuntimeError('a broken binding')\n")
    monkeypatch.syspath_prepend(str(tmp_path))
    monkeypatch.delitem(sys.modules, "re2", raising=False)
    engine.reset()
    monkeypatch.setattr(engine, "re2_wheel_fits", lambda facts=None: True)
    monkeypatch.setattr(doctor, "_re2_installed", lambda: True)
    try:
        row = doctor.engine_row()
    finally:
        engine.reset()
    assert row.state == "warn" and row.problem == FALLBACK
    # Installing the extra again skips a google-re2 that is installed: no command.
    words = ("Reinstall google-re2, which is installed but will not import, so every text "
             "is scanned")
    assert (row.fix, row.fix_words, row.fix_command) == (words, words, None)


def test_re2_installed_reads_the_distribution(monkeypatch):
    from importlib import metadata

    def version(name):
        assert name == "google-re2"
        raise metadata.PackageNotFoundError(name)

    monkeypatch.setattr(metadata, "version", version)
    assert doctor._re2_installed() is False
    monkeypatch.setattr(metadata, "version", lambda name: "1.1")
    assert doctor._re2_installed() is True


WORKER_FAILURES = {
    "will not start": (lambda tmp: [str(tmp / "no-such-python"), "-c", "pass"],
                       "the worker will not start"),
    "exits": (lambda tmp: [sys.executable, "-c", "import sys; sys.stdin.readline()"],
              "the worker exited"),
    "garbage": (lambda tmp: [sys.executable, "-c", "import sys; sys.stdin.readline(); "
                             "print('not json', flush=True)"],
                "the worker sent a reply that does not parse"),
}


WORKER = "The fallback engine's worker failed a test scan, so texts come back unscanned"
#: The engine row's fix when the worker fails: by whether a google-re2 wheel fits here,
#: and whether google-re2 is installed. (words, command)
WORKER_FIXES = {
    (True, False): ("Install the RE2 engine so secrets scans without the worker",
                    "moxi install secrets --with re2"),
    (True, True): ("Reinstall google-re2, which is installed but will not import, so "
                   "secrets scans without the worker", None),
    (False, False): ("Mend what stops the worker, as the detail says, then run the doctor "
                     "again", None),
}


@pytest.mark.parametrize("fits, installed", sorted(WORKER_FIXES))
@pytest.mark.parametrize("how", sorted(WORKER_FAILURES))
def test_engine_fail_names_how_the_worker_failed(fallback_engine, no_worker, monkeypatch,
                                                 tmp_path, how, fits, installed):
    argv, said = WORKER_FAILURES[how]
    monkeypatch.setattr(fallback, "command", lambda: argv(tmp_path))
    monkeypatch.setattr(engine, "re2_wheel_fits", lambda facts=None: fits)
    monkeypatch.setattr(doctor, "_re2_installed", lambda: installed)
    row = doctor.engine_row()
    assert row.state == "fail"
    assert row.detail.startswith("fallback: its worker failed a short scan: " + said)
    assert row.problem == WORKER
    words, command = WORKER_FIXES[fits, installed]
    assert (row.fix_words, row.fix_command) == (words, command)
    assert row.fix == (f"{words}. Run: {command}" if command else words)


def test_engine_fail_when_the_worker_misses_its_deadline(fallback_engine, no_worker,
                                                         monkeypatch):
    monkeypatch.setattr(fallback, "command", lambda: [
        sys.executable, "-c", "import sys, time; sys.stdin.readline(); time.sleep(30)"])
    monkeypatch.setattr(fallback, "BASE_DEADLINE", 0.3)
    row = doctor.engine_row()
    assert row.state == "fail"
    assert row.detail.endswith("the scan reached its deadline")
    assert row.problem == WORKER


# -- private names --------------------------------------------------------------------------

def test_private_names_off_without_a_config_file():
    row = doctor.private_names_row()
    assert row == Row("secrets", "private-names", "off",
                      "the list is empty, so the private-names set finds nothing",
                      "moxi config set secrets private_names.words --add NAME")


def test_private_names_off_with_only_allowed_entries(names_config):
    names_config(allowed=ALLOWED, author_name="Zorblax Q", author_email=EMAILS[0])
    row = doctor.private_names_row()
    assert row.state == "off"
    assert_no_entry(row, EVERY_ENTRY + ["Zorblax Q"])


def test_private_names_ok_gives_the_counts(names_config):
    names_config(words=WORDS, anywhere=ANYWHERE, emails=EMAILS, allowed=ALLOWED,
                 author_name="Zorblax Q", author_email=EMAILS[0])
    row = doctor.private_names_row()
    assert row == Row("secrets", "private-names", "ok",
                      "words 2, anywhere 1, emails 1, allowed 1")


def test_private_names_warn_by_key_and_position(names_config):
    names_config(words=WORDS + ["qx", " - _ "], anywhere=["  zq  "], emails=EMAILS,
                 allowed=ALLOWED + ["_"])
    row = doctor.private_names_row()
    assert row.state == "warn"
    assert row.detail == (
        "words 4, anywhere 1, emails 1, allowed 2; "
        "private_names.words entry 3 is shorter than 3 characters; "
        "private_names.words entry 4 is empty once separators are trimmed, so it is left "
        "out; "
        "private_names.anywhere entry 1 is shorter than 3 characters; "
        "private_names.allowed entry 2 is empty once separators are trimmed, so it is left "
        "out")
    assert row.problem == ("Private names entries under three characters may match more "
                           "than meant, and empty ones find nothing")
    assert_entries_fix(row)
    assert_no_entry(row, EVERY_ENTRY + ["qx", "zq"])


def test_private_names_warn_not_off_when_every_entry_trims_to_nothing(names_config):
    # The list finds nothing, as an empty one does, but the user wrote entries: the row
    # warns about them by position rather than calling the list empty.
    names_config(words=[" - _ "], emails=["_"])
    row = doctor.private_names_row()
    assert row.state == "warn"
    assert row.detail == (
        "words 1, anywhere 0, emails 1, allowed 0; "
        "private_names.words entry 1 is empty once separators are trimmed, so it is left "
        "out; "
        "private_names.emails entry 1 is empty once separators are trimmed, so it is left "
        "out")
    assert row.problem == ("Some private names entries are empty once trimmed, so they find "
                           "nothing")
    assert_entries_fix(row)


ENTRIES_WORDS = ("See the secrets settings, then lengthen or remove each entry the detail "
                 "names by its key and position")


def assert_entries_fix(row: Row) -> None:
    assert (row.fix_words, row.fix_command) == (ENTRIES_WORDS, "moxi config secrets")
    assert row.fix == f"{ENTRIES_WORDS}. Run: moxi config secrets"


@pytest.mark.parametrize("words, problem", [
    (WORDS + ["qx"], "A private names entry is under three characters, so it may match "
                     "more than meant"),
    (WORDS + ["qx", "zq"], "Some private names entries are under three characters, so "
                           "they may match more than meant"),
    (WORDS + [" - "], "A private names entry is empty once trimmed, so it finds nothing"),
])
def test_private_names_warn_says_which_kind_of_entry_and_how_many(names_config, words,
                                                                 problem):
    names_config(words=words, emails=EMAILS)
    row = doctor.private_names_row()
    assert row.state == "warn" and row.problem == problem
    assert_entries_fix(row)
    assert_no_entry(row, EVERY_ENTRY + ["qx", "zq"])


def test_a_three_character_entry_gets_no_warning(names_config):
    names_config(words=["-qxz-"])
    assert doctor.private_names_row().state == "ok"


def test_private_names_fail_on_an_item_that_is_not_a_string(names_config):
    names_config(raw=f'[private_names]\nwords = ["{WORDS[0]}", 7, "{WORDS[1]}"]\n'
                     f'emails = ["{EMAILS[0]}"]\n')
    row = doctor.private_names_row()
    assert row.state == "fail"
    assert "private_names.words" in row.detail and "item 2" in row.detail
    assert_unreadable(row)
    assert_no_entry(row, EVERY_ENTRY)


def test_private_names_fail_when_the_config_will_not_load(names_config):
    names_config(raw=f'[private_names]\nwords = ["{WORDS[0]}", "{ANYWHERE[0]}"\n')
    row = doctor.private_names_row()
    assert row.state == "fail"
    assert row.detail.startswith("the private names list will not load")
    assert_unreadable(row)
    assert_no_entry(row, EVERY_ENTRY)


def test_private_names_fail_on_a_value_of_the_wrong_type(names_config):
    names_config(raw=f'[private_names]\nwords = "{WORDS[0]}"\n')
    row = doctor.private_names_row()
    assert row.state == "fail" and "private_names.words" in row.detail
    assert_unreadable(row)
    assert_no_entry(row, EVERY_ENTRY)


def assert_unreadable(row: Row) -> None:
    assert row.problem == ("The private names list cannot be read, so no scan can look for "
                           "private names")
    assert row.fix_words == "Check the secrets settings to see what is wrong, then correct it"
    assert row.fix_command == "moxi config secrets check"


# -- the config file's location -------------------------------------------------------------

@pytest.fixture
def config_home(monkeypatch):
    """Point secrets' config root at a directory: config_home(path)."""
    def use(path):
        monkeypatch.setenv("MOXI_SECRETS_CONFIG_HOME", str(path))
        return path
    return use


def test_location_ok_outside_any_work_tree(config_home, tmp_path):
    config_home(tmp_path / "plain" / "config")
    row = doctor.private_names_location_row()
    assert row.state == "ok"
    assert "private allowlist" in row.detail


@pytest.mark.parametrize("git", ["directory", "file"])
@pytest.mark.parametrize("depth", ["the config root", "a parent", "a grandparent"])
def test_location_warn_inside_a_work_tree(config_home, tmp_path, git, depth):
    repo = tmp_path / "dotfiles"
    root = {"the config root": repo, "a parent": repo / "conf",
            "a grandparent": repo / "a" / "b" / "conf"}[depth]
    root.mkdir(parents=True)
    if git == "directory":
        (repo / ".git").mkdir()
    else:   # a linked work tree or a submodule has a .git file
        (repo / ".git").write_text("gitdir: elsewhere\n")
    config_home(root)
    row = doctor.private_names_location_row()
    assert row.state == "warn"
    assert "private names list" in row.detail and "private allowlist" in row.detail
    assert row.problem == ("The secrets settings are inside a git work tree, where a repo "
                           "could publish your private names")
    words = ("Run this command first to see where the settings file is now, then set "
             "MOXI_SECRETS_CONFIG_HOME or MOXI_HOME to a folder outside every git work tree. "
             "Run it again and move the file to the new path it shows")
    command = pasted_line(["moxi", "config", "secrets", "path"])
    assert (row.fix, row.fix_words, row.fix_command) == (f"{words}. Run: {command}", words,
                                                         command)


@pytest.mark.usefixtures("needs_symlinks")
def test_location_warn_when_the_config_dir_links_into_a_work_tree(config_home,
                                                                         tmp_path):
    repo = tmp_path / "repo"
    (repo / ".git").mkdir(parents=True)
    (repo / "kept").mkdir()
    root = tmp_path / "plain"
    root.mkdir()
    os.symlink(repo / "kept", root / "secrets", target_is_directory=True)
    config_home(root)
    assert doctor.private_names_location_row().state == "warn"


def test_location_ok_inside_a_git_dir(config_home, tmp_path):
    repo = tmp_path / "repo"
    (repo / ".git" / "moxi").mkdir(parents=True)
    config_home(repo / ".git" / "moxi")
    assert doctor.private_names_location_row().state == "ok"


def test_no_row_prints_the_config_path(config_home, tmp_path):
    """A config path can hold a login that is on the list."""
    from moxi.paths import Layout

    login = "plimtrox"
    repo = tmp_path / login / "home"
    (repo / ".git").mkdir(parents=True)
    config_home(repo / "config")
    path = Layout("secrets").config_file()
    assert login in str(path)
    path.parent.mkdir(parents=True)
    path.write_text(f'[private_names]\nwords = ["{login}", "qq"]\n'
                    f'emails = ["{EMAILS[0]}"]\n', encoding="utf-8")
    found = doctor.rows()
    assert {r.name: r.state for r in found}["private-names-location"] == "warn"
    assert {r.name: r.state for r in found}["private-names"] == "warn"
    for row in found:
        assert_no_entry(row, [login, "qq"] + EMAILS)
        assert str(tmp_path) not in row.detail + (row.fix or "")


# -- personal data --------------------------------------------------------------------------

def test_personal_data_ok_when_stdnum_imports():
    row = doctor.personal_data_row()
    assert row.state == "ok" and row.needs is None
    assert row.detail.startswith("python-stdnum ") and row.detail.endswith(" imports")


def test_personal_data_off_without_the_extra(monkeypatch):
    monkeypatch.setitem(sys.modules, "stdnum", None)
    monkeypatch.setattr(doctor, "_stdnum_version", lambda: None)
    row = doctor.personal_data_row()
    assert row == Row("secrets", "personal-data", "off",
                      "python-stdnum is not installed, so the personal-data set is off",
                      "moxi install secrets --with personal-data",
                      needs="secrets[personal-data]")


def test_personal_data_fail_when_installed_but_broken(monkeypatch):
    monkeypatch.setitem(sys.modules, "stdnum", None)
    monkeypatch.setattr(doctor, "_stdnum_version", lambda: "2.2")
    row = doctor.personal_data_row()
    assert row.state == "fail"
    # Hidden from import, the name raises ModuleNotFoundError, a kind of ImportError.
    assert row.detail.startswith("python-stdnum 2.2 is installed but will not import (")
    assert row.problem == ("The python-stdnum library is installed but will not load, so the "
                           "personal-data set cannot run")
    # Installing the extra again skips a library that is installed: no command.
    words = ("Reinstall python-stdnum by hand, since installing the personal-data extra "
             "again skips a library already installed")
    assert (row.fix, row.fix_words, row.fix_command) == (words, words, None)


# -- no entry in any row, in any state ------------------------------------------------------

@pytest.mark.parametrize("state", ["ok", "warn", "fail"])
def test_no_row_holds_an_entry_of_the_list(names_config, state):
    if state == "ok":
        names_config(words=WORDS, anywhere=ANYWHERE, emails=EMAILS, allowed=ALLOWED,
                     author_name="Zorblax Q", author_email=EMAILS[0])
    elif state == "warn":
        names_config(words=WORDS + ["zq"], anywhere=ANYWHERE + ["--"], emails=EMAILS,
                     allowed=ALLOWED)
    else:
        names_config(raw=f'[private_names]\nwords = ["{WORDS[0]}", ["{WORDS[1]}"]]\n'
                         f'anywhere = ["{ANYWHERE[0]}"]\nemails = ["{EMAILS[0]}"]\n')
    found = doctor.rows()
    assert {r.name: r.state for r in found}["private-names"] == state
    for row in found:
        assert_no_entry(row, EVERY_ENTRY + ["Zorblax Q", "zq"])
