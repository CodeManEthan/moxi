"""The export of one project's sessions (which sessions it takes, what it writes, the
rewrite of only what changed, the filter, the commit and push, its refusals) and the
import that builds an index from it."""

import json
import os
import subprocess
import time

import moxi_secrets
import pytest
from moxi.paths import Layout
from moxi_sessions import api

from moxi_memory import export, links, rows, state, table
from moxi_memory import ingest
from moxi_memory.cli import main

T = api.testing
TOKEN = "ghp_" + "aB3dE5fG7hJ9kL1mN3pQ5rS7tU9vW1xY3z5A"     # a 40-character token
CONFIG = {"harnesses": ["claude"], "index.include_subagents": False,
          "index.tail_chars": 1000, "redact.sets": ["credentials", "broad"]}


def run(mode="walk", **kw):
    kw.setdefault("config", dict(CONFIG))
    kw.setdefault("launcher", links.Link(links.NONE))
    kw.setdefault("then", lambda args: None)
    return ingest.run(mode, None, None, **kw)


_serial = [0]


def session(cwd, *texts, sid=None):
    _serial[0] += 1
    n = _serial[0]
    t = T.ClaudeTranscript(api.root("claude"),
                           session_id=sid or f"0190b000-0000-7000-8000-{n:012x}", cwd=str(cwd))
    t._count = n * 1000
    for text in texts:
        t.user(text)
        t.assistant(f"an answer to {text}")
    t.write()
    return t


def repo(path):
    (path / ".git").mkdir(parents=True)
    return path


def worktree(main, tree):
    gitdir = main / ".git" / "worktrees" / tree.name
    gitdir.mkdir(parents=True)
    (gitdir / "commondir").write_text("../..\n")
    tree.mkdir(parents=True)
    (tree / ".git").write_text(f"gitdir: {gitdir}\n")
    return tree


def q(path):
    """The path as a TOML string; JSON's escapes are TOML's, so a Windows path's
    backslashes stay backslashes."""
    return json.dumps(str(path))


def configure(text):
    path = Layout("memory").config_file()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def names(*words):
    path = Layout("secrets").config_file()
    path.parent.mkdir(parents=True, exist_ok=True)
    listed = ", ".join(f'"{w}"' for w in words)
    path.write_text(f"[private_names]\nwords = [{listed}]\n", encoding="utf-8")


def files_in(out_dir):
    return sorted(p.name for p in (out_dir / "sessions").iterdir())


def lines_of(path):
    return [json.loads(line) for line in path.read_text().splitlines()]


@pytest.fixture
def world(tmp_path):
    """Two projects named `api` in different folders, a worktree of the first, a nested
    repo inside it, and the export folder."""
    a = repo(tmp_path / "a" / "api")
    b = repo(tmp_path / "b" / "api")
    (a / "pkg").mkdir()
    inner = repo(a / "vendor" / "lib")
    wt = worktree(a, tmp_path / "wt" / "api-feature")
    out = tmp_path / "out"
    out.mkdir()
    return {"a": a, "b": b, "inner": inner, "wt": wt, "out": out, "tmp": tmp_path}


def test_only_sessions_inside_the_root_are_exported_whatever_the_label(world):
    mine = session(world["a"] / "pkg", "work in a")
    theirs = session(world["b"], "work in b")
    in_tree = session(world["wt"], "work in a worktree")
    nested = session(world["inner"], "work in the nested repo")
    run()
    done = export.export(world["a"], to=world["out"], push=False)
    assert done.ok and done.sessions == 2 and done.nested == 1
    assert files_in(world["out"]) == sorted([f"{mine.session_id}.jsonl",
                                             f"{in_tree.session_id}.jsonl"])
    assert theirs.session_id not in " ".join(files_in(world["out"]))
    assert nested.session_id not in " ".join(files_in(world["out"]))
    assert any("1 in a nested project" in line for line in done.lines)


def test_a_worktree_session_stays_in_once_its_worktree_is_gone(world):
    import shutil

    t = session(world["wt"], "worktree work")
    run()
    shutil.rmtree(world["wt"])
    done = export.export(world["a"], to=world["out"], push=False)
    assert files_in(world["out"]) == [f"{t.session_id}.jsonl"] and done.sessions == 1
    run("rebuild")
    done = export.export(world["a"], to=world["out"], push=False)
    assert files_in(world["out"]) == [f"{t.session_id}.jsonl"] and done.sessions == 1


def test_the_nearest_root_of_export_dirs_takes_a_nested_projects_sessions(world):
    inner_out = world["tmp"] / "inner-out"
    inner_out.mkdir()
    sub = world["a"] / "sub"
    sub.mkdir()
    configure(f'[export.dirs]\n{q(world["a"])} = {q(world["out"])}\n'
              f'{q(sub)} = {q(inner_out)}\n')
    outer = session(world["a"], "outer work")
    inner = session(sub, "inner work")
    run()
    done = export.export(world["a"], push=False)
    assert done.ok and done.to == str(world["out"]) and done.nested == 1
    assert files_in(world["out"]) == [f"{outer.session_id}.jsonl"]
    done = export.export(sub, push=False)
    assert done.ok and files_in(inner_out) == [f"{inner.session_id}.jsonl"]


def test_a_session_with_no_cwd_recorded_is_left_out_and_counted(world):
    t = session(world["a"], "old work")
    run()
    with state.connect() as sc:
        sc.execute("UPDATE sessions SET cwd = NULL, main_cwd = NULL")
    done = export.export(world["a"], to=world["out"], push=False)
    assert done.ok and done.sessions == 0 and done.no_cwd == 1
    assert any("1 with no folder recorded" in line for line in done.lines)
    run("rebuild")
    done = export.export(world["a"], to=world["out"], push=False)
    assert done.sessions == 1 and files_in(world["out"]) == [f"{t.session_id}.jsonl"]


def test_a_scratch_launch_is_left_out(world):
    t = session(world["a"], "scratch work")
    run()
    with state.connect() as sc:
        sc.execute("UPDATE sessions SET kind = ?", (table.SCRATCH,))
    done = export.export(world["a"], to=world["out"], push=False)
    assert done.sessions == 0 and done.scratch == 1
    assert t.session_id


def test_a_child_launch_is_left_out_and_counted_with_scratch_and_fork(world):
    session(world["a"], "child preset work")
    run()
    with state.connect() as sc:
        sc.execute("UPDATE sessions SET kind = ?", (table.CHILD,))
    done = export.export(world["a"], to=world["out"], push=False)
    assert done.sessions == 0 and done.scratch == 1
    assert not list(world["out"].rglob("*.jsonl"))
    assert any("1 launched as scratch, fork or child" in line for line in done.lines)


# -- a fork's own turns ---------------------------------------------------------------------

#: When the launcher wrote a fork's launch row, in epoch seconds: a whole second, so a time
#: a millisecond before it is written exactly.
FORKED_AT = 1_796_544_000.0
PARENT_ID = "0190b000-0000-7000-8000-00000000f000"
FORK_ID = "0190b000-0000-7000-8000-00000000f001"
FORK2_ID = "0190b000-0000-7000-8000-00000000f002"


def timed(cwd, sid, *turns):
    """A transcript whose user lines are written at the times given: (time, text)."""
    _serial[0] += 1
    t = T.ClaudeTranscript(api.root("claude"), session_id=sid, cwd=str(cwd), step=0.0)
    t._count = _serial[0] * 1000
    for at, text in turns:
        t.clock = at
        t.user(text)
    t.write()
    return t


def launch_row(request_id, session_id, at, **more):
    """A launch row written to the launch log by the launcher itself, at `at` (epoch
    seconds); returns the row's `created_at` as the log holds it."""
    from datetime import datetime, timezone

    store = pytest.importorskip("moxi_launcher.store")
    conn = store.connect()
    try:
        row = store.insert(conn, request_id=request_id, by="someone", harness="claude",
                           target="slot", cwd="/work", values={"cwd": "/work"},
                           argv=["claude"], env={}, posture="operator",
                           session_id=session_id,
                           at=store.stamp(datetime.fromtimestamp(at, timezone.utc)),
                           **more).row
    finally:
        conn.close()
    return row.created_at


def mark(kind, *session_ids):
    with state.connect() as sc:
        for sid in session_ids:
            sc.execute("UPDATE sessions SET kind = ? WHERE session_id = ?", (kind, sid))


def texts_of(out_dir, sid):
    return [line["text"] for line in lines_of(out_dir / "sessions" / f"{sid}.jsonl")]


COPIED = ((FORKED_AT - 60, "copied from the parent long before"),
          (FORKED_AT - 0.001, "copied a millisecond before the fork"))
OWN = ((FORKED_AT, "the fork's own turn at its launch"),
       (FORKED_AT + 5, "the fork's own later turn"))


def test_a_fork_exports_its_own_turns_from_its_launch_on(world):
    timed(world["a"], PARENT_ID, *COPIED)
    timed(world["a"], FORK_ID, *COPIED, *OWN)
    created = launch_row("f1", FORK_ID, FORKED_AT, fork_of=PARENT_ID)
    assert created.endswith("Z") and export.epoch(created) == FORKED_AT
    run()
    mark(table.FORK, FORK_ID)
    with state.connect() as sc:
        assert sc.execute("SELECT kind FROM sessions WHERE session_id = ?",
                          (FORK_ID,)).fetchone()[0] == "fork"
    done = export.export(world["a"], to=world["out"], push=False)
    assert done.ok and done.sessions == 2 and done.scratch == 0
    assert texts_of(world["out"], FORK_ID) == [text for _, text in OWN]
    assert texts_of(world["out"], PARENT_ID) == [text for _, text in COPIED]
    times = [line["time"] for line in lines_of(world["out"] / "sessions"
                                                   / f"{FORK_ID}.jsonl")]
    assert times == [FORKED_AT, FORKED_AT + 5]


def test_a_resumed_fork_keeps_the_cutoff_of_its_first_launch(world):
    timed(world["a"], FORK_ID, *COPIED, *OWN)
    launch_row("f1", FORK_ID, FORKED_AT, fork_of=PARENT_ID)
    launch_row("f2", FORK_ID, FORKED_AT + 3, fork_of=PARENT_ID, resume_of="f1",
               starting_s=0.0)
    run()
    mark(table.FORK, FORK_ID)
    done = export.export(world["a"], to=world["out"], push=False)
    assert done.ok and done.sessions == 1
    assert texts_of(world["out"], FORK_ID) == [text for _, text in OWN]


def test_a_fork_of_a_fork_leaves_out_its_parents_and_grandparents_turns(world):
    second = ((FORKED_AT + 100, "the second fork's own turn"),)
    timed(world["a"], PARENT_ID, *COPIED)
    timed(world["a"], FORK_ID, *COPIED, *OWN)
    timed(world["a"], FORK2_ID, *COPIED, *OWN, *second)
    launch_row("f1", FORK_ID, FORKED_AT, fork_of=PARENT_ID)
    launch_row("f2", FORK2_ID, FORKED_AT + 100, fork_of=FORK_ID)
    run()
    mark(table.FORK, FORK_ID, FORK2_ID)
    done = export.export(world["a"], to=world["out"], push=False)
    assert done.ok and done.sessions == 3
    assert texts_of(world["out"], FORK_ID) == [text for _, text in OWN]
    assert texts_of(world["out"], FORK2_ID) == [text for _, text in second]


def _forks_left_out_whole(world):
    timed(world["a"], PARENT_ID, *COPIED)
    timed(world["a"], FORK_ID, *COPIED, *OWN)
    run()
    mark(table.FORK, FORK_ID)
    done = export.export(world["a"], to=world["out"], push=False)
    assert done.ok and done.sessions == 1 and done.scratch == 1
    assert files_in(world["out"]) == [f"{PARENT_ID}.jsonl"]
    assert any("1 launched as scratch, fork or child" in line for line in done.lines)


def test_without_the_launcher_a_fork_is_left_out_whole_and_counted(world, monkeypatch):
    import moxi.modules

    launch_row("f1", FORK_ID, FORKED_AT, fork_of=PARENT_ID)
    real = moxi.modules.available
    monkeypatch.setattr(moxi.modules, "available",
                        lambda name: name != "launcher" and real(name))
    assert links.launcher_forks().state == links.NONE
    _forks_left_out_whole(world)


def test_a_launcher_without_interface_6_leaves_a_fork_out_whole(world, monkeypatch):
    import moxi.modules

    module = pytest.importorskip("moxi_launcher.module")
    launch_row("f1", FORK_ID, FORKED_AT, fork_of=PARENT_ID)
    monkeypatch.setattr(module, "INTERFACES", frozenset({1, 2, 3, 4, 5}))
    moxi.modules.reset()
    try:
        link = links.launcher_forks()
        assert link.state == links.NONE and links.NO_INTERFACE in link.reason
        _forks_left_out_whole(world)
    finally:
        moxi.modules.reset()


def test_a_fork_the_launcher_doesnt_know_or_cant_read_is_left_out_whole(world,
                                                                        monkeypatch):
    launcher_api = pytest.importorskip("moxi_launcher.api")
    _forks_left_out_whole(world)

    def busy(ids, **kw):
        raise launcher_api.Busy("the launch log is busy")

    launch_row("f1", FORK_ID, FORKED_AT, fork_of=PARENT_ID)
    monkeypatch.setattr(launcher_api, "fork_points", busy)
    done = export.export(world["a"], to=world["out"], push=False)
    assert done.ok and done.scratch == 1 and files_in(world["out"]) == [
        f"{PARENT_ID}.jsonl"]


def test_a_fork_made_by_hand_has_no_kind_and_is_exported_whole(world):
    timed(world["a"], FORK_ID, *COPIED, *OWN)
    run()
    with state.connect() as sc:
        assert sc.execute("SELECT kind FROM sessions WHERE session_id = ?",
                          (FORK_ID,)).fetchone()[0] is None
    done = export.export(world["a"], to=world["out"], push=False)
    assert done.ok and done.sessions == 1 and done.scratch == 0
    assert texts_of(world["out"], FORK_ID) == [text for _, text in (*COPIED, *OWN)]


def test_the_launcher_extra_admits_the_launcher_with_fork_points():
    from importlib.metadata import requires

    from packaging.requirements import Requirement
    from packaging.version import Version

    [req] = [req for req in map(Requirement, requires("moxi-memory"))
             if req.name == "moxi-launcher" and req.marker
             and req.marker.evaluate({"extra": "launcher"})]
    # launcher 0.1.5 is the first released with fork_points; a release raises the floor past it.
    [floor] = [Version(spec.version) for spec in req.specifier if spec.operator == ">="]
    assert floor >= Version("0.1.5") and floor in req.specifier
    assert "0.2.0" not in req.specifier
    assert export.LEFT_KINDS == (table.SCRATCH, table.CHILD)


def test_the_files_hold_the_rows_and_never_the_roots_path(world):
    t = session(world["a"], "a prompt about widgets")
    run()
    done = export.export(world["a"], to=world["out"], push=False)
    assert done.root_name == "api"
    got = lines_of(world["out"] / "sessions" / f"{t.session_id}.jsonl")
    assert {line["tier"] for line in got} == {1}
    assert {line["kind"] for line in got} >= {"user", "assistant"}
    prompt = next(line for line in got if line["text"] == "a prompt about widgets")
    assert prompt["session_id"] == t.session_id and prompt["harness"] == "claude"
    assert len(prompt["key"]) == export.KEY_CHARS and "|" not in prompt["key"]
    manifest = json.loads((world["out"] / export.MANIFEST).read_text())
    assert manifest == {"format": export.FORMAT, "redact_version": manifest["redact_version"],
                        "export_redact_version": rows.redact_version(),
                        "sets": ["credentials", "broad", "private-names"],
                        "root_name": "api"}
    for path in world["out"].rglob("*"):
        if path.is_file():
            assert str(world["tmp"]) not in path.read_text()


def test_only_what_changed_is_rewritten_and_a_session_that_left_is_removed(world):
    first = session(world["a"], "first")
    second = session(world["a"], "second")
    run()
    assert export.export(world["a"], to=world["out"], push=False).written == 2
    stamp = os.stat(world["out"] / "sessions" / f"{first.session_id}.jsonl").st_mtime_ns
    again = export.export(world["a"], to=world["out"], push=False)
    assert (again.written, again.removed) == (0, 0)
    second.user("more on the second")
    second.flush()
    run()
    again = export.export(world["a"], to=world["out"], push=False)
    assert (again.written, again.removed) == (1, 0)
    assert os.stat(world["out"] / "sessions"
                   / f"{first.session_id}.jsonl").st_mtime_ns == stamp
    os.remove(second.path)
    run("rebuild")
    again = export.export(world["a"], to=world["out"], push=False)
    assert (again.sessions, again.removed) == (1, 1)
    assert files_in(world["out"]) == [f"{first.session_id}.jsonl"]


def test_a_hit_is_redacted_in_the_file_and_counted(world):
    names("acmecorp")
    t = session(world["a"], "the acmecorp deal is on")
    run()
    done = export.export(world["a"], to=world["out"], push=False)
    assert done.ok and done.redactions >= 1
    body = (world["out"] / "sessions" / f"{t.session_id}.jsonl").read_text()
    assert "acmecorp" not in body and "[REDACTED:" in body


def test_the_root_dir_name_goes_through_the_filter(world):
    secret_root = repo(world["tmp"] / "acmecorp")
    names("acmecorp")
    session(secret_root, "plain work")
    run()
    done = export.export(secret_root, to=world["out"], push=False)
    assert done.ok and "acmecorp" not in done.root_name
    assert "acmecorp" not in (world["out"] / export.MANIFEST).read_text()
    assert not any("acmecorp" in line for line in done.lines)


def test_a_set_that_cant_run_stops_the_export_before_anything_is_written(world,
                                                                          monkeypatch):
    session(world["a"], "work")
    run()

    def broken(text, sets):
        raise moxi_secrets.SetUnavailable("private_names.words can't be read")

    monkeypatch.setattr(rows, "redact", broken)
    done = export.export(world["a"], to=world["out"], push=False)
    assert not done.ok and "nothing was written" in done.refused
    assert list(world["out"].iterdir()) == []


def test_a_set_that_fails_mid_export_writes_nothing(world, monkeypatch):
    session(world["a"], "work")
    run()
    real = rows.redact
    calls = []

    def fails_later(text, sets):
        calls.append(text)
        if len(calls) > 3:
            raise moxi_secrets.SetUnavailable("private_names.words can't be read")
        return real(text, sets)

    monkeypatch.setattr(rows, "redact", fails_later)
    done = export.export(world["a"], to=world["out"], push=False)
    assert not done.ok and list(world["out"].iterdir()) == []


def test_refusals_name_what_to_do(world, tmp_path):
    session(world["a"], "work")
    run()
    done = export.export(world["a"])
    assert not done.ok and "export.dirs names no export folder for" in done.refused
    done = export.export(world["a"], to=tmp_path / "missing", push=False)
    assert not done.ok and "is not a folder; clone" in done.refused
    plain = tmp_path / "plain"
    plain.mkdir()
    done = export.export(None, to=world["out"], cwd=plain, push=False)
    assert not done.ok and "--root" in done.refused


def test_an_export_into_the_projects_own_checkout_is_refused(world):
    session(world["a"], "work")
    run()
    for to in (world["a"], world["a"].parent, world["wt"]):
        for push in (True, False):
            done = export.export(world["a"], to=to, push=push)
            assert not done.ok and "own checkout" in done.refused, (to, push)
    configure(f'[export.dirs]\n{q(world["a"])} = {q(world["a"])}\n')
    done = export.export(world["a"])
    assert not done.ok and "own checkout" in done.refused
    assert not (world["a"] / export.MANIFEST).exists()
    assert not (world["wt"] / export.MANIFEST).exists()


def test_a_worktree_of_the_projects_repo_is_refused_when_the_root_is_a_subfolder(
        tmp_path):
    mono = tmp_path / "mono"
    subprocess.run(["git", "init", "-q", str(mono)], check=True)
    subprocess.run(["git", "-C", str(mono), "-c", "user.name=t", "-c",
                    "user.email=t@example.com", "commit", "-q", "--allow-empty", "-m", "x"],
                   check=True)
    tree = tmp_path / "mono-wt"
    subprocess.run(["git", "-C", str(mono), "worktree", "add", "-q", str(tree)], check=True)
    (mono / "api").mkdir()
    session(mono / "api", "work")
    run()
    for push in (True, False):
        done = export.export(mono / "api", to=tree, push=push)
        assert not done.ok and "own checkout" in done.refused, push
    assert not (tree / export.MANIFEST).exists() and not (tree / "sessions").exists()


def test_another_worktree_of_a_bare_repo_or_a_place_in_its_work_tree_is_refused(
        tmp_path):
    def git(*args):
        subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.com",
                        *args], check=True, capture_output=True)

    src = tmp_path / "src"
    git("init", "-q", str(src))
    git("-C", str(src), "commit", "-q", "--allow-empty", "-m", "x")
    bare = tmp_path / "proj.git"
    git("clone", "-q", "--bare", str(src), str(bare))
    wt1, wt2 = tmp_path / "wt1", tmp_path / "wt2"
    git("-C", str(bare), "worktree", "add", "-q", str(wt1))
    git("-C", str(bare), "worktree", "add", "-q", str(wt2))
    (wt1 / "api").mkdir()
    (wt1 / "docs").mkdir()
    session(wt1 / "api", "work")
    run()
    cases = [(wt1 / "api", wt2), (wt1, wt2), (wt1 / "api", wt1 / "docs")]
    for root, to in cases:
        for push in (True, False):
            done = export.export(root, to=to, push=push)
            assert not done.ok and "own checkout" in done.refused, (root, to, push)
    for to in (wt2, wt1 / "docs"):
        assert not (to / export.MANIFEST).exists() and not (to / "sessions").exists()


def test_the_root_defaults_to_the_git_work_tree_and_a_worktree_stands_for_its_main(
        tmp_path):
    main_tree = tmp_path / "proj"
    subprocess.run(["git", "init", "-q", str(main_tree)], check=True)
    subprocess.run(["git", "-C", str(main_tree), "-c", "user.name=t", "-c",
                    "user.email=t@example.com", "commit", "-q", "--allow-empty", "-m", "x"],
                   check=True)
    tree = tmp_path / "proj-wt"
    subprocess.run(["git", "-C", str(main_tree), "worktree", "add", "-q", str(tree)],
                   check=True)
    (main_tree / "pkg").mkdir()
    assert export.project_root(cwd=main_tree / "pkg") == str(main_tree)
    assert export.project_root(cwd=tree) == str(main_tree)


@pytest.fixture
def silent(monkeypatch):
    """A function that makes each git command holding `word` run out of time."""
    from moxi import proc

    real = proc.run

    def silence(word):
        def run(argv, **options):
            if word in argv:
                raise subprocess.TimeoutExpired(argv, options["timeout_s"])
            return real(argv, **options)

        monkeypatch.setattr(proc, "run", run)

    return silence


NO_ANSWER = "git gave no answer in 30 seconds"


def test_a_root_git_gave_no_answer_for_is_not_called_outside_git(tmp_path, silent):
    with pytest.raises(export.Refused, match="is in no git work tree"):
        export.project_root(cwd=tmp_path)
    silent("--show-toplevel")
    with pytest.raises(export.Refused) as caught:
        export.project_root(cwd=tmp_path)
    assert str(caught.value) == (
        f"git can't say which work tree {tmp_path} is in ({NO_ANSWER}); run export in the "
        "project's checkout, or give --root")


def test_the_root_is_read_from_the_cwd_not_from_the_shells_git_dir(tmp_path, monkeypatch):
    for name in ("one", "other"):
        subprocess.run(["git", "init", "-q", str(tmp_path / name)], check=True)
    monkeypatch.setenv("GIT_DIR", str(tmp_path / "other" / ".git"))
    monkeypatch.setenv("GIT_WORK_TREE", str(tmp_path / "other"))
    assert export.project_root(cwd=tmp_path / "one") == os.path.realpath(tmp_path / "one")


def test_an_export_says_when_git_cant_tell_whose_checkout_it_writes_to(world, silent):
    session(world["a"], "work")
    run()
    assert len(export.export(world["a"], to=world["out"], push=False).lines) == 1
    silent("--git-common-dir")
    done = export.export(world["a"], to=world["out"], push=False)
    assert done.ok and done.lines[-1] == (
        f"memory export: git couldn't say whether {done.to} is in a work tree of the "
        f"project's repo ({NO_ANSWER}); only their folders were compared")
    # What the folders show still holds.
    done = export.export(world["a"], to=world["wt"], push=False)
    assert not done.ok and "own checkout" in done.refused


def test_the_cli_prints_the_lines_and_exits_with_the_code(world, capsys):
    session(world["a"], "work")
    run()
    assert main(["export", "--root", str(world["a"]), "--to", str(world["out"]),
                 "--no-push"]) == 0
    out = capsys.readouterr().out
    assert out.startswith("memory export: api to ")
    assert main(["export", "--root", str(world["a"])]) == 1
    assert "refused" in capsys.readouterr().out


# -- the commit and push -----------------------------------------------------------------

def git(*args, cwd=None):
    return subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True,
                          text=True).stdout


@pytest.fixture
def clone(tmp_path):
    """A clone of an empty bare repo, the export folder a user keeps."""
    remote = tmp_path / "remote.git"
    git("init", "-q", "--bare", "-b", "main", str(remote))
    clone_dir = tmp_path / "clone"
    git("clone", "-q", str(remote), str(clone_dir))
    git("-C", str(clone_dir), "checkout", "-q", "-b", "main")
    return clone_dir, remote


def test_an_export_commits_and_pushes_through_repos_committer(world, clone):
    from moxi_memory import api

    clone_dir, remote = clone
    assert links.repo().ready
    t = session(world["a"], "work to push")
    run()
    done = api.export(world["a"], to=clone_dir)
    assert done.ok and done.commit.startswith("repo: memory/export committed")
    assert "pushed main" in done.commit and done.lines[-1] == done.commit
    pushed = git("--git-dir", str(remote), "ls-tree", "-r", "--name-only", "main")
    assert pushed.split() == ["export.json", f"sessions/{t.session_id}.jsonl"]
    assert "memory: export of api" in git("--git-dir", str(remote), "log", "-1",
                                          "--format=%s", "main")
    again = api.export(world["a"], to=clone_dir)
    assert again.ok and "nothing to commit" in again.commit


def test_no_push_writes_the_files_and_commits_nothing(world, clone):
    clone_dir, remote = clone
    session(world["a"], "work")
    run()
    done = export.export(world["a"], to=clone_dir, push=False)
    assert done.ok and done.commit is None and (clone_dir / export.MANIFEST).is_file()
    assert git("-C", str(clone_dir), "status", "--porcelain").strip()
    assert main(["export", "--root", str(world["a"]), "--to", str(clone_dir),
                 "--no-push"]) == 0


def test_an_export_dir_that_is_no_clones_top_is_refused_when_pushing(world, clone):
    clone_dir, _ = clone
    inside = clone_dir / "deeper"
    inside.mkdir()
    session(world["a"], "work")
    run()
    done = export.export(world["a"], to=inside)
    assert not done.ok and "top of a git clone" in done.refused
    assert export.export(world["a"], to=inside, push=False).ok


def test_a_clone_git_gave_no_answer_for_is_refused_with_that_reason(world, clone, silent):
    session(world["a"], "work")
    run()
    silent("--show-toplevel")
    done = export.export(world["a"], to=clone[0])
    assert not done.ok and done.refused == (
        f"git can't say whether {os.path.realpath(clone[0])} is the top of a git clone "
        f"({NO_ANSWER}); clone the project's private export repo there, or give --no-push")


def test_the_repo_extra_asks_for_a_repo_whose_commit_takes_wait_s():
    from importlib.metadata import requires

    from packaging.requirements import Requirement
    from packaging.version import Version

    [req] = [req for req in map(Requirement, requires("moxi-memory"))
             if req.name == "moxi-repo" and req.marker
             and req.marker.evaluate({"extra": "repo"})]
    # repo 0.1.2 is the first with wait_s; a release raises the floor past it.
    [floor] = [Version(spec.version) for spec in req.specifier if spec.operator == ">="]
    assert floor >= Version("0.1.2") and floor in req.specifier


def test_memory_offers_export_as_interface_3():
    import moxi.modules

    from moxi_memory import api, module

    assert {2, 3, 4} <= module.INTERFACES
    moxi.modules.reset()
    found = moxi.modules.load("memory", interface=3)
    assert found.ok, found.reason
    assert found.api.export is api.export


def test_without_repo_the_export_writes_and_says_to_commit(world, monkeypatch):
    monkeypatch.setattr(links, "repo", lambda: links.Link(links.NONE,
                                                          reason="repo is not installed"))
    session(world["a"], "work")
    run()
    done = export.export(world["a"], to=world["out"])
    assert done.ok and done.commit is None
    assert done.lines[-1] == (f"memory export: not committed: {export.REPO_INSTALL} turns "
                              f"it on; commit and push {world['out']} yourself")


def _reader(monkeypatch, *, answer):
    monkeypatch.setattr("moxi_repo.api.reads_anonymously", lambda url: answer(url)
                        if callable(answer) else answer)


def _project(path, *urls):
    """A real git checkout whose remotes are `urls`, each `name=url`."""
    path.mkdir(parents=True)
    git("init", "-q", cwd=path)
    for spec in urls:
        name, url = spec.split("=", 1)
        git("-C", str(path), "remote", "add", name, url)
    return path


def _with_userinfo(secret: str, rest: str) -> str:
    """An https URL with `secret` in the userinfo. The scheme is split in two."""
    return "https:/" + f"/user:{secret}@{rest}"


def test_a_push_address_that_reads_with_no_credentials_is_refused(world, clone,
                                                                   monkeypatch):
    clone_dir, _remote = clone
    kept = "https://example.invalid/acme/mem-kept.git"
    opened = _with_userinfo("s3cret", "example.invalid/acme/mem-open.git")
    git("-C", str(clone_dir), "remote", "set-url", "origin", kept)
    git("-C", str(clone_dir), "remote", "set-url", "--add", "--push", "origin", opened)
    _reader(monkeypatch, answer=lambda url: "mem-open" in url)
    done = export.export(world["a"], to=clone_dir)
    assert not done.ok and done.refused is not None
    assert "https://example.invalid/acme/mem-open" in done.refused
    assert "reads with no credentials" in done.refused and "--no-push" in done.refused
    assert "s3cret" not in done.refused and "user:" not in done.refused
    assert not (clone_dir / export.MANIFEST).exists()
    assert not (clone_dir / export.SESSIONS_DIR).exists()


def test_a_push_address_of_the_projects_own_repo_is_refused(tmp_path, clone, monkeypatch):
    proj = _project(tmp_path / "api", "origin=https://example.invalid/acme/else.git",
                    "upstream=ssh://git@example.invalid/acme/api.git")
    clone_dir, _remote = clone
    git("-C", str(clone_dir), "remote", "set-url", "origin",
        "https://example.invalid/acme/api/")
    _reader(monkeypatch, answer=False)
    done = export.export(proj, to=clone_dir)
    assert not done.ok and done.refused is not None
    assert "https://example.invalid/acme/api" in done.refused
    assert "own repo" in done.refused and "--no-push" in done.refused
    assert not (clone_dir / export.MANIFEST).exists()


def test_a_push_address_that_differs_only_in_case_is_the_projects_own_repo(
        tmp_path, clone, monkeypatch):
    proj = _project(tmp_path / "api", "origin=https://example.invalid/acme/api.git")
    clone_dir, _remote = clone
    git("-C", str(clone_dir), "remote", "set-url", "origin",
        "git@Example.invalid:Acme/Api.git")
    _reader(monkeypatch, answer=False)
    done = export.export(proj, to=clone_dir)
    assert not done.ok and done.refused is not None
    assert "https://example.invalid/Acme/Api" in done.refused and "own repo" in done.refused
    assert not (clone_dir / export.MANIFEST).exists()


def test_without_repo_an_address_of_the_projects_own_repo_is_still_refused(
        tmp_path, clone, monkeypatch):
    monkeypatch.setattr(links, "repo", lambda: links.Link(links.NONE,
                                                          reason="repo is not installed"))
    proj = _project(tmp_path / "api", "origin=https://example.invalid/acme/api.git")
    clone_dir, _remote = clone
    git("-C", str(clone_dir), "remote", "set-url", "origin",
        "git@example.invalid:acme/api.git")
    done = export.export(proj, to=clone_dir)
    assert not done.ok and "own repo" in (done.refused or "")
    assert not (clone_dir / export.MANIFEST).exists()


def test_a_remote_that_could_not_be_asked_is_written_and_the_next_export_pushes(
        world, clone, monkeypatch):
    clone_dir, remote = clone
    url = "https://example.invalid/acme/mem.git"
    git("-C", str(clone_dir), "remote", "set-url", "origin", url)
    asked = []

    def answer(one):
        asked.append(one)
        return None

    _reader(monkeypatch, answer=answer)
    session(world["a"], "work")
    run()
    done = export.export(world["a"], to=clone_dir)
    assert asked == [url]
    assert not done.ok and done.commit is None
    assert "could not be asked" in done.lines[-1] and "not pushed" in done.lines[-1]
    assert "next export" in done.lines[-1]
    assert (clone_dir / export.MANIFEST).is_file()
    import subprocess

    listed = subprocess.run(["git", "--git-dir", str(remote), "ls-tree", "-r",
                             "--name-only", "main"], capture_output=True, text=True)
    assert "export.json" not in listed.stdout
    git("-C", str(clone_dir), "remote", "set-url", "origin", str(remote))
    asked.clear()
    _reader(monkeypatch, answer=False)
    again = export.export(world["a"], to=clone_dir)
    assert asked == []
    assert again.ok and again.commit is not None and "pushed" in again.commit
    pushed = git("--git-dir", str(remote), "ls-tree", "-r", "--name-only", "main")
    assert "export.json" in pushed.split()


def test_a_local_push_address_is_still_pushed_when_the_ask_answers_none(
        world, clone, monkeypatch):
    _reader(monkeypatch, answer=None)
    session(world["a"], "work to push")
    run()
    done = export.export(world["a"], to=clone[0])
    assert done.ok and done.commit is not None and "pushed" in done.commit


def test_no_push_writes_the_files_and_asks_nothing_of_a_public_origin(
        world, clone, monkeypatch):
    clone_dir, _remote = clone
    git("-C", str(clone_dir), "remote", "set-url", "origin",
        "https://example.invalid/acme/mem.git")
    asked = []
    _reader(monkeypatch, answer=lambda url: asked.append(url) or True)
    session(world["a"], "work")
    run()
    done = export.export(world["a"], to=clone_dir, push=False)
    assert done.ok and done.commit is None and asked == []
    assert (clone_dir / export.MANIFEST).is_file()
    assert git("-C", str(clone_dir), "status", "--porcelain").strip()


def test_the_doctor_names_a_push_address_that_reads_with_no_credentials(
        world, clone, monkeypatch):
    from moxi_memory import doctor

    clone_dir, _remote = clone
    git("-C", str(clone_dir), "remote", "set-url", "origin",
        _with_userinfo("s3cret", "example.invalid/acme/mem.git"))
    _reader(monkeypatch, answer=True)
    configure(f'[export.dirs]\n{q(world["a"])} = {q(clone_dir)}\n')
    row = next(r for r in doctor.rows() if r.name == "export")
    assert row.state == "warn"
    assert "https://example.invalid/acme/mem" in row.detail
    assert "reads with no credentials" in row.detail
    assert (row.problem, row.fix_words, row.fix_command) == (
        "An export folder pushes to a public repo or the project's own, so its export is "
        "refused", "Point origin of each export folder the detail names at a private export "
        "repo of its own", None)
    assert "s3cret" not in row.detail and "each pushed" not in row.detail


def test_the_doctor_names_an_address_of_the_projects_own_repo(tmp_path, monkeypatch):
    from moxi_memory import doctor

    proj = _project(tmp_path / "api", "origin=git@example.invalid:acme/api.git")
    remote = tmp_path / "remote.git"
    git("init", "-q", "--bare", "-b", "main", str(remote))
    clone_dir = tmp_path / "clone"
    git("clone", "-q", str(remote), str(clone_dir))
    git("-C", str(clone_dir), "checkout", "-q", "-b", "main")
    git("-C", str(clone_dir), "remote", "set-url", "origin",
        "https://example.invalid/acme/api.git")
    _reader(monkeypatch, answer=False)
    configure(f'[export.dirs]\n{q(proj)} = {q(clone_dir)}\n')
    row = next(r for r in doctor.rows() if r.name == "export")
    assert row.state == "warn"
    assert "https://example.invalid/acme/api" in row.detail and "own repo" in row.detail
    assert row.problem == ("An export folder pushes to a public repo or the project's own, "
                           "so its export is refused")
    assert "each pushed" not in row.detail


def test_the_doctor_names_a_remote_it_could_not_ask(world, clone, monkeypatch):
    from moxi_memory import doctor

    clone_dir, _remote = clone
    git("-C", str(clone_dir), "remote", "set-url", "origin",
        "https://example.invalid/acme/mem.git")
    _reader(monkeypatch, answer=None)
    configure(f'[export.dirs]\n{q(world["a"])} = {q(clone_dir)}\n')
    row = next(r for r in doctor.rows() if r.name == "export")
    assert row.state == "warn" and "could not be asked" in row.detail
    assert (row.problem, row.fix_words, row.fix_command) == (
        "Where an export folder pushes to could not be checked, so its export was not pushed",
        None, None)
    assert "each pushed" not in row.detail


def _untouched(clone):
    """The clone holds an export's files, none committed, and its remote got nothing."""
    clone_dir, remote = clone
    assert (clone_dir / export.MANIFEST).is_file()
    assert list((clone_dir / export.SESSIONS_DIR).glob("*.jsonl"))
    assert git("-C", str(clone_dir), "rev-list", "--all") == ""
    assert git("--git-dir", str(remote), "for-each-ref") == ""


def _export_row():
    from moxi_memory import doctor

    return next(r for r in doctor.rows() if r.name == "export")


#: The end of the git command that is silent (none of repo's committer), and what the
#: export says it couldn't learn.
COMMON, ORIGIN = ("rev-parse", "--git-common-dir"), ("--push", "--all", "origin")
REMOTES, UPSTREAM = ("PROJECT", "remote"), ("--push", "--all", "upstream")
UNREAD = [
    (COMMON, "is in a work tree of the project's repo"),
    (ORIGIN, "git couldn't say where origin of"),
    (REMOTES, "git couldn't say which addresses the project's remotes have"),
    (UPSTREAM, "git couldn't say which addresses the project's remotes have"),
]


@pytest.fixture
def exported(tmp_path, clone, monkeypatch):
    """A project with a remote and a session in the index, and a function that exports it
    into the clone, and reads the doctor's row, while the git command that ends with the
    words given is "silent", or exits with the code given."""
    from moxi import proc

    proj = _project(tmp_path / "api", "upstream=https://example.invalid/acme/api.git")
    session(proj, "work")
    run()
    _reader(monkeypatch, answer=False)
    real = proc.run

    def go(words, end, *, err=b"fatal: no good\n", **options):
        wanted = [str(proj) if word == "PROJECT" else word for word in words]

        def fake(argv, **given):
            if argv[-len(wanted):] != wanted:
                return real(argv, **given)
            if end == "silent":
                raise subprocess.TimeoutExpired(argv, given["timeout_s"])
            return subprocess.CompletedProcess(argv, end, b"", err)

        with monkeypatch.context() as patched:
            patched.setattr(proc, "run", fake)
            done = export.export(proj, to=clone[0], **options)
            configure(f'[export.dirs]\n{q(proj)} = {q(clone[0])}\n')
            return done, _export_row()

    return go


@pytest.mark.parametrize("end, said", [("silent", NO_ANSWER), (128, "fatal: no good")])
@pytest.mark.parametrize("words, says", UNREAD)
def test_nothing_is_pushed_while_git_cant_say_whose_repo_it_would_go_to(
        exported, clone, words, says, end, said):
    done, row = exported(words, end)
    assert not done.ok and done.code == 1 and done.refused is None and done.commit is None
    assert done.lines[-1].startswith("memory export: not pushed: git couldn't say")
    assert says in done.lines[-1] and f"({said})" in done.lines[-1]
    assert done.lines[-1].endswith("nothing was pushed, and the next export tries again")
    _untouched(clone)
    assert row.state == "warn"
    assert done.lines[-1].removeprefix("memory export: not pushed: ") in row.detail
    # The next export, which git answers, pushes.
    again, row = exported(("no such word",), "silent")
    assert again.ok and "pushed" in again.commit and row.state == "ok"


@pytest.mark.parametrize("words", [COMMON, ORIGIN, REMOTES])
def test_a_held_export_shows_all_of_gits_words(exported, words):
    err = "fatal: refused " + "a long reason " * 30 + "\nTo go on, call:\n\n\tgit mend it\n"
    done, row = exported(words, 128, err=err.encode())
    said = " ".join(err.split())
    assert f"({said})" in done.lines[-1] and f"({said})" in row.detail


def test_a_repo_of_another_user_shows_gits_way_out(world, clone, monkeypatch, tmp_path):
    # git's own switch for its tests: every repository counts as another user's. The empty
    # entry clears a `safe.directory = *` of the machine's, with which git refuses none.
    config = tmp_path / "gitconfig"
    config.write_text("[safe]\n\tdirectory =\n", encoding="utf-8")
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(config))
    monkeypatch.setenv("GIT_TEST_ASSUME_DIFFERENT_OWNER", "1")
    way_out = "git config --global --add safe.directory"
    done = export.export(world["a"], to=clone[0])
    assert way_out in done.refused
    configure(f'[export.dirs]\n{q(world["a"])} = {q(clone[0])}\n')
    row = _export_row()
    assert row.state == "warn" and way_out in row.detail


@pytest.mark.parametrize("words, says", UNREAD)
def test_no_push_goes_on_whatever_git_cant_say(exported, clone, words, says):
    done, _ = exported(words, "silent", push=False)
    assert done.ok and done.commit is None
    # The addresses aren't read.
    assert [says in line for line in done.lines] == (
        [False, True] if words == COMMON else [False])
    _untouched(clone)


@pytest.mark.parametrize("words, says", UNREAD)
def test_without_repo_the_export_goes_on_and_says_what_git_couldnt_say(
        exported, clone, monkeypatch, words, says):
    monkeypatch.setattr(links, "repo", lambda: links.Link(links.NONE,
                                                          reason="repo is not installed"))
    done, row = exported(words, "silent")
    assert done.ok and says in done.lines[1] and "not committed" in done.lines[2]
    assert done.lines[1].removeprefix("memory export: ") in row.detail
    _untouched(clone)


def test_a_project_outside_git_is_exported_and_pushed(tmp_path, clone):
    proj = tmp_path / "plain"
    proj.mkdir()
    session(proj, "work")
    run()
    done = export.export(proj, to=clone[0])
    assert done.ok and len(done.lines) == 2 and "pushed" in done.commit


def test_a_known_refusal_goes_before_a_read_git_gave_no_answer_to(exported, clone,
                                                                  monkeypatch):
    clone_dir, _ = clone
    git("-C", str(clone_dir), "remote", "set-url", "origin",
        "git@example.invalid:acme/api.git")
    done, row = exported(COMMON, "silent")
    assert "own repo" in (done.refused or "") and done.refused in row.detail
    git("-C", str(clone_dir), "remote", "set-url", "origin",
        "https://example.invalid/acme/open.git")
    _reader(monkeypatch, answer=True)
    for words in (COMMON, REMOTES, UPSTREAM):
        done, row = exported(words, "silent")
        assert "reads with no credentials" in (done.refused or ""), words
        assert done.refused in row.detail
    assert not (clone_dir / export.MANIFEST).exists()
    assert not (clone_dir / export.SESSIONS_DIR).exists()


def test_the_doctor_names_an_export_dir_the_export_would_refuse(world, tmp_path):
    configure(f'[export.dirs]\n{q(world["a"])} = {q(world["wt"])}\n')
    assert "is the project's own checkout" in _export_row().detail
    configure(f'[export.dirs]\n{q(tmp_path / "gone")} = {q(world["out"])}\n')
    assert f"{tmp_path / 'gone'} is not a folder" in _export_row().detail


def _committed(path, *urls):
    """`_project` with one commit, so that worktrees can be added to it."""
    _project(path, *urls)
    git("-C", str(path), "-c", "user.name=t", "-c", "user.email=t@example.com", "commit",
        "-q", "--allow-empty", "-m", "x")
    return path


def _bare(path):
    path.parent.mkdir(parents=True, exist_ok=True)
    git("init", "-q", "--bare", str(path))
    return path


def _push_to(clone_dir, url):
    git("-C", str(clone_dir), "remote", "set-url", "--push", "origin", url)


@pytest.fixture
def elsewhere(tmp_path, monkeypatch):
    """This process runs in a folder of its own, beside neither repo."""
    place = tmp_path / "elsewhere" / "deeper"
    place.mkdir(parents=True)
    monkeypatch.chdir(place)
    return place


def _refused_own(done, clone_dir):
    assert not done.ok and "own repo" in (done.refused or ""), done.lines
    assert not (clone_dir / export.MANIFEST).exists()
    assert not (clone_dir / export.SESSIONS_DIR).exists()


def test_a_relative_project_remote_is_read_from_the_projects_top(
        tmp_path, clone, monkeypatch, elsewhere):
    remote = _bare(tmp_path / "proj-remote.git")
    proj = _project(tmp_path / "api", "origin=../proj-remote.git")
    clone_dir, _ = clone
    _push_to(clone_dir, str(remote))
    _reader(monkeypatch, answer=False)
    session(proj, "work")
    run()
    _refused_own(export.export(proj, to=clone_dir), clone_dir)


def test_a_relative_push_address_is_read_from_the_export_clones_top(
        tmp_path, clone, monkeypatch, elsewhere):
    remote = _bare(tmp_path / "proj-remote.git")
    proj = _project(tmp_path / "api", f"origin={remote}")
    clone_dir, _ = clone
    _push_to(clone_dir, os.path.join("..", "proj-remote.git"))
    _reader(monkeypatch, answer=False)
    session(proj, "work")
    run()
    _refused_own(export.export(proj, to=clone_dir), clone_dir)


def test_a_root_below_the_top_or_a_linked_worktree_reads_from_the_main_top(
        tmp_path, clone, monkeypatch, elsewhere):
    remote = _bare(tmp_path / "proj-remote.git")
    proj = _committed(tmp_path / "api", "origin=../proj-remote.git")
    (proj / "pkg").mkdir()
    tree = tmp_path / "trees" / "more" / "api-feature"
    git("-C", str(proj), "worktree", "add", "-q", str(tree))
    (tree / "pkg").mkdir()
    clone_dir, _ = clone
    _push_to(clone_dir, str(remote))
    _reader(monkeypatch, answer=False)
    session(proj, "work")
    run()
    for root in (proj / "pkg", tree, tree / "pkg"):
        _refused_own(export.export(root, to=clone_dir), clone_dir)
    for start in (proj / "pkg", tree / "pkg"):
        _refused_own(export.export(None, to=clone_dir, cwd=start), clone_dir)


def test_a_bare_projects_relative_remote_is_read_as_git_reads_it(
        tmp_path, clone, monkeypatch, elsewhere):
    src = _committed(tmp_path / "src")
    bare = tmp_path / "proj.git"
    git("clone", "-q", "--bare", str(src), str(bare))
    git("-C", str(bare), "remote", "set-url", "origin", "../proj-remote.git")
    tree = tmp_path / "trees" / "api"
    git("-C", str(bare), "worktree", "add", "-q", str(tree))
    # The two places the address could name: from the worktree's top, and from the bare
    # repo's folder. git's own push says which one it reads.
    near, far = _bare(tmp_path / "trees" / "proj-remote.git"), _bare(tmp_path / "proj-remote.git")
    subprocess.run(["git", "-C", str(tree), "push", "-q", "origin", "HEAD:refs/heads/probe"],
                   check=True, capture_output=True)
    pushed = [place for place in (near, far)
              if git("--git-dir", str(place), "for-each-ref").strip()]
    assert len(pushed) == 1
    [other] = [place for place in (near, far) if place not in pushed]
    clone_dir, _ = clone
    _reader(monkeypatch, answer=False)
    session(tree, "work")
    run()
    _push_to(clone_dir, str(pushed[0]))
    _refused_own(export.export(tree, to=clone_dir), clone_dir)
    _push_to(clone_dir, str(other))
    assert export.export(tree, to=clone_dir, push=False).refused is None
    assert "own repo" not in (export.export(tree, to=clone_dir).refused or "")


@pytest.mark.parametrize("address", ["proj-remote.git", "remotes/proj.git"])
def test_a_bare_name_with_no_leading_dot_is_a_relative_local_path(
        tmp_path, clone, monkeypatch, elsewhere, address):
    proj = _project(tmp_path / "api", f"origin={address}")
    remote = _bare(proj / address)
    clone_dir, _ = clone
    _push_to(clone_dir, str(remote))
    _reader(monkeypatch, answer=False)
    session(proj, "work")
    run()
    _refused_own(export.export(proj, to=clone_dir), clone_dir)


def test_the_same_relative_text_in_two_places_names_two_repos(
        tmp_path, clone, monkeypatch, elsewhere):
    shared = os.path.join("..", "shared.git")
    proj = _project(tmp_path / "work" / "api", f"origin={shared}")
    _bare(tmp_path / "work" / "shared.git")
    clone_dir, _ = clone
    _bare(clone_dir.parent / "shared.git")
    _push_to(clone_dir, shared)
    monkeypatch.chdir(proj)
    _reader(monkeypatch, answer=False)
    session(proj, "work")
    run()
    done = export.export(proj, to=clone_dir)
    assert done.ok and done.refused is None and "pushed" in done.commit


@pytest.mark.parametrize("side", ["project", "export"])
def test_a_relative_address_whose_base_git_cant_say_holds_the_push(
        tmp_path, clone, monkeypatch, elsewhere, side):
    from moxi import proc

    remote = _bare(tmp_path / "proj-remote.git")
    clone_dir, pushed_to = clone
    if side == "project":
        proj = _project(tmp_path / "api", "origin=../proj-remote.git")
        says = "git couldn't say which addresses the project's remotes have"
    else:
        proj = _project(tmp_path / "api", f"origin={remote}")
        _push_to(clone_dir, os.path.join("..", "remote.git"))
        says = f"git couldn't say where origin of {os.path.realpath(clone_dir)} pushes to"
    _reader(monkeypatch, answer=False)
    session(proj, "work")
    run()
    real = proc.run

    def fake(argv, **given):
        if "--show-cdup" in argv:
            return subprocess.CompletedProcess(argv, 128, b"", b"fatal: no base\n")
        return real(argv, **given)

    monkeypatch.setattr(proc, "run", fake)
    done = export.export(proj, to=clone_dir)
    assert not done.ok and done.refused is None and done.commit is None
    assert done.lines[-1].startswith(f"memory export: not pushed: {says}")
    assert "(fatal: no base)" in done.lines[-1]
    _untouched(clone)
    monkeypatch.setattr(links, "repo", lambda: links.Link(links.NONE,
                                                          reason="repo is not installed"))
    done = export.export(proj, to=clone_dir)
    assert done.ok and done.lines[1].startswith(f"memory export: {says}")
    assert "(fatal: no base)" in done.lines[1] and "not committed" in done.lines[2]
    assert git("--git-dir", str(pushed_to), "for-each-ref") == ""


def test_absolute_paths_and_hosts_ask_git_for_no_base(tmp_path, clone, monkeypatch):
    from moxi import proc

    proj = _project(tmp_path / "api", f"origin={tmp_path / 'proj-remote.git'}",
                    "upstream=https://example.invalid/acme/api.git")
    _reader(monkeypatch, answer=False)
    session(proj, "work")
    run()
    real = proc.run
    asked = []

    def fake(argv, **given):
        if "--show-cdup" in argv:
            asked.append(argv)
        return real(argv, **given)

    monkeypatch.setattr(proc, "run", fake)
    done = export.export(proj, to=clone[0])
    assert done.ok and "pushed" in done.commit and asked == []


def test_the_doctor_names_a_relative_address_of_the_projects_own_repo(
        tmp_path, clone, monkeypatch, elsewhere):
    remote = _bare(tmp_path / "proj-remote.git")
    proj = _project(tmp_path / "api", "origin=../proj-remote.git")
    clone_dir, _ = clone
    _push_to(clone_dir, str(remote))
    _reader(monkeypatch, answer=False)
    configure(f'[export.dirs]\n{q(proj)} = {q(clone_dir)}\n')
    row = _export_row()
    assert row.state == "warn" and "own repo" in row.detail


# -- the import ------------------------------------------------------------------------------

def fresh_machine():
    """Forget this machine's index and session table, as on a machine with neither."""
    import shutil

    from moxi_memory import settings

    shutil.rmtree(settings.cache_dir() / "index", ignore_errors=True)
    for path in settings.state_dir().glob("state.db*"):
        path.unlink()


def test_an_import_builds_a_searchable_index_and_turns_ingest_off(world):
    from moxi_memory import api, importer, settings

    mine = session(world["a"], "the zebrafish pipeline broke")
    session(world["b"], "the zebrafish in the other project")
    run()
    assert export.export(world["a"], to=world["out"], push=False).sessions == 1
    fresh_machine()
    done = importer.import_export(world["out"])
    assert done.ok and done.sessions == 1 and done.rows >= 2 and done.root_name == "api"
    assert "ingest stays off" in done.lines[0]
    assert str(settings.read()["import.from"]) == str(world["out"])
    hits = api.search("zebrafish").hits
    assert {h.session_id for h in hits} == {mine.session_id}
    assert api.search("zebrafish", project="api").hits
    with state.connect() as sc:
        row = table.row(sc, "claude", mine.session_id)
    assert row.settled and row.label == "api"
    assert api.status(with_backlog=False).imported_from == str(world["out"])
    report = run(config=settings.read())
    assert report.imported and "import.from" in report.line()
    assert {h.session_id for h in api.search("zebrafish").hits} == {mine.session_id}


@pytest.mark.parametrize("is_asked, is_old", [(True, True), (True, False), (False, True)])
def test_an_import_ends_a_removal_still_asked_for_and_says_what_it_holds(world, is_asked,
                                                                         is_old):
    from moxi_memory import importer

    session(world["a"], "work")
    run()
    export.export(world["a"], to=world["out"], push=False)
    fresh_machine()
    with state.connect() as sc:
        sc.execute("UPDATE first_setup SET moment = ?",
                   (time.time() + 9000 if is_old else 1.0,))
        if is_asked:
            state.ask_removal(sc)
    done = importer.import_export(world["out"])
    with state.connect() as sc:
        assert state.read_removal(sc) is None
    said = "taking old sessions out is no longer asked for"
    assert (said in done.lines[-1]) is (is_asked and is_old)
    assert done.ok and len(done.lines) == 1 + (is_asked and is_old)


def test_the_cli_import_and_a_refused_ingest(world, capsys):
    session(world["a"], "work")
    run()
    export.export(world["a"], to=world["out"], push=False)
    fresh_machine()
    assert main(["import", str(world["out"])]) == 0
    assert capsys.readouterr().out.startswith("memory import: 1 session")
    assert main(["ingest"]) == 1 and main(["reindex"]) == 1
    assert "moxi config unset memory import.from" in capsys.readouterr().out


@pytest.mark.parametrize("change, why", [
    ({"format": 2}, "export format 2"),
    ({"redact_version": 999}, "redact version 999"),
    ({"export_redact_version": 999}, "redact version 999"),
    ({"redact_version": "3"}, "no redact_version"),
])
def test_an_export_it_cant_read_is_refused(world, change, why):
    from moxi_memory import importer

    session(world["a"], "work")
    run()
    export.export(world["a"], to=world["out"], push=False)
    path = world["out"] / export.MANIFEST
    path.write_text(json.dumps({**json.loads(path.read_text()), **change}))
    done = importer.import_export(world["out"])
    assert not done.ok and why in done.refused


def test_a_bad_line_stops_the_import_and_leaves_the_index(world):
    from moxi_memory import api, importer

    t = session(world["a"], "the walrus memo")
    run()
    export.export(world["a"], to=world["out"], push=False)
    with (world["out"] / "sessions" / f"{t.session_id}.jsonl").open("a") as fh:
        fh.write('{"tier": 1, "key": "x"}\n')
    done = importer.import_export(world["out"])
    assert not done.ok and "line" in done.refused and "no harness" in done.refused
    assert api.search("walrus").hits
    assert importer.imported_from(__import__("moxi_memory").settings.read()) is None
    assert not importer.import_export(world["tmp"]).ok


def test_an_import_over_a_pointer_it_cant_read_is_refused(world, capsys):
    from moxi_memory import importer, index, settings

    session(world["a"], "the walrus memo")
    run()
    export.export(world["a"], to=world["out"], push=False)
    pointer = index.pointer_path()
    aside = pointer.with_name("aside")
    pointer.rename(aside)
    pointer.mkdir()
    assert main(["import", str(world["out"])]) == 1
    said = capsys.readouterr()
    assert "refused" in said.out + said.err and str(pointer) in said.out + said.err
    assert importer.imported_from(settings.read()) is None
    pointer.rmdir()
    aside.rename(pointer)
    with index.open_read() as reader:
        assert reader.conn.execute("SELECT count(*) FROM rows").fetchone()[0]


# -- the doctor ------------------------------------------------------------------------------

def test_the_doctor_row_names_each_project_and_what_is_missing(world, clone):
    from moxi_memory import doctor

    def row():
        return next(r for r in doctor.rows() if r.name == "export")

    assert row().state == "off"
    clone_dir, _ = clone
    configure(f'[export.dirs]\n{q(world["a"])} = {q(clone_dir)}\n'
              f'{q(world["b"])} = {q(world["tmp"] / "nowhere")}\n')
    found = row()
    assert found.state == "warn" and "2 projects" in found.detail
    assert "nowhere isn't there" in found.detail
    assert (found.problem, found.fix_words, found.fix_command) == (
        "An export folder is not there, so its project's sessions are not exported",
        "Clone each project's private export repo into the export folder the detail names "
        "for it", None)
    configure(f'[export.dirs]\n{q(world["a"])} = {q(clone_dir)}\n')
    assert row().state == "ok"
    configure(f'[import]\nfrom = {q(clone_dir)}\n')
    found = row()
    assert found.state == "ok" and "came from the export" in found.detail


def test_the_doctor_tells_a_silent_git_from_a_place_that_is_no_clone(world, clone, silent):
    from moxi_memory import doctor

    def detail():
        return next(r for r in doctor.rows() if r.name == "export").detail

    def said():
        found = next(r for r in doctor.rows() if r.name == "export")
        return found.problem, found.fix_words, found.fix_command

    no_clone = ("An export folder is not a git clone with a remote to push to, so its export "
                "cannot be pushed", "Make each export folder the detail names a clone of the "
                "project's private export repo", None)
    unsure = ("Git cannot say whether an export folder can be pushed from, so its export may "
              "not be pushed", None, None)
    clone_dir, _ = clone
    configure(f'[export.dirs]\n{q(world["a"])} = {q(world["out"])}\n')
    assert "isn't the top of a git clone" in detail()
    assert said() == no_clone
    configure(f'[export.dirs]\n{q(world["a"])} = {q(clone_dir)}\n')
    subprocess.run(["git", "-C", str(clone_dir), "remote", "rename", "origin", "old"],
                   check=True, capture_output=True)
    assert "has no origin remote to push to" in detail()
    assert said() == no_clone
    silent("get-url")
    assert f"git can't say whether {clone_dir} has an origin remote ({NO_ANSWER})" in detail()
    assert said() == unsure
    silent("--show-toplevel")
    assert (f"git can't say whether {clone_dir} is the top of a git clone ({NO_ANSWER})"
            in detail())
    assert said() == unsure
