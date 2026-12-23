"""Keeping memory snapshots: `list` and `show` with the count of transcript files that no
longer check out, `old-schema`, `remove` with the run lock and `--force`, and a cut made
again with `--like` and `--replace`."""

import errno
import hashlib
import json
import os
import shutil
import subprocess
import sys
import time
import tomllib
from pathlib import Path

import pytest
from moxi import files, modules
from moxi.paths import Layout
from moxi_sessions import api as sessions
from snapshot_format_one import make_format_one

from moxi_memory import cli, index, links, snapshot, snapshot_seat

T = sessions.testing
#: When the made-up transcripts start, a day before the test runs.
START = float(int(time.time()) - 86_400)
#: The moment the snapshots are cut at.
AT = START + 100
SESSION = "0190b000-0000-7000-8000-00000000c001"
OTHER = "0190b000-0000-7000-8000-00000000c002"


@pytest.fixture(autouse=True)
def live_index(short_home):
    """A live index whose first full read is done, and the notes root there."""
    with index.writer() as w:
        conn = w.connect()
        index.meta_set(conn, "first_read", 1)
        conn.close()
    links.load(links.NOTES, snapshot.NOTES_INTERFACE).api.root().mkdir(parents=True,
                                                                        exist_ok=True)


def plant(session=SESSION, word="quillabrent"):
    """A Claude Code session dated before the moment, read into the live index. Returns
    its transcript file."""
    from moxi_memory import ingest

    t = T.ClaudeTranscript(sessions.root("claude"), session_id=session, start=START)
    t.user(f"{word} is a word from before the moment")
    path = t.write()
    config = {"harnesses": ["claude"], "index.include_subagents": True,
              "index.tail_chars": 1000, "redact.sets": ["credentials", "broad"]}
    ingest.run("walk", None, None, config=config, launcher=links.Link(links.NONE),
               then=lambda args: None)
    return path


def cut(name="p5", **kw):
    return snapshot.add(snapshot.Ask(name=name, at=AT, **kw))


def commit(repo, name, when):
    """Commit a file `name` in `repo`, made a git repository first, dated `when`."""
    env = os.environ | {"GIT_AUTHOR_DATE": f"{int(when)} +0000",
                        "GIT_COMMITTER_DATE": f"{int(when)} +0000"}
    repo.mkdir(exist_ok=True)
    (repo / name).write_text(f"{name}\n")
    for args in (("init", "-q", "-b", "main"), ("add", name),
                 ("-c", "user.name=t", "-c", "user.email=t@example.invalid",
                  "commit", "-q", "-m", name)):
        subprocess.run(["git", "-C", str(repo), *args], check=True, env=env)
    return repo


def run(argv, capsys):
    code = cli.main(argv)
    out = capsys.readouterr()
    return code, out.out, out.err


def tree(top):
    """Every file and folder under `top`, each file with the SHA-256 of its bytes and
    every entry with its time of last change."""
    out = {}
    for here, dirs, names in os.walk(top):
        for name in dirs:
            path = os.path.join(here, name)
            out[os.path.relpath(path, top)] = os.lstat(path).st_mtime_ns
        for name in names:
            path = os.path.join(here, name)
            with open(path, "rb") as fh:
                out[os.path.relpath(path, top)] = (hashlib.sha256(fh.read()).hexdigest(),
                                                   os.lstat(path).st_mtime_ns)
    return out


def unfreeze(path):
    os.chmod(path.parent, 0o700)
    os.chmod(path, 0o600)


def set_schema(added, schema):
    manifest = added.path / snapshot.MANIFEST
    unfreeze(manifest)
    text = manifest.read_text(encoding="utf-8")
    found = tomllib.loads(text)
    manifest.write_text(text.replace(f"schema = {found['schema']}", f"schema = {schema}"),
                        encoding="utf-8")


def hold_run(added, launch_id="launch-1"):
    """A run folder in the snapshot whose lock this process holds."""
    run_dir = added.path / snapshot.RUNS_DIR / launch_id
    run_dir.mkdir(mode=0o700)
    return files.lock(run_dir / snapshot_seat.RUN_LOCK, timeout_s=0)


# -- list and show ----------------------------------------------------------------------

def test_list_and_show_count_the_transcript_files_that_no_longer_check_out(capsys):
    gone = plant()
    plant(OTHER, "brindlecove")
    cut()

    code, out, _ = run(["snapshot", "list"], capsys)
    assert code == 0
    assert out.startswith("p5  at ")
    assert "0 runs, 0 running  0 of 2 transcript files no longer check out" in out
    assert snapshot.OLD_SCHEMA not in out

    gone.unlink()
    code, out, _ = run(["snapshot", "list"], capsys)
    assert "1 of 2 transcript files no longer check out" in out
    code, out, _ = run(["snapshot", "show", "p5"], capsys)
    assert code == 0
    assert "transcripts at the cut: 2 sessions in 2 files" in out
    assert "transcripts now: 1 of 2 transcript files no longer check out" in out
    assert f"sessions with a file changed or gone (1 of 2):\n    {SESSION}\n" in out
    assert "cut it again: moxi memory snapshot add NEW --like p5" in out


def test_a_format_1_snapshot_counts_its_decay_and_a_recut_makes_it_format_2(capsys):
    gone = plant()
    plant(OTHER, "brindlecove")
    added = cut()
    make_format_one(added.path)
    gone.unlink()
    code, out, _ = run(["snapshot", "list"], capsys)
    assert code == 0 and "1 of 2 transcript files no longer check out" in out
    assert snapshot.NEWER_FORMAT not in out
    code, out, _ = run(["snapshot", "show", "p5"], capsys)
    assert code == 0 and "transcripts now: 1 of 2 transcript files no longer check out" in out

    code, _, err = run(["snapshot", "add", "p5", "--like", "p5", "--replace"], capsys)
    assert code == 0, err
    again = snapshot.find("p5")
    held = os.listdir(again.path)
    assert "sessions.jsonl" in held and "cut-list.jsonl" not in held
    assert again.manifest["format"] == 2


def test_list_and_show_write_nothing(capsys):
    plant()
    added = cut()
    with hold_run(added):
        before = tree(snapshot.snapshots_dir())
        transcripts = tree(sessions.root("claude"))
        for argv in (["snapshot", "list"], ["snapshot", "show", "p5"]):
            assert run(argv, capsys)[0] == 0
        assert tree(snapshot.snapshots_dir()) == before
        assert tree(sessions.root("claude")) == transcripts


def test_show_refuses_a_name_no_snapshot_has(capsys):
    code, _, err = run(["snapshot", "show", "p9"], capsys)
    assert code == 3 and "there is no memory snapshot named p9" in err
    assert run(["snapshot", "list"], capsys)[1] == "no memory snapshots\n"


def test_without_sessions_interface_16_the_files_go_unchecked(capsys, monkeypatch):
    plant()
    cut()
    announcement = sys.modules["moxi_sessions.module"]
    monkeypatch.setattr(announcement, "INTERFACES", frozenset(range(2, 17)))
    modules.reset()
    try:
        code, out, _ = run(["snapshot", "list"], capsys)
    finally:
        monkeypatch.undo()
        modules.reset()
    assert code == 0
    assert "transcripts not checked: needs moxi-sessions with interface 17" in out


def test_a_snapshot_this_memory_cant_read_is_old_schema_and_the_seat_names_the_recut(
        capsys, tmp_path):
    plant()
    added = cut()
    set_schema(added, len(index.SCHEMA) + 1)

    code, out, _ = run(["snapshot", "list"], capsys)
    assert code == 0 and "  old-schema\n" in out
    assert "  fix: moxi memory snapshot add p5 --like p5 --replace\n" in out
    assert snapshot.find("p5").marks == (snapshot.OLD_SCHEMA,)
    with pytest.raises(snapshot.Refused) as refused:
        snapshot_seat.snapshot_plan("p5", launch_id="launch-1", work_dir=tmp_path)
    assert "old-schema" in refused.value.what
    assert refused.value.fix == "cut it again: moxi memory snapshot add p5 --like p5 --replace"


# -- remove -----------------------------------------------------------------------------

def test_remove_takes_the_snapshots_dir_with_its_runs_and_keeps_the_ledger(capsys):
    plant()
    added = cut()
    other = cut("p6")
    ledger = snapshot.ledger_path()
    ledger.write_text(json.dumps({"session": "s-1"}) + "\n", encoding="utf-8")
    with hold_run(added):
        pass

    code, out, _ = run(["snapshot", "remove", "p5"], capsys)

    assert code == 0 and out.startswith("snapshot p5 removed, with 1 runs: ")
    assert not os.path.lexists(added.path)
    assert other.path.is_dir() and snapshot.names() == {"p6": other.snapshot_id}
    assert ledger.read_text(encoding="utf-8") == '{"session": "s-1"}\n'
    assert sorted(os.listdir(snapshot.snapshots_dir())) == sorted(
        [other.snapshot_id, snapshot.RUNS_LEDGER, snapshot.SNAPSHOTS_LOCK])


def test_remove_refuses_while_a_run_holds_its_lock_unless_forced(capsys, tmp_path):
    plant()
    repo = commit(tmp_path / "proj", "readme.md", START)
    added = cut(repo_dirs=(str(repo),))
    with snapshot_seat.make_snapshot_run("p5", launch_id="launch-1", work_dir=repo):
        code, _, err = run(["snapshot", "remove", "p5"], capsys)
        assert code == 3
        assert "1 runs of the memory snapshot p5 still hold their lock: launch-1" in err
        assert "fix: wait for them to end, or remove the snapshot anyway with --force" in err
        assert added.path.is_dir() and snapshot.names() == {"p5": added.snapshot_id}
        assert snapshot.find("p5").running == ("launch-1",)

        code, out, err = run(["snapshot", "remove", "p5", "--force"], capsys)
        if os.name == "nt":                 # no folder with a file open in it is renamed
            assert code == 3
            assert ("1 runs of the memory snapshot p5 still use it, and this system can't "
                    "take its folder away until they end: launch-1") in err
            assert "fix: wait for them to end, or end them, then try again" in err
            assert snapshot.find("p5").running == ("launch-1",)
            assert parts() == []
        else:
            assert code == 0 and "(1 still held their lock)" in out
    if os.name == "nt":
        assert run(["snapshot", "remove", "p5"], capsys)[0] == 0
    assert not os.path.lexists(added.path)
    assert parts() == []


def parts():
    """The part folders and part lock files in the snapshots folder."""
    return sorted(n for n in os.listdir(snapshot.snapshots_dir()) if n.startswith("."))


def refuse_moves(monkeypatch, refused):
    """Make the system refuse each rename for which `refused(src, dst)` holds."""
    real = os.replace

    def move(src, dst):
        if refused(Path(src), Path(dst)):
            raise PermissionError(errno.EACCES, "Permission denied", str(src))
        real(src, dst)

    monkeypatch.setattr(files, "REPLACE_RETRY", 0.0)
    monkeypatch.setattr(os, "replace", move)


@pytest.mark.parametrize("force", [(), ("--force",)])
def test_a_remove_the_system_refuses_leaves_the_snapshot_whole_and_listed(
        capsys, monkeypatch, force):
    plant()
    added = cut()
    before = tree(added.path)
    refuse_moves(monkeypatch, lambda src, _dst: src == added.path)

    code, out, err = run(["snapshot", "remove", "p5", *force], capsys)

    assert code == 3 and out == ""
    assert ("the system didn't let the folder of the memory snapshot p5 be taken away "
            "(Permission denied), so the snapshot stays as it was: ") in err
    assert "fix: close any program or window that has it or a file in it open" in err
    assert tree(added.path) == before and snapshot.names() == {"p5": added.snapshot_id}
    assert parts() == []
    monkeypatch.undo()
    assert run(["snapshot", "remove", "p5"], capsys)[0] == 0


def test_a_removed_snapshots_files_the_system_keeps_go_at_the_next_cut(
        capsys, monkeypatch):
    plant()
    added = cut()
    left = added.path.with_name(f".{added.snapshot_id}.part")

    def refuse(_path):
        raise PermissionError(errno.EACCES, "Permission denied")

    monkeypatch.setattr(snapshot, "remove_tree", refuse)
    code, out, _ = run(["snapshot", "remove", "p5"], capsys)
    assert code == 0 and f"the next cut removes them: {left}\n" in out
    assert snapshot.names() == {} and parts() == [left.name]
    assert snapshot.remove_stale_parts() == []
    monkeypatch.undo()
    cut("p6")
    assert parts() == []


def test_a_run_lock_that_cant_be_read_counts_as_held(capsys):
    plant()
    added = cut()
    run_dir = added.path / snapshot.RUNS_DIR / "launch-1"
    run_dir.mkdir(mode=0o700)
    lock = run_dir / snapshot_seat.RUN_LOCK
    lock.write_text("")
    os.chmod(lock, 0)
    try:
        if os.access(lock, os.R_OK):
            pytest.skip("this account reads a file whatever its mode")
        assert snapshot.find("p5").running == ("launch-1",)
        assert run(["snapshot", "remove", "p5"], capsys)[0] == 3
        assert added.path.is_dir()
    finally:
        os.chmod(lock, 0o600)


@pytest.mark.usefixtures("needs_symlinks")
def test_remove_refuses_a_snapshot_dir_that_is_a_link_and_leaves_its_target(
        capsys, tmp_path):
    plant()
    added = cut()
    outside = tmp_path / "outside"
    shutil.copytree(added.path, outside, symlinks=True)
    snapshot.remove_tree(added.path)
    os.symlink(outside, added.path)

    code, _, err = run(["snapshot", "remove", "p5"], capsys)

    assert code == 3 and "is not a folder of its own" in err
    assert os.path.islink(added.path) and (outside / snapshot.MANIFEST).is_file()
    snapshot.remove_tree(outside)


@pytest.mark.usefixtures("needs_symlinks")
def test_remove_takes_a_link_in_the_runs_dir_away_and_not_what_it_points_at(
        capsys, tmp_path):
    plant()
    added = cut()
    outside = tmp_path / "outside-run"
    outside.mkdir()
    (outside / "keep.txt").write_text("kept")
    with files.lock(outside / snapshot_seat.RUN_LOCK, timeout_s=0):
        os.symlink(outside, added.path / snapshot.RUNS_DIR / "linked")
        assert snapshot.find("p5").runs == ()
        assert run(["snapshot", "remove", "p5"], capsys)[0] == 0
    assert not os.path.lexists(added.path)
    assert (outside / "keep.txt").read_text() == "kept"


# -- cutting one again ------------------------------------------------------------------

def test_like_cuts_at_the_same_moment_with_the_parameters_recorded(capsys, tmp_path):
    plant()
    plant(OTHER, "brindlecove")
    marker_file = tmp_path / "markers.txt"
    marker_file.write_text("a marker line of at least eight words that nobody wrote\n")
    extra = tmp_path / "extra-notes"
    extra.mkdir()
    (extra / "a.md").write_text("a note")
    first = cut(exclude_sessions=(OTHER,), exclude_notes=("drafts/**",),
                markers=(str(marker_file),), notes_dirs=(str(extra),),
                keep_sessions=("0190b000-0000-7000-8000-00000000c009",))

    code, out, err = run(["snapshot", "add", "p6", "--like", "p5"], capsys)

    assert code == 0, err
    p5 = tomllib.loads((first.path / snapshot.MANIFEST).read_text(encoding="utf-8"))
    p6_dir = snapshot.snapshots_dir() / snapshot.names()["p6"]
    p6 = tomllib.loads((p6_dir / snapshot.MANIFEST).read_text(encoding="utf-8"))
    assert p6["at"] == p5["at"] == AT
    for key in ("exclude_notes", "exclude_sessions", "keep_sessions", "cut_sessions",
                "keep_notes", "sweep_transcripts", "prompt_file"):
        assert p6["params"].get(key) == p5["params"].get(key), key
    assert [f["path"] for f in p6["markers"]["files"]] == [str(marker_file)]
    assert [f["live"] for f in p6["notes"]["folders"]][1:] == [str(extra)]
    assert p6["index"] == p5["index"] and p6["cut_list"] == p5["cut_list"]
    assert (p6_dir / snapshot.CUT_LIST).read_bytes().split(b"\n")[1:] == \
        (first.path / snapshot.CUT_LIST).read_bytes().split(b"\n")[1:]


MARKER_LINE = "a marker line of at least eight words that nobody wrote"
PROMPT_TEXT = "describe the orbital harmonics of seven distant moons in plain words"


def manifest_of(name):
    path = snapshot.snapshots_dir() / snapshot.names()[name] / snapshot.MANIFEST
    return tomllib.loads(path.read_text(encoding="utf-8"))


def test_like_reads_the_files_the_first_cut_read_wherever_it_runs(capsys, tmp_path,
                                                                   monkeypatch):
    plant()
    first_dir, other_dir = tmp_path / "first", tmp_path / "other"
    first_dir.mkdir()
    other_dir.mkdir()
    (first_dir / "markers.txt").write_text(f"{MARKER_LINE}\n")
    (first_dir / "prompt.md").write_text(f"{PROMPT_TEXT}\n")
    monkeypatch.chdir(first_dir)
    cut(markers=("markers.txt",), prompt_file="prompt.md", keep_sessions=(SESSION,))
    monkeypatch.chdir(other_dir)

    code, out, err = run(["snapshot", "add", "p6", "--like", "p5"], capsys)

    assert code == 0, err
    assert "warning" not in out
    p5, p6 = manifest_of("p5"), manifest_of("p6")
    marker_path = str(first_dir / "markers.txt")
    assert p5["params"]["prompt_file"] == p6["params"]["prompt_file"] == \
        str(first_dir / "prompt.md")
    assert p5["params"]["markers"] == [marker_path]
    assert [f["path"] for f in p6["markers"]["files"]] == [marker_path]
    assert p6["review"]["prompt_sha256"] == p5["review"]["prompt_sha256"]


def test_like_warns_of_each_file_that_changed_since_the_first_cut(capsys, tmp_path):
    plant()
    markers, prompt = tmp_path / "markers.txt", tmp_path / "prompt.md"
    markers.write_text(f"{MARKER_LINE}\n")
    prompt.write_text(f"{PROMPT_TEXT}\n")
    cut(markers=(str(markers),), prompt_file=str(prompt), keep_sessions=(SESSION,))
    code, out, err = run(["snapshot", "add", "p6", "--like", "p5"], capsys)
    assert code == 0 and "warning" not in out, err
    markers.write_text(f"{MARKER_LINE}\nanother marker line of at least eight words here\n")
    prompt.write_text(f"{PROMPT_TEXT} and their rings\n")

    code, out, err = run(["snapshot", "add", "p7", "--like", "p5"], capsys)

    assert code == 0, err
    assert (f"warning: the marker file {markers} has changed since p5 was cut; "
            "this cut reads its lines as they are now\n") in out
    assert (f"warning: the prompt file {prompt} has changed since p5 was cut; "
            "this cut reviews it as it is now\n") in out


def rewrite(repo, when):
    """Drop `repo`'s last commit and amend the one beneath it, keeping its date `when`, so
    the moment that commit stood for gives another commit."""
    env = os.environ | {"GIT_AUTHOR_DATE": f"{int(when)} +0000",
                        "GIT_COMMITTER_DATE": f"{int(when)} +0000"}
    for args in (("reset", "-q", "--hard", "HEAD~1"),
                 ("-c", "user.name=t", "-c", "user.email=t@example.invalid",
                  "commit", "-q", "--amend", "-m", "rewritten")):
        subprocess.run(["git", "-C", str(repo), *args], check=True, env=env)


def test_like_warns_of_each_repo_and_notes_whose_commit_for_the_moment_changed(capsys, tmp_path):
    plant()
    repo = commit(tmp_path / "repo", "a.md", START)
    notes = commit(tmp_path / "notes", "a.md", START)
    cut(repo_dirs=(str(repo),), notes_dirs=(str(notes),))
    code, out, err = run(["snapshot", "add", "p6", "--like", "p5"], capsys)
    assert code == 0 and "warning" not in out, err
    commit(repo, "b.md", AT + 50)
    commit(notes, "b.md", AT + 50)
    code, out, err = run(["snapshot", "add", "p7", "--like", "p5"], capsys)
    assert code == 0 and "warning" not in out, err
    rewrite(repo, START)
    rewrite(notes, START)

    code, out, err = run(["snapshot", "add", "p8", "--like", "p5"], capsys)

    assert code == 0, err
    p5, p8 = manifest_of("p5"), manifest_of("p8")
    (notes_then,), (notes_now,) = (
        [f for f in m["notes"]["folders"] if f["live"] == str(notes)] for m in (p5, p8))
    (repo_then,), (repo_now,) = (m["repos"]["folders"] for m in (p5, p8))
    assert notes_now["commit"] != notes_then["commit"]
    assert repo_now["commit"] != repo_then["commit"]
    assert [line for line in out.splitlines() if line.startswith("warning")] == [
        f"warning: the notes folder {notes} gives commit {notes_now['commit'][:12]} for "
        f"the moment, not {notes_then['commit'][:12]} as when p5 was cut; this cut copies "
        f"{notes_now['commit'][:12]}",
        f"warning: the repo {repo_now['live']} gives commit {repo_now['commit'][:12]} for "
        f"the moment, not {repo_then['commit'][:12]} as when p5 was cut; this cut clones "
        f"{repo_now['commit'][:12]}",
    ]


def test_like_warns_of_notes_read_from_git_that_are_in_no_git_tree_now(
        capsys, tmp_path):
    plant()
    notes = commit(tmp_path / "notes", "a.md", START)
    cut(notes_dirs=(str(notes),))
    (first,) = [f for f in manifest_of("p5")["notes"]["folders"] if f["live"] == str(notes)]
    os.replace(notes / ".git", tmp_path / "git-moved-away")

    code, out, err = run(["snapshot", "add", "p6", "--like", "p5"], capsys)

    assert code == 0, err
    assert [line for line in out.splitlines() if line.startswith("warning")] == [
        f"warning: the notes folder {notes} was read from commit {first['commit'][:12]} "
        "when p5 was cut and is in no git work tree now; this cut copies its files by "
        "their times"]


def test_like_takes_the_lists_the_first_cut_recorded_not_todays_config(capsys, tmp_path):
    plant()
    first_markers, later_markers = tmp_path / "first.txt", tmp_path / "later.txt"
    first_markers.write_text(f"{MARKER_LINE}\n")
    later_markers.write_text("a later marker line of at least eight words here\n")
    first_notes, later_notes = tmp_path / "first-notes", tmp_path / "later-notes"
    for notes_dir in (first_notes, later_notes):
        notes_dir.mkdir()
        (notes_dir / "a.md").write_text("a note")
    config = Layout("memory").config_file()
    config.parent.mkdir(parents=True, exist_ok=True)
    config.write_text("[snapshot]\nexclude_notes = ['drafts/**']\n"
                      f"marker_files = ['{first_markers}']\nnotes_dirs = ['{first_notes}']\n")
    cut()
    config.write_text("[snapshot]\nexclude_notes = ['drafts/**', 'later/**']\n"
                      f"marker_files = ['{first_markers}', '{later_markers}']\n"
                      f"notes_dirs = ['{first_notes}', '{later_notes}']\n")

    code, out, err = run(["snapshot", "add", "p6", "--like", "p5"], capsys)

    assert code == 0, err
    p5, p6 = manifest_of("p5"), manifest_of("p6")
    assert p6["params"]["exclude_notes"] == p5["params"]["exclude_notes"] == ["drafts/**"]
    assert [f["path"] for f in p6["markers"]["files"]] == [str(first_markers)]
    assert [f["live"] for f in p6["notes"]["folders"]][1:] == [str(first_notes)]


def test_like_cuts_each_repo_the_first_cut_cloned_and_show_names_it(capsys, tmp_path):
    plant()
    named, listed, later = (commit(tmp_path / name, "a.md", START)
                            for name in ("named", "listed", "later"))
    config = Layout("memory").config_file()
    config.parent.mkdir(parents=True, exist_ok=True)
    config.write_text(f"[snapshot]\nrepo_dirs = ['{listed}']\n")
    cut(repo_dirs=(str(named),))
    config.write_text(f"[snapshot]\nrepo_dirs = ['{later}']\n")
    commit(named, "b.md", AT + 50)

    code, out, err = run(["snapshot", "add", "p6", "--like", "p5"], capsys)

    assert code == 0, err
    p5, p6 = manifest_of("p5"), manifest_of("p6")
    assert [Path(f["live"]).name for f in p6["repos"]["folders"]] == ["listed", "named"]
    assert p6["repos"] == p5["repos"]
    code, out, _ = run(["snapshot", "show", "p6"], capsys)
    for held in p6["repos"]["folders"]:
        assert f"  repo: {held['live']}: commit {held['commit'][:12]}\n" in out


def test_add_takes_either_at_or_like(capsys):
    assert run(["snapshot", "add", "p6"], capsys)[0] == 2
    assert run(["snapshot", "add", "p6", "--at", "1", "--like", "p5"], capsys)[0] == 2
    code, _, err = run(["snapshot", "add", "p6", "--like", "p5"], capsys)
    assert code == 3 and "there is no memory snapshot named p5" in err


def test_replace_cuts_the_new_one_whole_before_the_old_one_goes(capsys, monkeypatch):
    plant()
    old = cut()
    code, _, err = run(["snapshot", "add", "p5", "--like", "p5"], capsys)
    assert code == 3 and "a snapshot named p5 exists" in err and "--replace" in err

    seen = {}
    real = os.replace

    def rename(src, dst):
        if Path(dst) == old.path.with_name(f".{old.snapshot_id}.part"):
            seen["new_whole"] = sorted(
                n for n in os.listdir(snapshot.snapshots_dir()) if n.endswith(".part"))
        real(src, dst)

    monkeypatch.setattr(os, "replace", rename)
    code, out, err = run(["snapshot", "add", "p5", "--like", "p5", "--replace"], capsys)
    monkeypatch.undo()

    assert code == 0, err
    assert "the snapshot p5 cut before is removed" in out
    new_id = snapshot.names()["p5"]
    assert new_id != old.snapshot_id and not os.path.lexists(old.path)
    assert len(seen["new_whole"]) == 1
    new_part = snapshot.snapshots_dir() / seen["new_whole"][0]
    assert new_part.name == f".{new_id}.part"
    assert not any(n.startswith(".") for n in os.listdir(snapshot.snapshots_dir()))


@pytest.mark.parametrize(("refused", "words"), [
    ("old", "the system didn't let the folder of the memory snapshot p5 be taken away"),
    ("new", "the system didn't let the new memory snapshot p5 be put in place"),
])
def test_a_replace_the_system_refuses_keeps_the_old_one_and_drops_the_cut(
        capsys, monkeypatch, refused, words):
    plant()
    old = cut()
    before = tree(old.path)
    aside = old.path.with_name(f".{old.snapshot_id}.part")
    refuse_moves(monkeypatch, lambda src, dst: src == old.path if refused == "old" else
                 src.name.endswith(".part") and src != aside)

    code, _, err = run(["snapshot", "add", "p5", "--like", "p5", "--replace"], capsys)

    assert code == 3 and words in err
    assert tree(old.path) == before and snapshot.names() == {"p5": old.snapshot_id}
    assert parts() == []


def test_replace_refuses_while_a_run_of_the_old_one_holds_its_lock(capsys):
    plant()
    old = cut()
    with hold_run(old):
        code, _, err = run(["snapshot", "add", "p5", "--like", "p5", "--replace"], capsys)
    assert code == 3 and "still hold their lock" in err
    assert snapshot.names() == {"p5": old.snapshot_id}
    assert not any(n.startswith(".") for n in os.listdir(snapshot.snapshots_dir()))


def test_replace_refuses_when_a_run_takes_the_old_ones_lock_during_the_cut(monkeypatch):
    plant()
    old = cut()
    held = []
    real = snapshot.write_config_copies

    def copies(*args, **kw):
        held.append(hold_run(old))
        held[0].__enter__()
        return real(*args, **kw)

    monkeypatch.setattr(snapshot, "write_config_copies", copies)
    try:
        with pytest.raises(snapshot.Refused, match="still hold their lock"):
            snapshot.add(snapshot.ask_like("p5", name="p5",
                                           more=snapshot.Ask(name="p5", at=0.0,
                                                             replace=True)))
    finally:
        held[0].__exit__(None, None, None)
    assert snapshot.names() == {"p5": old.snapshot_id}
    assert not any(n.startswith(".") for n in os.listdir(snapshot.snapshots_dir()))

