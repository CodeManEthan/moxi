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
    """Raise if a path at or below an archive is stated, listed, opened, tested as a
    folder or resolved.

    `isdir` and `realpath` are watched as well as `stat` and `lstat`. On Linux and macOS
    they reach those, but on Windows `os.path.isdir` is `nt._path_isdir` and `realpath`
    asks `_getfinalpathname`, so neither goes through `os.stat` or `os.lstat`."""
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

    def watch(call: str, real):
        def watched(path, *args, **kwargs):
            if hits(path):
                raise AssertionError(
                    f"{call} touched {os.fspath(path)} before the archive answered")
            return real(path, *args, **kwargs)

        return watched

    saved_os = {name: getattr(os, name)
                for name in ("listdir", "lstat", "open", "scandir", "stat")}
    saved_path = {name: getattr(os.path, name) for name in ("isdir", "realpath")}
    saved_open = builtins.open
    for name, real in saved_os.items():
        setattr(os, name, watch(name, real))
    for name, real in saved_path.items():
        setattr(os.path, name, watch(name, real))
    builtins.open = watch("open", saved_open)
    try:
        yield
    finally:
        for name, real in saved_os.items():
            setattr(os, name, real)
        for name, real in saved_path.items():
            setattr(os.path, name, real)
        builtins.open = saved_open


def test_the_stand_in_watches_each_call_by_name(tmp_path):
    vault = tmp_path / "vault"
    vault.mkdir()
    inside = str(vault / "x")
    real_isdir, real_realpath = os.path.isdir, os.path.realpath
    # Each call is looked up when it runs, so the watched one is reached.
    calls = {
        "isdir": lambda path: os.path.isdir(path),
        "listdir": lambda path: os.listdir(path),
        "lstat": lambda path: os.lstat(path),
        "open": lambda path: open(path, encoding="utf-8"),
        "realpath": lambda path: os.path.realpath(path),
        "scandir": lambda path: os.scandir(path),
        "stat": lambda path: os.stat(path),
    }
    with no_archive_touch(vault):
        for name, call in calls.items():
            with pytest.raises(AssertionError, match=f"^{name} touched"):
                call(inside)
        assert os.path.isdir(str(tmp_path))
    assert os.path.isdir is real_isdir and os.path.realpath is real_realpath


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
    held = found["media: held"]
    assert held.state == "fail"
    assert len(media.hold) > 1
    assert (held.problem, held.fix_words, held.fix_command) == (
        "This directory kind is not used, because the detail names settings that cannot "
        "stand as they are",
        "Change each of those settings with moxi config set directories, or in the kinds "
        f"file at {kinds.path()}", None)
    assert "clash" not in held.problem + held.fix_words
    assert "media: root" not in found and "media: archives" not in found
    session = home() / "code" / "alpha"
    assert listener.start(listener_event(session)) is None
    assert lookup.kind_dirs(str(session))["media"].rule == "blocked"
    write_kinds('[media]\narchives = ["~/media/old"]\n')
    assert len(kinds.get("media").hold) == 1
    held = rows()["media: held"]
    assert (held.problem, held.fix_words, held.fix_command) == (
        "This directory kind is not used, because the detail names a setting that cannot "
        "stand as it is",
        "Change that setting with moxi config set directories, or in the kinds file at "
        f"{kinds.path()}", None)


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


#: The exit `moxi directories find` gives for each outcome.
FIND_EXITS = {"found": 0, "not-there": 1, "may-be-there": 75, "no-folder": 3}


def recording(asked: list, *, ok: bool = True):
    """A stand-in answer that notes each archive a call asks about."""

    def stand_in(archive_dir, *, fresh=False):
        asked.append(archive_dir)
        return ArchiveAnswer(archive_dir, ok=ok, reason=None if ok else "does not exist")

    return stand_in


@pytest.mark.parametrize("archived", [False, True], ids=["no-archives", "archives"])
def test_find_walks_its_outcomes_once_the_root_is_recorded_holding_files(
        tmp_path, monkeypatch, archived):
    project, live = alpha()
    root = home() / "media"
    root.mkdir()
    (root / "x.png").write_bytes(b"x")
    state.note_seen("media", root)
    vault = tmp_path / "vault"
    if archived:
        (vault / "code" / "alpha").mkdir(parents=True)
        (vault / "code" / "alpha" / "cold.png").write_bytes(b"cold")
        set_row("media.archives", listed(str(vault)))

    def find(item, session=project, *, ok=True):
        with held_tests(stand_in=answers(ok=ok, reason=None if ok else "does not exist")):
            code, out, err = moxi_cmd("directories", "find", "media", item,
                                      "--path", str(session), "--json")
        doc = json.loads(out)
        assert code == FIND_EXITS[doc["outcome"]], out + err
        return doc

    # A place folder never made under a root that is there is a miss.
    assert not live.exists()
    assert find("a.png")["outcome"] == "not-there"
    if archived:
        assert find("cold.png")["outcome"] == "found"
        offline = find("a.png", ok=False)
        assert offline["outcome"] == "may-be-there" and "offline" in offline["reason"]
    live.mkdir(parents=True)
    (live / "a.png").write_bytes(b"a")
    assert find("a.png")["path"] == str(live / "a.png")
    assert find("b.png")["outcome"] == "not-there"
    # A place folder gone after its own record may be on a drive that is offline.
    (live / "a.png").unlink()
    live.rmdir()
    gone = find("a.png")
    assert gone["outcome"] == "may-be-there" and gone["reason"] == "the live folder is offline"
    # Another place, never recorded: offline only once the root lacks its marker or is gone.
    beta = repo(home() / "code" / "beta")
    assert find("a.png", beta)["outcome"] == "not-there"
    state.change("media", lambda held: {
        **held, "taken": {"root": str(root), "marker": "from-the-last-backup"}})
    assert find("a.png", beta)["outcome"] == "may-be-there"
    state.change("media", lambda held: {k: v for k, v in held.items() if k != "taken"})
    assert find("a.png", beta)["outcome"] == "not-there"
    root.rename(home() / "media-unplugged")
    assert find("a.png", beta)["outcome"] == "may-be-there"
    # Projects unreadable, an excluded session and a refused ITEM.
    (home() / "media-unplugged").rename(root)
    with monkeypatch.context() as patch:
        patch.setattr(lookup, "project_for", lambda path: (None, PROJECTS_UNREADABLE))
        assert find("a.png", beta)["reason"] == PROJECTS_UNREADABLE
    set_row("media.exclude", listed(str(home() / "code")))
    assert find("a.png", beta)["outcome"] == "no-folder"
    code, _out, err = moxi_cmd("directories", "find", "media", "..", "--path", str(beta))
    assert code == 2 and ".." in err


def test_find_starts_no_archive_test_when_the_live_dir_holds_the_item(tmp_path):
    project, live = alpha()
    live.mkdir(parents=True)
    (live / "a.png").write_bytes(b"a")
    vault = tmp_path / "vault"
    set_row("media.archives", listed(str(vault)))
    asked: list = []
    with held_tests(stand_in=recording(asked, ok=False)):
        with no_archive_touch(vault):
            found = lookup.find_item("media", project, "a.png")
            assert asked == []
            missed = lookup.find_item("media", project, "b.png")
    assert found.outcome == "found" and found.path == str(live / "a.png")
    assert missed.outcome == "may-be-there" and asked == [str(vault)]


def test_find_for_a_row_dir_outside_the_root_reads_no_archive(tmp_path, monkeypatch):
    project, _live = alpha()
    outside = tmp_path / "alpha-media"
    outside.mkdir()
    vault = tmp_path / "vault"
    vault.mkdir()
    (vault / "a.png").write_bytes(b"another project's")
    set_row("media.archives", listed(str(vault)))
    row = SimpleNamespace(key="alpha", root=str(project), dirs={"media": str(outside)})
    monkeypatch.setattr(lookup, "project_for", lambda path: (row, None))
    asked: list = []
    with held_tests(stand_in=recording(asked)):
        with no_archive_touch(vault):
            res = lookup.kind_dir("media", project)
            found = lookup.find_item("media", project, "a.png")
    assert res.dir == outside and res.place == ()
    assert found.outcome == "not-there" and asked == []
    (outside / "a.png").write_bytes(b"this project's")
    assert lookup.find_item("media", project, "a.png").path == str(outside / "a.png")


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
    assert (warned.problem, warned.fix_words, warned.fix_command) == (
        "An archive folder of this kind did not answer, so it was not read",
        "Mount the folder, or remove it from kinds.media.archives", None)
    assert "offline" in offline and "does not exist" in offline
    second = tmp_path / "second vault"
    second.mkdir()
    set_row("media.archives", listed(str(vault), str(second)))
    with held_tests(stand_in=answers(ok=False, reason="does not exist")):
        warned = rows()["media: archives"]
    assert warned.detail.count("is offline") == 2
    assert (warned.problem, warned.fix_words, warned.fix_command) == (
        "Some archive folders of this kind did not answer, so they were not read",
        "Mount each folder, or remove each one you no longer use from kinds.media.archives",
        None)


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
