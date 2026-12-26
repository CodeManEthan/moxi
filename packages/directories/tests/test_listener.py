"""The start row: its lines, their order, an empty template, no folder, one projects read,
the over-cap mark, the session's folder and a kinds file that can't be read."""

from __future__ import annotations

import os
from types import SimpleNamespace

import pytest

from moxi_directories import listener, listeners, lookup, state
from moxi_directories.kinds import MEDIA_LINE

from dirs_kit import git_env, home, repo, set_row, write_kinds


@pytest.fixture(autouse=True)
def _git(tmp_path, monkeypatch):
    git_env(tmp_path, monkeypatch)


def event(cwd=None, **env) -> SimpleNamespace:
    return SimpleNamespace(event="start", cwd=None if cwd is None else str(cwd), env=env)


def test_the_row_is_registered_for_start():
    assert listeners.LISTENERS[0] == (("start",), "moxi_directories.listener:start")


def test_media_gives_its_line_for_a_repo_under_home():
    alpha = repo(home() / "code" / "alpha")
    media_dir = home() / "media" / "code" / "alpha"
    assert listener.start(event(alpha)) == MEDIA_LINE.replace("{dir}", str(media_dir))


def test_kinds_answer_in_kind_order_and_an_empty_line_or_no_dir_gives_none():
    set_row("datasets.root", "~/datasets")
    set_row("audio.root", "~/audio")
    set_row("audio.start_line", "")
    set_row("scans.root", "~/scans")
    set_row("scans.exclude", '["~/code"]')
    alpha = repo(home() / "code" / "alpha")
    lines = listener.start(event(alpha)).split("\n")
    assert [line.split(" directory:")[0] for line in lines] == ["Media", "Datasets"]
    assert lines[1] == f"Datasets directory: {home() / 'datasets' / 'code' / 'alpha'}"


def test_no_kind_answering_gives_none():
    assert listener.start(event(home())) is None
    set_row("media.enabled", "false")
    assert listener.start(event(repo(home() / "code" / "alpha"))) is None


def test_the_dir_replaces_the_placeholder_as_literal_text():
    set_row("media.start_line", "Media {x} {dir} {{dir}}")
    alpha = repo(home() / "code" / "alpha")
    media_dir = home() / "media" / "code" / "alpha"
    assert listener.start(event(alpha)) == f"Media {{x}} {media_dir} {{{media_dir}}}"


def test_a_lookup_warning_follows_in_square_brackets(monkeypatch):
    monkeypatch.setattr(lookup, "project_for", lambda path: (None, "projects is shy"))
    alpha = repo(home() / "code" / "alpha")
    assert listener.start(event(alpha)).endswith(") [projects is shy]")


def test_the_lookup_reads_projects_once(monkeypatch):
    set_row("datasets.root", "~/datasets")
    calls = []
    monkeypatch.setattr(lookup, "project_for",
                        lambda path: calls.append(path) or (None, None))
    listener.start(event(repo(home() / "code" / "alpha")))
    assert len(calls) == 1


def test_a_kind_measured_past_its_cap_is_marked_and_nothing_is_walked(monkeypatch):
    set_row("media.cap_mib", "1")
    alpha = repo(home() / "code" / "alpha")
    assert not listener.start(event(alpha)).endswith(listener.OVER_CAP)
    state.change("media", lambda held: {**held, "measured": {"bytes": 2 * state.MIB}})
    with monkeypatch.context() as patched:
        patched.setattr(os, "scandir", lambda *a: pytest.fail("the start row walked"))
        patched.setattr(os, "walk", lambda *a: pytest.fail("the start row walked"))
        line = listener.start(event(alpha))
    assert line.endswith(f"here) {listener.OVER_CAP}")
    set_row("media.cap_mib", "0")
    assert not listener.start(event(alpha)).endswith(listener.OVER_CAP)


def test_the_sessions_dir_is_cwd_then_pwd_then_the_working_dir(monkeypatch):
    alpha = repo(home() / "code" / "alpha")
    beta = repo(home() / "code" / "beta")
    monkeypatch.chdir(beta)
    assert listener.session_path(event(alpha, PWD=str(beta))) == str(alpha)
    assert listener.session_path(event("relative", PWD=str(alpha))) == str(alpha)
    assert listener.session_path(event(home() / "gone", PWD="")) == str(beta)


def test_a_kinds_file_that_cannot_be_read_gives_one_line_saying_so():
    write_kinds("[media]\ncap_mib = -1\n")
    line = listener.start(event(repo(home() / "code" / "alpha")))
    assert "\n" not in line
    assert line.startswith("Directory kinds: none named here, the kinds file can't be read")
    assert "moxi doctor directories" in line


# --------------------------------------------------------------------------- the preview

def asked(cwd, **env):
    """turns' request for a launch in `cwd`."""
    from moxi_turns import PreviewRequest

    return PreviewRequest("claude", str(cwd), "worker", {}, {**os.environ, **env})


def previewed(cwd, **env) -> str | None:
    parts = listener.preview(asked(cwd, **env))
    if parts is None:
        return None
    (part,) = parts
    assert (part.kind, part.route, part.note, part.if_off, part.later_text) == (
        "text", "start-list", "where files of each kind go",
        "it won't be told where files of each kind go", "")
    return part.text


def test_the_preview_is_registered_for_turns_start_count():
    from moxi import modules

    (entry,) = [e for e in modules.extensions("moxi.turns.start_previews")
                if e.name == "directories"]
    assert entry.load() is listener.preview


def test_the_preview_is_the_start_for_no_kind_and_for_one():
    assert previewed(home()) is None is listener.start(event(home()))
    alpha = repo(home() / "code" / "alpha")
    assert previewed(alpha) == listener.start(event(alpha)) is not None


def test_the_preview_is_the_start_for_several_kinds():
    set_row("datasets.root", "~/datasets")
    set_row("scans.root", "~/scans")
    alpha = repo(home() / "code" / "alpha")
    got = previewed(alpha)
    assert got == listener.start(event(alpha))
    assert len(got.split("\n")) == 3


def test_the_preview_is_the_start_over_a_cap():
    set_row("media.cap_mib", "1")
    state.change("media", lambda held: {**held, "measured": {"bytes": 2 * state.MIB}})
    alpha = repo(home() / "code" / "alpha")
    assert previewed(alpha) == listener.start(event(alpha))
    assert previewed(alpha).endswith(listener.OVER_CAP)


def test_the_preview_is_the_start_with_a_lookup_warning(monkeypatch):
    monkeypatch.setattr(lookup, "project_for", lambda path: (None, "projects is shy"))
    alpha = repo(home() / "code" / "alpha")
    assert previewed(alpha) == listener.start(event(alpha))
    assert previewed(alpha).endswith("[projects is shy]")


def test_the_preview_is_the_start_for_a_kinds_file_that_cannot_be_read():
    write_kinds("[media]\ncap_mib = -1\n")
    alpha = repo(home() / "code" / "alpha")
    assert previewed(alpha) == listener.start(event(alpha))
    assert previewed(alpha).startswith("Directory kinds: none named here")


def test_the_preview_for_a_session_dir_not_made_yet_is_the_start_once_it_is(monkeypatch):
    later = home() / "code" / "later"
    monkeypatch.chdir(home())
    got = previewed(later)
    assert not later.exists()
    repo(later)
    assert got == listener.start(event(later)) is not None


def test_the_preview_takes_the_cwd_as_given_and_a_relative_one_gives_none(
        monkeypatch):
    alpha = repo(home() / "code" / "alpha")
    monkeypatch.chdir(alpha)
    assert previewed("code/alpha", PWD=str(alpha)) is None
    assert previewed("", PWD=str(alpha)) is None
    assert previewed(home(), PWD=str(alpha)) is None


def test_the_preview_tests_no_archive_and_records_nothing(tmp_path):
    from moxi.archives import ArchiveAnswer, held_tests

    from dirs_kit import no_subprocess

    alpha = repo(home() / "code" / "alpha")
    vault = tmp_path / "vault"
    vault.mkdir()
    (vault / "clip").write_text("x", encoding="utf-8")
    set_row("media.archives", f'["{vault.as_posix()}"]')
    held = state.read("media")

    def tested(archive_dir, *, fresh=False):
        raise AssertionError(f"the preview tested {archive_dir}")

    with held_tests(stand_in=tested), no_subprocess():
        got = previewed(alpha)
    assert state.read("media") == held
    with held_tests(stand_in=lambda archive_dir, *, fresh=False: ArchiveAnswer(
            archive_dir, ok=True)):
        assert got == listener.start(event(alpha))
    assert "[archives: " in got and "offline" not in got


@pytest.mark.parametrize("project_row", [False, True])
def test_the_preview_uses_an_answering_archive_for_a_launch_or_project_row(
        tmp_path, project_row):
    from moxi.archives import ArchiveAnswer, held_tests

    from dirs_kit import add_project, no_subprocess

    vault = tmp_path / "vault"
    archived = vault / "clips"
    archived.mkdir(parents=True)
    set_row("media.archives", f'["{vault.as_posix()}"]')
    cwd = archived
    if project_row:
        cwd = home() / "code" / "alpha"
        cwd.mkdir(parents=True)
        add_project("alpha", cwd, "--dir", f"media={archived}")

    def tested(archive_dir, *, fresh=False):
        pytest.fail(f"the preview tested {archive_dir}")

    with held_tests(stand_in=tested), no_subprocess():
        got = previewed(cwd)
    assert got.startswith(f"Media directory: {home() / 'media' / 'clips'}")
    with held_tests(stand_in=lambda archive_dir, *, fresh=False: ArchiveAnswer(
            archive_dir, ok=True)):
        assert got == listener.start(event(cwd))


def test_the_preview_keeps_the_closed_projects_store_bytes():
    from moxi.paths import Layout

    from dirs_kit import add_project

    alpha = home() / "code" / "alpha"
    alpha.mkdir(parents=True)
    media_dir = home() / "custom" / "media"
    add_project("alpha", alpha, "--dir", f"media={media_dir}")
    data_dir = Layout("projects").data_dir()
    store = data_dir / "projects.db"
    before = store.read_bytes()
    paths = set(data_dir.iterdir())
    sidecars = {data_dir / "projects.db-wal", data_dir / "projects.db-shm"}
    assert not paths & sidecars
    assert previewed(alpha) == MEDIA_LINE.replace("{dir}", str(media_dir))
    assert store.read_bytes() == before
    assert set(data_dir.iterdir()) - sidecars == paths
