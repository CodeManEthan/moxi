"""The committer: one pass at a time, named paths only, what it leaves out and why, the
prepare step, the paths it hands git, git hooks on its commits, and the push part."""

from __future__ import annotations

import json
import os
import shlex
import shutil
import subprocess
import sys
import time
from pathlib import Path
from types import SimpleNamespace

import pytest

import moxi_repo
from moxi import files
from moxi_dev.testing import need_symlinks
from moxi_repo import api, catchup, cli, committer, gitrun
from tests.conftest import POSIX_ONLY, git, head

pytestmark = POSIX_ONLY

AUTHOR = ("snap-bot", "snap@example.invalid")


def spec(repo: Path, **kw) -> moxi_repo.Spec:
    kw.setdefault("name", "demo/snap")
    kw.setdefault("paths", ("notes",))
    kw.setdefault("author", AUTHOR)
    return moxi_repo.Spec(root=repo, **kw)


def write(repo: Path, name: str, text: str = "a line\n") -> Path:
    path = repo / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


def staged(repo: Path) -> list[str]:
    out = git(repo, "diff", "--cached", "--name-only", "-z").stdout
    return sorted(x for x in out.split("\0") if x)


def in_head(repo: Path) -> list[str]:
    out = git(repo, "ls-tree", "-r", "--name-only", "-z", "HEAD").stdout
    return sorted(x for x in out.split("\0") if x)


def last_files(repo: Path) -> list[str]:
    out = git(repo, "show", "--name-only", "-z", "--format=", "HEAD").stdout
    return sorted(x for x in out.split("\0") if x.strip("\n"))


@pytest.fixture
def clock(monkeypatch):
    """The committer's clock, which a test moves on by hand."""
    now = [time.time()]
    monkeypatch.setattr(committer, "_now", lambda: now[0])
    return now


# -- the git wrapper ------------------------------------------------------------------------

WRAPPER = '''#!{python} -I
import json, os, subprocess, sys
REAL = {real!r}
argv = sys.argv[1:]
data = None
if "--pathspec-from-file=-" in argv:
    data = sys.stdin.buffer.read()
names = ("GIT_LITERAL_PATHSPECS", "GIT_GLOB_PATHSPECS", "GIT_NOGLOB_PATHSPECS",
         "GIT_ICASE_PATHSPECS")
record = {{"argv": argv,
          "stdin": None if data is None else [os.fsdecode(x) for x in data.split(b"\\0") if x],
          "env": {{k: v for k, v in os.environ.items() if k in names}},
          "committer": os.environ.get("MOXI_REPO_COMMITTER"),
          "hook": "GIT_INDEX_FILE" in os.environ or "GIT_EXEC_PATH" in os.environ}}
with open(os.environ["GITWRAP_LOG"], "a", encoding="utf-8") as fh:
    fh.write(json.dumps(record) + "\\n")
if data is None:
    os.execv(REAL, [REAL, *argv])
sys.exit(subprocess.run([REAL, *argv], input=data).returncode)
'''

GLOBAL_OPTIONS = ("--literal-pathspecs", "--glob-pathspecs", "--noglob-pathspecs",
                  "--icase-pathspecs")


@pytest.fixture
def calls(demo, tmp_path, monkeypatch):
    """Put a git first on PATH that logs each call's argv, stdin and pathspec variables;
    return a function that reads (and empties) the log."""
    real = shutil.which("git")
    bin_dir = tmp_path / "wrap"
    bin_dir.mkdir()
    wrapper = bin_dir / "git"
    wrapper.write_text(WRAPPER.format(python=sys.executable, real=real), encoding="utf-8")
    wrapper.chmod(0o755)
    log = tmp_path / "git-calls.log"
    monkeypatch.setenv("GITWRAP_LOG", str(log))
    monkeypatch.setenv("PATH", f"{bin_dir}{os.pathsep}{os.environ['PATH']}")
    monkeypatch.setattr(gitrun, "_local_vars", None)

    def read() -> list[dict]:
        if not log.exists():
            return []
        out = [json.loads(x) for x in log.read_text(encoding="utf-8").splitlines() if x]
        log.unlink()
        return out

    return read


def paths_handed(call: dict) -> list[str]:
    """Every path a call hands git: argv after `--`, and stdin entries."""
    argv = call["argv"]
    out = list(argv[argv.index("--") + 1:]) if "--" in argv else []
    return out + list(call["stdin"] or [])


# -- one at a time ----------------------------------------------------------------------------

STORM = 8
CHILD = """
import json, pathlib, sys
import moxi_repo
root, n, wait = pathlib.Path(sys.argv[1]), sys.argv[2], float(sys.argv[3])
(root / "notes" / ("storm-%s.md" % n)).write_text("# storm %s\\n" % n)
result = moxi_repo.commit(moxi_repo.Spec(
    name="demo/storm", root=root, paths=("notes",),
    author=("snap-bot", "snap@example.invalid")), wait_s=wait)
print(json.dumps(result.as_dict()))
raise SystemExit(result.exit_code)
"""


@pytest.mark.parametrize("wait", [20, 0])
def test_eight_parallel_passes_each_land_or_read_busy_and_none_fails(demo, wait):
    repo = demo.repo()
    (repo / "notes").mkdir()
    procs = [subprocess.Popen([sys.executable, "-c", CHILD, str(repo), str(n), str(wait)],
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
             for n in range(STORM)]
    results = []
    for proc in procs:
        out, err = proc.communicate(timeout=120)
        results.append((proc.returncode, out, err))
    assert all(code == 0 for code, _, _ in results), results
    blob = "\n".join(out + err for _, out, err in results)
    for poison in ("index.lock", "Traceback", "fatal:"):
        assert poison not in blob, blob
    statuses = [json.loads(out)["status"] for _, out, _ in results]
    allowed = {"committed", "clean"} if wait else {"committed", "clean", "busy"}
    assert set(statuses) <= allowed, statuses
    if not wait:
        # The holder commits what the busy ones wrote, or the next pass does.
        moxi_repo.commit(spec(repo, name="demo/storm"))
    assert all(f"notes/storm-{n}.md" in in_head(repo) for n in range(STORM))
    assert staged(repo) == []
    for sha in git(repo, "rev-list", "HEAD").stdout.split():
        assert git(repo, "show", "--name-only", "--format=", sha).stdout.strip()


def test_a_held_lock_is_busy_and_wait_takes_it_once_freed(demo):
    repo = demo.repo()
    write(repo, "notes/a.md")
    lock = repo / ".git" / "moxi-repo" / "lock"
    with files.lock(lock):
        result = moxi_repo.commit(spec(repo))
    assert result.status == "busy" and result.exit_code == 0
    assert staged(repo) == [] and "notes/a.md" not in in_head(repo)
    assert moxi_repo.commit(spec(repo), wait_s=5).status == "committed"


def test_the_committer_lock_waits_again_when_a_timed_acquire_returns_early(
        demo, monkeypatch):
    """The lock retries on a test-owned clock when a timed acquire ends early."""
    now_s = [100.0]
    timeouts = []

    class EarlyGate:
        def acquire(self, *, timeout):
            timeouts.append(timeout)
            now_s[0] += timeout / 2 if len(timeouts) == 1 else timeout
            return False

    where = committer._where(demo.repo())
    key = os.path.abspath(where.own / committer.LOCK)
    monkeypatch.setattr(committer, "time", SimpleNamespace(monotonic=lambda: now_s[0]))
    monkeypatch.setitem(committer._gates, key, EarlyGate())
    with pytest.raises(files.LockTimeout), committer._take(where, 0.2):
        pass
    assert timeouts == pytest.approx([0.2, 0.1])
    assert now_s[0] == pytest.approx(100.2)


# -- what a pass takes ---------------------------------------------------------------------------

def test_cadence_reads_only_this_authors_commits(demo):
    repo = demo.repo()
    write(repo, "notes/a.md")
    assert moxi_repo.commit(spec(repo, min_interval_s=3600)).status == "committed"
    write(repo, "notes/b.md")
    result = moxi_repo.commit(spec(repo, min_interval_s=3600))
    assert result.status == "throttled" and "interval is 3600 s" in result.detail
    # An author whose name is a prefix of that one, or whose email differs only where a
    # regex dot would match, has no commit yet.
    other = moxi_repo.commit(spec(repo, min_interval_s=3600, author=("snap", "snap@example.invalid")))
    assert other.status == "committed"
    write(repo, "notes/c.md")
    dotted = moxi_repo.commit(spec(repo, min_interval_s=3600,
                                   author=("snap-bot", "snap@exampleXinvalid")))
    assert dotted.status == "committed"


def test_named_paths_only(demo):
    repo = demo.repo()
    write(repo, "notes/a.md")
    write(repo, "other.txt")
    result = moxi_repo.commit(spec(repo))
    assert result.status == "committed" and result.files == ("notes/a.md",)
    assert git(repo, "status", "--porcelain").stdout == "?? other.txt\n"
    assert git(repo, "log", "-1", "--format=%an <%ae>|%cn <%ce>|%s").stdout.strip() == (
        "snap-bot <snap@example.invalid>|snap-bot <snap@example.invalid>|demo/snap: 1 path")


def test_a_path_someone_else_staged_waits_and_is_named(demo):
    repo = demo.repo()
    write(repo, "notes/x.md")
    moxi_repo.commit(spec(repo))
    write(repo, "notes/x.md", "someone's work in progress\n")
    git(repo, "add", "notes/x.md")
    write(repo, "notes/y.md")
    result = moxi_repo.commit(spec(repo))
    assert result.status == "committed" and result.files == ("notes/y.md",)
    assert result.left == (("notes/x.md", "staged by someone else"),)
    assert staged(repo) == ["notes/x.md"]
    assert "left out 1: notes/x.md (staged by someone else)" in result.line()


def test_an_oversize_file_and_a_nested_repo_are_left_out(demo):
    repo = demo.repo()
    write(repo, "notes/big.md", "x" * 50)
    write(repo, "notes/small.md", "x\n")
    git(repo / "notes", "init", "-q", "inner")
    write(repo, "notes/inner/f.txt")
    result = moxi_repo.commit(spec(repo, max_bytes=10))
    assert result.status == "committed" and result.files == ("notes/small.md",)
    assert dict(result.left) == {"notes/big.md": "over 10 bytes",
                                 "notes/inner/": "a nested repository"}


def test_a_first_commit_on_an_unborn_branch(demo):
    repo = demo.repo(commit=False)
    write(repo, "notes/a.md")
    result = moxi_repo.commit(spec(repo))
    assert result.status == "committed" and result.files == ("notes/a.md",)
    assert in_head(repo) == ["notes/a.md"]


def test_trailers_are_written_and_parse_as_trailers(demo):
    repo = demo.repo()
    write(repo, "notes/a.md")
    write(repo, "notes/b.md")
    result = moxi_repo.commit(spec(repo, trailers="demo_pieces.committing:trailers",
                                   message="a snapshot of the notes"))
    assert result.status == "committed"
    got = git(repo, "log", "-1", "--format=%s|%(trailers:key=Demo-Paths,valueonly)"
              "|%(trailers:key=Demo-Since,valueonly)").stdout
    assert got.rstrip("\n").split("|") == ["a snapshot of the notes", "2\n", "no"]


# -- prepare --------------------------------------------------------------------------------------

def test_prepare_sees_our_changes_with_their_blobs_and_drops_a_plain_path(demo, monkeypatch):
    repo = demo.repo()
    write(repo, "notes/keep.md")
    write(repo, "notes/key.txt", "a secret\n")
    log = demo.tmp / "prepare.log"
    monkeypatch.setenv("DEMO_PREPARE_LOG", str(log))
    monkeypatch.setenv("DEMO_DROP", "notes/key.txt")
    result = moxi_repo.commit(spec(repo, prepare="demo_pieces.committing:prepare"))
    assert result.status == "committed" and result.files == ("notes/keep.md",)
    assert result.left == (("notes/key.txt", "dropped: demo says so"),)
    assert "left out 1: notes/key.txt (dropped: demo says so)" in result.line()
    [seen] = [json.loads(x) for x in log.read_text().splitlines()]
    blob = git(repo, "hash-object", "notes/keep.md").stdout.strip()
    assert ["A", "notes/keep.md", None, blob] in seen["changes"]
    assert seen["spec"] == "demo/snap" and seen["root"] == str(repo)
    assert staged(repo) == []
    assert git(repo, "status", "--porcelain").stdout == "?? notes/key.txt\n"


def test_a_dropped_rename_is_dropped_whole(demo):
    repo = demo.repo()
    write(repo, "notes/old.md", "the same text, long enough to pair as a rename\n")
    moxi_repo.commit(spec(repo))
    (repo / "notes/old.md").rename(repo / "notes/new.md")
    seen = []

    def prepare(ctx):
        seen.extend(ctx.changes)
        return moxi_repo.Prepared(drop=[("notes/new.md", "no")])

    result = moxi_repo.commit(spec(repo, prepare=prepare))
    assert [(c.status, c.path, c.old_path) for c in seen] == [
        ("R", "notes/new.md", "notes/old.md")]
    assert result.status == "clean"
    assert dict(result.left) == {"notes/new.md": "dropped: no",
                                 "notes/old.md": "dropped with its rename to notes/new.md: no"}
    assert staged(repo) == [] and "notes/old.md" in in_head(repo)


def test_dropping_an_added_file_holds_back_every_deletion(demo):
    repo = demo.repo()
    write(repo, "notes/gone.md", "one text\n")
    write(repo, "notes/edit.md", "two\n")
    moxi_repo.commit(spec(repo))
    (repo / "notes/gone.md").unlink()
    write(repo, "notes/edit.md", "two, edited\n")
    write(repo, "notes/fresh.md", "an unrelated new file\n")
    result = moxi_repo.commit(spec(repo, prepare=lambda ctx: moxi_repo.Prepared(
        drop=[("notes/fresh.md", "no")])))
    assert result.status == "committed" and result.files == ("notes/edit.md",)
    assert dict(result.left) == {"notes/fresh.md": "dropped: no",
                                 "notes/gone.md": "held back: an added file was dropped"}
    assert "notes/gone.md" in in_head(repo) and staged(repo) == []


def test_a_drop_that_does_not_take_is_an_error(demo, monkeypatch):
    repo = demo.repo()
    write(repo, "notes/a.md")
    write(repo, "notes/b.md")
    real = committer._g

    def no_reset(p, *args, **kw):
        if args[0] == "reset":
            return subprocess.CompletedProcess(args, 0, "", "")
        return real(p, *args, **kw)

    monkeypatch.setattr(committer, "_g", no_reset)
    result = moxi_repo.commit(spec(repo, prepare=lambda ctx: moxi_repo.Prepared(
        drop=[("notes/a.md", "no")])))
    assert result.status == "error" and "notes/a.md" in result.detail
    assert result.exit_code == 1


def test_a_prepare_that_refuses_or_raises_unstages_everything(demo, monkeypatch):
    repo = demo.repo()
    write(repo, "notes/a.md")
    for action, status in (("refuse", "refused"), ("raise", "error")):
        monkeypatch.setenv("DEMO_PREPARE", action)
        result = moxi_repo.commit(spec(repo, prepare="demo_pieces.committing:prepare"))
        assert result.status == status, result
        assert staged(repo) == []
        if action == "refuse":
            assert result.detail == "prepare refused: demo prepare says no"
    monkeypatch.delenv("DEMO_PREPARE")
    bad = moxi_repo.commit(spec(repo, prepare="demo_pieces.nowhere:prepare"))
    assert bad.status == "error" and "can't be loaded" in bad.detail
    assert staged(repo) == []


# -- git hooks on the committer's commits ------------------------------------------------------

def test_a_refusing_pre_commit_piece_gives_refused_and_a_clean_index(demo):
    repo = demo.repo()
    api.add(repo, ["demo/gate"])
    demo.act(gate="refuse")
    write(repo, "notes/a.md")
    result = moxi_repo.commit(spec(repo))
    assert result.status == "refused" and result.exit_code == 3
    assert result.detail == "pre-commit refused by demo/gate: gate says no"
    assert result.line().count("repo:") == 1
    assert any("gate says no" in x for x in result.hook_lines)
    assert "gate says no" in result.line()
    assert staged(repo) == [] and "notes/a.md" not in in_head(repo)
    [run] = demo.runs()
    assert run["committer"] == "demo/snap"


def test_lines_a_piece_prints_on_ok_reach_the_result(demo):
    repo = demo.repo()
    api.add(repo, ["demo/gate"])
    demo.act(gate="print")
    write(repo, "notes/a.md")
    result = moxi_repo.commit(spec(repo))
    assert result.status == "committed"
    assert "gate printed this" in result.hook_lines


def test_glob_pathspecs_in_a_piece_and_an_existing_hook_see_every_staged_md(demo, monkeypatch):
    repo = demo.repo()
    out = demo.tmp / "hook-saw.txt"
    # The existing hook is there before add, so in shim mode add moves it beside the shim.
    hook = repo / ".git" / "hooks" / "pre-commit"
    hook.write_text(f"#!/bin/sh\ngit diff --cached --name-only -- '*.md' > '{out}'\n"
                    f"env | grep PATHSPECS >> '{out}' || true\n", encoding="utf-8")
    hook.chmod(0o755)
    api.add(repo, ["demo/gate"])
    demo.act(gate="glob")
    monkeypatch.setenv("GIT_LITERAL_PATHSPECS", "1")
    monkeypatch.setenv("GIT_ICASE_PATHSPECS", "1")
    for name in ("notes/one.md", "notes/two[x].md", "notes/other.txt"):
        write(repo, name)
    result = moxi_repo.commit(spec(repo))
    assert result.status == "committed", result
    [run] = demo.runs()
    assert run["glob"] == ["notes/one.md", "notes/two[x].md"]
    assert out.read_text().split("\n") == ["notes/one.md", "notes/two[x].md", ""]


def test_what_prepare_did_not_judge_is_named_committed_unjudged(demo, monkeypatch):
    repo = demo.repo()
    api.add(repo, ["demo/gate"])
    demo.act(gate="stage")
    monkeypatch.setenv("DEMO_PREPARE", "edit")
    write(repo, "notes/a.md")
    result = moxi_repo.commit(spec(repo, prepare="demo_pieces.committing:prepare"))
    assert result.status == "committed"
    # notes/a.md was edited after prepare judged it: what lands is what prepare judged,
    # and the edit waits in the work tree. The piece staged a file of its own.
    assert result.unjudged == ("staged-by-piece.txt",)
    assert "committed unjudged 1: staged-by-piece.txt" in result.line()
    assert git(repo, "show", "HEAD:notes/a.md").stdout == "a line\n"
    assert "edited after prepare" in (repo / "notes/a.md").read_text()
    [run] = demo.runs()
    assert run["committer"] == "demo/snap"


# -- the paths it hands git -------------------------------------------------------------------

ODD = ("notes/a[1].md", "notes/a1.md", "notes/st*r.md", "notes/q?.md", "notes/:colon.md",
       "notes/new\nline.md")


def test_odd_names_commit_by_name_and_every_path_is_literal(demo, calls):
    repo = demo.repo()
    for name in ODD:
        write(repo, name)
    calls()
    result = moxi_repo.commit(spec(repo, prepare=lambda ctx: moxi_repo.Prepared(
        drop=[("notes/a1.md", "no")])))
    assert result.status == "committed", result
    assert set(result.files) == set(ODD) - {"notes/a1.md"}
    assert set(last_files(repo)) == set(ODD) - {"notes/a1.md"}
    assert result.left == (("notes/a1.md", "dropped: no"),)
    assert git(repo, "status", "--porcelain", "-z").stdout == "?? notes/a1.md\0"
    # The git hooks take the message file after `--`, not paths.
    log = [c for c in calls() if c["argv"][2:3] != ["hook"]]
    handed = [x for call in log for x in paths_handed(call)]
    assert handed and all(x.startswith(":(literal)") for x in handed), handed
    assert any(c["stdin"] for c in log if c["argv"][:3] == ["-C", str(repo), "add"])


def test_no_call_holds_a_pathspec_variable_or_option(demo, calls, monkeypatch):
    repo = demo.repo()
    api.add(repo, ["demo/gate"])
    log = demo.tmp / "prepare.log"
    monkeypatch.setenv("DEMO_PREPARE_LOG", str(log))
    monkeypatch.setenv("GIT_LITERAL_PATHSPECS", "1")
    monkeypatch.setenv("GIT_ICASE_PATHSPECS", "1")
    write(repo, "notes/a.md")
    write(repo, "notes/B.md")
    calls()
    result = moxi_repo.commit(spec(repo, prepare="demo_pieces.committing:prepare"))
    assert result.status == "committed", result
    log_calls = calls()
    assert len(log_calls) > 8
    for call in log_calls:
        assert call["env"] == {}, call
        assert not set(call["argv"]) & set(GLOBAL_OPTIONS), call
    # The prepare step's own git saw both files through a glob: no pathspec variable.
    [seen] = [json.loads(x) for x in log.read_text().splitlines()]
    assert seen["glob"] == ["notes/B.md", "notes/a.md"]
    # The commit, and the git hook it ran, carried the spec's name.
    assert any(c["committer"] == "demo/snap" for c in log_calls)


def test_thousands_of_changed_paths_never_reach_argv(demo, calls):
    repo = demo.repo()
    names = [f"notes/n{i:04d}.md" for i in range(3000)]
    for name in names:
        write(repo, name, "x\n")
    calls()
    result = moxi_repo.commit(spec(repo))
    assert result.status == "committed" and len(result.files) == 3000
    for call in calls():
        assert not any(name in arg for name in ("n0001.md", "n2999.md")
                       for arg in call["argv"]), call["argv"][:12]


def test_a_spec_over_the_bound_is_an_error(demo):
    repo = demo.repo()
    many = moxi_repo.commit(spec(repo, paths=tuple(f"p{i}" for i in range(65))))
    assert many.status == "error" and "65 paths" in many.detail
    long = moxi_repo.commit(spec(repo, paths=("x" * 9000,)))
    assert long.status == "error" and "bytes of path text" in long.detail
    with pytest.raises(ValueError):
        moxi_repo.changes(repo, paths=[f"p{i}" for i in range(65)])


def test_a_candidate_deleted_between_status_and_add_retries_once(demo, monkeypatch):
    repo = demo.repo()
    write(repo, "notes/a.md")
    vanish = write(repo, "notes/vanish.md")
    real = committer._dirty
    seen = []

    def dirty(p, paths):
        out = real(p, paths)
        seen.append(out)
        if len(seen) == 1:
            vanish.unlink()
        return out

    monkeypatch.setattr(committer, "_dirty", dirty)
    result = moxi_repo.commit(spec(repo))
    assert len(seen) == 2
    assert result.status == "committed" and result.files == ("notes/a.md",)


def test_a_lone_candidate_deleted_between_status_and_add_reads_clean(demo, monkeypatch):
    repo = demo.repo()
    vanish = write(repo, "notes/vanish.md")
    real = committer._dirty
    seen = []

    def dirty(p, paths):
        out = real(p, paths)
        seen.append(out)
        if len(seen) == 1:
            vanish.unlink()
        return out

    monkeypatch.setattr(committer, "_dirty", dirty)
    result = moxi_repo.commit(spec(repo))
    assert len(seen) == 2 and result.status == "clean" and result.left == ()


# -- a folder replaced by a link ------------------------------------------------------------

def on_disk(*roots: Path) -> dict[str, tuple]:
    """Every file, folder and link under `roots`, `.git` aside, each with a file's bytes or
    a link's target; a link is never followed."""
    out: dict[str, tuple] = {}
    for root in roots:
        for dirpath, dirnames, filenames in os.walk(root):
            dirnames[:] = [x for x in dirnames if x != ".git"]
            for name in dirnames + filenames:
                path = Path(dirpath, name)
                if path.is_symlink():
                    out[str(path)] = ("link", os.readlink(path))
                elif path.is_dir():
                    out[str(path)] = ("folder",)
                else:
                    out[str(path)] = ("file", path.read_bytes())
    return out


def linked(demo, tracked_dir: str = "notes/dir", names=("a.md", "b.md", "c.md"), *,
           link: str | None = None) -> tuple[Path, Path]:
    """A repo whose tracked `tracked_dir` of `names` is replaced by a link (at `link`,
    `tracked_dir` or a folder above it) to a far folder that holds files of the same
    names, with an edit of `notes/other.md` beside it; the repo and the far folder."""
    need_symlinks()
    repo = demo.repo()
    for name in names:
        write(repo, f"{tracked_dir}/{name}", f"tracked {name}\n")
    write(repo, "notes/other.md", "one\n")
    assert moxi_repo.commit(spec(repo)).status == "committed"
    link = link or tracked_dir
    far = demo.tmp / "far"
    for name in names:
        write(far / Path(tracked_dir).relative_to(link), name, f"far {name}\n")
    shutil.rmtree(repo / link)
    (repo / link).symlink_to(far, target_is_directory=True)
    write(repo, "notes/other.md", "two\n")
    return repo, far


def link_reason(link_dir: str) -> str:
    return f"removed from the index: its folder {link_dir} is now a link"


def test_tracked_paths_behind_a_link_leave_the_index_and_nothing_on_disk_changes(demo):
    repo, far = linked(demo)
    before = on_disk(repo, far)
    result = moxi_repo.commit(spec(repo))
    assert result.status == "committed", result.line()
    gone = ["notes/dir/a.md", "notes/dir/b.md", "notes/dir/c.md"]
    assert last_files(repo) == ["notes/dir", *gone, "notes/other.md"]
    assert in_head(repo) == ["README.md", "notes/dir", "notes/other.md"]
    assert git(repo, "ls-tree", "HEAD", "notes/dir").stdout.startswith("120000 ")
    index = git(repo, "ls-files", "-z").stdout.split("\0")
    assert not set(gone) & set(index) and "notes/dir" in index
    assert result.left == tuple((x, link_reason("notes/dir")) for x in gone)
    assert "left out 3: notes/dir/a.md (removed from the index: its folder" in result.line()
    assert on_disk(repo, far) == before
    assert git(repo, "status", "--porcelain").stdout == ""


def test_a_link_above_the_direct_parent_counts(demo):
    repo, far = linked(demo, "notes/top/sub", ("x.md",), link="notes/top")
    before = on_disk(repo, far)
    result = moxi_repo.commit(spec(repo))
    assert result.status == "committed"
    assert result.left == (("notes/top/sub/x.md", link_reason("notes/top")),)
    assert in_head(repo) == ["README.md", "notes/other.md", "notes/top"]
    assert on_disk(repo, far) == before


def test_a_tracked_dir_merely_missing_is_a_plain_deletion(demo):
    repo = demo.repo()
    write(repo, "notes/dir/a.md")
    write(repo, "notes/dir/b.md")
    assert moxi_repo.commit(spec(repo)).status == "committed"
    shutil.rmtree(repo / "notes/dir")
    result = moxi_repo.commit(spec(repo))
    assert result.status == "committed" and result.left == ()
    assert result.files == ("notes/dir/a.md", "notes/dir/b.md")
    assert in_head(repo) == ["README.md"]


def test_a_parent_that_cannot_be_read_is_never_taken_for_a_link(demo, monkeypatch):
    repo, far = linked(demo)
    before = on_disk(repo, far)
    real, asked = committer._lstat, []

    def lstat(path):
        asked.append(Path(path))
        if Path(path) == repo / "notes" / "dir":
            raise PermissionError(13, "Permission denied")
        return real(path)

    monkeypatch.setattr(committer, "_lstat", lstat)
    result = moxi_repo.commit(spec(repo))
    assert repo / "notes" / "dir" in asked
    assert not [x for x in result.left if "is now a link" in x[1]]
    # git refuses each of them itself; they are named with its refusal.
    assert {x for x, _ in result.left} == {"notes/dir/a.md", "notes/dir/b.md",
                                           "notes/dir/c.md"}
    assert all(why.startswith("git add refused it: ") for _, why in result.left)
    assert result.status == "committed" and "notes/other.md" in result.files
    assert on_disk(repo, far) == before


def test_paths_behind_a_link_stay_named_until_it_is_a_dir_again(demo):
    repo, far = linked(demo)
    assert moxi_repo.commit(spec(repo)).status == "committed"
    held = committer.read_state(repo / ".git")["specs"]["demo/snap"]["behind_link"]
    assert set(held) == {"notes/dir"}
    assert held["notes/dir"]["count"] == 3
    assert held["notes/dir"]["paths"] == ["notes/dir/a.md", "notes/dir/b.md",
                                          "notes/dir/c.md"]
    assert moxi_repo.commit(spec(repo)).status == "clean"
    entry = committer.read_state(repo / ".git")["specs"]["demo/snap"]
    assert entry["behind_link"] == held and entry["left"] == {}
    (repo / "notes/dir").unlink()
    for name in ("a.md", "b.md", "c.md"):
        write(repo, f"notes/dir/{name}", f"tracked {name}\n")
    result = moxi_repo.commit(spec(repo))
    assert result.status == "committed" and result.left == ()
    assert result.files == ("notes/dir", "notes/dir/a.md", "notes/dir/b.md",
                            "notes/dir/c.md")
    assert "behind_link" not in committer.read_state(repo / ".git")["specs"]["demo/snap"]


def test_the_state_of_many_paths_behind_a_link_names_a_few_and_counts(demo):
    names = [f"n{i:02d}.md" for i in range(12)]
    repo, _ = linked(demo, names=names)
    result = moxi_repo.commit(spec(repo))
    assert result.status == "committed" and len(result.left) == 12
    held = committer.read_state(repo / ".git")["specs"]["demo/snap"]["behind_link"]
    assert held["notes/dir"]["count"] == 12
    assert held["notes/dir"]["paths"] == [f"notes/dir/{x}" for x in names[:committer.NAMED]]


def test_a_dropped_added_file_holds_back_the_paths_behind_a_link_with_the_link(demo):
    repo, far = linked(demo)
    write(repo, "notes/fresh.md", "an unrelated new file\n")
    before = on_disk(repo, far)
    result = moxi_repo.commit(spec(repo, prepare=lambda ctx: moxi_repo.Prepared(
        drop=[("notes/fresh.md", "no")])))
    assert result.status == "committed" and result.files == ("notes/other.md",)
    held = "held back: an added file was dropped"
    assert dict(result.left) == {
        "notes/fresh.md": "dropped: no", "notes/dir/a.md": held, "notes/dir/b.md": held,
        "notes/dir/c.md": held,
        "notes/dir": "held back: the tracked paths it replaced were held back"}
    assert in_head(repo) == ["README.md", "notes/dir/a.md", "notes/dir/b.md",
                             "notes/dir/c.md", "notes/other.md"]
    assert "behind_link" not in committer.read_state(repo / ".git")["specs"]["demo/snap"]
    assert on_disk(repo, far) == before


# -- adding in batches ----------------------------------------------------------------------

def many(repo: Path, n: int = 6) -> list[str]:
    names = [f"notes/n{i}.md" for i in range(n)]
    for name in names:
        write(repo, name, f"{name}\n")
    return names


def add_stand_in(monkeypatch, *, timeout_on=(), refuse=(), every=False):
    """Put a stand-in before the committer's git: an `add` whose paths hold one of
    `timeout_on` runs out of time (leaving its index's lock behind, as a git that is
    stopped can), one holding one of `refuse` exits 128; with `every`, each add runs out of
    time. No real time passes. The adds it saw, as lists of paths."""
    real, seen = committer._g, []

    def g(p, *args, **kw):
        if args and args[0] == "add":
            paths = [os.fsdecode(x).removeprefix(":(literal)")
                     for x in kw["stdin_data"].split(b"\0") if x]
            seen.append(paths)
            if every or set(paths) & set(timeout_on):
                index = kw["extra_env"]["GIT_INDEX_FILE"]
                Path(index + ".lock").write_bytes(b"")
                raise subprocess.TimeoutExpired(["git", "add"], kw.get("timeout_s"))
            if set(paths) & set(refuse):
                return subprocess.CompletedProcess(["git", *args], 128, "",
                                                   "fatal: a path git refuses\n")
        return real(p, *args, **kw)

    monkeypatch.setattr(committer, "_g", g)
    return seen


def test_a_batch_that_runs_out_of_time_is_named_and_the_others_commit(demo, monkeypatch):
    repo = demo.repo()
    names = many(repo)
    monkeypatch.setattr(committer, "ADD_BATCH_PATHS", 2)
    real = committer._g
    seen = add_stand_in(monkeypatch, timeout_on=("notes/n2.md",))
    result = moxi_repo.commit(spec(repo))
    assert seen == [names[0:2], names[2:4], names[4:6]]
    assert result.status == "committed"
    assert result.files == tuple(names[0:2] + names[4:6])
    why = f"git add ran past {committer.ADD_BATCH_TIMEOUT_S:g} s"
    assert result.left == ((names[2], why), (names[3], why))
    assert staged(repo) == []
    monkeypatch.setattr(committer, "_g", real)
    again = moxi_repo.commit(spec(repo))
    assert again.status == "committed" and again.files == tuple(names[2:4])
    assert again.left == ()


def test_a_path_git_refuses_costs_only_itself_not_its_batch(demo, monkeypatch):
    repo = demo.repo()
    names = many(repo, 8)
    monkeypatch.setattr(committer, "ADD_BATCH_PATHS", 4)
    seen = add_stand_in(monkeypatch, refuse=("notes/n5.md",))
    result = moxi_repo.commit(spec(repo))
    assert result.status == "committed"
    assert result.files == tuple(x for x in names if x != "notes/n5.md")
    assert result.left == (("notes/n5.md", "git add refused it: fatal: a path git refuses"),)
    # The first try refuses the batch; the second reads status again and splits it.
    assert seen[:2] == [names[0:4], names[4:8]]
    assert len(seen) <= 2 + 1 + 2 * 2


def test_every_batch_failing_is_an_error(demo, monkeypatch):
    repo = demo.repo()
    many(repo)
    monkeypatch.setattr(committer, "ADD_BATCH_PATHS", 2)
    start = head(repo)
    add_stand_in(monkeypatch, every=True)
    result = moxi_repo.commit(spec(repo))
    assert result.status == "error" and result.detail.startswith("git add failed for every")
    assert head(repo) == start and len(result.left) == 6


def test_a_pass_adds_up_to_its_bound_and_the_next_takes_the_rest(demo, monkeypatch):
    repo = demo.repo()
    names = many(repo)
    monkeypatch.setattr(committer, "ADD_BATCH_PATHS", 2)
    monkeypatch.setattr(committer, "ADD_PASS_PATHS", 4)
    result = moxi_repo.commit(spec(repo))
    assert result.status == "committed" and result.files == tuple(names[:4])
    assert result.detail == "2 more paths wait for the next pass"
    assert result.left == ()
    rest = moxi_repo.commit(spec(repo))
    assert rest.status == "committed" and rest.files == tuple(names[4:])
    assert rest.detail == ""


def test_a_batch_is_cut_by_bytes_too(demo, monkeypatch):
    repo = demo.repo()
    for n in range(4):
        write(repo, f"notes/b{n}.md", "x" * 40)
    monkeypatch.setattr(committer, "ADD_BATCH_BYTES", 100)
    seen = add_stand_in(monkeypatch)
    result = moxi_repo.commit(spec(repo))
    assert result.status == "committed" and len(result.files) == 4
    assert [len(x) for x in seen] == [2, 2]


def test_changes_reads_staged_and_ranged_changes(demo):
    repo = demo.repo()
    write(repo, "notes/a[1].md", "one\n")
    write(repo, "notes/b.md", "the same text, long enough to pair as a rename\n")
    git(repo, "add", "notes")
    got = moxi_repo.changes(repo, paths=["notes/a[1].md"])
    assert [(c.status, c.path) for c in got] == [("A", "notes/a[1].md")]
    first = head(repo)
    git(repo, "commit", "-q", "-m", "two")
    git(repo, "mv", "notes/b.md", "notes/c.md")
    git(repo, "commit", "-q", "-m", "moved")
    ranged = moxi_repo.changes(repo, rev_range=(first, "HEAD"))
    assert {(c.status, c.path, c.old_path) for c in ranged} == {
        ("A", "notes/a[1].md", None), ("A", "notes/c.md", None)}
    moved = moxi_repo.changes(repo, rev_range=("HEAD~1", "HEAD"))
    assert [(c.status, c.path, c.old_path) for c in moved] == [
        ("R", "notes/c.md", "notes/b.md")]
    raw = moxi_repo.git(repo, "cat-file", "blob", moved[0].blob, binary=True)
    assert raw.stdout == b"the same text, long enough to pair as a rename\n"


# -- push ----------------------------------------------------------------------------------------

def make_remote(demo, repo: Path) -> Path:
    bare = demo.tmp / f"{repo.name}-remote.git"
    git(demo.tmp, "init", "-q", "--bare", str(bare))
    hook = bare / "hooks" / "pre-receive"
    hook.write_text("#!/bin/sh\nif [ -e deny ]; then echo 'remote says no' >&2; exit 1; fi\n",
                    encoding="utf-8")
    hook.chmod(0o755)
    git(repo, "remote", "add", "origin", str(bare))
    return bare


def remote_head(bare: Path, branch: str = "main") -> str | None:
    done = git(bare, "rev-parse", "-q", "--verify", f"refs/heads/{branch}", check=False)
    return done.stdout.strip() or None


def deny(bare: Path, *, enabled: bool) -> None:
    flag = bare / "deny"
    if enabled:
        flag.write_text("", encoding="utf-8")
    elif flag.exists():
        flag.unlink()


def test_a_failed_push_keeps_the_commit_and_throttled_and_clean_passes_retry(demo, clock):
    repo = demo.repo()
    bare = make_remote(demo, repo)
    deny(bare, enabled=True)
    write(repo, "notes/a.md")
    s = spec(repo, push="origin", push_backoff_s=300, min_interval_s=3600)
    first = moxi_repo.commit(s)
    assert first.status == "committed" and first.push_error
    assert "remote says no" in first.push_error and first.exit_code == 1
    assert head(repo) == first.sha and remote_head(bare) is None
    deny(bare, enabled=False)
    clock[0] += 10
    write(repo, "notes/b.md")
    early = moxi_repo.commit(s)
    assert early.status == "throttled" and early.pushed == () and early.push_error is None
    assert remote_head(bare) is None
    clock[0] += 400
    late = moxi_repo.commit(s)
    assert late.status == "throttled" and late.pushed == ("main",)
    assert remote_head(bare) == first.sha
    # The same with a clean pass.
    deny(bare, enabled=True)
    s0 = spec(repo, push="origin", push_backoff_s=300)
    second = moxi_repo.commit(s0)
    assert second.status == "committed" and second.push_error
    deny(bare, enabled=False)
    clock[0] += 10
    assert moxi_repo.commit(s0).status == "clean" and remote_head(bare) == first.sha
    clock[0] += 400
    again = moxi_repo.commit(s0)
    assert again.status == "clean" and again.pushed == ("main",)
    assert remote_head(bare) == second.sha


def test_a_busy_pass_never_pushes_and_an_index_busy_pass_does(demo, clock):
    repo = demo.repo()
    bare = make_remote(demo, repo)
    deny(bare, enabled=True)
    write(repo, "notes/a.md")
    s = spec(repo, push="origin", push_backoff_s=300)
    assert moxi_repo.commit(s).push_error
    deny(bare, enabled=False)
    clock[0] += 400
    with files.lock(repo / ".git" / "moxi-repo" / "lock"):
        busy = moxi_repo.commit(s)
    assert busy.status == "busy" and busy.pushed == () and remote_head(bare) is None
    write(repo, "notes/b.md")
    demo.mp.setattr(catchup, "INDEX_WAIT_S", 0.2)
    (repo / ".git" / "index.lock").write_text("", encoding="utf-8")
    try:
        held = moxi_repo.commit(s)
    finally:
        (repo / ".git" / "index.lock").unlink()
    assert held.status == "index-busy" and held.exit_code == 0
    assert held.pushed == ("main",) and remote_head(bare) == head(repo)


def test_a_failed_push_of_one_branch_is_retried_from_another_and_from_detached(demo, clock):
    repo = demo.repo()
    bare = make_remote(demo, repo)
    s = spec(repo, push="origin", push_backoff_s=300)
    git(repo, "switch", "-q", "-c", "a")
    deny(bare, enabled=True)
    write(repo, "notes/a.md")
    assert moxi_repo.commit(s).push_error
    a_sha = head(repo)
    deny(bare, enabled=False)
    git(repo, "switch", "-q", "-c", "b")
    write(repo, "notes/b.md")
    clock[0] += 400
    from_b = moxi_repo.commit(s)
    assert from_b.status == "committed" and set(from_b.pushed) == {"a", "b"}
    assert remote_head(bare, "a") == a_sha
    # Again, from a detached HEAD.
    git(repo, "switch", "-q", "a")
    deny(bare, enabled=True)
    write(repo, "notes/c.md")
    assert moxi_repo.commit(s).push_error
    a_sha = head(repo)
    git(repo, "switch", "-q", "--detach")
    deny(bare, enabled=False)
    clock[0] += 400
    detached = moxi_repo.commit(s)
    assert detached.detached and detached.pushed == ("a",)
    assert remote_head(bare, "a") == a_sha and "HEAD is detached" in detached.line()


def _push_entry(repo: Path, name: str = "demo/snap") -> dict:
    return committer.read_state(repo / ".git")["specs"][name]


def test_a_push_run_keeps_when_it_began_and_a_push_that_goes_out_keeps_its_time(demo, clock):
    repo = demo.repo()
    bare = make_remote(demo, repo)
    s = spec(repo, push="origin", push_backoff_s=300)
    write(repo, "notes/a.md")
    pushed_at = clock[0]
    assert moxi_repo.commit(s).pushed == ("main",)
    entry = _push_entry(repo)
    assert entry["pushed_at"] == {"main": pushed_at} and entry["push"] == {}
    # Three failed pushes in a row: `failed_at` moves on, `since` stays at the first.
    deny(bare, enabled=True)
    began = clock[0] = clock[0] + 60
    write(repo, "notes/b.md")
    assert moxi_repo.commit(s).push_error
    for _ in range(2):
        clock[0] += 400
        write(repo, f"notes/{clock[0]}.md")
        assert moxi_repo.commit(s).push_error
    entry = _push_entry(repo)
    assert entry["push"]["main"]["since"] == began
    assert entry["push"]["main"]["failed_at"] == clock[0]
    assert entry["pushed_at"] == {"main": pushed_at}
    [listed] = committer.listing(repo)
    assert listed["push"]["main"]["since"] == began
    assert listed["pushed_at"] == {"main": pushed_at}
    # A push that goes out ends the run: one entry per failing branch, gone once it clears.
    deny(bare, enabled=False)
    clock[0] += 400
    assert moxi_repo.commit(s).pushed == ("main",)
    entry = _push_entry(repo)
    assert entry["push"] == {} and entry["pushed_at"] == {"main": clock[0]}
    # The next run begins afresh.
    deny(bare, enabled=True)
    clock[0] += 10
    write(repo, "notes/c.md")
    assert moxi_repo.commit(s).push_error
    assert _push_entry(repo)["push"]["main"]["since"] == clock[0]


def test_a_push_run_begins_at_its_first_failures_own_time(demo, monkeypatch):
    """A push that fails slowly ends well before the pass records it: the run's `since` is
    that failure's `failed_at`, not the time the pass ends."""
    ticks = [time.time()]

    def tick() -> float:
        ticks[0] += 30
        return ticks[0]

    monkeypatch.setattr(committer, "_now", tick)
    repo = demo.repo()
    bare = make_remote(demo, repo)
    deny(bare, enabled=True)
    write(repo, "notes/a.md")
    assert moxi_repo.commit(spec(repo, push="origin")).push_error
    failed = _push_entry(repo)["push"]["main"]
    assert failed["since"] == failed["failed_at"] < ticks[0]


def test_a_failing_push_an_older_repo_recorded_gets_no_since_until_it_clears(demo, clock):
    repo = demo.repo()
    bare = make_remote(demo, repo)
    s = spec(repo, push="origin", push_backoff_s=0)
    deny(bare, enabled=True)
    write(repo, "notes/a.md")
    assert moxi_repo.commit(s).push_error

    def strip(specs: dict) -> None:
        specs["demo/snap"]["push"]["main"].pop("since")

    committer._change_state(repo / ".git", strip)
    clock[0] += 10
    write(repo, "notes/b.md")
    assert moxi_repo.commit(s).push_error
    assert "since" not in _push_entry(repo)["push"]["main"]


def test_a_remote_not_configured_is_a_push_run_with_its_since(demo, clock):
    repo = demo.repo()
    s = spec(repo, push="origin")
    write(repo, "notes/a.md")
    began = clock[0]
    assert "remote origin is not configured" in moxi_repo.commit(s).push_error
    clock[0] += 10
    write(repo, "notes/b.md")
    moxi_repo.commit(s)
    assert _push_entry(repo)["push"]["main"] == {"error": "remote origin is not configured",
                                                  "since": began}


def test_a_spec_that_stops_pushing_forgets_its_push_times(demo, clock):
    repo = demo.repo()
    make_remote(demo, repo)
    write(repo, "notes/a.md")
    assert moxi_repo.commit(spec(repo, push="origin")).pushed == ("main",)
    assert "pushed_at" in _push_entry(repo)
    write(repo, "notes/b.md")
    moxi_repo.commit(spec(repo))
    entry = _push_entry(repo)
    assert "pushed_at" not in entry and "pushed_sha" not in entry


# -- saved specs and the CLI --------------------------------------------------------------------

def test_a_saved_spec_round_trips_through_git_config(demo):
    repo = demo.repo()
    s = spec(repo, paths=("notes", "a[1].md", "with space.md"), min_interval_s=90.5,
             message="snapshot", trailers="demo_pieces.committing:trailers",
             prepare="demo_pieces.committing:prepare", push="origin", push_backoff_s=60,
             max_bytes=None)
    moxi_repo.save_spec(s)
    back = committer.saved_spec(repo, "demo/snap")
    assert back == s
    assert git(repo, "config", "moxi-repo.spec.demo/snap.min-interval-s").stdout == "90.5\n"
    with pytest.raises(committer.SpecError):
        moxi_repo.save_spec(spec(repo, prepare=lambda ctx: None))


def test_a_specs_doc_and_timer_are_saved_read_back_and_listed(demo):
    repo = demo.repo()
    s = spec(repo, doc="commits the demo notes on its own", timer="demo/snap")
    moxi_repo.save_spec(s)
    assert committer.saved_spec(repo, "demo/snap") == s
    assert git(repo, "config", "moxi-repo.spec.demo/snap.timer").stdout == "demo/snap\n"
    [listed] = committer.listing(repo)
    assert (listed["spec"]["doc"], listed["spec"]["timer"]) == (
        "commits the demo notes on its own", "demo/snap")
    # Saved again without them, neither is left in the section.
    moxi_repo.save_spec(spec(repo))
    [listed] = committer.listing(repo)
    assert (listed["spec"]["doc"], listed["spec"]["timer"]) == (None, None)


@pytest.mark.parametrize("field, value, says", [
    ("doc", "", "doc is one line"), ("doc", "two\nlines", "doc is one line"),
    ("doc", "x" * (committer.DOC_MAX_CHARS + 1), "doc is one line"),
    ("timer", "snapshot", "timer is the <module>/<name>"),
    ("timer", "Notes/snap shot", "timer is the <module>/<name>")])
def test_a_doc_or_timer_that_isnt_one_is_refused(demo, field, value, says):
    repo = demo.repo()
    with pytest.raises(committer.SpecError, match=says):
        moxi_repo.save_spec(spec(repo, **{field: value}))


@pytest.mark.parametrize("old, new", [("min-interval", "min-interval-s"),
                                      ("push-backoff", "push-backoff-s")])
def test_a_saved_spec_with_a_renamed_key_is_refused_naming_the_new_one(demo, old, new):
    repo = demo.repo()
    moxi_repo.save_spec(spec(repo))
    git(repo, "config", f"moxi-repo.spec.demo/snap.{old}", "60")
    with pytest.raises(committer.SpecError, match=f"saved {old} is renamed: set {new} "
                                                  "instead"):
        committer.saved_spec(repo, "demo/snap")
    moxi_repo.save_spec(spec(repo))
    assert committer.saved_spec(repo, "demo/snap") == spec(repo)


def test_moxi_repo_commit_refuses_the_old_wait_flag(tmp_path, capsys):
    with pytest.raises(SystemExit) as exc:
        cli.main(["commit", str(tmp_path), "--wait", "0.1"])
    assert exc.value.code == 2
    assert "unrecognized arguments: --wait" in capsys.readouterr().err


def test_moxi_repo_commit_runs_saved_specs_and_gives_exit_codes(demo, capsys):
    repo = demo.repo()
    moxi_repo.save_spec(spec(repo))
    moxi_repo.save_spec(spec(repo, name="demo/other", paths=("other",)))
    write(repo, "notes/a.md")
    assert cli.main(["commit", str(repo)]) == 0
    out = capsys.readouterr().out
    assert "repo: demo/snap committed" in out and "repo: demo/other nothing to commit" in out
    write(repo, "notes/b.md")
    assert cli.main(["commit", str(repo), "--spec", "demo/snap", "--json"]) == 0
    [one] = json.loads(capsys.readouterr().out)
    assert one["status"] == "committed" and one["files"] == ["notes/b.md"]
    assert cli.main(["commit", str(repo), "--spec", "demo/none"]) == 2
    with files.lock(repo / ".git" / "moxi-repo" / "lock"):
        assert cli.main(["commit", str(repo), "--spec", "demo/snap"]) == 0
        assert "busy" in capsys.readouterr().out
        assert cli.main(["commit", str(repo), "--spec", "demo/snap", "--wait-s", "0.2"]) == 75
    demo.mp.setattr(catchup, "INDEX_WAIT_S", 0.2)
    (repo / ".git" / "index.lock").write_text("", encoding="utf-8")
    write(repo, "notes/c.md")
    try:
        assert cli.main(["commit", str(repo), "--spec", "demo/snap"]) == 0
    finally:
        (repo / ".git" / "index.lock").unlink()
    assert "index-busy" in capsys.readouterr().out
    api.add(repo, ["demo/gate"])
    demo.act(gate="refuse")
    assert cli.main(["commit", str(repo), "--spec", "demo/snap"]) == 3
    err = capsys.readouterr().err
    assert "refused" in err and "gate says no" in err


# -- what a pass leaves staged when git pairs paths or a call fails part way -----------------

PAIRED = "the same text, long enough to pair as a rename\n" * 3


def test_our_deletion_paired_with_someone_elses_staged_add_is_still_ours(demo):
    repo = demo.repo()
    write(repo, "notes/a.md", PAIRED)
    assert moxi_repo.commit(spec(repo)).status == "committed"
    write(repo, "notes/b.md", PAIRED)
    git(repo, "add", "notes/b.md")
    (repo / "notes/a.md").unlink()
    result = moxi_repo.commit(spec(repo))
    assert result.status == "committed" and result.files == ("notes/a.md",)
    assert result.left == (("notes/b.md", "staged by someone else"),)
    assert staged(repo) == ["notes/b.md"] and "notes/a.md" not in in_head(repo)


def test_a_pass_that_reads_nothing_back_as_ours_leaves_the_index_alone(demo, monkeypatch):
    repo = demo.repo()
    write(repo, "notes/a.md")
    real = committer._staged

    def blind(p, paths, *, renames, base, index=None):
        if renames and index is not None:
            return []
        return real(p, paths, renames=renames, base=base, index=index)

    monkeypatch.setattr(committer, "_staged", blind)
    result = moxi_repo.commit(spec(repo))
    assert result.status == "clean"
    assert staged(repo) == []


def test_a_drop_naming_a_renames_old_side_drops_the_rename_whole(demo):
    repo = demo.repo()
    write(repo, "notes/old.md", PAIRED)
    moxi_repo.commit(spec(repo))
    (repo / "notes/old.md").rename(repo / "notes/new.md")
    result = moxi_repo.commit(spec(repo, prepare=lambda ctx: moxi_repo.Prepared(
        drop=[("notes/old.md", "no")])))
    assert result.status == "clean"
    assert dict(result.left) == {"notes/new.md": "dropped: no",
                                 "notes/old.md": "dropped with its rename to notes/new.md: no"}
    assert staged(repo) == [] and "notes/old.md" in in_head(repo)


def test_a_timeout_in_the_commit_part_still_pushes_and_records(demo, monkeypatch):
    repo = demo.repo()
    bare = make_remote(demo, repo)
    write(repo, "notes/a.md")
    git(repo, "add", "notes/a.md")
    git(repo, "commit", "-q", "-m", "by hand")

    def slow(p, paths):
        raise subprocess.TimeoutExpired(["git", "status"], 30)

    monkeypatch.setattr(committer, "_dirty", slow)
    result = moxi_repo.commit(spec(repo, push="origin"))
    assert result.status == "error" and "TimeoutExpired" in result.detail
    assert result.pushed == ("main",) and remote_head(bare) == head(repo)
    entry = committer.read_state(repo / ".git")["specs"]["demo/snap"]
    assert entry["last"]["status"] == "error"


@pytest.mark.parametrize("failure", [
    subprocess.TimeoutExpired(["git", "diff-index"], 30),
    gitrun.GitFailed(("diff-index",), 128, "fatal: broken"),
    OSError("no git"),
])
def test_a_failure_after_staging_unstages_our_paths(demo, monkeypatch, failure):
    repo = demo.repo()
    write(repo, "notes/a.md")
    write(repo, "notes/other.md")
    git(repo, "add", "notes/other.md")
    real = committer._staged

    def breaks(p, paths, *, renames):
        if renames:
            raise failure
        return real(p, paths, renames=renames)

    monkeypatch.setattr(committer, "_staged", breaks)
    result = moxi_repo.commit(spec(repo))
    assert result.status == "error", result
    assert staged(repo) == ["notes/other.md"]
    entry = committer.read_state(repo / ".git")["specs"]["demo/snap"]
    assert "stranded" not in entry


def test_a_failure_in_the_push_part_is_a_push_error_and_the_pass_is_recorded(demo, monkeypatch):
    repo = demo.repo()
    make_remote(demo, repo)
    write(repo, "notes/a.md")
    real = committer._g

    def rev_list_hangs(p, *args, **kw):
        if args[0] == "rev-list" and "--count" in args:
            raise subprocess.TimeoutExpired(["git", *args], 30)
        return real(p, *args, **kw)

    monkeypatch.setattr(committer, "_g", rev_list_hangs)
    result = moxi_repo.commit(spec(repo, push="origin"))
    assert result.status == "committed" and result.sha == head(repo)
    assert result.push_error and "TimeoutExpired" in result.push_error
    entry = committer.read_state(repo / ".git")["specs"]["demo/snap"]
    assert entry["last"]["sha"] == head(repo)


def test_the_sha_is_our_commit_even_when_head_moves_right_after(demo, monkeypatch):
    repo = demo.repo()
    write(repo, "notes/a.md")
    real = committer._g

    def another_commit_lands(p, *args, **kw):
        done = real(p, *args, **kw)
        if args[:4] == ("hook", "run", "--ignore-missing", "post-commit"):
            write(repo, "elsewhere.md")
            git(repo, "add", "elsewhere.md")
            git(repo, "commit", "-q", "-m", "someone else")
        return done

    monkeypatch.setattr(committer, "_g", another_commit_lands)
    result = moxi_repo.commit(spec(repo))
    ours = git(repo, "rev-parse", "HEAD^").stdout.strip()
    assert result.status == "committed" and result.sha == ours
    assert result.files == ("notes/a.md",) and result.unjudged == ()



# -- ssh, and the lock across threads ------------------------------------------------------

def _ssh_script(path: Path, marker: Path) -> Path:
    path.write_text(f"#!/bin/sh\necho \"$@\" > '{marker}'\nexit 1\n", encoding="utf-8")
    path.chmod(0o755)
    return path


@pytest.mark.parametrize("how", ["core.sshCommand", "GIT_SSH", "none"])
def test_git_keeps_the_users_own_ssh_and_else_runs_ssh_in_batch_mode(demo, tmp_path,
                                                                    monkeypatch, how):
    repo = demo.repo()
    fake_bin = tmp_path / "bin"
    fake_bin.mkdir()
    default = tmp_path / "default-ssh-ran"
    _ssh_script(fake_bin / "ssh", default)
    monkeypatch.setenv("PATH", f"{fake_bin}{os.pathsep}{os.environ['PATH']}")
    monkeypatch.delenv("GIT_SSH_COMMAND", raising=False)
    monkeypatch.delenv("GIT_SSH", raising=False)
    mine = tmp_path / "mine-ran"
    user_ssh = _ssh_script(tmp_path / "user-ssh", mine)
    if how == "core.sshCommand":
        git(repo, "config", "core.sshCommand", shlex.quote(str(user_ssh)))
    elif how == "GIT_SSH":
        monkeypatch.setenv("GIT_SSH", str(user_ssh))
    moxi_repo.git(repo, "ls-remote", "ssh://example.invalid/x.git")
    if how == "none":
        assert not mine.exists() and "BatchMode=yes" in default.read_text()
    else:
        assert mine.exists() and not default.exists()


def test_wait_queues_behind_another_thread_of_this_process(demo):
    import threading

    repo = demo.repo()
    write(repo, "notes/a.md")
    where = committer._where(repo)
    taken, release = threading.Event(), threading.Event()

    def hold():
        with committer._locked(where, 0) as held:
            assert held
            taken.set()
            release.wait(10)

    thread = threading.Thread(target=hold)
    thread.start()
    try:
        assert taken.wait(10)
        assert moxi_repo.commit(spec(repo)).status == "busy"
        threading.Timer(0.3, release.set).start()
        assert moxi_repo.commit(spec(repo), wait_s=10).status == "committed"
    finally:
        release.set()
        thread.join(10)
    taken.clear()
    release.clear()
    thread = threading.Thread(target=hold)
    thread.start()
    try:
        assert taken.wait(10)
        with pytest.raises(files.LockTimeout):
            moxi_repo.save_spec(spec(repo), wait_s=0.2)
        threading.Timer(0.3, release.set).start()
        moxi_repo.save_spec(spec(repo), wait_s=10)
    finally:
        release.set()
        thread.join(10)
    assert committer.saved_names(repo / ".git") == ["demo/snap"]


def test_save_spec_tries_again_while_another_git_holds_the_config_lock(demo, monkeypatch):
    repo = demo.repo()
    moxi_repo.save_spec(spec(repo, paths=("notes",)))
    real = committer.git
    failed = []

    def flaky(root, *args, **kw):
        verb = next((a for a in args if a in ("--remove-section", "--add")), None)
        if verb and verb not in failed:
            failed.append(verb)
            return subprocess.CompletedProcess(args, 255, "",
                                               "error: could not lock config file")
        return real(root, *args, **kw)

    monkeypatch.setattr(committer, "git", flaky)
    moxi_repo.save_spec(spec(repo, paths=("other",)))
    assert failed == ["--remove-section", "--add"]
    monkeypatch.setattr(committer, "git", real)
    assert committer.saved_spec(repo, "demo/snap").paths == ("other",)
