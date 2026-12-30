"""A seat on a memory snapshot: the plan, which reads and makes nothing; the run folder
with its state copy, its lock and its protected paths by kind; the variables that point
memory, sessions and notes at the snapshot; a launch from inside a seat; and the
refusals."""

import hashlib
import json
import os
import subprocess
import sys
import time
import tomllib
from pathlib import Path

import pytest
from memory_old_sessions import sessions_at_12
from snapshot_format_one import make_format_one
from moxi import config, files, harnesses, modules
from moxi.paths import Layout, claude_home
from moxi_sessions import api as sessions

from moxi_memory import index, links, search, settings, snapshot, snapshot_seat, state


T = sessions.testing
#: When the made-up transcript starts, a day before the test runs.
START = float(int(time.time()) - 86_400)
#: The moment the snapshot is cut at.
AT = START + 100
SESSION = "0190b000-0000-7000-8000-00000000b001"
#: A word dated before the moment, which the seat finds, and one after, which it doesn't.
BEFORE, AFTER = "quillabrent", "snorvelith"


@pytest.fixture(autouse=True)
def live_index(short_home):
    """A live index whose first full read is done: what a cut asks before it copies."""
    with index.writer() as w:
        conn = w.connect()
        index.meta_set(conn, "first_read", 1)
        conn.close()


#: The live repo each test's snapshot freezes, which the seat's working folder lies in.
PROJECT: list[Path] = []


@pytest.fixture(autouse=True)
def project_repo(tmp_path):
    """A repo with one commit before the moment, which `cut` freezes by default."""
    repo = tmp_path / "proj"
    repo.mkdir()
    _git(repo, "init", "-q", "-b", "main")
    (repo / "readme.md").write_text("readme\n")
    _git(repo, "add", "readme.md")
    _git(repo, "commit", "-q", "-m", "readme", when=int(START))
    PROJECT[:] = [repo]
    yield repo
    PROJECT.clear()


def project():
    return PROJECT[0]


def write_config(module_name, text):
    path = Layout(module_name).config_file()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)
    return path


def notes_root():
    root = links.load(links.NOTES, snapshot.NOTES_INTERFACE).api.root()
    root.mkdir(parents=True, exist_ok=True)
    return root


def plant():
    """One Claude Code session with a word before the moment and one after, read into
    the live index."""
    from moxi_memory import ingest

    t = T.ClaudeTranscript(sessions.root("claude"), session_id=SESSION, start=START)
    t.user(f"{BEFORE} is the word before the moment")
    t.clock = AT + 30
    t.user(f"{AFTER} came after the moment")
    t.write()
    config = {"harnesses": ["claude"], "index.include_subagents": True,
              "index.tail_chars": 1000, "redact.sets": ["credentials", "broad"]}
    ingest.run("walk", None, None, config=config, launcher=links.Link(links.NONE),
               then=lambda args: None)


def cut(name="p5", **kw):
    notes_root()
    kw.setdefault("repo_dirs", (str(project()),))
    return snapshot.add(snapshot.Ask(name=name, at=AT, **kw))


def tree(top):
    """Every file under `top` with the SHA-256 of its bytes."""
    out = {}
    for here, _dirs, names in os.walk(top):
        for name in names:
            path = os.path.join(here, name)
            with open(path, "rb") as fh:
                out[os.path.relpath(path, top)] = hashlib.sha256(fh.read()).hexdigest()
    return out


def seat_env(run):
    return {**os.environ, **run.env}


# -- the config copies ------------------------------------------------------------------

def test_the_config_copy_turns_the_snapshot_read_guard_on_whatever_the_operator_set():
    write_config("memory", "[guard]\nsnapshot_read = false\n")
    assert settings.read()["guard.snapshot_read"] is False
    added = cut()
    with open(added.path / snapshot.CONFIG_DIR / "memory" / "config.toml", "rb") as fh:
        assert tomllib.load(fh)["guard"]["snapshot_read"] is True


def test_the_snapshot_read_guard_is_on_by_default():
    assert settings.read()["guard.snapshot_read"] is True


# -- the plan ---------------------------------------------------------------------------

def test_the_plan_names_every_variable_and_the_run_dir_and_makes_nothing(tmp_path):
    added = cut()
    before = tree(added.path)
    plan = snapshot_seat.snapshot_plan("p5", launch_id="launch-1", work_dir=project())
    assert tree(added.path) == before
    assert not (added.path / snapshot.RUNS_DIR / "launch-1").exists()
    run_dir = added.path / snapshot.RUNS_DIR / "launch-1"
    assert (plan.name, plan.snapshot_id, plan.snapshot_dir) == ("p5", added.snapshot_id,
                                                                 added.path)
    assert plan.at == AT and plan.run_dir == run_dir and plan.work_dir == project()
    assert plan.seat_dir == run_dir / "work" / "proj"
    assert plan.cut_list == added.path / snapshot.CUT_LIST and plan.cut_list.is_file()
    config_dir = str(added.path / snapshot.CONFIG_DIR)
    assert dict(plan.env) == {
        "CLAUDE_CODE_DISABLE_AUTO_MEMORY": "1",
        "MOXI_MEMORY_CACHE_HOME": str(added.path / snapshot.CACHE_DIR),
        "MOXI_MEMORY_CONFIG_HOME": config_dir,
        "MOXI_MEMORY_DATA_HOME": str(run_dir / "data"),
        "MOXI_MEMORY_RUNTIME_DIR": str(run_dir / "runtime"),
        "MOXI_MEMORY_SNAPSHOT": str(run_dir),
        "MOXI_MEMORY_STATE_HOME": str(run_dir / "state"),
        "MOXI_NOTES_CONFIG_HOME": config_dir,
        "MOXI_SESSIONS_CONFIG_HOME": config_dir,
    }
    live_root = str(links.load(links.NOTES, snapshot.NOTES_INTERFACE).api.root())
    assert plan.notes == {live_root: added.path / snapshot.NOTES_DIR / snapshot.NOTES_ROOT_DIR}


def test_memory_publishes_the_seat_calls_as_interface_5():
    found = modules.load("memory", interface=5)
    assert found.ok
    assert found.api.snapshot_plan is snapshot_seat.snapshot_plan
    assert found.api.make_snapshot_run is snapshot_seat.make_snapshot_run
    assert found.api.SNAPSHOT_ENV == "MOXI_MEMORY_SNAPSHOT"
    assert found.api.SnapshotRefused is snapshot.Refused


# -- the run ----------------------------------------------------------------------------

def test_the_run_holds_its_own_state_and_lock_and_leaves_the_snapshot_as_it_was(
        tmp_path):
    added = cut()
    before = tree(added.path)
    with snapshot_seat.make_snapshot_run("p5", launch_id="launch-1",
                                         work_dir=project()) as run:
        run_dir = added.path / snapshot.RUNS_DIR / "launch-1"
        assert run.run_dir == run_dir and run.protected == run_dir / "protected.json"
        assert files.lock_held(run_dir / "run.lock")
        for part in ("state", "data", "runtime"):
            assert (run_dir / part).is_dir()
            if sys.platform != "win32":  # Windows keeps no owner-only mode bits
                assert (run_dir / part).stat().st_mode & 0o777 == 0o700
        db = run_dir / "state" / "memory" / state.STATE_DB
        assert os.access(db, os.W_OK) and state.path(seat_env(run)) == db
        conn = state.connect(seat_env(run))
        conn.execute("DELETE FROM sessions")
        conn.commit()
        conn.close()
        with pytest.raises(snapshot.Refused, match="already there"):
            snapshot_seat.make_snapshot_run("p5", launch_id="launch-1", work_dir=project())
    assert not files.lock_held(run_dir / "run.lock")
    after = {k: v for k, v in tree(added.path).items()
             if not k.startswith(snapshot.RUNS_DIR + os.sep)}
    assert after == before


def test_in_the_seat_memory_reads_the_frozen_index_and_the_snapshots_config(tmp_path):
    plant()
    assert search.search(AFTER).hits
    added = cut()
    with snapshot_seat.make_snapshot_run("p5", launch_id="l", work_dir=project()) as run:
        env = seat_env(run)
        assert [h.session_id for h in search.search(BEFORE, env=env).hits] == [SESSION]
        assert not search.search(AFTER, env=env).hits
        read = settings.read(env)
        assert read["guard.snapshot_read"] is True and read["ingest.timer.enabled"] is False
        assert settings.data_dir(env) == run.run_dir / "data" / "memory"
        sessions_config = Layout("sessions").config_file(env)
        with open(sessions_config, "rb") as fh:
            assert tomllib.load(fh)["cut_list"] == str(added.path / snapshot.CUT_LIST)


def test_a_run_that_fails_leaves_nothing_behind(tmp_path, monkeypatch):
    added = cut()

    def broken(*_a, **_k):
        raise snapshot.Refused("no protected paths")

    monkeypatch.setattr(snapshot_seat, "protected_paths", broken)
    with pytest.raises(snapshot.Refused, match="no protected paths"):
        snapshot_seat.make_snapshot_run("p5", launch_id="l", work_dir=project())
    assert os.listdir(added.path / snapshot.RUNS_DIR) == []


# -- the protected paths ----------------------------------------------------------------

def by_kind(protected):
    out = {}
    for entry in protected.entries:
        out.setdefault(entry.kind, {})[entry.path] = entry
    return out


def test_the_protected_paths_name_each_live_place_with_its_kind(tmp_path):
    archive = tmp_path / "archive"
    archive.mkdir()
    write_config("sessions", f"[claude]\narchives = ['{archive}']\n")
    project_notes = tmp_path / "project-notes"
    project_notes.mkdir()
    linked = tmp_path / "linked-notes"
    linked.symlink_to(project_notes)
    added = cut()
    work = project() / "work"
    work.mkdir()
    with snapshot_seat.make_snapshot_run("p5", launch_id="l", work_dir=work,
                                         notes_dir=linked) as run:
        protected = snapshot_seat.load_protected(run.run_dir)
    if sys.platform != "win32":  # the core sets a written file's mode on POSIX only
        assert run.protected.stat().st_mode & 0o777 == 0o400
    assert protected.snapshot_dir == str(added.path) and protected.run_dir == str(run.run_dir)
    kinds = by_kind(protected)
    assert set(kinds) == set(snapshot_seat.KINDS) - {snapshot_seat.KIND_GIT,
                                                     snapshot_seat.KIND_WORKTREE}
    assert set(kinds["repo"]) == {str(project())}
    notes = kinds["notes"]
    live_root = str(links.load(links.NOTES, snapshot.NOTES_INTERFACE).api.root())
    assert live_root in notes and str(linked) in notes
    assert notes[str(linked)].real == str(project_notes)
    modules_ = kinds["module"]
    for name in ("memory", "notes", "sessions"):
        layout = Layout(name)
        for place in (layout.data_dir(), layout.state_dir(), layout.cache_dir(),
                      layout.runtime_dir()):
            assert str(place) in modules_, (name, place)
    core = Layout("moxi", prefix="")
    assert str(core.data_dir()) not in modules_ and str(core.state_dir()) not in modules_
    memory_data = modules_[str(settings.data_dir())]
    frozen_notes = str(added.path / "notes")
    work_copy = str(run.run_dir / "work")
    assert memory_data.exceptions == ((frozen_notes, frozen_notes), (work_copy, work_copy))
    assert all(not e.exceptions for p, e in modules_.items() if p != str(settings.data_dir()))
    transcripts = kinds["transcripts"]
    assert str(sessions.root("claude")) in transcripts and str(archive) in transcripts
    history = set(kinds["history"])
    assert {str(claude_home() / "history.jsonl"), str(claude_home() / "file-history")} <= history


def claude_accounts(tmp_path, *, with_default):
    """Two Claude accounts in the core `accounts` list; with none marked the default, a
    list the core refuses. Gives the second account's folder."""
    second = tmp_path / "claude-second"
    config.set_value("moxi", "accounts", [
        {"id": "first", "harness": "claude", "name": "first", "home": "default",
         "default": with_default},
        {"id": "second", "harness": "claude", "name": "second", "home": str(second)},
    ], by="test")
    return second


def test_every_listed_accounts_transcripts_are_protected(tmp_path):
    second = claude_accounts(tmp_path, with_default=True)
    cut()
    with snapshot_seat.make_snapshot_run("p5", launch_id="l", work_dir=project()) as run:
        kinds = by_kind(snapshot_seat.load_protected(run.run_dir))
    assert {str(sessions.root("claude")), str(second / "projects")} <= set(kinds["transcripts"])


def test_every_listed_accounts_history_files_are_protected_each_once(tmp_path):
    """Two Claude Code accounts with folders of their own, one of them shared with a
    Codex account, and one on the harness's own folder, which comes once."""
    second, shared = tmp_path / "claude-second", tmp_path / "shared"
    config.set_value("moxi", "accounts", [
        {"id": "first", "harness": "claude", "name": "first", "home": "default",
         "default": True},
        {"id": "second", "harness": "claude", "name": "second", "home": str(second)},
        {"id": "third", "harness": "claude", "name": "third", "home": str(shared)},
        {"id": "work", "harness": "codex", "name": "work", "home": str(shared)},
    ], by="test")
    cut()
    with snapshot_seat.make_snapshot_run("p5", launch_id="l", work_dir=project()) as run:
        entries = snapshot_seat.load_protected(run.run_dir).entries
    history = [e.path for e in entries if e.kind == snapshot_seat.KIND_HISTORY]
    codex_own = harnesses.own_dir("codex")
    assert set(history) == {str(claude_home() / "history.jsonl"),
                            str(claude_home() / "file-history"),
                            str(codex_own / "history.jsonl"),
                            str(second / "history.jsonl"), str(second / "file-history"),
                            str(shared / "history.jsonl"), str(shared / "file-history")}
    assert len(history) == len(set(history))
    found = snapshot_seat._harness_places(os.environ)[1]
    assert sorted(found) == sorted(history)


def test_a_refused_accounts_list_refuses_the_seat(tmp_path):
    cut()
    claude_accounts(tmp_path, with_default=False)
    with pytest.raises(snapshot.Refused, match="core `accounts` setting can't be read"):
        snapshot_seat.make_snapshot_run("p5", launch_id="l", work_dir=project())


def test_a_linked_worktree_is_protected_with_the_main_repo_and_its_git_dir(tmp_path):
    main, worktree = _linked(tmp_path)
    cut(repo_dirs=(str(worktree),))
    with snapshot_seat.make_snapshot_run("p5", launch_id="l", work_dir=worktree) as run:
        kinds = by_kind(snapshot_seat.load_protected(run.run_dir))
    assert _same(next(iter(kinds["repo"])), worktree)
    assert _same(next(iter(kinds["worktree"])), main)
    assert _same(next(iter(kinds["git"])), main / ".git")
    assert (run.run_dir / "work" / worktree.name / "a.txt").is_file()


def _linked(tmp_path):
    """A main repo and a linked worktree, each with a commit before the moment."""
    main = tmp_path / "main"
    main.mkdir()
    _git(main, "init", "-q", "-b", "main")
    (main / "a.txt").write_text("a\n")
    _git(main, "add", "a.txt")
    _git(main, "commit", "-q", "-m", "a", when=int(START))
    sha = _git(main, "rev-parse", "HEAD").strip()
    _git(main, "branch", "feature", sha)
    worktree = tmp_path / "wt"
    _git(main, "worktree", "add", "-q", str(worktree), "feature")
    return main, worktree


def _git(repo, *args, when=None):
    env = {**os.environ, "GIT_AUTHOR_NAME": "Snapshot Test",
           "GIT_AUTHOR_EMAIL": "snapshot@example.com",
           "GIT_COMMITTER_NAME": "Snapshot Test",
           "GIT_COMMITTER_EMAIL": "snapshot@example.com"}
    if when is not None:
        env["GIT_AUTHOR_DATE"] = env["GIT_COMMITTER_DATE"] = f"{when} +0000"
    done = subprocess.run(["git", "-C", os.fspath(repo), *args], env=env,
                          capture_output=True, text=True)
    if done.returncode != 0:
        raise AssertionError(f"git {args[0]} failed: {done.stderr}")
    return done.stdout


def _same(path, other) -> bool:
    return os.path.realpath(path) == os.path.realpath(other)


def test_the_roots_the_cut_list_reads_are_protected_too(tmp_path):
    plant()
    added = cut()
    roots = snapshot_seat.cut_list_roots(added.path / snapshot.CUT_LIST)
    assert roots == (str(sessions.root("claude")),)
    archive = tmp_path / "old" / "projects"
    head = {"cut_list": 1, "at": AT, "harnesses": ["claude"], "left_out": []}
    entry = {"root": "/gone/projects", "rel_path": "p/s.jsonl",
             "archive": f"{archive}/p/s.jsonl"}
    listed = tmp_path / "cut-list.jsonl"
    listed.write_text(json.dumps(head) + "\n" + json.dumps(entry) + "\n")
    assert snapshot_seat.cut_list_roots(listed) == ("/gone/projects", str(archive))


# -- a launch from inside a seat ----------------------------------------------------------

def test_a_launch_from_inside_a_seat_runs_on_its_snapshot_and_copies_its_protected_paths(
        tmp_path):
    added = cut()
    with snapshot_seat.make_snapshot_run("p5", launch_id="outer", work_dir=project()) as outer:
        inner_env = seat_env(outer)
        plan = snapshot_seat.snapshot_plan("p5", launch_id="inner", work_dir=project(),
                                           env=inner_env)
        assert plan.snapshot_dir == added.path and plan.caller_run_dir == outer.run_dir
        assert plan.run_dir == added.path / snapshot.RUNS_DIR / "inner"
        by_run_dir = snapshot_seat.snapshot_plan(str(outer.run_dir), launch_id="inner",
                                                work_dir=project(), env=inner_env)
        assert by_run_dir == plan
        with snapshot_seat.make_snapshot_run(str(outer.run_dir), launch_id="inner",
                                             work_dir=project(), env=inner_env) as inner:
            outer_paths = snapshot_seat.load_protected(outer.run_dir)
            inner_paths = snapshot_seat.load_protected(inner.run_dir)
            assert list(inner_paths.entries) == snapshot_seat._moved(
                outer_paths.entries, outer.run_dir, inner.run_dir)
            assert inner.env["MOXI_MEMORY_SNAPSHOT"] == str(inner.run_dir)


def test_inside_a_seat_another_snapshot_is_refused(tmp_path):
    cut("p5")
    cut("p6")
    with snapshot_seat.make_snapshot_run("p5", launch_id="outer", work_dir=project()) as outer:
        with pytest.raises(snapshot.Refused, match="its own memory snapshot, not p6"):
            snapshot_seat.snapshot_plan("p6", launch_id="inner", work_dir=project(),
                                        env=seat_env(outer))


def test_inside_a_seat_another_snapshots_run_dir_is_refused(tmp_path):
    cut("p5")
    cut("p6")
    with (snapshot_seat.make_snapshot_run("p5", launch_id="outer", work_dir=project()) as outer,
          snapshot_seat.make_snapshot_run("p5", launch_id="beside", work_dir=project()) as beside,
          snapshot_seat.make_snapshot_run("p6", launch_id="other", work_dir=project()) as other):
        env = seat_env(outer)
        link = outer.run_dir.parent / "link"
        link.symlink_to(other.run_dir)
        climbed = (f"{outer.run_dir}/../../../{other.run_dir.parent.parent.name}"
                   f"/{snapshot.RUNS_DIR}/other")
        for run_dir in (other.run_dir, str(other.run_dir), link, climbed):
            with pytest.raises(snapshot.Refused, match="its own memory snapshot"):
                snapshot_seat.snapshot_plan(run_dir, launch_id="inner", work_dir=project(),
                                            env=env)
            with pytest.raises(snapshot.Refused, match="its own memory snapshot"):
                snapshot_seat.make_snapshot_run(run_dir, launch_id="inner",
                                                work_dir=project(), env=env)
        for run in (outer, beside):
            plan = snapshot_seat.snapshot_plan(run.run_dir, launch_id="inner",
                                               work_dir=project(), env=env)
            assert plan.snapshot_dir == outer.run_dir.parent.parent


# -- refusals ---------------------------------------------------------------------------

def test_a_snapshot_that_isnt_there_is_refused_with_the_cut_as_its_fix(tmp_path):
    with pytest.raises(snapshot.Refused) as caught:
        snapshot_seat.snapshot_plan("p9", launch_id="l", work_dir=project())
    assert "no memory snapshot named p9" in caught.value.what
    assert "moxi memory snapshot add p9" in caught.value.fix


def test_a_sessions_without_interface_14_cuts_a_snapshot_and_is_refused_a_seat_on_it(
        tmp_path):
    with sessions_at_12():
        added = cut()
        for launch in (snapshot_seat.snapshot_plan, snapshot_seat.make_snapshot_run):
            with pytest.raises(snapshot.Refused) as caught:
                launch("p5", launch_id="l", work_dir=project())
            assert "sessions with interface 14" in caught.value.what
            assert "offers interfaces {2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12}" in caught.value.what
            assert caught.value.fix == "upgrade moxi-sessions"
    runs = added.path / snapshot.RUNS_DIR
    assert not runs.exists() or not list(runs.iterdir())
    assert snapshot_seat.snapshot_plan("p5", launch_id="l", work_dir=project())


@pytest.mark.parametrize("launch_id", ["", "..", "a/b", "-x", "x."])
def test_a_launch_id_that_cant_name_a_run_dir_is_refused(tmp_path, launch_id):
    cut()
    with pytest.raises(snapshot.Refused, match="can't name a run folder"):
        snapshot_seat.snapshot_plan("p5", launch_id=launch_id, work_dir=project())


def test_a_relative_work_dir_is_refused():
    cut()
    with pytest.raises(snapshot.Refused, match="not an absolute path"):
        snapshot_seat.snapshot_plan("p5", launch_id="l", work_dir="work")


def unfreeze(path):
    os.chmod(path.parent, 0o700)
    if path.exists():
        os.chmod(path, 0o600)


@pytest.mark.parametrize("damage", ["garbage", "empty", "no-root", "gone"])
def test_a_snapshot_whose_cut_list_cant_be_read_is_refused(tmp_path, damage):
    added = cut()
    listed = added.path / snapshot.CUT_LIST
    unfreeze(listed)
    head = json.dumps({"cut_list": 1, "at": AT, "harnesses": [], "left_out": []})
    if damage == "gone":
        listed.unlink()
    else:
        listed.write_text({"garbage": "not json\n", "empty": "",
                           "no-root": head + '\n{"rel_path": "a"}\n'}[damage])
    with pytest.raises(snapshot.Refused, match="cut list .* can't be read"):
        snapshot_seat.snapshot_plan("p5", launch_id="l", work_dir=project())
    assert not (added.path / snapshot.RUNS_DIR / "l").exists()


def test_a_snapshot_cut_under_an_index_schema_this_memory_cant_read_is_refused(tmp_path):
    added = cut()
    manifest = added.path / snapshot.MANIFEST
    unfreeze(manifest)
    text = manifest.read_text()
    manifest.write_text(text.replace(f"schema = {len(index.SCHEMA)}",
                                     f"schema = {len(index.SCHEMA) + 1}"))
    with pytest.raises(snapshot.Refused, match="this memory can't read"):
        snapshot_seat.snapshot_plan("p5", launch_id="l", work_dir=project())


def test_a_snapshot_of_format_1_gives_a_plan_and_a_run_with_the_sandbox_off():
    plant()
    added = cut()
    old = make_format_one(added.path)
    plan = snapshot_seat.snapshot_plan("p5", launch_id="l", work_dir=project())
    assert plan.cut_list == old
    with snapshot_seat.make_snapshot_run("p5", launch_id="l", work_dir=project()) as run:
        transcripts = {e.path for e in snapshot_seat.load_protected(run.run_dir).entries
                       if e.kind == "transcripts"}
        assert str(sessions.root("claude")) in transcripts
        done = subprocess.run([sys.executable, "-m", "moxi", "sessions", "read", SESSION],
                              env=seat_env(run), capture_output=True, text=True,
                              timeout=120, check=False)
        assert done.returncode == 0, done.stderr
        assert BEFORE in done.stdout and AFTER not in done.stdout
    assert sorted(os.listdir(added.path / snapshot.RUNS_DIR)) == ["l"]
    assert "cut-list.jsonl" in os.listdir(added.path)
    assert "sessions.jsonl" not in os.listdir(added.path)


def test_a_snapshot_holding_both_names_reads_the_new_one():
    added = cut()
    os.chmod(added.path, 0o700)
    (added.path / "cut-list.jsonl").write_text("not json\n")
    plan = snapshot_seat.snapshot_plan("p5", launch_id="l", work_dir=project())
    assert plan.cut_list == added.path / "sessions.jsonl"


def test_a_snapshot_of_a_newer_format_is_refused_as_cut_by_a_newer_memory():
    added = cut()
    manifest = added.path / snapshot.MANIFEST
    unfreeze(manifest)
    text = manifest.read_text()
    manifest.write_text(text.replace("format = 2\n", "format = 3\n", 1))
    with pytest.raises(snapshot.Refused, match="cut by a newer memory"):
        snapshot_seat.snapshot_plan("p5", launch_id="l", work_dir=project())


def test_a_snapshot_missing_its_state_template_is_refused(tmp_path):
    added = cut()
    template = added.path / snapshot.STATE_TEMPLATE_DIR / state.STATE_DB
    unfreeze(template)
    template.unlink()
    with pytest.raises(snapshot.Refused, match="lacks state.db"):
        snapshot_seat.snapshot_plan("p5", launch_id="l", work_dir=project())


def test_a_path_that_is_not_a_run_dir_is_refused(tmp_path):
    cut()
    with pytest.raises(snapshot.Refused, match="not a memory snapshot seat's run folder"):
        snapshot_seat.snapshot_plan(str(tmp_path), launch_id="l", work_dir=project())


def test_the_run_and_its_protected_paths_name_nothing_of_the_test(tmp_path):
    added = cut("zandrel-plan")
    with snapshot_seat.make_snapshot_run("zandrel-plan", launch_id="l",
                                         work_dir=project()) as run:
        assert "zandrel" not in str(run.run_dir)
        assert "zandrel" not in "".join(run.env.values())
        assert "zandrel" not in Path(run.protected).read_text()
    assert added.snapshot_id in str(run.run_dir)
