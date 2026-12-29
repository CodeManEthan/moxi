"""Landing: what a cloud session pushed to an export's repo, written into the row's notes
folder on this machine, the waiting items it leaves, and the snapshot cycle's step."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest

from moxi import times
from moxi_notes import export, export_state, land, snapshot

from export_kit import commit_notes, row, set_row, world
from gate_kit import notes_repo, sh, token, tree, write
from notes_kit import configure, git_env, moxi_cmd, no_projects

posix = pytest.mark.skipif(sys.platform == "win32",
                           reason="the clean filter's wrapper runs through POSIX sh; the "
                                  "Windows run is owed")


@pytest.fixture(autouse=True)
def _git(tmp_path, monkeypatch):
    git_env(tmp_path, monkeypatch)
    no_projects(monkeypatch)


def exported_world(tmp_path, files=None):
    """The notes repo, row `api` exported and pushed: (notes root, origin)."""
    root, origin, _ = world(tmp_path, files or {"work/api/plan.md": "the plan\n",
                                                "work/api/log.md": "the log\n"})
    ran = export.run(row("api"))
    assert ran.state == "done", ran.reason
    return root, origin


class Session:
    """A cloud session's clone of the export, on its own branch."""

    def __init__(self, tmp_path: Path, origin: Path, ident: str, *, start: str = "main"):
        self.branch = f"notes-cloud/{ident}"
        self.dir = tmp_path / "sessions" / ident
        self.dir.parent.mkdir(parents=True, exist_ok=True)
        sh(tmp_path, "clone", "-q", str(origin), str(self.dir))
        sh(self.dir, "checkout", "-q", "-b", self.branch, f"origin/{start}")

    def write(self, path: str, text: str) -> None:
        write(self.dir, path, text)

    def delete(self, path: str) -> None:
        (self.dir / path).unlink()

    def push(self, message: str = "notes from a session") -> str:
        sh(self.dir, "add", "-A")
        sh(self.dir, "commit", "-q", "-m", message)
        sh(self.dir, "push", "-q", "origin", self.branch)
        return sh(self.dir, "rev-parse", "HEAD").stdout.strip()


def landed(**kw):
    return land.land(row("api"), **kw)


def crafted_push(s: Session, files: dict[str, str]) -> str:
    """Push on the session's branch a commit of its `HEAD`'s tree with `files` added,
    built with `git mktree`, which takes names (`..`, `.git`) git's own commands won't
    write; the commit."""
    d = s.dir
    flat = {}
    for line in sh(d, "ls-tree", "-r", "HEAD").stdout.splitlines():
        meta, path = line.split("\t", 1)
        mode, _, sha = meta.split()
        flat[path] = (mode, sha)
    for path, text in files.items():
        sha = sh(d, "hash-object", "-w", "--stdin", stdin_data=text).stdout.strip()
        flat[path] = ("100644", sha)

    def build(entries: dict) -> str:
        lines, groups = [], {}
        for parts, (mode, sha) in entries.items():
            if len(parts) == 1:
                lines.append(f"{mode} blob {sha}\t{parts[0]}")
            else:
                groups.setdefault(parts[0], {})[parts[1:]] = (mode, sha)
        for name, sub in groups.items():
            lines.append(f"040000 tree {build(sub)}\t{name}")
        return sh(d, "mktree", "-z", stdin_data="\0".join(lines) + "\0").stdout.strip()

    top = build({tuple(p.split("/")): v for p, v in flat.items()})
    commit = sh(d, "commit-tree", top, "-p", "HEAD", "-m", "a crafted tree").stdout.strip()
    sh(d, "update-ref", f"refs/heads/{s.branch}", commit)
    sh(d, "push", "-q", "origin", s.branch)
    return commit


def fetched_unchecked(s: Session) -> None:
    """Fetch the session's branch into the row's clone where landing fetches it, without
    git checking its objects, as a clone that already holds them is."""
    sh(Path(row("api").clone), "fetch", "-q", "--refmap=", "origin",
       f"+refs/heads/{s.branch}:{land.FETCH_PREFIX}{s.branch}")


ESCAPES = {"notes/../escaped.md": "escaped\n",
           "notes/../../.git/hooks/pre-commit": "#!/bin/sh\necho escaped\n",
           "notes/.git/config": "[core]\n\tfsmonitor = echo\n",
           "notes/sub/.GIT/config": "[core]\n",
           "notes/git~1/config": "[core]\n",
           "notes/sub/.git./x.md": "x\n"}


def nothing_escaped(root: Path) -> None:
    assert not (root / "work/escaped.md").exists()
    assert not (root / ".git/hooks/pre-commit").exists()
    assert not (root / "work/api/.git").exists()
    assert not (root / "work/api/sub").exists()
    assert not (root / "work/api/git~1").exists()


# -- writes in place --------------------------------------------------------------------

def test_a_new_and_a_changed_note_land_in_place_and_the_tip_is_marked(tmp_path):
    root, origin = exported_world(tmp_path)
    s = Session(tmp_path, origin, "20261127t0107-3fa2c1")
    s.write("notes/plan.md", "the plan, edited in the cloud\n")
    s.write("notes/new/idea.md", "an idea\n")
    tip = s.push()
    result = landed()
    assert result.state == "done", result.lines
    assert result.lines[0] == ("landed api from notes-cloud/20261127t0107-3fa2c1: "
                               "2 written, 0 deleted, 0 waiting")
    assert (root / "work/api/plan.md").read_text() == "the plan, edited in the cloud\n"
    assert (root / "work/api/new/idea.md").read_text() == "an idea\n"
    state = export_state.read("api")
    assert state["landed"] == {s.branch: tip} and state["tips"] == [tip]
    clone = Path(row("api").clone)
    assert sh(clone, "for-each-ref", "--format=%(refname)", "refs/remotes/").stdout.split() \
        == ["refs/remotes/origin/main"]
    assert export.run(row("api")).state in ("done", "clean")
    again = landed()
    assert (again.state, again.branches) == ("clean", [])


def test_a_session_deletion_of_an_unchanged_note_deletes_it(tmp_path):
    root, origin = exported_world(tmp_path)
    s = Session(tmp_path, origin, "a1")
    s.delete("notes/log.md")
    s.push()
    result = landed()
    assert result.branches[0].deleted == ["work/api/log.md"]
    assert not (root / "work/api/log.md").exists()


def test_a_path_outside_notes_is_left_out_and_counted(tmp_path):
    root, origin = exported_world(tmp_path)
    s = Session(tmp_path, origin, "a2")
    s.write("stray.md", "outside\n")
    s.write("notes/plan.md", "edited\n")
    s.push()
    result = landed()
    assert result.lines[0].endswith("1 written, 0 deleted, 0 waiting, 1 left out")
    assert "  left out: stray.md (notes/outside-notes)" in result.lines
    assert not (root / "work/api/stray.md").exists()


def test_a_session_path_with_a_dotdot_or_dotgit_part_is_left_out(tmp_path):
    root, origin = exported_world(tmp_path)
    s = Session(tmp_path, origin, "e1")
    crafted_push(s, {**ESCAPES, "notes/plan.md": "edited\n"})
    fetched_unchecked(s)
    result = landed()
    assert result.state == "done", result.lines
    one = result.branches[0]
    assert one.written == ["work/api/plan.md"]
    assert sorted(one.left_out) == sorted((p, land.UNSAFE) for p in ESCAPES)
    assert "  left out: notes/../escaped.md (notes/unsafe-path)" in result.lines
    nothing_escaped(root)


def test_git_refuses_to_fetch_a_branch_with_a_dotdot_part_and_the_others_still_land(
        tmp_path):
    root, origin = exported_world(tmp_path)
    bad = Session(tmp_path, origin, "e2")
    crafted_push(bad, ESCAPES)
    good = Session(tmp_path, origin, "e3")
    good.write("notes/plan.md", "from the good session\n")
    good.push()
    result = landed()
    assert result.state == "failed"
    failed = [b for b in result.branches if b.state == "failed"]
    assert [b.branch for b in failed] == [bad.branch]
    assert failed[0].line.startswith(
        f"land api: failed: {bad.branch}: git fetch: error: object ")
    assert ": hasDot" in failed[0].line
    assert (root / "work/api/plan.md").read_text() == "from the good session\n"
    nothing_escaped(root)
    assert_land_record("Notes could not fetch some branches that cloud sessions pushed, "
                       "so their notes have not landed")
    assert bad.branch not in export_state.read("api")["landed"]
    sh(origin, "update-ref", "-d", f"refs/heads/{bad.branch}")
    assert landed().state == "clean"
    assert "land.api" not in records()


def test_a_translated_git_fsck_line_keeps_its_cause():
    sha = "1" * 40
    done = subprocess.CompletedProcess(
        ["git", "fetch"], 1, stderr=(
            f"Fehler: Objekt {sha}: hasDotdot: enthält '..'\n"
            "Schwerwiegend: index-pack fehlgeschlagen\n"))
    assert land._remote_line(done) == (
        f"Fehler: Objekt {sha}: hasDotdot: enthält '..'")


@pytest.mark.parametrize("error, fatal", [
    ("error", "fatal: index-pack failed"),
    ("Fehler", "Schwerwiegend: index-pack fehlgeschlagen")])
def test_any_fsck_id_keeps_its_cause_in_any_locale(error, fatal):
    sha = "2" * 64
    cause = f"{error}: object {sha}: duplicateEntries: contains duplicate file entries"
    done = subprocess.CompletedProcess(["git", "fetch"], 1, stderr=f"{cause}\n{fatal}\n")
    assert land._remote_line(done) == cause


def duplicate_push(s: Session) -> None:
    """Push on the session's branch a commit whose top tree holds one entry twice."""
    d = s.dir
    entries = sh(d, "ls-tree", "HEAD").stdout.splitlines()
    top = sh(d, "mktree", stdin_data="\n".join([*entries, entries[0]]) + "\n").stdout.strip()
    commit = sh(d, "commit-tree", top, "-p", "HEAD", "-m", "a doubled entry").stdout.strip()
    sh(d, "update-ref", f"refs/heads/{s.branch}", commit)
    sh(d, "push", "-q", "origin", s.branch)


def git_translates(locale: str) -> bool:
    done = subprocess.run(["git", "show-ref", "--verify", "refs/heads/none"],
                          capture_output=True, text=True, timeout=30,
                          env={**os.environ, "LC_ALL": locale})
    return not done.stderr.startswith("fatal:")


@pytest.mark.parametrize("locale", ["C", "de_AT.UTF-8"])
def test_a_branch_refused_for_a_non_dot_fsck_id_names_it_in_any_locale(
        tmp_path, monkeypatch, locale):
    if locale != "C" and not git_translates(locale):
        pytest.skip(f"git here prints no {locale} messages")
    root, origin = exported_world(tmp_path)
    bad = Session(tmp_path, origin, "d1")
    duplicate_push(bad)
    good = Session(tmp_path, origin, "d2")
    good.write("notes/plan.md", "from the good session\n")
    good.push()
    monkeypatch.setenv("LC_ALL", locale)
    result = landed()
    assert result.state == "failed"
    failed = [b for b in result.branches if b.state == "failed"]
    assert [b.branch for b in failed] == [bad.branch]
    assert ": duplicateEntries: " in failed[0].line
    assert (root / "work/api/plan.md").read_text() == "from the good session\n"


def test_a_target_outside_the_rows_notes_fails_the_branch_and_writes_nothing(
        tmp_path, monkeypatch):
    root, origin = exported_world(tmp_path)
    s = Session(tmp_path, origin, "e4")
    crafted_push(s, {"notes/../escaped.md": "escaped\n"})
    fetched_unchecked(s)
    monkeypatch.setattr(land, "unsafe_path", lambda path: False)
    result = landed(windows=False)
    assert result.state == "failed"
    assert result.branches[0].reason.endswith("escaped.md: outside the row's folder")
    assert not (root / "work/escaped.md").exists()


@pytest.mark.parametrize("name", [".git", ".GIT", ".Git", ".git.", ".git ", ".git. .",
                                  "git~1", "GIT~1", ".git::$INDEX_ALLOCATION",
                                  ".g\u200cit", "\ufeff.git"])
def test_each_spelling_of_dotgit_is_unsafe(name):
    assert land.is_dotgit(name)
    assert land.unsafe_path(f"a/{name}/b")


@pytest.mark.parametrize("path", ["a/.github/x.md", ".gitignore", "git/x", ".gitkeep",
                                  "a/git~2/x", "..md", "a.b/c"])
def test_names_like_dotgit_are_safe(path):
    assert not land.unsafe_path(path)


@pytest.mark.parametrize("path", ["a//b", "./a", "a/..", "a/./b", ""])
def test_an_empty_dot_or_dotdot_part_is_unsafe(path):
    assert land.unsafe_path(path)


def test_a_later_push_on_the_same_branch_lands_only_what_is_new(tmp_path):
    root, origin = exported_world(tmp_path)
    s = Session(tmp_path, origin, "a3")
    s.write("notes/plan.md", "one\n")
    first = s.push()
    landed()
    s.write("notes/log.md", "two\n")
    second = s.push()
    result = landed()
    assert result.branches[0].base == first
    assert result.branches[0].written == ["work/api/log.md"]
    assert export_state.read("api")["landed"][s.branch] == second


def test_a_file_the_machine_already_holds_is_not_written(tmp_path):
    root, origin = exported_world(tmp_path)
    write(root, "work/api/plan.md", "same text\n")
    s = Session(tmp_path, origin, "a4")
    s.write("notes/plan.md", "same text\n")
    s.push()
    result = landed()
    assert result.lines[0].endswith("0 written, 0 deleted, 0 waiting")


# -- changed on the machine -------------------------------------------------------------

def test_a_file_changed_on_both_sides_gets_the_copy_beside_it(tmp_path):
    root, origin = exported_world(tmp_path)
    write(root, "work/api/plan.md", "the plan, edited here\n")
    s = Session(tmp_path, origin, "20261127t0107-3fa2c1")
    s.write("notes/plan.md", "the plan, edited there\n")
    s.push()
    result = landed()
    beside = root / "work/api/plan.cloud-20261127t0107-3fa2c1.md"
    assert (root / "work/api/plan.md").read_text() == "the plan, edited here\n"
    assert beside.read_text() == "the plan, edited there\n"
    assert result.lines[0].endswith("0 written, 0 deleted, 1 waiting")
    items = land.waiting("api")
    assert [(i["kind"], i["path"], i["original"]) for i in items] == [
        ("conflict", "work/api/plan.cloud-20261127t0107-3fa2c1.md", "work/api/plan.md")]
    beside.unlink()
    assert land.waiting("api") == []


def test_a_name_with_no_dot_gets_the_tag_at_its_end(tmp_path):
    assert land.beside_name("Makefile", "x1") == "Makefile.cloud-x1"
    assert land.beside_name(".env", "x1") == ".env.cloud-x1"
    assert land.beside_name("a.tar.gz", "x1") == "a.tar.cloud-x1.gz"
    assert land.numbered("a.cloud-x1.md", 2) == "a.cloud-x1-2.md"


def test_a_repeat_conflict_replaces_its_untouched_copy_and_moves_on_from_an_edited_one(
        tmp_path):
    root, origin = exported_world(tmp_path)
    write(root, "work/api/plan.md", "here\n")
    s = Session(tmp_path, origin, "b1")
    s.write("notes/plan.md", "there 1\n")
    s.push()
    landed()
    beside = root / "work/api/plan.cloud-b1.md"
    s.write("notes/plan.md", "there 2\n")
    s.push()
    landed()
    assert beside.read_text() == "there 2\n"
    assert len(land.waiting("api")) == 1
    beside.write_text("there 2, merged by hand halfway\n")
    s.write("notes/plan.md", "there 3\n")
    s.push()
    landed()
    assert beside.read_text() == "there 2, merged by hand halfway\n"
    assert (root / "work/api/plan.cloud-b1-2.md").read_text() == "there 3\n"
    assert sorted(i["path"] for i in land.waiting("api")) == [
        "work/api/plan.cloud-b1-2.md", "work/api/plan.cloud-b1.md"]


def test_a_session_deletion_of_a_note_changed_here_leaves_it_waiting(tmp_path):
    root, origin = exported_world(tmp_path)
    write(root, "work/api/log.md", "the log, kept here\n")
    s = Session(tmp_path, origin, "b2")
    s.delete("notes/log.md")
    s.push()
    landed()
    assert (root / "work/api/log.md").read_text() == "the log, kept here\n"
    items = land.waiting("api")
    assert [(i["kind"], i["path"]) for i in items] == [("deleted", "work/api/log.md")]
    (root / "work/api/log.md").unlink()
    assert land.waiting("api") == []


def test_two_branches_changing_one_file_land_oldest_first(tmp_path, monkeypatch):
    root, origin = exported_world(tmp_path)
    late = Session(tmp_path, origin, "c-late")
    early = Session(tmp_path, origin, "c-early")
    monkeypatch.setenv("GIT_COMMITTER_DATE", "2026-11-27T01:00:00Z")
    early.write("notes/plan.md", "early\n")
    early.push()
    monkeypatch.setenv("GIT_COMMITTER_DATE", "2026-11-27T02:00:00Z")
    late.write("notes/plan.md", "late\n")
    late.push()
    result = landed()
    assert [b.branch for b in result.branches] == ["notes-cloud/c-early", "notes-cloud/c-late"]
    assert (root / "work/api/plan.md").read_text() == "early\n"
    assert (root / "work/api/plan.cloud-c-late.md").read_text() == "late\n"


def test_a_target_changed_between_the_check_and_the_rename_counts_as_changed(
        tmp_path, monkeypatch):
    root, origin = exported_world(tmp_path)
    s = Session(tmp_path, origin, "d1")
    s.write("notes/plan.md", "there\n")
    s.push()
    real = land.Machine.checkout_bytes

    def racing(self, rel, blob):
        if rel == "work/api/plan.md":
            write(root, rel, "edited at the last moment\n")
        return real(self, rel, blob)

    monkeypatch.setattr(land.Machine, "checkout_bytes", racing)
    landed()
    assert (root / "work/api/plan.md").read_text() == "edited at the last moment\n"
    assert (root / "work/api/plan.cloud-d1.md").read_text() == "there\n"
    assert not [p for p in (root / "work/api").iterdir() if p.name.endswith(".tmp")]


# -- the base ---------------------------------------------------------------------------

def test_a_branch_whose_base_is_not_this_export_is_skipped_until_its_tip_moves(tmp_path):
    root, origin = exported_world(tmp_path)
    stray = tmp_path / "stray"
    sh(tmp_path, "init", "-q", str(stray))
    sh(stray, "checkout", "-q", "-b", "notes-cloud/e1")
    write(stray, "notes/plan.md", "from elsewhere\n")
    sh(stray, "add", "-A")
    sh(stray, "commit", "-q", "-m", "elsewhere")
    sh(stray, "push", "-q", str(origin), "notes-cloud/e1")
    result = landed()
    assert result.lines == ["land api: skipped notes-cloud/e1: its base is not from this "
                            "export"]
    assert (root / "work/api/plan.md").read_text() == "the plan\n"
    assert landed().branches == []
    code, out, err = moxi_cmd("notes", "export", "land", "api", "notes-cloud/e1", "--apply")
    assert code == 3, out + err


# -- paths landing won't write in place -------------------------------------------------

def test_a_path_in_a_nested_rows_dir_is_moved(tmp_path):
    root, origin = exported_world(tmp_path, {"work/api/plan.md": "plan\n",
                                             "work/api/sub/x.md": "nested\n"})
    from export_kit import origin_and_clone

    _, sub_clone = origin_and_clone(tmp_path, "sub")
    set_row("sub", folder="work/api/sub", clone=str(sub_clone))
    s = Session(tmp_path, origin, "f1")
    s.write("notes/sub/x.md", "written into the nested folder\n")
    s.push()
    result = landed()
    assert (root / "work/api/sub/x.md").read_text() == "nested\n"
    assert (root / "work/api/cloud-f1/sub/x.md").read_text() == \
        "written into the nested folder\n"
    assert [(w["kind"], w["path"]) for w in result.branches[0].waiting] == [
        ("moved", "work/api/cloud-f1/sub/x.md")]


@pytest.mark.skipif(sys.platform == "win32", reason="a symlink needs a privilege there")
def test_a_path_through_a_link_is_moved_and_nothing_is_written_through_it(tmp_path):
    root, origin = exported_world(tmp_path)
    outside = tmp_path / "outside"
    outside.mkdir()
    os.symlink(outside, root / "work/api/linked")
    s = Session(tmp_path, origin, "f2")
    s.write("notes/linked/x.md", "through a link\n")
    s.push()
    landed()
    assert list(outside.iterdir()) == []
    assert (root / "work/api/cloud-f2/linked/x.md").read_text() == "through a link\n"


def test_a_name_this_system_cant_hold_is_moved_with_its_characters_replaced(tmp_path):
    root, origin = exported_world(tmp_path)
    s = Session(tmp_path, origin, "f3")
    s.write("notes/a_b.md", "plain\n")
    s.push()
    machine_says = land.land(row("api"), windows=True)
    assert machine_says.state == "done"
    assert land.safe_part("a:b?.md", windows=True) == "a_b_.md"
    assert land.safe_part("con.md", windows=True) == "_con.md"
    assert land.safe_part("trail.", windows=True) == "trail_"
    assert land.safe_part("a:b", windows=False) == "a:b"


def test_a_windows_name_from_a_session_goes_under_cloud_id(tmp_path, monkeypatch):
    root, origin = exported_world(tmp_path)
    s = Session(tmp_path, origin, "f4")
    s.write("notes/what.md", "plain\n")
    s.push()
    monkeypatch.setattr(export, "windows_refuses", lambda path: path == "what.md")
    landed(windows=True)
    assert not (root / "work/api/what.md").exists()
    assert (root / "work/api/cloud-f4/what.md").read_text() == "plain\n"


# -- line endings and redaction ---------------------------------------------------------

def bytes_world(tmp_path, data: bytes):
    """`exported_world` with `work/api/plan.md` committed as `data`, byte for byte."""
    root, origin, _ = world(tmp_path, {"work/api/log.md": "the log\n"})
    (root / "work/api/plan.md").write_bytes(data)
    commit_notes(root)
    assert subprocess.run(["git", "cat-file", "blob", "HEAD:work/api/plan.md"], cwd=root,
                          capture_output=True, check=True).stdout == data
    ran = export.run(row("api"))
    assert ran.state == "done", ran.reason
    return root, origin


def test_a_crlf_checkout_under_autocrlf_reads_unchanged_and_lands_in_crlf(tmp_path):
    root, origin = bytes_world(tmp_path, b"the plan\n")
    sh(root, "config", "core.autocrlf", "true")
    (root / "work/api/plan.md").write_bytes(b"the plan\r\n")
    s = Session(tmp_path, origin, "g1")
    (s.dir / "notes/plan.md").write_bytes(b"the plan\nand more\n")
    s.push()
    result = landed()
    assert result.branches[0].written == ["work/api/plan.md"]
    assert (root / "work/api/plan.md").read_bytes() == b"the plan\r\nand more\r\n"


def test_a_crlf_note_committed_before_autocrlf_was_set_reads_unchanged(tmp_path):
    root, origin = bytes_world(tmp_path, b"the plan\r\n")
    sh(root, "config", "core.autocrlf", "true")
    s = Session(tmp_path, origin, "g2")
    assert (s.dir / "notes/plan.md").read_bytes() == b"the plan\r\n"
    (s.dir / "notes/plan.md").write_bytes(b"the plan\r\nand more\r\n")
    s.push()
    result = landed()
    assert result.state == "done", result.lines
    assert result.branches[0].written == ["work/api/plan.md"]
    assert result.branches[0].waiting == []
    assert (root / "work/api/plan.md").read_bytes() == b"the plan\r\nand more\r\n"


def test_a_crlf_note_that_already_holds_the_sessions_copy_is_left(tmp_path):
    root, origin = bytes_world(tmp_path, b"the plan\r\n")
    sh(root, "config", "core.autocrlf", "true")
    (root / "work/api/plan.md").write_bytes(b"the plan\r\nand more\r\n")
    s = Session(tmp_path, origin, "g3")
    (s.dir / "notes/plan.md").write_bytes(b"the plan\r\nand more\r\n")
    s.push()
    result = landed()
    assert result.lines[0].endswith("0 written, 0 deleted, 0 waiting"), result.lines


@posix
def test_under_redact_a_secret_only_on_disk_reads_as_changed(tmp_path):
    from moxi_notes import filter as notes_filter

    root = notes_repo("notes/secret-gate")
    configure(action="redact")
    notes_filter.install(root)
    write(root, "work/api/plan.md", "intro\nkey = " + token() + "\n")
    commit_notes(root)
    committed = sh(root, "show", "HEAD:work/api/plan.md").stdout
    assert token() not in committed
    from export_kit import origin_and_clone

    origin, clone = origin_and_clone(tmp_path)
    set_row("api", folder="work/api", clone=str(clone))
    assert export.run(row("api")).state == "done"
    s = Session(tmp_path, origin, "g2")
    s.write("notes/plan.md", committed + "a line from the session\n")
    s.push()
    landed()
    assert token() in (root / "work/api/plan.md").read_text()
    assert (root / "work/api/plan.cloud-g2.md").exists()


# -- temporary files --------------------------------------------------------------------

def test_a_snapshot_never_commits_a_landing_temporary_file(tmp_path):
    from gate_kit import snapshot as snapshot_pass

    root, _ = exported_world(tmp_path)
    write(root, "work/api/.plan.md.moxi-land-0a1b2c.tmp", "half written\n")
    write(root, "work/api/.plan.md.moxi-land-0a1b2c.tmp.0a1b2c3d.tmp", "half\n")
    write(root, "work/api/real.md", "a real note\n")
    result = snapshot_pass(root)
    assert result.status == "committed"
    assert "work/api/real.md" in tree(root)
    assert not [p for p in tree(root) if "moxi-land" in p]
    assert ("work/api/.plan.md.moxi-land-0a1b2c.tmp", "landing's temporary file") in [
        (p, why.removeprefix("dropped: ")) for p, why in result.left]


def test_a_temporary_file_a_cut_off_landing_left_is_removed_at_the_next(tmp_path):
    root, origin = exported_world(tmp_path)
    left = write(root, "work/api/.plan.md.moxi-land-abcdef.tmp", "cut off\n")
    inner = write(root, "work/api/..plan.md.moxi-land-abcdef.tmp.0123abcd.tmp", "cut\n")
    export_state.update("api", temps=["work/api/.plan.md.moxi-land-abcdef.tmp"])
    landed()
    assert not left.exists() and not inner.exists()
    assert export_state.read("api")["temps"] == []


# -- failures ---------------------------------------------------------------------------

def test_a_failed_fetch_leaves_a_record_the_next_landing_clears(tmp_path):
    root, origin = exported_world(tmp_path)
    moved = origin.with_name("gone.git")
    origin.rename(moved)
    result = landed()
    assert result.state == "failed" and result.lines[0].startswith("land api: failed: ")
    assert_land_record("Landing the notes that cloud sessions pushed failed")
    moved.rename(origin)
    assert landed().state == "clean"
    assert "land.api" not in records()


def records() -> dict:
    import json

    import moxi.paths

    path = moxi.paths.Layout("notes").state_dir() / "doctor.json"
    return json.loads(path.read_text()) if path.exists() else {}


def assert_land_record(problem: str) -> None:
    """The landing's record of row api says `problem`, with the dry run as its command."""
    from moxi.terminal import pasted_line

    record = records()["land.api"]
    words = "See what landing would do, then run it again with --apply to land"
    command = ["moxi", "notes", "export", "land", "api"]
    assert record["text"].startswith("landing api's cloud session branches failed: ")
    assert record["problem"] == problem
    assert (record["fix_words"], record["fix_command"]) == (words, command)
    assert record["fix"] == f"{words}. Run: {pasted_line(command)}"


def test_a_busy_row_is_left_for_the_next_pass(tmp_path):
    from moxi import files

    exported_world(tmp_path)
    with files.lock(export_state.lock_file("api"), timeout_s=0):
        assert landed().state == "busy"


# -- the snapshot cycle -----------------------------------------------------------------

def test_the_snapshot_cycle_lands_a_row_at_most_once_in_five_minutes(tmp_path):
    root, origin = exported_world(tmp_path)
    s = Session(tmp_path, origin, "h1")
    s.write("notes/plan.md", "one\n")
    s.push()
    first = land.after_snapshot(now=1_000_000.0)
    assert [lg.state for lg in first] == ["done"]
    export_state.update("api", land_tried=1_000_000.0)
    s.write("notes/plan.md", "two\n")
    s.push()
    assert land.after_snapshot(now=1_000_100.0) == []
    assert (root / "work/api/plan.md").read_text() == "one\n"
    assert [lg.state for lg in land.after_snapshot(now=1_000_301.0)] == ["done"]
    assert (root / "work/api/plan.md").read_text() == "two\n"


def test_auto_land_off_lands_nothing_on_the_cycle(tmp_path):
    _, origin = exported_world(tmp_path)
    configure(export__auto_land=False)
    s = Session(tmp_path, origin, "h2")
    s.write("notes/plan.md", "one\n")
    s.push()
    assert land.after_snapshot() == []


def test_a_snapshot_pass_prints_the_landing_line_after_its_own(tmp_path, capsys):
    root, origin = exported_world(tmp_path)
    s = Session(tmp_path, origin, "h3")
    s.write("notes/plan.md", "from the cloud\n")
    s.push()
    snapshot.main([])
    out = capsys.readouterr().out.splitlines()
    assert "landed api from notes-cloud/h3: 1 written, 0 deleted, 0 waiting" in out
    assert (root / "work/api/plan.md").read_text() == "from the cloud\n"
    snapshot.main([])
    assert "work/api/plan.md" in tree(root)
    assert sh(root, "show", "HEAD:work/api/plan.md").stdout == "from the cloud\n"


def test_the_snapshot_verb_lands_too(tmp_path):
    root, origin = exported_world(tmp_path)
    s = Session(tmp_path, origin, "h4")
    s.write("notes/plan.md", "from the cloud\n")
    s.push()
    code, out, err = moxi_cmd("notes", "snapshot")
    assert "landed api from notes-cloud/h4: 1 written, 0 deleted, 0 waiting" in out, err


# -- the verbs --------------------------------------------------------------------------

def test_land_without_apply_writes_nothing_and_with_apply_lands(tmp_path):
    root, origin = exported_world(tmp_path)
    s = Session(tmp_path, origin, "i1")
    s.write("notes/plan.md", "from the cloud\n")
    s.push()
    code, out, err = moxi_cmd("notes", "export", "land", "api")
    assert code == 0, err
    assert "would land api from notes-cloud/i1: 1 written" in out
    assert (root / "work/api/plan.md").read_text() == "the plan\n"
    assert export_state.read("api")["landed"] == {}
    code, out, err = moxi_cmd("notes", "export", "land", "api", "--apply", "--json")
    assert code == 0, err
    import json

    [one] = json.loads(out)
    assert one["branch"] == "notes-cloud/i1" and one["written"] == ["work/api/plan.md"]
    assert set(one) == {"branch", "tip", "base", "written", "deleted", "waiting",
                        "left_out", "line"}


def test_land_names_any_branch_and_refuses_an_unknown_one(tmp_path):
    root, origin = exported_world(tmp_path)
    s = Session(tmp_path, origin, "unused")
    s.branch = "Agent/Hand_Pushed"
    sh(s.dir, "checkout", "-q", "-b", s.branch)
    s.write("notes/plan.md", "edited\n")
    write(root, "work/api/plan.md", "edited here\n")
    s.push()
    assert landed().branches == []
    code, out, err = moxi_cmd("notes", "export", "land", "api", "Agent/Hand_Pushed",
                              "--apply")
    assert code == 0, out + err
    assert (root / "work/api/plan.cloud-agent-hand-pushed.md").read_text() == "edited\n"
    code, _, err = moxi_cmd("notes", "export", "land", "api", "no/such", "--apply")
    assert code == 3 and "origin has no branch no/such" in err
    code, _, err = moxi_cmd("notes", "export", "land", "nope")
    assert code == 3 and "no export row is named nope" in err


def test_waiting_lists_and_done_clears_by_hand(tmp_path):
    root, origin = exported_world(tmp_path)
    write(root, "work/api/plan.md", "here\n")
    s = Session(tmp_path, origin, "j1")
    s.write("notes/plan.md", "there\n")
    s.push()
    landed()
    code, out, _ = moxi_cmd("notes", "export", "waiting")
    assert code == 0
    assert "api  conflict  work/api/plan.cloud-j1.md  from notes-cloud/j1" in out
    assert "beside work/api/plan.md: merge the session's copy" in out
    code, out, err = moxi_cmd("notes", "export", "waiting", "api", "--done",
                              "plan.cloud-j1.md")
    assert code == 0, err
    assert land.waiting("api") == []
    assert (root / "work/api/plan.cloud-j1.md").exists()
    code, _, err = moxi_cmd("notes", "export", "waiting", "api", "--done", "nothing.md")
    assert code == 3


def test_the_doctor_warns_while_items_wait(tmp_path):
    from moxi_notes import doctor

    root, origin = exported_world(tmp_path)
    configure(snapshot__timer=False)
    write(root, "work/api/plan.md", "here\n")
    s = Session(tmp_path, origin, "k1")
    s.write("notes/plan.md", "there\n")
    s.push()
    landed()
    found = {r.name: r for r in doctor.rows()}["exports"]
    assert found.state == "warn", found.detail
    assert "api: 1 waiting from cloud sessions (moxi notes export waiting api)" in found.detail
    assert "export.auto_land is on and snapshot.timer is off" in found.detail
    from moxi.terminal import pasted_line

    timer = pasted_line(["moxi", "config", "set", "notes", "snapshot.timer", "true"])
    assert found.problem == ("Notes from cloud sessions wait for you to look at them. "
                             "Notes from cloud sessions land only while a session runs "
                             "here, because the snapshot timer is off")
    assert found.fix_words == ("List what landing wrote or left for you to look at; also "
                               f"run {timer} to turn the snapshot timer on")
    assert found.fix_command == pasted_line(["moxi", "notes", "export", "waiting"])
    assert found.fix == f"{found.fix_words}. Run: {found.fix_command}"


def test_the_doctors_fix_for_a_failed_landing_is_landing_by_hand(tmp_path):
    from moxi_notes import doctor

    exported_world(tmp_path)
    configure(snapshot__timer=True)
    export_state.update("api", land={"at": "2026-12-06T10:00:00Z", "ok": False,
                                     "line": "failed: origin can't be reached"})
    found = {r.name: r for r in doctor.rows()}["exports"]
    assert found.state == "warn", found.detail
    at = times.moment("2026-12-06T10:00:00Z")
    assert f"api: the last landing, at {at}, ended: failed" in found.detail
    from moxi.terminal import pasted_line

    assert found.problem == "The last landing of notes from cloud sessions did not succeed"
    assert found.fix_words == ("See what landing api would do, then run it again with "
                               "--apply to land")
    assert found.fix_command == pasted_line(["moxi", "notes", "export", "land", "api"])


def test_the_doctor_names_the_timer_when_only_it_keeps_notes_from_landing(tmp_path):
    from moxi.terminal import pasted_line
    from moxi_notes import doctor

    exported_world(tmp_path)
    configure(snapshot__timer=False)
    found = {r.name: r for r in doctor.rows()}["exports"]
    assert found.state == "warn", found.detail
    assert found.detail.startswith("export.auto_land is on and snapshot.timer is off: ")
    assert found.problem == ("Notes from cloud sessions land only while a session runs "
                             "here, because the snapshot timer is off")
    assert found.fix_words == "Turn the snapshot timer on"
    assert found.fix_command == pasted_line(
        ["moxi", "config", "set", "notes", "snapshot.timer", "true"])
