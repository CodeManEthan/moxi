"""A snapshot's repo cut: the folder's own HEAD, committer date, the refusals that write
nothing, and a run clone that shares no object inode with the snapshot or the live repo."""

import os
import subprocess
import tomllib
from pathlib import Path

import pytest
from moxi.paths import Layout
from moxi_dev.testing import short_dir

from moxi_memory import cli, index, links, settings, snapshot, snapshot_repo, snapshot_seat

#: A committer date before the moment, the moment, and one after it.
OLD = 1_700_000_000
AT = 1_700_000_050.0
NEW = 1_700_000_100
#: A marker line long enough for the default minimum, matched as this fixed text.
MARKER = "the hand test marker line stays out of this frozen tree always"


@pytest.fixture(autouse=True)
def short_home(monkeypatch):
    """On Windows, memory's home in a short folder: a snapshot's clone under the test's
    profile passes 260 characters, which Windows refuses while long paths are off."""
    if os.name != "nt":
        yield
        return
    with short_dir() as home:
        monkeypatch.setenv("MOXI_MEMORY_HOME", os.path.realpath(home))
        yield


@pytest.fixture(autouse=True)
def live_index(short_home):
    """A live index whose first full read is done, with no folder to wait on."""
    with index.writer() as w:
        conn = w.connect()
        index.meta_set(conn, "first_read", 1)
        conn.close()


def write_config(module_name, text):
    path = Layout(module_name).config_file()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)
    return path


def _git(repo, *args, when=None, author_when=None, ok=(0,)):
    env = {**os.environ, "GIT_AUTHOR_NAME": "Snapshot Test",
           "GIT_AUTHOR_EMAIL": "snapshot@example.com",
           "GIT_COMMITTER_NAME": "Snapshot Test",
           "GIT_COMMITTER_EMAIL": "snapshot@example.com"}
    if when is not None:
        env["GIT_COMMITTER_DATE"] = f"{int(when)} +0000"
        env["GIT_AUTHOR_DATE"] = f"{int(when if author_when is None else author_when)} +0000"
    done = subprocess.run(["git", "-C", os.fspath(repo), *args], env=env,
                          capture_output=True, text=True)
    if done.returncode not in ok:
        raise AssertionError(f"git {args[0]} failed ({done.returncode}): {done.stderr}")
    return done


def _init(path, branch="main"):
    path.mkdir(parents=True)
    _git(path, "init", "-q", "-b", branch)
    return path


def _commit_file(repo, name, text, message, when, author_when=None):
    path = repo / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)
    _git(repo, "add", "--", name)
    _git(repo, "commit", "-q", "-m", message, when=when, author_when=author_when)
    return _git(repo, "rev-parse", "HEAD").stdout.strip()


def _manifest(added):
    with open(added.path / snapshot.MANIFEST, "rb") as fh:
        return tomllib.load(fh)


def _one(added):
    got = _manifest(added)
    assert got["repos"]["held"] is True and len(got["repos"]["folders"]) == 1
    return got["repos"]["folders"][0], got


def _copy(added, n=1):
    return added.path / snapshot_repo.REPOS_DIR / str(n)


def _same(path, other) -> bool:
    return os.path.realpath(path) == os.path.realpath(other)


def _repo_dir_named(fix):
    """The folder a refusal's fix names after `--repo-dir`, as git printed it."""
    assert "--repo-dir " in fix
    return fix.split("--repo-dir ", 1)[1]


def _inodes(top):
    out = set()
    for here, _dirs, names in os.walk(Path(top) / ".git" / "objects"):
        for name in names:
            path = os.path.join(here, name)
            if os.path.isfile(path) and not os.path.islink(path):
                out.add(os.stat(path).st_ino)
    return out


def _absent(repo, sha):
    done = _git(repo, "cat-file", "-e", sha, ok=(1, 128))
    assert done.returncode != 0


def _nothing_written():
    root = snapshot.snapshots_dir()
    assert not root.exists() or os.listdir(root) == []


def _ask(repo, **kw):
    repos = kw.pop("repo_dirs", (str(repo),) if repo is not None else ())
    return snapshot.Ask(name=kw.pop("name", "p5"), at=kw.pop("at", AT), repo_dirs=repos, **kw)


# -- the commit the clone keeps -----------------------------------------------------------

def test_a_linked_worktrees_own_head_is_the_commit_the_clone_keeps(tmp_path):
    main = _init(tmp_path / "main")
    base = _commit_file(main, "base.txt", "base\n", "base", OLD)
    _commit_file(main, "main.txt", "main\n", "main", OLD + 10)
    _git(main, "branch", "feature", base)
    worktree = tmp_path / "wt"
    _git(main, "worktree", "add", "-q", str(worktree), "feature")
    own = _commit_file(worktree, "wt.txt", "wt\n", "wt", OLD + 20)
    later = _commit_file(worktree, "later.txt", "later\n", "later", NEW)
    main_later = _commit_file(main, "after.txt", "after\n", "after", NEW)
    added = snapshot.add(_ask(worktree))
    entry, _got = _one(added)
    assert entry["commit"] == own and entry["branch"] == "feature"
    assert entry["committed_at"] == OLD + 20 and entry["name"] == "wt"
    assert _same(entry["live"], worktree)
    clone = _copy(added)
    assert _git(clone, "rev-parse", "HEAD").stdout.strip() == own
    assert _git(clone, "rev-parse", "--abbrev-ref", "HEAD").stdout.strip() == "feature"
    assert (clone / "base.txt").read_text() == "base\n"
    assert (clone / "wt.txt").read_text() == "wt\n"
    assert not (clone / "later.txt").exists() and not (clone / "main.txt").exists()
    assert not (clone / "after.txt").exists()
    _absent(clone, later)
    _absent(clone, main_later)
    assert _git(clone, "remote").stdout.strip() == ""
    assert not (clone / ".git" / "logs").exists()
    assert any(own[:12] in line for line in added.lines)


def test_a_detached_head_is_cut_with_no_other_ref(tmp_path):
    repo = _init(tmp_path / "solo")
    parent = _commit_file(repo, "a.txt", "a\n", "a", OLD)
    later = _commit_file(repo, "b.txt", "b\n", "b", NEW)
    _git(repo, "checkout", "-q", "--detach", later)
    added = snapshot.add(_ask(repo))
    entry, _got = _one(added)
    assert entry["commit"] == parent and entry.get("detached") is True
    assert "branch" not in entry
    clone = _copy(added)
    assert _git(clone, "rev-parse", "HEAD").stdout.strip() == parent
    assert _git(clone, "rev-parse", "--abbrev-ref", "HEAD").stdout.strip() == "HEAD"
    assert _git(clone, "show-ref", ok=(0, 1)).stdout.strip() == ""
    assert (clone / "a.txt").read_text() == "a\n" and not (clone / "b.txt").exists()
    _absent(clone, later)
    with snapshot_seat.make_snapshot_run("p5", launch_id="l", work_dir=repo) as run:
        run_clone = run.run_dir / "work" / "solo"
        assert _git(run_clone, "rev-parse", "--abbrev-ref", "HEAD").stdout.strip() == "HEAD"
        assert _git(run_clone, "show-ref", ok=(0, 1)).stdout.strip() == ""
        _absent(run_clone, later)


def test_a_rebased_commit_whose_committer_date_is_after_the_moment_is_left_out(tmp_path):
    repo = _init(tmp_path / "proj")
    parent = _commit_file(repo, "parent.txt", "parent\n", "parent", OLD)
    child = _commit_file(repo, "child.txt", "child\n", "child", NEW, author_when=OLD)
    added = snapshot.add(_ask(repo))
    entry, _got = _one(added)
    assert entry["commit"] == parent and entry["branch"] == "main"
    clone = _copy(added)
    assert (clone / "parent.txt").read_text() == "parent\n"
    assert not (clone / "child.txt").exists()
    _absent(clone, child)


def test_a_commit_a_fraction_before_the_moment_is_kept_and_one_at_it_is_not(tmp_path):
    repo = _init(tmp_path / "proj")
    _commit_file(repo, "a.txt", "a\n", "a", OLD)
    kept = _commit_file(repo, "b.txt", "b\n", "b", OLD + 50)
    later = _commit_file(repo, "c.txt", "c\n", "c", OLD + 51)
    added = snapshot.add(_ask(repo, at=OLD + 50.5))
    entry, _got = _one(added)
    assert entry["commit"] == kept
    clone = _copy(added)
    assert (clone / "b.txt").read_text() == "b\n" and not (clone / "c.txt").exists()
    _absent(clone, later)


def test_the_run_clone_shares_no_inode_and_drops_uncommitted_and_later_work(tmp_path):
    repo = _init(tmp_path / "proj")
    kept = _commit_file(repo, "a.txt", "committed\n", "a", OLD)
    later = _commit_file(repo, "b.txt", "later\n", "b", NEW)
    (repo / "a.txt").write_text("dirty\n")
    (repo / "scratch.txt").write_text("scratch\n")
    added = snapshot.add(_ask(repo))
    entry, _got = _one(added)
    assert entry["commit"] == kept
    snap = _copy(added)
    assert (snap / "a.txt").read_text() == "committed\n"
    assert not (snap / "b.txt").exists() and not (snap / "scratch.txt").exists()
    _absent(snap, later)
    config = (repo / ".git" / "config").read_text()
    assert "uploadpack" not in config and "allowReachableSHA1InWant" not in config
    live, frozen = _inodes(repo), _inodes(snap)
    assert live and frozen and live.isdisjoint(frozen)
    with snapshot_seat.make_snapshot_run("p5", launch_id="l", work_dir=repo) as run:
        run_clone = run.run_dir / "work" / "proj"
        assert (run_clone / "a.txt").read_text() == "committed\n"
        assert not (run_clone / "scratch.txt").exists() and not (run_clone / "b.txt").exists()
        copied = _inodes(run_clone)
        assert copied and copied.isdisjoint(frozen) and copied.isdisjoint(live)
        _absent(run_clone, later)
        assert _git(run_clone, "remote").stdout.strip() == ""


def test_a_file_removed_before_the_moment_stays_reachable_and_is_not_a_refusal(tmp_path):
    repo = _init(tmp_path / "proj")
    (repo / "secret.md").write_text("a secret that was removed\n")
    _git(repo, "add", "--", "secret.md")
    _git(repo, "commit", "-q", "-m", "secret", when=OLD - 100)
    old = _git(repo, "rev-parse", "HEAD").stdout.strip()
    _git(repo, "rm", "-q", "secret.md")
    _commit_file(repo, "keep.txt", "keep\n", "remove", OLD)
    added = snapshot.add(_ask(repo, exclude_notes=("secret.md",)))
    entry, _got = _one(added)
    clone = _copy(added)
    assert entry["commit"] == _git(repo, "rev-parse", "HEAD").stdout.strip()
    assert not (clone / "secret.md").exists() and (clone / "keep.txt").is_file()
    _git(clone, "cat-file", "-e", old)


# -- refusals, before anything is written --------------------------------------------------

def test_a_path_in_no_repository_is_refused(tmp_path):
    plain = tmp_path / "plain"
    plain.mkdir()
    with pytest.raises(snapshot.Refused, match="not in a git repository"):
        snapshot.add(_ask(plain))
    _nothing_written()


def test_a_repo_with_no_commit_before_the_moment_is_refused(tmp_path):
    repo = _init(tmp_path / "proj")
    _commit_file(repo, "a.txt", "a\n", "a", int(AT))
    with pytest.raises(snapshot.Refused, match="no commit before"):
        snapshot.add(_ask(repo))
    _nothing_written()


def test_a_tree_holding_an_excluded_file_is_refused_and_names_it(tmp_path):
    repo = _init(tmp_path / "proj")
    sha = _commit_file(repo, "hand-tests/secret.md", "secret\n", "secret", OLD)
    with pytest.raises(snapshot.Refused, match="hand-tests/secret.md") as caught:
        snapshot.add(_ask(repo, exclude_notes=("hand-tests/**",)))
    assert sha in caught.value.what and "matches an exclude glob" in caught.value.what
    _nothing_written()


def test_a_tree_holding_a_marker_line_is_refused_and_names_the_file(tmp_path):
    repo = _init(tmp_path / "proj")
    sha = _commit_file(repo, "plan.md", MARKER + "\n", "plan", OLD)
    markers = tmp_path / "markers.txt"
    markers.write_text(MARKER + "\n")
    write_config("memory", f"[snapshot]\nmarker_files = ['{markers}']\n")
    with pytest.raises(snapshot.Refused, match="plan.md") as caught:
        snapshot.add(_ask(repo))
    assert sha in caught.value.what and "holds a marker line" in caught.value.what
    _nothing_written()


#: A prompt whose first twelve words hold punctuation, a line break and a doubled space.
PROMPT = "Hi, can you look at the build?\nIt  failed twice today, and I want to know why.\n"


def test_a_tree_holding_the_prompts_opening_is_refused_whatever_stands_between_its_words(
        tmp_path):
    repo = _init(tmp_path / "proj")
    _commit_file(repo, "notes/ask.md", "# ask\n\n" + PROMPT, "ask", OLD)
    sha = _commit_file(repo, "other.md", "hi can you look at the build it failed twice today\n",
                 "other", OLD + 1)
    prompt = tmp_path / "prompt.md"
    prompt.write_text(PROMPT)
    with pytest.raises(snapshot.Refused, match="notes/ask.md") as caught:
        snapshot.add(_ask(repo, prompt_file=str(prompt)))
    assert sha in caught.value.what and "holds the prompt's opening" in caught.value.what
    assert "other.md" not in caught.value.what
    _nothing_written()


def test_a_tree_holding_the_openings_words_out_of_order_is_frozen(tmp_path):
    repo = _init(tmp_path / "proj")
    sha = _commit_file(repo, "words.md", "why know to want I and today twice failed It "
                       "build the at look you can Hi\n", "words", OLD)
    prompt = tmp_path / "prompt.md"
    prompt.write_text(PROMPT)
    entry, _got = _one(snapshot.add(_ask(repo, prompt_file=str(prompt))))
    assert entry["commit"] == sha


def test_a_repo_that_holds_the_notes_root_is_refused(tmp_path):
    repo = _init(tmp_path / "proj")
    _commit_file(repo, "a.txt", "a\n", "a", OLD)
    notes = repo / "notes"
    notes.mkdir()
    write_config("notes", f"root = '{notes}'\n")
    with pytest.raises(snapshot.Refused, match="holds") as caught:
        snapshot.add(_ask(repo))
    assert str(notes) in caught.value.what and "notes folder" in caught.value.what
    _nothing_written()


def test_every_reason_a_named_repo_cant_be_frozen_is_named(tmp_path):
    plain = tmp_path / "plain"
    plain.mkdir()
    missing = tmp_path / "missing"
    with pytest.raises(snapshot.Refused, match="can't be frozen") as caught:
        snapshot.add(_ask(None, repo_dirs=(str(plain), str(missing))))
    text = "\n".join(caught.value.lines)
    assert "not in a git repository" in text and "there is no folder" in text
    _nothing_written()


def test_a_relative_repo_dir_is_refused(tmp_path):
    with pytest.raises(snapshot.Refused, match="not an absolute folder"):
        snapshot.add(_ask(None, repo_dirs=("proj",)))
    _nothing_written()


def test_a_named_repo_is_refused_without_the_repo_module(tmp_path, monkeypatch):
    repo = _init(tmp_path / "proj")
    _commit_file(repo, "a.txt", "a\n", "a", OLD)
    real = links.load

    def wrapped(name, interface):
        if name == links.REPO:
            return links.Link(links.NONE, reason="repo is not installed")
        return real(name, interface)

    monkeypatch.setattr(links, "load", wrapped)
    with pytest.raises(snapshot.Refused, match="needs the repo module"):
        snapshot.add(_ask(repo))
    _nothing_written()


def test_a_cut_that_names_no_repo_records_none_and_needs_no_repo_module(monkeypatch):
    real = links.load

    def wrapped(name, interface):
        if name == links.REPO:
            return links.Link(links.NONE, reason="repo is not installed")
        return real(name, interface)

    monkeypatch.setattr(links, "load", wrapped)
    added = snapshot.add(_ask(None))
    got = _manifest(added)
    assert got["repos"] == {"held": False, "folders": []}
    assert got["params"]["repo_dirs"] == []
    assert snapshot_repo.REPOS_DIR not in os.listdir(added.path)


# -- several repos, and a launch outside one ----------------------------------------------

def test_two_paths_in_one_work_tree_are_one_clone(tmp_path):
    repo = _init(tmp_path / "proj")
    (repo / "sub").mkdir()
    _commit_file(repo, "a.txt", "a\n", "a", OLD)
    added = snapshot.add(_ask(None, repo_dirs=(str(repo), str(repo / "sub"))))
    entry, got = _one(added)
    assert _same(entry["live"], repo)
    assert got["params"]["repo_dirs"] == [str(repo), str(repo / "sub")]


def test_two_repos_with_the_same_dir_name_land_as_name_and_name_2(tmp_path):
    first = _init(tmp_path / "a" / "proj")
    second = _init(tmp_path / "b" / "proj")
    _commit_file(first, "a.txt", "a\n", "a", OLD)
    _commit_file(second, "b.txt", "b\n", "b", OLD)
    added = snapshot.add(_ask(None, repo_dirs=(str(first), str(second))))
    entries = _manifest(added)["repos"]["folders"]
    assert [item["name"] for item in entries] == ["proj", "proj-2"]
    assert (_copy(added, 1) / "a.txt").read_text() == "a\n"
    assert (_copy(added, 2) / "b.txt").read_text() == "b\n"


def test_a_repo_named_in_config_is_frozen_and_the_ask_records_only_its_own(tmp_path):
    repo = _init(tmp_path / "proj")
    _commit_file(repo, "a.txt", "a\n", "a", OLD)
    write_config("memory", f"[snapshot]\nrepo_dirs = ['{repo}']\n")
    added = snapshot.add(_ask(None))
    entry, got = _one(added)
    assert _same(entry["live"], repo) and got["params"]["repo_dirs"] == []
    assert settings.read()["snapshot.repo_dirs"] == [str(repo)]


def test_a_launch_in_no_git_repository_is_refused_as_a_limit_and_names_no_repo_dir(tmp_path):
    repo = _init(tmp_path / "proj")
    _commit_file(repo, "a.txt", "a\n", "a", OLD)
    added = snapshot.add(_ask(repo))
    other = tmp_path / "other"
    other.mkdir()
    for launch in (snapshot_seat.snapshot_plan, snapshot_seat.make_snapshot_run):
        with pytest.raises(snapshot.Refused, match="in no git repository") as caught:
            launch("p5", launch_id="l", work_dir=other)
        assert "limit of this version" in caught.value.fix
        assert "--repo-dir" not in caught.value.what + caught.value.fix
    assert not (added.path / snapshot.RUNS_DIR / "l").exists()


def test_a_launch_in_a_work_tree_not_cloned_is_refused_naming_repo_dir_and_the_held_one(
        tmp_path):
    main = _init(tmp_path / "main")
    base = _commit_file(main, "a.txt", "a\n", "a", OLD)
    _git(main, "branch", "feature", base)
    worktree = tmp_path / "wt"
    _git(main, "worktree", "add", "-q", str(worktree), "feature")
    loose = _init(tmp_path / "loose")
    _commit_file(loose, "b.txt", "b\n", "b", OLD)
    snapshot.add(_ask(main))
    with pytest.raises(snapshot.Refused) as caught:
        snapshot_seat.snapshot_plan("p5", launch_id="l", work_dir=worktree)
    assert _same(_repo_dir_named(caught.value.fix), worktree)
    assert main.as_posix() in caught.value.what and "another worktree" in caught.value.what
    with pytest.raises(snapshot.Refused) as caught:
        snapshot_seat.make_snapshot_run("p5", launch_id="l", work_dir=loose)
    assert _same(_repo_dir_named(caught.value.fix), loose)
    assert "another worktree" not in caught.value.what


def test_the_seat_works_at_the_matching_place_in_the_runs_clone(tmp_path):
    repo = _init(tmp_path / "proj")
    _commit_file(repo, "pkg/src/mod.py", "x = 1\n", "a", OLD)
    (repo / "later" / "deep").mkdir(parents=True)
    snapshot.add(_ask(repo))
    plan = snapshot_seat.snapshot_plan("p5", launch_id="l", work_dir=repo / "pkg" / "src")
    assert plan.seat_dir == plan.run_dir / "work" / "proj" / "pkg" / "src"
    assert not plan.run_dir.exists()
    with snapshot_seat.make_snapshot_run("p5", launch_id="l", work_dir=repo / "pkg") as run:
        assert run.plan.seat_dir == run.run_dir / "work" / "proj" / "pkg"
        assert (run.plan.seat_dir / "src" / "mod.py").read_text() == "x = 1\n"
    with snapshot_seat.make_snapshot_run("p5", launch_id="m",
                                         work_dir=repo / "later" / "deep") as run:
        assert run.plan.seat_dir.is_dir()


def test_a_launch_from_inside_a_seat_keeps_working_in_the_callers_clone(tmp_path):
    repo = _init(tmp_path / "proj")
    _commit_file(repo, "a.txt", "a\n", "a", OLD)
    snapshot.add(_ask(repo))
    with snapshot_seat.make_snapshot_run("p5", launch_id="outer", work_dir=repo) as outer:
        env = {**os.environ, **outer.env}
        seat = outer.plan.seat_dir
        with snapshot_seat.make_snapshot_run("p5", launch_id="inner", work_dir=seat,
                                             env=env) as inner:
            assert inner.plan.seat_dir == seat
            assert not (inner.run_dir / "work").exists()
            protected = snapshot_seat.load_protected(inner.run_dir)
            assert protected.work_dir == str(outer.run_dir / "work")
            memory_data = next(e for e in protected.entries
                               if e.kind == snapshot_seat.KIND_MODULE and e.exceptions)
            assert (str(outer.run_dir / "work"),) * 2 in memory_data.exceptions
        with snapshot_seat.make_snapshot_run("p5", launch_id="beside", work_dir=repo,
                                             env=env) as beside:
            assert (beside.run_dir / "work" / "proj" / "a.txt").is_file()
            protected = snapshot_seat.load_protected(beside.run_dir)
            assert protected.work_dir == str(beside.run_dir / "work")


def test_a_seat_outside_a_frozen_repo_still_has_it_protected(tmp_path):
    repo = _init(tmp_path / "proj")
    _commit_file(repo, "a.txt", "a\n", "a", OLD)
    second = _init(tmp_path / "second")
    _commit_file(second, "b.txt", "b\n", "b", OLD)
    snapshot.add(_ask(None, repo_dirs=(str(repo), str(second))))
    with snapshot_seat.make_snapshot_run("p5", launch_id="l", work_dir=second) as run:
        assert not (run.run_dir / "work" / "proj").exists()
        protected = snapshot_seat.load_protected(run.run_dir)
    repos = [entry.path for entry in protected.entries if entry.kind == snapshot_seat.KIND_REPO]
    assert any(_same(path, repo) for path in repos)
    assert any(_same(path, second) for path in repos)


def test_snapshot_add_takes_repo_dir(capsys, tmp_path):
    plain = tmp_path / "plain"
    plain.mkdir()
    code = cli.main(["snapshot", "add", "p5", "--at", str(int(AT)), "--repo-dir", str(plain)],
                    prog="moxi memory")
    _out, err = capsys.readouterr()
    assert code == 3 and "not in a git repository" in err
    _nothing_written()
