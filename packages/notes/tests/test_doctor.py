"""The doctor's rows: each one's states."""

from __future__ import annotations

import io
import shutil
import sys
from pathlib import Path

import pytest

import moxi.modules
import moxi.paths
from moxi.terminal import pasted_line
from moxi_notes import doctor, setup, spec

from gate_kit import allow_line, notes_repo, sh
from notes_kit import configure, git_env, home, moxi_cmd, no_projects, repo

posix = pytest.mark.skipif(sys.platform == "win32",
                           reason="git hooks through POSIX sh; the Windows run is owed")


@pytest.fixture(autouse=True)
def _git(tmp_path, monkeypatch):
    git_env(tmp_path, monkeypatch)
    monkeypatch.setattr(sys, "stdin", io.StringIO(""))


def rows() -> dict[str, object]:
    return {row.name: row for row in doctor.rows()}


def state(name: str) -> str:
    return rows()[name].state


#: The two commands most rows give, as the lines a row holds.
SETUP_LINE = pasted_line(["moxi", "notes", "setup"])
CONFIG_LINE = pasted_line(["moxi", "config", "notes"])


def said(row) -> tuple:
    """A row's sentence, its fix's words and its command's line."""
    return row.problem, row.fix_words, row.fix_command


def set_up(**values) -> Path:
    root = notes_repo("notes/secret-gate")
    if values:
        configure(**values)
    assert setup.setup(out=io.StringIO()) == 0
    return root


# -- root ---------------------------------------------------------------------------------

def _setup_ran(monkeypatch, *, ran: bool) -> list[str]:
    asked = []
    monkeypatch.setattr(moxi.modules, "setup_ran", lambda m: asked.append(m) or ran)
    return asked


def test_root_fails_when_the_dir_is_missing_after_setup_ran(monkeypatch):
    asked = _setup_ran(monkeypatch, ran=True)
    row = rows()["root"]
    assert row.state == "fail" and "missing" in row.detail
    assert said(row) == (
        "The notes folder is missing",
        "Make the folder again, or set another with moxi config set notes root PATH, "
        "then run moxi notes setup", None)
    assert row.fix == row.fix_words
    assert asked == ["notes"]


def test_a_missing_root_before_setup_ran_warns_and_names_the_install():
    # The fence's home is fresh: the core's own record says notes' setup never ran here.
    assert moxi.modules.setup_ran("notes") is False
    found = rows()
    row = found["root"]
    assert row.state == "warn"
    assert row.detail.startswith("notes' setup has not run here")
    assert str(home() / "notes") in row.detail
    assert said(row) == (
        "Notes' setup has not run here, so the notes folder is not made yet",
        "Install notes, which runs its setup and makes the folder",
        pasted_line(["moxi", "install", "notes"]))
    assert row.fix == f"{row.fix_words}. Run: {row.fix_command}"
    assert not [r.name for r in found.values() if r.state == "fail"]


def test_the_setup_record_is_read_only_for_a_missing_root(monkeypatch):
    asked = _setup_ran(monkeypatch, ran=False)
    (home() / "notes").mkdir()
    assert rows()["root"].state == "off"
    assert asked == []


@posix
def test_setup_repairs_a_recreated_root(monkeypatch):
    _setup_ran(monkeypatch, ran=True)
    found = rows()
    assert list(found) == ["root", "snapshot", "gates", "filter", "allowlist", "topics",
                           "exports"]
    assert found["root"].state == "fail"
    assert found["root"].detail == f"the notes root {home() / 'notes'} is missing"
    assert found["root"].fix.endswith("then run moxi notes setup")
    for name in ("snapshot", "gates", "filter", "allowlist"):
        assert found[name].state == "off"

    (home() / "notes").mkdir()
    code, out, err = moxi_cmd("notes", "setup")
    assert code == 0, out + err
    assert state("root") == "ok"


@pytest.mark.parametrize("kind", ["plain", "git", "nested"])
def test_an_unagreed_root_has_only_one_off_row(kind):
    root = home() / "notes"
    if kind == "plain":
        root.mkdir()
    elif kind == "git":
        repo(root)
    elif kind == "nested":
        repo(home())
        root.mkdir()
    [row] = rows().values()
    assert (row.name, row.state) == ("root", "off")
    assert row.detail == f"notes leaves {root} alone"
    assert row.fix == "moxi notes setup"


def test_unreadable_git_registrations_fail_closed(monkeypatch):
    monkeypatch.setenv("LC_ALL", "C")
    root = repo(home() / "notes")
    git_config = root / ".git" / "config"
    contents = git_config.read_bytes() + b"[broken\n"
    git_config.write_bytes(contents)
    [row] = rows().values()
    assert (row.name, row.state) == ("root", "fail")
    assert "can't be read" in row.detail and "bad config line" in row.detail
    assert said(row) == (
        "Git could not say whether notes looks after the notes folder, so it does "
        "nothing there",
        "Check that Git runs here, then fix any problem the error names in the "
        "folder's .git", None)
    out = io.StringIO()
    assert setup.setup(out=out) == 1
    assert "can't read the Git registrations" in out.getvalue()
    assert git_config.read_bytes() == contents


@pytest.mark.parametrize("result, detail", [("not-run", "no git is on PATH"),
                                            ("timed-out", "git gave no answer in 2 seconds")])
def test_git_that_cannot_answer_gives_the_root_remedy(monkeypatch, result, detail):
    from moxi import git

    repo(home() / "notes")
    monkeypatch.setattr(git, "run", lambda root, *args, timeout_s, keep_config: (
        git.Answer(("git", *args), result, None, b"", b"", timeout_s)))
    [row] = rows().values()
    assert (row.name, row.state) == ("root", "fail")
    assert row.detail.endswith(detail)
    assert said(row) == (
        "Git could not say whether notes looks after the notes folder, so it does "
        "nothing there",
        "Check that Git runs here, then fix any problem the error names in the "
        "folder's .git", None)


def test_a_config_that_cannot_be_read_fails_the_root_row():
    path = Path(moxi.paths.Layout("notes").config_file())
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("max_mib = 'many'\n", encoding="utf-8")
    found = list(doctor.rows())
    assert [(r.name, r.state) for r in found] == [("root", "fail")]
    assert found[0].detail.startswith("notes' config can't be read: ")
    assert said(found[0]) == (
        "Notes' settings cannot be read",
        "Show notes' settings to find what is wrong, then correct it", CONFIG_LINE)


def test_a_root_that_is_no_repo_or_lies_inside_one_warns():
    root = home() / "notes"
    root.mkdir()
    row = doctor._root(setup.where(root))  # noqa: SLF001 -- the row of a folder notes looks after
    assert row.state == "warn" and row.detail.endswith("is no git repo, so snapshots "
                                                       "and the gates are off")
    assert said(row) == (
        "The notes folder is not a git repo, so nothing snapshots it and no secret "
        "check guards it",
        "Run notes' setup, which makes the folder a git repo and sets up both",
        SETUP_LINE)
    repo(home())
    row = doctor._root(setup.where(root))  # noqa: SLF001 -- the row of a folder notes looks after
    assert row.state == "warn" and "not its top" in row.detail
    assert said(row) == (
        "The notes folder is inside another git repo, so nothing snapshots it and no "
        "secret check guards it",
        "Set root to that repo's top with moxi config set notes root PATH, or make the "
        "notes folder a repo of its own, then run moxi notes setup", None)


@posix
def test_after_setup_every_row_is_ok():
    set_up()
    found = rows()
    assert {name: row.state for name, row in found.items()} == {
        "root": "ok", "snapshot": "ok", "gates": "ok", "filter": "ok", "allowlist": "ok",
        "topics": "ok", "exports": "off"}


# -- snapshot -----------------------------------------------------------------------------

@posix
def test_snapshot_is_off_with_both_triggers_off_and_warns_on_a_spec_that_differs():
    set_up()
    configure(snapshot__interval_minutes=30)
    row = rows()["snapshot"]
    assert row.state == "warn" and "differs" in row.detail
    assert said(row) == (
        "The snapshot's settings saved in the notes repo differ from notes' settings",
        "Run notes' setup, which saves the current ones, or wait for the next snapshot "
        "notes starts, which does the same", SETUP_LINE)
    assert row.fix == f"{row.fix_words}. Run: {SETUP_LINE}"
    configure(snapshot__session_end=False)
    assert state("snapshot") == "off"
    configure(snapshot__timer=True)
    assert state("snapshot") == "warn"
    assert setup.setup(out=io.StringIO()) == 0
    assert state("snapshot") == "ok"


@posix
def test_snapshot_warns_when_no_spec_is_saved():
    notes_repo("notes/secret-gate")
    row = rows()["snapshot"]
    assert row.state == "warn" and "no spec" in row.detail
    assert said(row) == (
        "The snapshot's settings are not saved in the notes repo yet, so repo's commit "
        "command cannot run it",
        "Run notes' setup, which saves them from notes' settings", SETUP_LINE)


@posix
def test_snapshot_warns_when_the_saved_spec_cannot_be_read(monkeypatch):
    from moxi_repo import api

    set_up()

    def unreadable(root, name):
        raise api.SpecError("the section is cut short")

    monkeypatch.setattr(api, "saved_spec", unreadable)
    row = rows()["snapshot"]
    assert row.state == "warn"
    assert row.detail == "the saved spec can't be read: the section is cut short"
    assert said(row) == (
        "The snapshot's settings saved in the notes repo cannot be read",
        "Run notes' setup, which saves them again from notes' settings", SETUP_LINE)


# -- gates --------------------------------------------------------------------------------

@posix
def test_gates_fail_when_a_piece_is_missing_or_disabled():
    from moxi_repo import api

    root = notes_repo()
    spec.ensure_saved(spec.build())
    words = "Run notes' setup, which registers both secret checks and turns them on"
    row = rows()["gates"]
    assert row.state == "fail" and "notes/secret-gate is not registered" in row.detail
    assert said(row) == (
        "Both secret checks of the notes repo are missing or off, so a secret can reach "
        "a commit or a push", words, SETUP_LINE)
    assert setup.setup(out=io.StringIO()) == 0
    api.disable(root, "notes/secret-gate")
    row = rows()["gates"]
    assert row.state == "fail" and "notes/secret-gate is disabled" in row.detail
    assert said(row) == (
        "A secret check of the notes repo is missing or off, so a secret can reach a "
        "commit or a push", words, SETUP_LINE)
    assert row.fix == f"{words}. Run: {SETUP_LINE}"
    api.remove(root, "notes/push-gate")
    row = rows()["gates"]
    assert "notes/push-gate is not registered" in row.detail
    assert said(row) == (
        "Both secret checks of the notes repo are missing or off, so a secret can reach "
        "a commit or a push", words, SETUP_LINE)


@posix
def test_gates_fail_when_the_pieces_cannot_be_read(monkeypatch):
    from moxi_repo import api

    root = set_up()

    def refuse(found_root):
        raise api.Failure("the hooks folder can't be listed")

    monkeypatch.setattr(api, "status", refuse)
    row = doctor._gates(setup.where(root))  # noqa: SLF001 -- the one row, with repo's read refused
    assert row.state == "fail"
    assert row.detail == "the git hook pieces can't be read: the hooks folder can't be listed"
    assert said(row) == (
        "Notes could not read the notes repo's git hook pieces, so it cannot tell "
        "whether secret checks run",
        "Run notes' setup, which registers both secret checks again and says what "
        "stops it", SETUP_LINE)


# -- filter -------------------------------------------------------------------------------

@posix
def test_filter_fails_under_redact_without_the_driver_or_the_attribute():
    root = set_up(action="redact")
    assert state("filter") == "ok"
    attributes = root / ".git" / "info" / "attributes"
    attributes.write_text("", encoding="utf-8")
    row = rows()["filter"]
    assert row.state == "fail" and "attribute line" in row.detail
    missing = ("Notes is set to redact, but part of its git filter is "
               "missing, so files with a secret are left out",
               "Run notes' setup, which puts the filter in place", SETUP_LINE)
    assert said(row) == missing
    sh(root, "config", "--remove-section", "filter.moxi-notes")
    row = rows()["filter"]
    assert "the driver command" in row.detail and said(row) == missing
    configure(action="leave-out")
    assert state("filter") == "ok"


@posix
def test_filter_fails_when_its_interpreter_is_missing():
    root = set_up(action="redact")
    sh(root, "config", "filter.moxi-notes.process",
       f"'{home() / 'gone' / 'python'}' -I -m moxi_notes.filter")
    row = rows()["filter"]
    assert row.state == "fail" and "interpreter" in row.detail and "missing" in row.detail
    assert said(row) == (
        "The Python that notes' redacting filter runs with is gone, so nothing is "
        "redacted",
        "Run notes' setup, which writes the filter for the Python Moxi runs on now",
        SETUP_LINE)


@posix
def test_filter_warns_when_required_or_written_for_another_interpreter():
    root = set_up(action="redact")
    sh(root, "config", "filter.moxi-notes.required", "true")
    row = rows()["filter"]
    assert row.state == "warn" and "required" in row.detail
    assert said(row) == (
        "The notes repo's redacting filter is marked required, so one file it fails on "
        "stops every snapshot",
        "Run notes' setup, which takes the required mark off", SETUP_LINE)
    sh(root, "config", "filter.moxi-notes.required", "false")
    other = home() / "other-python"
    shutil.copyfile(sys.executable, other)
    sh(root, "config", "filter.moxi-notes.process", f"'{other}' -I -m moxi_notes.filter")
    row = rows()["filter"]
    assert row.state == "warn" and "another interpreter" in row.detail
    assert said(row) == (
        "The notes repo's redacting filter was set up for another Python than the one "
        "Moxi runs on now",
        "Run notes' setup, which writes it for this one", SETUP_LINE)


@posix
def test_filter_warns_on_leftovers_under_leave_out():
    from moxi_notes import filter as clean_filter

    root = set_up()
    clean_filter.install(root)
    row = rows()["filter"]
    assert row.state == "warn" and "left from redact" in row.detail
    assert said(row) == (
        "Parts of the redacting filter are left in the notes repo, though notes is set "
        "to leave files out",
        "Run notes' setup, which removes them", SETUP_LINE)
    assert row.fix == f"Run notes' setup, which removes them. Run: {SETUP_LINE}"
    assert setup.setup(out=io.StringIO()) == 0
    assert state("filter") == "ok"


# -- allowlist ----------------------------------------------------------------------------

@posix
def test_allowlist_reads_the_private_file_in_the_common_git_dir():
    root = set_up()
    private = root / ".git" / "secrets-allow-private"
    private.write_text(allow_line("*", "private-names/private-name", "text:quillon"),
                       encoding="utf-8")
    row = rows()["allowlist"]
    assert row.state == "ok" and "1 allowance lines" in row.detail
    assert str(private) in row.detail


@posix
def test_allowlist_fails_on_a_malformed_line_by_file_and_line():
    root = set_up()
    private = root / ".git" / "secrets-allow-private"
    private.write_text("# fine\nnot a line\n", encoding="utf-8")
    row = rows()["allowlist"]
    assert row.state == "fail"
    assert f"{private}: line 2" in row.detail and "no allowance applies" in row.detail
    unreadable = ("An allowlist of the notes repo cannot be read, so no "
                  "allowance applies until it is corrected",
                  "Correct or remove the line the error names in that file", None)
    assert said(row) == unreadable
    private.unlink()
    (root / ".secrets-allow").write_text(
        allow_line("*", "private-names/private-name", "text:quillon"), encoding="utf-8")
    row = rows()["allowlist"]
    assert row.state == "fail" and ".secrets-allow: line 1" in row.detail
    assert said(row) == unreadable


@posix
def test_allowlist_warns_on_a_private_file_at_the_root():
    root = set_up()
    (root / ".secrets-allow-private").write_text("", encoding="utf-8")
    row = rows()["allowlist"]
    assert row.state == "warn" and "is never read" in row.detail
    assert said(row) == (
        "A private allowlist in the notes folder itself is never read, and a snapshot "
        "would commit it",
        f"Move its lines to {root / '.git' / 'secrets-allow-private'}, then remove it",
        None)
    assert row.fix == row.fix_words


@posix
def test_allowlist_fails_closed_for_a_separate_git_dir(tmp_path):
    root = home() / "notes"
    (tmp_path / "store").mkdir()
    sh(tmp_path, "init", "-q", f"--separate-git-dir={tmp_path / 'store' / 'notes.git'}",
       str(root))
    spec.ensure_saved(spec.build())
    assert setup.setup(out=io.StringIO()) == 0
    # With no private file there is nothing to refuse: secrets reads a missing file as
    # no lines wherever it would be, so only the public file's allowances apply.
    assert rows()["allowlist"].state == "ok"
    private = tmp_path / "store" / "notes.git" / "secrets-allow-private"
    private.write_text(allow_line("*", "private-names/private-name", "text:quillon"),
                       encoding="utf-8")
    row = rows()["allowlist"]
    assert row.state == "fail" and "is not a folder named .git" in row.detail
    assert str(private) in row.detail
    assert said(row) == (
        "The notes repo's private allowlist is where secrets will "
        "not read it, so no allowance applies",
        f"Move {private} away, so that the public allowlist applies again, or keep the "
        "notes in a repo whose git data is in its own .git folder, where a private one "
        "is read", None)
    # A line that can't be read is that fault, wherever the git dir is.
    private.unlink()
    (root / ".secrets-allow").write_text("not a line\n", encoding="utf-8")
    row = rows()["allowlist"]
    assert row.state == "fail" and "is not a folder named .git" in row.detail
    assert row.problem == ("An allowlist of the notes repo cannot be read, so no "
                           "allowance applies until it is corrected")
    assert row.fix_words == "Correct or remove the line the error names in that file"


# -- topics -------------------------------------------------------------------------------

def test_topics_is_off_without_projects(monkeypatch):
    no_projects(monkeypatch)
    notes_repo()
    spec.ensure_saved(spec.build())
    row = rows()["topics"]
    assert row.state == "off" and row.fix == "moxi install projects"
    assert row.needs == "projects"


def test_topics_warns_on_a_missing_dir_and_on_a_git_inside():
    notes_repo()
    spec.ensure_saved(spec.build())
    for key in ("gardening", "baking"):
        code, out, err = moxi_cmd("projects", "add", key, "--kind", "topic", "--create")
        assert code == 0, out + err
    row = rows()["topics"]
    assert row.state == "ok" and "2 topics" in row.detail and row.needs is None
    topics = home() / "notes" / "topics"
    (topics / "baking" / ".git").mkdir()
    row = rows()["topics"]
    assert row.state == "warn" and "baking" in row.detail and ".git" in row.detail
    assert said(row) == (
        "The folder of a topic holds a git repo of its own, so no snapshot takes its "
        "files",
        "Move the notes out of that repo, or remove its .git", None)
    (topics / "gardening" / ".git").mkdir()
    assert said(rows()["topics"]) == (
        "The folders of some topics hold git repos of their own, so no snapshot takes "
        "their files",
        "Move the notes out of that repo, or remove its .git", None)
    shutil.rmtree(topics / "gardening")
    row = rows()["topics"]
    assert row.state == "warn" and "missing: gardening" in row.detail
    again = ("Make each folder again, or take the topic off with moxi projects remove "
             "KEY and add it anew with moxi projects add KEY --kind topic --create")
    assert said(row) == ("The folder of a topic is missing", again, None)
    shutil.rmtree(topics / "baking")
    row = rows()["topics"]
    assert row.detail == "topic folders missing: baking, gardening" or (
        row.detail == "topic folders missing: gardening, baking")
    assert said(row) == ("The folders of some topics are missing", again, None)


def test_topics_warns_when_projects_cannot_be_used(monkeypatch):
    from types import SimpleNamespace

    notes_repo()
    spec.ensure_saved(spec.build())
    real = moxi.modules.load
    monkeypatch.setattr(moxi.modules, "load", lambda name, **kw: (
        SimpleNamespace(ok=False) if name == "projects" else real(name, **kw)))
    row = rows()["topics"]
    assert row.state == "warn"
    assert row.detail == "projects can't be loaded, so topics can't be checked"
    assert said(row) == (
        "The projects module is installed but notes cannot use it, so the topics' "
        "folders are not checked",
        "See why projects will not load", pasted_line(["moxi", "doctor", "projects"]))


def test_topics_warns_with_projects_own_fix_when_its_store_cannot_be_read(monkeypatch):
    api = moxi.modules.load("projects", interface=1).api
    notes_repo()
    spec.ensure_saved(spec.build())

    def unreadable(kind):
        raise api.Unreadable("the store is from a newer projects", "update projects")

    monkeypatch.setattr(api, "list_projects", unreadable)
    row = rows()["topics"]
    assert row.state == "warn" and row.detail.startswith("projects can't be read: ")
    assert said(row) == (
        "Notes could not read the list of projects, so the topics' folders are not "
        "checked", None, None)
    assert row.fix == "update projects"


# -- exports ------------------------------------------------------------------------------

def test_exports_is_off_with_no_rows(monkeypatch):
    no_projects(monkeypatch)
    notes_repo()
    spec.ensure_saved(spec.build())
    row = rows()["exports"]
    assert row.state == "off" and "no export rows" in row.detail


def test_exports_names_each_row_and_its_last_push(tmp_path, monkeypatch):
    from moxi_notes import export

    from export_kit import row as export_row
    from export_kit import world

    no_projects(monkeypatch)
    world(tmp_path)
    found = rows()["exports"]
    assert found.state == "ok" and "1 row: api to " in found.detail
    assert found.detail.endswith("last pushed never, never landed")
    configure(export__auto_land=False)
    export.run(export_row("api"))
    assert "last pushed never" not in rows()["exports"].detail


@pytest.mark.parametrize("clock, at", [("12-hour", "2026-11-09 12:42 AM"),
                                       ("24-hour", "2026-11-09 00:42")])
def test_exports_shows_the_last_push_in_the_setting(tmp_path, monkeypatch, clock, at):
    from moxi_dev.testing import assert_no_raw_times, time_settings
    from moxi_notes import export_state

    from export_kit import world

    no_projects(monkeypatch)
    time_settings("Asia/Kolkata", clock)
    _, _, clone = world(tmp_path)
    configure(export__auto_land=False)
    export_state.update("api", made="2026-11-08T19:12:30Z")
    found = rows()["exports"]
    assert found.state == "ok" and found.detail.endswith(f"last pushed {at}, never landed")
    assert_no_raw_times(found.detail.replace(str(clone), ""), clock)


def test_exports_fails_on_a_clone_off_its_default_branch(tmp_path, monkeypatch):
    from moxi_notes import export

    from export_kit import origin_and_clone, set_row, world
    from export_kit import row as export_row

    no_projects(monkeypatch)
    _, _, clone = world(tmp_path, {"work/api/plan.md": "the plan\n",
                                   "work/second/plan.md": "the other plan\n"})
    export.run(export_row("api"))
    sh(clone, "checkout", "-q", "-b", "side")
    found = rows()["exports"]
    assert found.state == "fail" and found.detail.startswith("api: origin's default ")
    assert said(found) == (
        "An export cannot run as it is set up",
        "List the exports with what is wrong with each",
        pasted_line(["moxi", "notes", "export", "list"]))
    assert found.fix == ("List the exports with what is wrong with each. Run: "
                         + pasted_line(["moxi", "notes", "export", "list"]))
    _, second = origin_and_clone(tmp_path, "second")
    set_row("second", folder="work/second", clone=str(second))
    export.run(export_row("second"))
    sh(second, "checkout", "-q", "-b", "side")
    assert said(rows()["exports"]) == (
        "Some exports cannot run as they are set up",
        "List the exports with what is wrong with each",
        pasted_line(["moxi", "notes", "export", "list"]))


def test_exports_fails_on_a_table_that_cannot_be_read(tmp_path, monkeypatch):
    from moxi.config import ConfigError
    from moxi_notes import exports

    from export_kit import world

    no_projects(monkeypatch)
    world(tmp_path)

    def unreadable(*, places):
        raise ConfigError("exports.toml", None, "a row is cut short", "write it again")

    monkeypatch.setattr(exports, "rows", unreadable)
    found = rows()["exports"]
    assert found.state == "fail"
    assert found.detail.startswith("the exports table can't be read: exports.toml: ")
    assert said(found) == (
        "Notes' table of exports cannot be read, so no notes folder is exported",
        "Show notes' settings to find what is wrong in the exports table, then correct "
        "it", CONFIG_LINE)


def test_exports_warns_on_history_until_the_remote_is_replaced(tmp_path, monkeypatch):
    from moxi_notes import export, export_state

    from export_kit import origin_and_clone, set_row, world
    from export_kit import row as export_row
    from gate_kit import private_names

    no_projects(monkeypatch)
    world(tmp_path, {"work/api/a.md": "a\n", "work/api/b.md": "met Quillon\n"})
    export.run(export_row("api"))
    private_names("quillon")
    export.run(export_row("api"))
    found = rows()["exports"]
    assert found.state == "warn"
    assert found.detail.startswith("api: 1 files taken out stay in ")
    history = ("Make a new empty private repo, clone it, point the row's clone at it, "
               "export, then delete the old repo")
    timer = pasted_line(["moxi", "config", "set", "notes", "snapshot.timer", "true"])
    assert said(found) == (
        "Files that an export took out still stay in the history of its remote. "
        "Notes from cloud sessions land only while a session runs here, because the "
        "snapshot timer is off",
        f"{history}; also run {timer} to turn the snapshot timer on", None)
    assert found.fix == found.fix_words
    export_state.update("api", land={"at": "2026-12-06T10:00:00Z", "ok": False,
                                     "line": "failed: origin can't be reached"})
    found = rows()["exports"]
    land = pasted_line(["moxi", "notes", "export", "land", "api"])
    assert said(found) == (
        "Files that an export took out still stay in the history of its remote. "
        "The last landing of notes from cloud sessions did not succeed. Notes from "
        "cloud sessions land only while a session runs here, because the snapshot "
        "timer is off",
        f"{history}; also run {land} to see what landing api would do, then run it "
        f"again with --apply to land; also run {timer} to turn the snapshot timer on",
        None)
    export_state.update("api", land=None)
    _, fresh = origin_and_clone(tmp_path, "fresh")
    set_row("api", folder="work/api", clone=str(fresh))
    configure(export__auto_land=False)
    assert rows()["exports"].state == "ok"


def test_exports_warns_on_waiting_items_failed_landing_and_timer(tmp_path, monkeypatch):
    from moxi_notes import export_state

    from export_kit import world

    no_projects(monkeypatch)
    world(tmp_path)
    export_state.update("api", made="2026-12-06T09:00:00Z",
                        waiting=[{"kind": "moved", "path": "work/api/plan.md"}],
                        land={"at": "2026-12-06T10:00:00Z", "ok": False,
                              "line": "failed: origin can't be reached"})
    found = rows()["exports"]
    assert found.state == "warn"
    assert "1 waiting from cloud sessions" in found.detail
    land = pasted_line(["moxi", "notes", "export", "land", "api"])
    timer = pasted_line(["moxi", "config", "set", "notes", "snapshot.timer", "true"])
    assert said(found) == (
        "Notes from cloud sessions wait for you to look at them. The last landing of "
        "notes from cloud sessions did not succeed. Notes from cloud sessions land "
        "only while a session runs here, because the snapshot timer is off",
        f"List what landing wrote or left for you to look at; also run {land} to see "
        f"what landing api would do, then run it again with --apply to land; also run "
        f"{timer} to turn the snapshot timer on",
        pasted_line(["moxi", "notes", "export", "waiting"]))


def test_the_announcement_gives_the_short_line_and_the_timers_words():
    from moxi import modules, units

    from moxi_notes import module as announcement

    assert announcement.SHORT_SUMMARY == "session notes and snapshots of the notes repo"
    assert announcement.SHOWN_ON == {"repo": "its snapshot shows"}
    assert announcement.ANNOUNCES == 6
    timer = announcement.TIMERS["snapshot"]
    assert timer["title"] == "Notes snapshot timer"
    assert timer["purpose"] == ("Commits a snapshot of your notes outside agent sessions, "
                                "and with exports set up also exports them and lands "
                                "cloud sessions' notes.")
    assert "needed_by" not in timer
    assert modules.words_schema_problem("TIMERS['snapshot']", "timer", timer, 6) is None
    # The words ride along: no unit file and no digest changes with them.
    bare = {k: v for k, v in timer.items() if k not in ("title", "purpose")}
    assert units.digest(timer) == units.digest(bare)


def test_moxi_doctor_notes_shows_the_rows():
    notes_repo()
    spec.ensure_saved(spec.build())
    code, out, err = moxi_cmd("doctor", "notes")
    for name in ("root", "topics"):
        assert name in out + err
