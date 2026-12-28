"""The doctor's rows: each one's states."""

from __future__ import annotations

import io
import shutil
import sys
from pathlib import Path

import pytest

import moxi.modules
import moxi.paths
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
    assert "moxi notes setup" in row.fix
    assert asked == ["notes"]


def test_a_missing_root_before_setup_ran_warns_and_names_the_install():
    # The fence's home is fresh: the core's own record says notes' setup never ran here.
    assert moxi.modules.setup_ran("notes") is False
    found = rows()
    row = found["root"]
    assert row.state == "warn"
    assert row.detail.startswith("notes' setup has not run here")
    assert str(home() / "notes") in row.detail
    assert row.fix == "moxi install notes"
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
    assert found["root"].fix.endswith("then moxi notes setup")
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
    out = io.StringIO()
    assert setup.setup(out=out) == 1
    assert "can't read the Git registrations" in out.getvalue()
    assert git_config.read_bytes() == contents


def test_a_config_that_cannot_be_read_fails_the_root_row():
    path = Path(moxi.paths.Layout("notes").config_file())
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("max_mib = 'many'\n", encoding="utf-8")
    found = list(doctor.rows())
    assert [(r.name, r.state) for r in found] == [("root", "fail")]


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
    assert row.fix == "moxi notes setup"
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


# -- gates --------------------------------------------------------------------------------

@posix
def test_gates_fail_when_a_piece_is_missing_or_disabled():
    from moxi_repo import api

    root = notes_repo()
    spec.ensure_saved(spec.build())
    row = rows()["gates"]
    assert row.state == "fail" and "notes/secret-gate is not registered" in row.detail
    assert setup.setup(out=io.StringIO()) == 0
    api.disable(root, "notes/secret-gate")
    row = rows()["gates"]
    assert row.state == "fail" and "notes/secret-gate is disabled" in row.detail
    assert row.fix == "moxi notes setup"
    api.remove(root, "notes/push-gate")
    assert "notes/push-gate is not registered" in rows()["gates"].detail


# -- filter -------------------------------------------------------------------------------

@posix
def test_filter_fails_under_redact_without_the_driver_or_the_attribute():
    root = set_up(action="redact")
    assert state("filter") == "ok"
    attributes = root / ".git" / "info" / "attributes"
    attributes.write_text("", encoding="utf-8")
    row = rows()["filter"]
    assert row.state == "fail" and "attribute line" in row.detail
    sh(root, "config", "--remove-section", "filter.moxi-notes")
    assert "the driver command" in rows()["filter"].detail
    configure(action="leave-out")
    assert state("filter") == "ok"


@posix
def test_filter_fails_when_its_interpreter_is_missing():
    root = set_up(action="redact")
    sh(root, "config", "filter.moxi-notes.process",
       f"'{home() / 'gone' / 'python'}' -I -m moxi_notes.filter")
    row = rows()["filter"]
    assert row.state == "fail" and "interpreter" in row.detail and "missing" in row.detail


@posix
def test_filter_warns_when_required_or_written_for_another_interpreter():
    root = set_up(action="redact")
    sh(root, "config", "filter.moxi-notes.required", "true")
    row = rows()["filter"]
    assert row.state == "warn" and "required" in row.detail
    sh(root, "config", "filter.moxi-notes.required", "false")
    other = home() / "other-python"
    shutil.copyfile(sys.executable, other)
    sh(root, "config", "filter.moxi-notes.process", f"'{other}' -I -m moxi_notes.filter")
    row = rows()["filter"]
    assert row.state == "warn" and "another interpreter" in row.detail


@posix
def test_filter_warns_on_leftovers_under_leave_out():
    from moxi_notes import filter as clean_filter

    root = set_up()
    clean_filter.install(root)
    row = rows()["filter"]
    assert row.state == "warn" and "left from redact" in row.detail
    assert row.fix == "moxi notes setup"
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
    private.unlink()
    (root / ".secrets-allow").write_text(
        allow_line("*", "private-names/private-name", "text:quillon"), encoding="utf-8")
    row = rows()["allowlist"]
    assert row.state == "fail" and ".secrets-allow: line 1" in row.detail


@posix
def test_allowlist_warns_on_a_private_file_at_the_root():
    root = set_up()
    (root / ".secrets-allow-private").write_text("", encoding="utf-8")
    row = rows()["allowlist"]
    assert row.state == "warn" and "is never read" in row.detail
    assert row.fix == f"move its lines to {root / '.git' / 'secrets-allow-private'}"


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
    (topics / "gardening").rmdir()
    row = rows()["topics"]
    assert row.state == "warn" and "missing: gardening" in row.detail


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

    from export_kit import row as export_row
    from export_kit import world

    no_projects(monkeypatch)
    _, _, clone = world(tmp_path)
    export.run(export_row("api"))
    sh(clone, "checkout", "-q", "-b", "side")
    found = rows()["exports"]
    assert found.state == "fail" and found.detail.startswith("api: origin's default ")
    assert found.fix == "moxi notes export list"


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
    assert found.fix == (f"{doctor.HISTORY_FIX}; "
                         "moxi config set notes snapshot.timer true")
    export_state.update("api", land={"at": "2026-12-06T10:00:00Z", "ok": False,
                                     "line": "failed: origin can't be reached"})
    found = rows()["exports"]
    assert found.fix == (f"{doctor.HISTORY_FIX}; moxi notes export land api; "
                         "moxi config set notes snapshot.timer true")
    export_state.update("api", land=None)
    _, fresh = origin_and_clone(tmp_path, "fresh")
    set_row("api", folder="work/api", clone=str(fresh))
    configure(export__auto_land=False)
    assert rows()["exports"].state == "ok"


def test_moxi_doctor_notes_shows_the_rows():
    notes_repo()
    spec.ensure_saved(spec.build())
    code, out, err = moxi_cmd("doctor", "notes")
    for name in ("root", "topics"):
        assert name in out + err
