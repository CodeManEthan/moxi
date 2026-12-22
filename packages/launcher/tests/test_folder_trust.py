"""Antigravity folder trust read from saved settings without changing them."""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
from pathlib import Path

import pytest

from moxi_launcher import catalog, folder_trust
from moxi_launcher.codex_trust import NO_ENTRY, TRUSTED, USERS


TRUST = catalog.Trust("--settings", "trustedWorkspaces",
                      "~/.gemini/antigravity-cli/settings.json")
POSIX = pytest.mark.skipif(sys.platform == "win32",
                           reason="these linked-worktree paths use POSIX separators")


def saved_file(home: Path) -> Path:
    path = home / ".gemini" / "antigravity-cli" / "settings.json"
    path.parent.mkdir(parents=True)
    return path


def write_saved(home: Path, value, *, bom: bool = False) -> Path:
    path = saved_file(home)
    prefix = "\ufeff" if bom else ""
    path.write_text(prefix + json.dumps(value), encoding="utf-8")
    return path


def unchanged(path: Path):
    before = (path.read_bytes(), path.stat().st_mtime_ns)

    def check() -> None:
        assert (path.read_bytes(), path.stat().st_mtime_ns) == before

    return check


def test_a_missing_saved_file_records_no_entry_and_passes_the_workspace(tmp_path):
    work = tmp_path / "work"
    work.mkdir()
    record, forms, saved = folder_trust.settle(
        str(work), dict(HOME=str(tmp_path), USERPROFILE=str(tmp_path)), TRUST)
    assert (record.case, record.level) == (NO_ENTRY, TRUSTED)
    assert forms == (str(work),)
    assert dict(saved) == {}
    assert "does not exist" in record.line and "written nowhere" in record.line


def test_a_saved_entry_for_the_workspace_is_honoured_without_changing_the_file(tmp_path):
    work = tmp_path / "work"
    work.mkdir()
    path = write_saved(tmp_path, {"trustedWorkspaces": [str(work)]})
    check = unchanged(path)
    record, forms, saved = folder_trust.settle(
        str(work), dict(HOME=str(tmp_path), USERPROFILE=str(tmp_path)), TRUST)
    assert (record.case, record.level, forms) == (USERS, TRUSTED, (str(work),))
    assert "your agy settings trust" in record.line
    assert dict(saved) == {"trustedWorkspaces": [str(work)]}
    check()


@pytest.mark.parametrize("entry", ["parent", "git-root"])
def test_a_parent_or_git_root_does_not_trust_a_subfolder(tmp_path, entry):
    root = tmp_path / "repo"
    work = root / "inside"
    work.mkdir(parents=True)
    (root / ".git").mkdir()
    trusted = tmp_path if entry == "parent" else root
    path = write_saved(tmp_path, {"trustedWorkspaces": [str(trusted)]})
    check = unchanged(path)
    record, _, _ = folder_trust.settle(
        str(work), dict(HOME=str(tmp_path), USERPROFILE=str(tmp_path)), TRUST)
    assert record.case == NO_ENTRY
    check()


@pytest.mark.usefixtures("needs_symlinks")
def test_a_symlinked_workspace_passes_the_given_and_canonical_forms(tmp_path):
    real = tmp_path / "real"
    real.mkdir()
    linked = tmp_path / "linked"
    linked.symlink_to(real, target_is_directory=True)
    record, forms, _ = folder_trust.settle(
        str(linked), dict(HOME=str(tmp_path), USERPROFILE=str(tmp_path)), TRUST)
    assert record.case == NO_ENTRY
    assert forms == (str(linked), str(real))


def test_a_bom_saved_file_is_read(tmp_path):
    work = tmp_path / "work"
    work.mkdir()
    path = write_saved(tmp_path, {"trustedWorkspaces": [str(work)]}, bom=True)
    check = unchanged(path)
    record, _, _ = folder_trust.settle(
        str(work), dict(HOME=str(tmp_path), USERPROFILE=str(tmp_path)), TRUST)
    assert record.case == USERS
    check()


@pytest.mark.parametrize("text", ["not json", "[]", '{"trustedWorkspaces": {}}'])
def test_an_invalid_saved_file_refuses_trust_without_changing_it(tmp_path, text):
    work = tmp_path / "work"
    work.mkdir()
    path = saved_file(tmp_path)
    path.write_text(text)
    check = unchanged(path)
    with pytest.raises(folder_trust.TrustUnsettled) as caught:
        folder_trust.settle(
            str(work), dict(HOME=str(tmp_path), USERPROFILE=str(tmp_path)), TRUST)
    assert caught.value.code == "trust-unsettled" and caught.value.row == "trust"
    assert "error screen" in caught.value.problem
    check()


def test_an_unreadable_saved_file_refuses_trust_without_writing_it(
        tmp_path, monkeypatch):
    work = tmp_path / "work"
    work.mkdir()
    path = write_saved(tmp_path, {"trustedWorkspaces": []})
    check = unchanged(path)
    real = Path.read_text

    def unreadable(self, *args, **kwargs):
        if self == path:
            raise PermissionError("denied")
        return real(self, *args, **kwargs)

    monkeypatch.setattr(Path, "read_text", unreadable)
    with pytest.raises(folder_trust.TrustUnsettled, match="denied"):
        folder_trust.settle(
            str(work), dict(HOME=str(tmp_path), USERPROFILE=str(tmp_path)), TRUST)
    check()


def test_an_unplaceable_home_records_no_entry(tmp_path, monkeypatch):
    work = tmp_path / "work"
    work.mkdir()

    def no_home(_env):
        raise LookupError("no home")

    monkeypatch.setattr(folder_trust.paths, "home", no_home)
    record, forms, saved = folder_trust.settle(str(work), {}, TRUST)
    assert (record.case, forms) == (NO_ENTRY, (str(work),))
    assert "couldn't be placed (no home)" in record.line
    assert dict(saved) == {}


def test_windows_saved_entries_compare_case_blind(tmp_path):
    work = tmp_path / "Work"
    work.mkdir()
    path = write_saved(tmp_path, {"trustedWorkspaces": [str(work).upper()]})
    check = unchanged(path)
    record, _, _ = folder_trust.settle(
        str(work), dict(HOME=str(tmp_path), USERPROFILE=str(tmp_path)), TRUST,
        is_windows=True)
    assert record.case == USERS
    check()


def linked_worktree(tmp_path: Path, *, name: str = "work",
                    relative: bool = False) -> tuple[Path, Path, Path]:
    """A linked-worktree file shape, made without running git."""
    common = tmp_path / "repo" / ".git"
    gitdir = common / "worktrees" / "one"
    work = tmp_path / name
    work.mkdir(parents=True)
    (common / "objects").mkdir(parents=True)
    (common / "refs").mkdir()
    gitdir.mkdir(parents=True)
    (gitdir / "HEAD").write_text("ref: refs/heads/main\n")
    dotgit = work / ".git"
    named_gitdir = os.path.relpath(gitdir, work) if relative else str(gitdir)
    dotgit.write_text(f"gitdir: {named_gitdir}\n")
    named_dotgit = os.path.relpath(dotgit, gitdir) if relative else str(dotgit)
    (gitdir / "gitdir").write_text(f"{named_dotgit}\n")
    named_common = os.path.relpath(common, gitdir) if relative else str(common)
    (gitdir / "commondir").write_text(f"{named_common}\n")
    return work, gitdir, common


@POSIX
@pytest.mark.parametrize("relative", [False, True])
def test_a_linked_worktree_and_its_subfolder_get_the_tied_git_paths(
        tmp_path, relative):
    work, gitdir, common = linked_worktree(tmp_path, relative=relative)
    sub = work / "sub"
    sub.mkdir()
    found, line = folder_trust.git_dirs(str(sub))
    assert found is not None
    assert found.dotgit[-1] == str((work / ".git").resolve())
    assert found.gitdir[-1] == str(gitdir.resolve())
    assert found.common[-1] == str(common.resolve())
    assert "git: reads" in line and "for this launch only" in line


@POSIX
@pytest.mark.parametrize(("shape", "failed"), [
    ("plain", "directory"),
    ("none", "no .git file"),
    ("malformed", "not one gitdir line"),
    ("no-head", "has no HEAD"),
    ("no-back", "back-pointer"),
    ("wrong-back", "does not point back"),
    ("no-common", "commondir"),
    ("no-objects", "objects"),
    ("no-refs", "refs"),
])
def test_an_incomplete_git_shape_gets_no_rules(tmp_path, shape, failed):
    if shape == "none":
        work = tmp_path / "work"
        work.mkdir()
    elif shape == "plain":
        work = tmp_path / "work"
        (work / ".git").mkdir(parents=True)
    else:
        work, gitdir, common = linked_worktree(tmp_path)
        if shape == "malformed":
            (work / ".git").write_text("two\nlines\n")
        elif shape == "no-head":
            (gitdir / "HEAD").unlink()
        elif shape == "no-back":
            (gitdir / "gitdir").unlink()
        elif shape == "wrong-back":
            (gitdir / "gitdir").write_text(str(tmp_path / "other"))
        elif shape == "no-common":
            (gitdir / "commondir").unlink()
        elif shape == "no-objects":
            (common / "objects").rmdir()
        elif shape == "no-refs":
            (common / "refs").rmdir()
    found, line = folder_trust.git_dirs(str(work))
    assert found is None and failed in line


@POSIX
def test_a_submodule_shape_and_a_foreign_common_dir_get_no_rules(tmp_path):
    root = tmp_path / "root"
    work = root / "sub"
    gitdir = root / ".git" / "modules" / "sub"
    work.mkdir(parents=True)
    gitdir.mkdir(parents=True)
    (work / ".git").write_text(f"gitdir: {gitdir}\n")
    (gitdir / "HEAD").write_text("ref: refs/heads/main\n")
    found, line = folder_trust.git_dirs(str(work))
    assert found is None and "back-pointer" in line

    hostile = tmp_path / "hostile"
    hostile.mkdir()
    own_gitdir = hostile / "made-up"
    own_gitdir.mkdir()
    dotgit = hostile / ".git"
    dotgit.write_text(f"gitdir: {own_gitdir}\n")
    (own_gitdir / "HEAD").write_text("x")
    (own_gitdir / "gitdir").write_text(str(dotgit))
    foreign = tmp_path / "foreign" / ".git"
    (foreign / "objects").mkdir(parents=True)
    (foreign / "refs").mkdir()
    (foreign / "worktrees").mkdir()
    (own_gitdir / "commondir").write_text(str(foreign))
    found, line = folder_trust.git_dirs(str(hostile))
    assert found is None and "not inside" in line and str(foreign) in line


@POSIX
@pytest.mark.usefixtures("needs_symlinks")
def test_a_symlinked_dotgit_file_is_refused(tmp_path):
    work, _, _ = linked_worktree(tmp_path)
    real = work / ".git"
    saved = work / "real-dotgit"
    real.rename(saved)
    real.symlink_to(saved)
    found, line = folder_trust.git_dirs(str(work))
    assert found is None and "symlink" in line


@POSIX
@pytest.mark.usefixtures("needs_symlinks")
@pytest.mark.parametrize("char", list("(),:*?[]{}\\") + ["\x1f"])
def test_an_uncarriable_written_form_is_dropped_when_the_canonical_form_is_clean(
        tmp_path, char):
    work, _, _ = linked_worktree(tmp_path)
    link = tmp_path / f"linked{char}form"
    link.symlink_to(work, target_is_directory=True)
    found, line = folder_trust.git_dirs(str(link))
    assert found is not None
    assert found.dotgit == (str((work / ".git").resolve()),)
    assert "dropped uncarriable form" in line


@POSIX
def test_a_relative_commondir_is_carried_once_without_its_dot_segments(tmp_path):
    work, gitdir, common = linked_worktree(tmp_path, relative=True)
    assert (gitdir / "commondir").read_text().strip() == "../.."
    found, line = folder_trust.git_dirs(str(work))
    assert found is not None
    assert found.common == (str(common.resolve()),)
    assert all(".." not in Path(form).parts
               for form in (*found.dotgit, *found.gitdir, *found.common))
    assert "../.." not in line


@POSIX
@pytest.mark.parametrize("where", ["dotgit", "back", "common"])
def test_a_git_line_holding_a_nul_gets_no_rules(tmp_path, where):
    work, gitdir, _common = linked_worktree(tmp_path)
    if where == "dotgit":
        (work / ".git").write_bytes(b"gitdir: /no\x00such\n")
    elif where == "back":
        (gitdir / "gitdir").write_bytes(b"/no\x00such\n")
    else:
        (gitdir / "commondir").write_bytes(b"../\x00..\n")
    found, line = folder_trust.git_dirs(str(work))
    assert found is None and line.startswith("git:")


def _git(*args, cwd: Path) -> None:
    subprocess.run(
        ["git", *args], cwd=cwd, check=True, capture_output=True,
        env={"GIT_CONFIG_GLOBAL": "/dev/null", "GIT_CONFIG_NOSYSTEM": "1",
             "PATH": os.environ.get("PATH", "/usr/bin:/bin"),
             "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.com",
             "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.com"})


@POSIX
def test_a_real_git_worktree_gets_the_tied_paths_with_one_common_form(tmp_path):
    repo = tmp_path / "repo"
    repo.mkdir()
    (repo / "f.txt").write_text("x\n")
    _git("init", "-q", cwd=repo)
    _git("add", ".", cwd=repo)
    _git("commit", "-q", "-m", "one", cwd=repo)
    linked = tmp_path / "linked"
    _git("worktree", "add", "-q", str(linked), cwd=repo)
    sub = linked / "sub"
    sub.mkdir()
    found, line = folder_trust.git_dirs(str(sub))
    assert found is not None
    assert found.dotgit[-1] == str((linked / ".git").resolve())
    assert found.common == (str((repo / ".git").resolve()),)
    assert all(".." not in Path(form).parts
               for form in (*found.dotgit, *found.gitdir, *found.common))
    assert "git: reads" in line


def _git_found() -> tuple[int, int] | None:
    """The first two numbers of the version of the git on PATH, or None when it can't say."""
    try:
        done = subprocess.run(["git", "version"], capture_output=True, text=True, timeout=30)
    except (OSError, subprocess.SubprocessError):
        return None
    found = re.search(r"(\d+)\.(\d+)", done.stdout)
    return (int(found[1]), int(found[2])) if done.returncode == 0 and found else None


#: The first git with `worktree add --relative-paths`.
RELATIVE_PATHS_FROM = (2, 48)
GIT_FOUND = _git_found()
#: Skipped under an older git on Linux, but never on GitHub's Linux runners, which are
#: where the test is known to run: there an older git fails it. Read at import, since the
#: test fence takes `GITHUB_ACTIONS` out of the environment a test sees.
NEEDS_RELATIVE_PATHS = pytest.mark.skipif(
    sys.platform.startswith("linux") and os.environ.get("GITHUB_ACTIONS") != "true"
    and (GIT_FOUND is None or GIT_FOUND < RELATIVE_PATHS_FROM),
    reason="needs git 2.48 or later for `worktree add --relative-paths`; the git found is "
           + (".".join(map(str, GIT_FOUND)) if GIT_FOUND else "none"))


@POSIX
@NEEDS_RELATIVE_PATHS
@pytest.mark.usefixtures("needs_symlinks")
def test_a_relative_paths_worktree_opened_through_a_symlink_gets_rules(tmp_path):
    base = tmp_path / "with space"
    repo = base / "repo"
    repo.mkdir(parents=True)
    (repo / "f.txt").write_text("x\n")
    _git("init", "-q", cwd=repo)
    _git("add", ".", cwd=repo)
    _git("commit", "-q", "-m", "one", cwd=repo)
    linked = base / "wt-rel"
    _git("worktree", "add", "-q", "--relative-paths", str(linked), cwd=repo)
    assert (linked / ".git").read_text().startswith("gitdir: ../")
    other = tmp_path / "other"
    other.mkdir()
    link = other / "wtlink"
    link.symlink_to(linked, target_is_directory=True)
    found, line = folder_trust.git_dirs(str(link))
    assert found is not None
    assert found.dotgit[-1] == str((linked / ".git").resolve())
    assert found.gitdir[-1] == str(
        (repo / ".git" / "worktrees" / "wt-rel").resolve())
    assert found.common == (str((repo / ".git").resolve()),)
    assert all(".." not in Path(form).parts
               for form in (*found.dotgit, *found.gitdir, *found.common))
    assert "git: reads" in line


@POSIX
@pytest.mark.usefixtures("needs_symlinks")
def test_a_symlink_to_a_worktree_subfolder_gets_the_tied_git_paths(tmp_path):
    work, gitdir, common = linked_worktree(tmp_path)
    sub = work / "sub"
    sub.mkdir()
    other = tmp_path / "other"
    other.mkdir()
    link = other / "sublink"
    link.symlink_to(sub, target_is_directory=True)
    found, line = folder_trust.git_dirs(str(link))
    assert found is not None
    assert found.dotgit[-1] == str((work / ".git").resolve())
    assert found.gitdir[-1] == str(gitdir.resolve())
    assert found.common[-1] == str(common.resolve())
    assert "git: reads" in line


@POSIX
@pytest.mark.usefixtures("needs_symlinks")
@pytest.mark.parametrize("host_shape", ["plain", "worktree"])
def test_a_symlink_under_another_git_root_gets_the_physical_worktree(
        tmp_path, host_shape):
    work, gitdir, common = linked_worktree(tmp_path / "a", name="wt-a")
    sub = work / "sub"
    sub.mkdir()
    if host_shape == "plain":
        host = tmp_path / "plainhome"
        (host / ".git").mkdir(parents=True)
    else:
        host, _, _ = linked_worktree(tmp_path / "b", name="wt-b")
    link = host / "sublink"
    link.symlink_to(sub, target_is_directory=True)
    found, line = folder_trust.git_dirs(str(link))
    assert found is not None
    assert found.dotgit[-1] == str((work / ".git").resolve())
    assert found.gitdir[-1] == str(gitdir.resolve())
    assert found.common[-1] == str(common.resolve())
    assert "git: reads" in line


@POSIX
def test_a_space_is_carried_but_no_carriable_dotgit_form_gets_no_rules(tmp_path):
    spaced, _, _ = linked_worktree(tmp_path / "with space")
    found, _ = folder_trust.git_dirs(str(spaced))
    assert found is not None and "with space" in found.dotgit[0]

    bad, _, _ = linked_worktree(tmp_path / "with:colon")
    found, line = folder_trust.git_dirs(str(bad))
    assert found is None and "no form" in line
