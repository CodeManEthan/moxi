"""A project's bookkeeping files: the table's reading, the globs of `paths`, the
version-only reading of a `version_only` path per side, and `checked_lockfiles`."""

from __future__ import annotations

from moxi_rounds import bookkeeping, settings
from moxi_rounds.gitreads import Git

LOCK = """\
version = 1

[[package]]
name = "alpha"
version = "0.1.0"
source = { editable = "packages/alpha" }

[[package]]
name = "beta"
version = "0.2.0"
dependencies = [
    { name = "alpha" },
]
"""

TABLE = """\
[projects.proj-a.bookkeeping]
paths = ["packages/*/CHANGELOG.md", "README.md", ".residue-allow"]
version_only = ["uv.lock", "package-lock.json"]
checked_lockfiles = ["uv.lock"]
"""


def change(git_repo, files: dict[str, str]) -> tuple[str, str]:
    """Commit `files` on main, then the base and head of that one commit."""
    base = git_repo.rev("main")
    for name, text in files.items():
        path = git_repo.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        git_repo.git("add", "--", name)
    git_repo.git("commit", "-q", "-m", "a change")
    return base, git_repo.rev("main")


def ignored(git_repo, base: str, head: str) -> tuple[str, ...]:
    paths = Git(git_repo.root).changed_paths(base, head)
    return bookkeeping.ignored(Git(git_repo.root), settings.load(), "proj-a", paths,
                               base, head)


def test_no_table_reads_every_key_empty_and_leaves_nothing_out(git_repo, write_config):
    write_config("[projects.proj-a]\n")
    base, head = change(git_repo, {"packages/alpha/CHANGELOG.md": "one\n",
                                   "uv.lock": LOCK})
    assert bookkeeping.table(settings.load(), "proj-a") == {
        "paths": [], "version_only": [], "checked_lockfiles": []}
    assert bookkeeping.checked_lockfiles(settings.load(), "proj-a") == ()
    assert ignored(git_repo, base, head) == ()


def test_a_glob_of_paths_leaves_its_paths_out_as_drift_matches_a_glob(
        git_repo, write_config):
    write_config(TABLE)
    base, head = change(git_repo, {"packages/alpha/CHANGELOG.md": "one\n",
                                   "packages/alpha/src/code.py": "x = 1\n",
                                   "docs/README.md": "a nested one\n",
                                   ".residue-allow": "word\n"})
    assert ignored(git_repo, base, head) == (
        ".residue-allow", "docs/README.md", "packages/alpha/CHANGELOG.md")
    assert bookkeeping.checked_lockfiles(settings.load(), "proj-a") == ("uv.lock",)


def test_a_version_only_lockfile_change_is_bookkeeping_on_that_side(
        git_repo, write_config):
    write_config(TABLE)
    change(git_repo, {"uv.lock": LOCK})
    base, head = change(git_repo, {"uv.lock": LOCK.replace('"0.1.0"', '"0.1.1"')
                                   .replace('"0.2.0"', '"0.3.0"')})
    assert ignored(git_repo, base, head) == ("uv.lock",)


def test_a_lockfile_change_with_any_other_line_still_counts(git_repo, write_config):
    write_config(TABLE)
    change(git_repo, {"uv.lock": LOCK})
    base, head = change(git_repo, {"uv.lock": LOCK.replace('"0.1.0"', '"0.1.1"').replace(
        '    { name = "alpha" },\n', '    { name = "alpha" },\n    { name = "gamma" },\n')})
    assert ignored(git_repo, base, head) == ()
    assert not bookkeeping.is_version_only(Git(git_repo.root), "uv.lock", base, head)


def test_a_lockfile_version_only_names_nowhere_counts(git_repo, write_config):
    write_config('[projects.proj-a.bookkeeping]\npaths = ["*.md"]\n')
    change(git_repo, {"uv.lock": LOCK})
    base, head = change(git_repo, {"uv.lock": LOCK.replace('"0.1.0"', '"0.1.1"')})
    assert ignored(git_repo, base, head) == ()
    assert bookkeeping.is_version_only(Git(git_repo.root), "uv.lock", base, head)


def test_package_lock_json_never_reads_version_only(git_repo, write_config):
    write_config(TABLE)
    change(git_repo, {"package-lock.json": '{\n  "version": "1.0.0"\n}\n'})
    base, head = change(git_repo, {"package-lock.json": '{\n  "version": "1.0.1"\n}\n'})
    assert ignored(git_repo, base, head) == ()


def test_a_diff_git_cannot_give_counts(git_repo, write_config):
    write_config(TABLE)
    change(git_repo, {"uv.lock": LOCK})
    _base, head = change(git_repo, {"uv.lock": LOCK.replace('"0.1.0"', '"0.1.1"')})
    missing = "0" * 40
    assert not bookkeeping.is_version_only(Git(git_repo.root), "uv.lock", missing, head)
    assert bookkeeping.ignored(Git(git_repo.root), settings.load(), "proj-a",
                               ["uv.lock"], missing, head) == ()


def test_a_path_git_shows_no_line_for_is_not_version_only(git_repo, write_config):
    write_config(TABLE)
    base = git_repo.rev("main")
    git_repo.git("update-index", "--chmod=+x", "README")
    git_repo.git("commit", "-q", "-m", "mode only")
    head = git_repo.rev("main")
    assert not bookkeeping.is_version_only(Git(git_repo.root), "README", base, head)


def test_a_diff_that_is_not_utf_8_is_not_version_only(git_repo, write_config):
    write_config(TABLE)
    path = git_repo.root / "uv.lock"
    found = []
    for version in (b"0.1.0", b"0.1.\xe9"):
        path.write_bytes(b'version = "' + version + b'"\n')
        git_repo.git("add", "--", "uv.lock")
        git_repo.git("commit", "-q", "-m", "a change")
        found.append(git_repo.rev("main"))
    base, head = found
    assert not bookkeeping.is_version_only(Git(git_repo.root), "uv.lock", base, head)
    assert ignored(git_repo, base, head) == ()
