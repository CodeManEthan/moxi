"""Archive folders on a directory kind: where new items go, what is held, and find.

An archive is read only after it answers. These tests stand in for that answer except the
one that keeps a real local folder's answer, which is the bounded child-process test.
"""

from __future__ import annotations

import json
import os
from contextlib import contextmanager
from types import SimpleNamespace

import pytest
from moxi.archives import ArchiveAnswer, archive_below, held_tests
from moxi.config import ConfigError

from moxi_directories import backup, doctor, guard, kinds, listener, lookup, settings, state
from moxi_directories.kinds import MEDIA_LINE
from moxi_directories.lookup import PROJECTS_UNREADABLE

from dirs_kit import (
    add_project, git_env, home, moxi_cmd, no_subprocess, repo, set_row, write_kinds,
)


@pytest.fixture(autouse=True)
def _git(tmp_path, monkeypatch):
    git_env(tmp_path, monkeypatch)


def listed(*paths: str) -> str:
    """A TOML list of strings, as `moxi config set` is given one."""
    return json.dumps(list(paths))


def answers(*, ok: bool, empty: bool = False, reason: str | None = None):
    """A stand-in answer for every archive a call asks about."""

    def stand_in(archive_dir, *, fresh=False):
        return ArchiveAnswer(archive_dir, ok=ok, empty=empty, reason=reason)

    return stand_in


def alpha():
    """A project folder under home, and the media folder a session there computes."""
    path = repo(home() / "code" / "alpha")
    return path, home() / "media" / "code" / "alpha"


def rows() -> dict:
    return {row.name: row for row in doctor.rows()}


def listener_event(path):
    return SimpleNamespace(event="start", cwd=str(path), env={})


@contextmanager
def no_archive_touch(*archive_dirs: str):
    """Raise if a path at or below an archive is stated, listed or opened."""
    import builtins

    targets = [os.path.normpath(os.fspath(archive)) for archive in archive_dirs]

    def hits(path) -> bool:
        if isinstance(path, int):
            return False
        try:
            text = os.fspath(path)
        except TypeError:
            return False
        return any(archive_below(text, archive) is not None for archive in targets)

    def guard_path(path):
        if hits(path):
            raise AssertionError(f"touched {os.fspath(path)} before the archive answered")

    saved = (os.stat, os.lstat, os.scandir, os.listdir, os.open, builtins.open)

    def stat(path, *args, **kwargs):
        guard_path(path)
        return saved[0](path, *args, **kwargs)

    def lstat(path, *args, **kwargs):
        guard_path(path)
        return saved[1](path, *args, **kwargs)

    def scandir(path, *args, **kwargs):
        guard_path(path)
        return saved[2](path, *args, **kwargs)

    def listdir(path, *args, **kwargs):
        guard_path(path)
        return saved[3](path, *args, **kwargs)

    def os_open(path, *args, **kwargs):
        guard_path(path)
        return saved[4](path, *args, **kwargs)

    def open_file(path, *args, **kwargs):
        guard_path(path)
        return saved[5](path, *args, **kwargs)

    os.stat, os.lstat, os.scandir, os.listdir, os.open = stat, lstat, scandir, listdir, os_open
    builtins.open = open_file
    try:
        yield
    finally:
        os.stat, os.lstat, os.scandir, os.listdir, os.open, builtins.open = saved


# --- the setting ----------------------------------------------------------------------

def test_media_ships_with_no_archives_and_the_waits_have_units():
    media = {kind.name: kind for kind in kinds.read()}["media"]
    assert media.archives == () and not media.is_held
    assert list(kinds.SETTINGS)[3] == "archives"
    read = settings.read()
    assert read["archives.answer_wait_s"] == 5.0
    assert read["archives.start_wait_ms"] == 500
    code, out, err = moxi_cmd("config", "set", "directories", "archives.start_wait_ms", "-1")
    assert code == 0, out + err
    assert guard.start_wait_s() == 0.0


def test_an_archive_below_home_is_kept_and_one_at_or_above_home_is_refused():
    assert set_row("media.archives", listed("~/OneDrive/media"))[0] is True
    media = {kind.name: kind for kind in kinds.read()}["media"]
    assert media.archives == (home() / "OneDrive" / "media",) and not media.is_held
    for path, why in (("~", "is the home folder or holds it"),
                      (str(home().parent), "is the home folder or holds it"),
                      ("~/media", "overlaps the root")):
        with pytest.raises(ConfigError) as exc:
            set_row("media.archives", listed(path))
        assert why in exc.value.problem


def test_an_archive_named_twice_or_nested_is_refused():
    with pytest.raises(ConfigError) as twice:
        set_row("media.archives", listed("~/vault", "~/vault/"))
    assert "twice" in twice.value.problem
    with pytest.raises(ConfigError) as nested:
        set_row("media.archives", listed("~/vault", "~/vault/deep"))
    assert "overlap" in nested.value.problem


def test_a_root_clash_with_no_archive_is_named_by_doctor_and_holds_nothing():
    write_kinds('[media]\nroot = "~/m"\n[photos]\nroot = "~/m/photos"\n')
    found = kinds.read()
    assert not any(kind.is_held for kind in found)
    assert any("nests with kind media's root" in line for line in kinds.clashes(found))


def test_a_hand_edited_archive_of_home_holds_the_kind(tmp_path):
    write_kinds('[media]\narchives = ["~"]\n')
    media = kinds.get("media")
    assert media is not None and media.is_held
    assert any("home folder" in line for line in media.hold)
    # Outside the archive the kind is held. Under it, every kind is blocked.
    code, out, err = moxi_cmd("directories", "list", "--path", str(tmp_path))
    assert code == 0, err
    assert "none (held)" in out and "home folder" in out
    code, out, err = moxi_cmd("directories", "show", "media", "--path", str(tmp_path))
    assert code == 3 and "home folder" in out
    code, out, err = moxi_cmd("directories", "find", "media", "a.png", "--path", str(tmp_path))
    assert code == 3 and "held" in out
    code, out, err = moxi_cmd("directories", "backup", "media")
    assert code == 3, out + err
    found = rows()
    assert found["media: held"].state == "fail"
    assert "media: root" not in found and "media: archives" not in found
    session = home() / "code" / "alpha"
    assert listener.start(listener_event(session)) is None
    assert lookup.kind_dirs(str(session))["media"].rule == "blocked"


# --- lookup ---------------------------------------------------------------------------

def test_a_session_under_its_archive_uses_the_root_for_new_items(tmp_path):
    vault = tmp_path / "vault"
    vault.mkdir()
    set_row("datasets.root", "~/datasets")
    set_row("media.archives", listed(str(vault)))
    session = vault / "proj" / "alpha"
    with held_tests(stand_in=answers(ok=True)):
        found = lookup.kind_dirs(str(session))
    media = found["media"]
    assert media.rule == "inside" and media.place == ("proj", "alpha")
    assert media.dir == home() / "media" / "proj" / "alpha"
    assert media.warning is None
    # The session is outside home, so the other kind has no folder. It is not blocked.
    assert found["datasets"].rule == "none" and found["datasets"].dir is None


def test_an_offline_archive_is_not_touched_and_blocks_every_other_kind(tmp_path, monkeypatch):
    vault = tmp_path / "vault"
    set_row("datasets.root", "~/datasets")
    set_row("media.archives", listed(str(vault)))
    write_kinds(
        "[media]\n"
        f"archives = [{json.dumps(str(vault))}]\n"
        "\n"
        "[datasets]\n"
        'root = "not/absolute"\n')
    asked = []
    monkeypatch.setattr(lookup, "project_for",
                        lambda path: asked.append(path) or (None, None))
    offline = answers(ok=False, reason="does not exist")
    session = vault / "proj" / "alpha"
    with held_tests(stand_in=offline):
        with no_archive_touch(vault):
            found = lookup.kind_dirs(str(session))
            above = lookup.kind_dirs(str(tmp_path))
    assert asked == []
    media = found["media"]
    assert media.rule == "inside" and media.place == ("proj", "alpha")
    assert media.dir == home() / "media" / "proj" / "alpha"
    assert "offline" in (media.warning or "")
    assert found["datasets"].rule == "held"
    assert above["media"].rule == "blocked" and guard.BLOCKED in (above["media"].warning or "")
    assert above["datasets"].rule == "held"


def test_a_row_dir_that_holds_an_archive_is_used_once_that_archive_answers(tmp_path):
    shelf = tmp_path / "shelf"
    archive = shelf / "old"
    set_row("datasets.root", "~/datasets")
    set_row("media.archives", listed(str(archive)))
    datasets = kinds.get("datasets")
    session = str(home() / "code" / "alpha")

    def row(row_text):
        return SimpleNamespace(key="alpha", root=session, dirs={"datasets": row_text})

    ok = {str(archive): ArchiveAnswer(str(archive), ok=True)}
    res = lookup.resolve(datasets, session, row(str(shelf)), None, lambda: session,
                         answers=ok)
    assert res.rule == "project" and res.dir == shelf
    offline = {str(archive): ArchiveAnswer(str(archive), ok=False, reason="does not exist")}
    with no_archive_touch(archive):
        res = lookup.resolve(datasets, session, row(str(shelf)), None, lambda: session,
                             answers=offline)
    assert res.rule == "computed" and "has not answered" in (res.warning or "")
    res = lookup.resolve(datasets, session, row(str(archive / "x")), None, lambda: session,
                         answers=ok)
    assert res.rule == "computed" and "another directory kind's archive" in (res.warning or "")


def test_a_session_under_a_held_archive_blocks_every_kind():
    write_kinds('[media]\narchives = ["~"]\n')
    session = home() / "code" / "alpha"
    with no_subprocess():
        found = lookup.kind_dirs(str(session))
    assert found["media"].rule == "blocked"
    assert guard.BLOCKED_HELD in (found["media"].warning or "")


# --- find -----------------------------------------------------------------------------

def test_find_reads_the_root_then_an_answering_archive_and_misses_a_missing_place(tmp_path):
    project, live = alpha()
    live.mkdir(parents=True)
    (live / "live.png").write_bytes(b"live")
    vault = tmp_path / "vault"
    place = vault / "code" / "alpha"
    place.mkdir(parents=True)
    (place / "cold.png").write_bytes(b"cold")
    set_row("media.archives", listed(str(vault)))
    with held_tests(stand_in=answers(ok=True)):
        in_root = lookup.find_item("media", project, "live.png")
        in_archive = lookup.find_item("media", project, "cold.png")
        missing = lookup.find_item("media", project, "nope.png")
    assert in_root.outcome == "found" and in_root.path == str(live / "live.png")
    assert in_archive.outcome == "found"
    assert os.path.normpath(in_archive.path or "") == os.path.normpath(place / "cold.png")
    assert missing.outcome == "not-there" and missing.path is None
    # The place folder was never made: a miss, not an offline archive.
    other = tmp_path / "other"
    other.mkdir()
    set_row("media.archives", listed(str(other)))
    with held_tests(stand_in=answers(ok=True)):
        absent = lookup.find_item("media", project, "cold.png")
    assert absent.outcome == "not-there"


def test_find_exits_and_an_offline_archive_is_not_stated(tmp_path):
    project, live = alpha()
    live.mkdir(parents=True)
    (live / "live.png").write_bytes(b"live")
    vault = tmp_path / "vault"
    set_row("media.archives", listed(str(vault)))
    offline = answers(ok=False, reason="does not exist")
    with held_tests(stand_in=offline):
        with no_archive_touch(vault):
            code, out, err = moxi_cmd("directories", "find", "media", "live.png",
                                      "--path", str(project))
            assert code == 0, err
            assert out.strip() == str(live / "live.png")
            code, out, err = moxi_cmd("directories", "find", "media", "cold.png",
                                      "--path", str(project), "--json")
    assert code == 75, out + err
    doc = json.loads(out)
    assert doc["outcome"] == "may-be-there" and "offline" in doc["reason"]
    assert doc["kind"] == "media" and doc["item"] == "cold.png" and doc["path"] is None
    set_row("media.archives", listed())
    code, out, err = moxi_cmd("directories", "find", "media", "nope.png", "--path", str(project))
    assert code == 1 and out.startswith("not-there")
    code, _out, err = moxi_cmd("directories", "find", "media", "..", "--path", str(project))
    assert code == 2 and ".." in err
    code, _out, err = moxi_cmd("directories", "find", "media", "/abs", "--path", str(project))
    assert code == 2 and "relative" in err


def test_an_empty_root_is_a_miss_and_a_seen_missing_dir_may_be_there():
    project, live = alpha()
    assert lookup.find_item("media", project, "a.png").outcome == "not-there"
    live.mkdir(parents=True)
    assert lookup.find_item("media", project, "a.png").outcome == "not-there"
    state.note_seen("media", live)
    found = lookup.find_item("media", project, "a.png")
    live.rmdir()
    again = lookup.find_item("media", project, "a.png")
    assert found.outcome == "not-there"
    assert again.outcome == "may-be-there" and "offline" in (again.reason or "")


def test_an_archive_that_answers_empty_after_it_held_entries_may_be_there(tmp_path):
    project, _live = alpha()
    vault = tmp_path / "vault"
    set_row("media.archives", listed(str(vault)))
    state.note_seen("media", vault)
    with held_tests(stand_in=answers(ok=True, empty=True)):
        found = lookup.find_item("media", project, "a.png")
    assert found.outcome == "may-be-there"
    assert "empty after it held entries" in (found.reason or "")


def test_unreadable_projects_and_an_excluded_session_have_their_own_find_results(monkeypatch):
    project, live = alpha()
    live.mkdir(parents=True)
    monkeypatch.setattr(lookup, "project_for", lambda path: (None, PROJECTS_UNREADABLE))
    found = lookup.find_item("media", project, "a.png")
    assert found.outcome == "may-be-there" and "could not be read" in (found.reason or "")
    set_row("media.exclude", listed(str(home() / "code")))
    excluded = lookup.find_item("media", project, "a.png")
    assert excluded.outcome == "no-folder" and excluded.reason == "excluded"


def test_windows_device_names_and_colons_are_refused_on_windows_only():
    for item in ("NUL", "nul.txt", "in/NUL", "in\\NUL", "CON", "COM1", "LPT9", "a:b"):
        assert guard.item_problem(item, system="windows")
    assert guard.item_problem("NUL", system="linux") is None
    assert guard.item_problem("a:b", system="linux") is None
    assert guard.item_problem("\\abs", system="windows")
    assert guard.item_problem("/abs")
    if os.name == "nt":
        assert guard.item_problem("NUL")
    else:
        assert guard.item_problem("NUL") is None


def test_an_archive_answer_is_kept(tmp_path):
    """A real local folder's answer is kept for a minute, and fresh asks again."""
    vault = tmp_path / "vault"
    vault.mkdir()
    (vault / "item").write_text("x", encoding="utf-8")
    set_row("media.archives", listed(str(vault)))
    archive = os.fspath(kinds.get("media").archives[0])
    session = os.path.join(archive, "shot")
    calls: list[str] = []
    with held_tests(on_test=calls.append, keep_s=60):
        lookup.kind_dirs(session)
        lookup.kind_dirs(session)
    assert calls == [archive]
    calls.clear()
    with held_tests(on_test=calls.append, keep_s=0):
        lookup.kind_dirs(session)
        lookup.kind_dirs(session)
    assert calls == [archive, archive]
    calls.clear()
    with held_tests(on_test=calls.append, keep_s=60):
        guard.judge([("media", archive)], wait_s=5, fresh=True)
        guard.judge([("media", archive)], wait_s=5, fresh=True)
    assert calls == [archive, archive]


# --- backup, doctor, the start line, projects -----------------------------------------

def test_a_backup_argument_that_overlaps_an_archive_is_refused_and_not_run():
    vault = home() / "vault"
    assert set_row("media.archives", listed("~/vault"))[0] is True
    with pytest.raises(ConfigError) as exc:
        set_row("media.backup", listed("echo", str(vault / "out.tar")))
    assert "overlaps the archive" in exc.value.problem
    assert set_row("media.backup", listed("echo", "~/vault/out.tar"))[0] is True
    assert backup.command(kinds.get("media")) == ["echo", "~/vault/out.tar"]
    write_kinds(
        "[media]\n"
        'archives = ["~/vault"]\n'
        f"backup = [{json.dumps('echo')}, {json.dumps(str(vault / 'pack'))}]\n")
    media = kinds.get("media")
    assert media.is_held and any("overlaps the archive" in line for line in media.hold)
    with no_subprocess():
        outcome = backup.by_hand("media")
    assert outcome.state == "blocked" and "overlaps" in outcome.detail
    code, out, _err = moxi_cmd("directories", "backup", "media")
    assert code == 3 and "blocked" in out


def test_doctor_and_the_start_line_name_archives_without_backing_them_up(tmp_path):
    project, _live = alpha()
    vault = tmp_path / "vault"
    vault.mkdir()
    (vault / "clip").write_text("x", encoding="utf-8")
    set_row("media.archives", listed(str(vault)))
    set_row("media.cap_mib", "5")
    with held_tests(stand_in=answers(ok=True)):
        found = rows()
        line = listener.start(listener_event(project))
    assert found["media: archives"].state == "ok"
    assert "not backed up by Moxi" in found["media: archives"].detail
    assert "archives are not counted" in found["media: size"].detail
    shown = os.path.normpath(os.path.join(str(vault), "code", "alpha"))
    assert shown in line and "moxi directories find media ITEM" in line
    assert "offline" not in line
    with held_tests(stand_in=answers(ok=False, reason="does not exist")):
        warned = rows()["media: archives"]
        offline = listener.start(listener_event(project))
    assert warned.state == "warn" and "offline" in warned.detail
    assert "offline" in offline and "does not exist" in offline


def test_show_names_an_archive_that_answered(tmp_path):
    project, _live = alpha()
    vault = tmp_path / "vault"
    set_row("media.archives", listed(str(vault)))
    with held_tests(stand_in=answers(ok=True)):
        code, out, err = moxi_cmd("directories", "show", "media", "--path", str(project))
        assert code == 0, err
        assert "archive:" in out and "answered" in out
        code, doc = _json("show", "media", "--path", str(project))
    assert code == 0, doc
    assert any("answered" in line for line in doc["archives"])


def _json(*argv: str) -> tuple[int, dict]:
    code, out, err = moxi_cmd("directories", *argv, "--json")
    return code, json.loads(out) if out else {"err": err}


def test_adding_a_project_on_an_archive_is_refused_and_remove_names_files_there(tmp_path):
    vault = tmp_path / "vault"
    vault.mkdir()
    set_row("media.archives", listed(str(vault)))
    beside = home() / "code" / "beta"
    beside.mkdir(parents=True)
    with no_subprocess():
        add_project("beta", beside)
    on_archive = vault / "proj"
    on_archive.mkdir()
    code, _out, err = moxi_cmd("projects", "add", "on", "--root", str(on_archive))
    assert code == 1, err
    assert "overlaps the archive" in err
    project, _live = alpha()
    add_project("alpha", project)
    place = vault / "code" / "alpha"
    place.mkdir(parents=True)
    (place / "cold.png").write_bytes(b"cold")
    with held_tests(stand_in=answers(ok=True)):
        code, _out, err = moxi_cmd("projects", "remove", "alpha")
    assert code == 3, err
    assert str(place) in err and "1 file" in err
    with held_tests(stand_in=answers(ok=False, reason="does not exist")):
        with no_archive_touch(vault):
            code, _out, err = moxi_cmd("projects", "remove", "beta")
    assert code == 3 and "offline" in err


def test_a_held_kind_refuses_removal_without_reading_its_dirs():
    project = home() / "work" / "gamma"
    project.mkdir(parents=True)
    add_project("gamma", project)
    write_kinds('[media]\narchives = ["not-absolute"]\n')
    with no_subprocess():
        code, _out, err = moxi_cmd("projects", "remove", "gamma")
    assert code == 3, err
    assert "held" in err


def test_find_is_interface_2_and_interface_1_still_loads():
    import moxi.modules

    first = moxi.modules.load("directories", interface=1)
    second = moxi.modules.load("directories", interface=2)
    assert first.ok and second.ok
    assert callable(second.api.find_item)
    assert [kind.name for kind in first.api.kind_settings()] == ["media"]
