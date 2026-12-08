"""A green batch carried onto a target that moved: the tests that leave bookkeeping
out, the merge with generated files rebuilt, the check of the merge and how it ends, the
landing at the merge, the records, and each way a carry is refused. The reach command
the red path ranks by is read here too."""

from __future__ import annotations

import dataclasses
import json
import shlex
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest
from test_queue_batch import (  # noqa: F401 -- fixtures
    OTHER, ROUND, configure, events, fake, lander_pass, queue, ready, repo)
from test_queue_local import VALUES, local_ci, recorded
from test_queue_telling import FakeComms

from moxi_rounds import (batching, check_line, checking, ci, leads, queue_ci, queue_file,
                         queue_view, rebuilding, settings)

REACH_PY = """
import sys

open(sys.argv[1], "a", encoding="utf-8").write("ran\\n")
print('{"packages": ["unexpected"]}')
"""

LOCK = """\
version = 1

[[package]]
name = "alpha"
version = "0.1.0"
dependencies = [
    { name = "beta" },
]
"""


def configure_with(configure, ci_table: str = 'ci = { workflows = ["ci.yml"], local = "none" }',
                   extra: str = "") -> None:
    """The project's settings with `ci_table`, then `extra` lines of its table."""
    configure(f"{ci_table}\n{extra}")


def carry_events() -> list[dict]:
    batch = queue().batches[0]
    return [one for one in batch.runs if one.get("kind") == batching.CARRY]


def wait_events() -> list[dict]:
    batch = queue().batches[0]
    return [one for one in batch.runs if one.get("kind") == batching.CARRY_WAIT]


def moved(repo, ready, lander_pass, *, name: str = "hand.txt",
          text: str = "a hand commit on main", **ready_args) -> tuple:
    """A green batch built, then main moved by committing `text` to `name`. The batch's
    base, candidate and branch, and main's new head."""
    ready(**ready_args)
    lander_pass()
    built = queue().running()
    repo.commit(name, text)
    return built.main, str(built.candidate), built.branch, repo.rev("main")


def test_a_disjoint_batch_is_carried_on_the_scoped_check_of_the_merge(
        repo, ready, fake, configure, tmp_path):
    reach_log = tmp_path / "reach.log"
    script = tmp_path / "reach.py"
    script.write_text(REACH_PY, encoding="utf-8")
    command = shlex.join([sys.executable, str(script), str(reach_log)])
    configure_with(configure, f'ci = {{ workflows = ["ci.yml"], local = "none", '
                              f'reach = {{ command = {json.dumps(command)} }} }}')
    comms = FakeComms()

    def lander_pass(now: float = 0.0) -> None:
        batching.step("proj-a", candidate_ci=fake, comms=comms, say=lambda _line: None,
                      clock=lambda: now)

    base, _candidate, branch, head = moved(repo, ready, lander_pass)
    leads.mark(ROUND, "lead-a", by="planner")
    tip = queue().member(ROUND, "B1").tip

    lander_pass()

    assert queue().member(ROUND, "B1").state == queue_file.LANDED
    landed_at = repo.rev("main")
    assert repo.git("rev-list", "--parents", "-n", "1", "main").split()[1:] == [head, tip]
    (checked,) = fake.checks
    assert checked["argv"][-2:] == ["--base", base]
    assert checked["values"]["tip"] == landed_at
    assert checked["values"]["branch"] == branch
    assert checked["values"]["stage"] == queue().batches[0].id
    assert checked["wait_s"] == batching.CARRY_WAIT_S == 900.0
    assert checked["timeout_s"] == checking.DEFAULT_TIMEOUT_S
    (carried,) = carry_events()
    assert carried["carried"] is True and carried["commit"] == landed_at
    assert carried["onto"] == head and carried["base"] == base
    assert carried["paths"] == ["hand.txt"]
    assert carried["shared"] == [] and carried["meeting"] == []
    assert carried["ignored"] == {"batch": [], "main": []}
    assert "reach" not in carried and "rebuilt" not in carried
    assert carried["check"] == {
        "kind": "scoped", "same_tree": None, "argv": checked["argv"], "exit_code": 0,
        "ended": "exit", "duration_s": 2.5, "output": carried["check"]["output"],
        "check_lock": 1}
    assert carried["check"]["output"].endswith("carry.log")
    assert not any(one.get("kind") == "reach" for one in queue().batches[0].runs)
    assert not reach_log.exists()
    read = events(tmp_path, ROUND, ci.READ)[-1]
    assert read["carried"] == {"onto": head, "commit": landed_at,
                               "check": {"kind": "scoped", "exit_code": 0}}
    notice = comms.to("lead-a")[-1]
    assert (f"It was carried onto {head[:12]} with no new run; the scoped check of the "
            "merge passed in 2.5 s.") in notice
    assert repo.git("branch", "--list", f"{branch}-carry") == ""


def reach_declared(argv: tuple[str, ...], timeout_s: float | None = 30) -> ci.Declared:
    """A `ci` setting whose only interesting part is `reach`."""
    return ci.Declared(workflows=(), local=None, local_timeout_s=None, remote=None,
                       status=(), ids=(), status_timeout_s=1, reach=argv,
                       reach_timeout_s=timeout_s)


def test_a_reach_that_prints_nothing_usable_fails(tmp_path):
    def reached(declared) -> tuple:
        found = ci.run_reach(declared, cwd=tmp_path, base="b")
        return found.packages, found.error

    def ran(code: str, timeout_s: float = 30):
        return reached(reach_declared((sys.executable, "-c", code), timeout_s))

    bare = reach_declared(())
    bare = dataclasses.replace(bare, reach=None, reach_timeout_s=None)
    assert reached(bare) == (None, "the project declares no reach")
    assert ran("print('nope')") == (None, "printed no JSON object")
    assert ran('print("{\\"packages\\": 1}")') == (None, "printed no packages list")
    assert ran('import json; print(json.dumps({"packages": [], "note": "kept"}))') == (
        [], None)
    missing, why = reached(reach_declared(("/no/such/reach-command",)))
    assert missing is None and why is not None and why.startswith("could not run:")
    _packages, why = ran("import time; time.sleep(30)", 1)
    assert why == "ran past its limit of 1 s"


def test_a_leftover_rebuild_process_holds_the_carry_until_the_next_pass(
        repo, ready, fake, lander_pass, monkeypatch):
    ready()
    lander_pass()
    batch = queue().running()
    repo.commit("hand.txt", "a hand commit on main")
    left = [4321]
    monkeypatch.setattr(rebuilding, "end_leftovers", lambda _place: left)

    said = lander_pass()

    assert any("a process of an earlier rebuild of the generated files still runs "
               "there and could not be ended (pid 4321); the batch is carried at the "
               "next pass" in line for line in said)
    assert queue().running().id == batch.id
    assert carry_events() == [] and fake.checks == []

    left.clear()
    lander_pass()
    assert queue().member(ROUND, "B1").state == queue_file.LANDED


def test_a_leftover_found_while_readying_the_carry_waits_without_an_event(
        repo, ready, fake, lander_pass, monkeypatch):
    ready()
    lander_pass()
    batch = queue().running()
    repo.commit("hand.txt", "a hand commit on main")
    left = iter(([], [4321]))
    monkeypatch.setattr(rebuilding, "end_leftovers", lambda _place: next(left, []))

    said = lander_pass()

    assert any("the batch is carried at the next pass" in line for line in said)
    assert queue().running().id == batch.id
    assert carry_events() == [] and fake.checks == []

    lander_pass()
    assert queue().member(ROUND, "B1").state == queue_file.LANDED


def test_a_rewritten_target_ends_the_batch_with_no_check(repo, ready, fake, lander_pass):
    ready()
    lander_pass()
    base = queue().running().main
    repo.git("checkout", "--quiet", "main")
    repo.git("commit", "--amend", "--allow-empty", "--quiet", "-m", "rewritten")
    lander_pass()

    (carried,) = carry_events()
    assert carried["carried"] is False
    assert carried["why"] == f"the target was rewritten under {base[:12]}"
    assert "paths" not in carried and "reach" not in carried
    assert fake.checks == []
    assert queue().batches[-1].why == batching.MOVED_WHY


def _carry(repo, ready, fake, configure, lander_pass, *, extra: str = "", name: str,
           text: str | None = None, **ready_args) -> dict:
    """Configure `extra`, build a green batch, move main by committing `name`, and carry.
    The newest carry event."""
    configure_with(configure, extra=extra)
    moved(repo, ready, lander_pass, name=name,
          text=f"main changes {name}" if text is None else text, **ready_args)
    lander_pass()
    return carry_events()[-1]


def test_an_unlisted_lockfile_on_mains_side_blocks_the_carry(
        repo, ready, fake, configure, lander_pass):
    carried = _carry(repo, ready, fake, configure, lander_pass,
                     extra='bookkeeping = { paths = ["docs/*"] }', name="uv.lock")
    assert carried["carried"] is False
    assert carried["why"] == "main's change holds a shared path: uv.lock"
    assert carried["shared"] == ["uv.lock"] and carried["meeting"] == []
    assert carried["ignored"] == {"batch": [], "main": []}
    assert fake.checks == []
    assert queue().batches[-1].why == batching.MOVED_WHY


def test_a_checked_lockfile_with_a_dependency_change_on_mains_side_is_carried(
        repo, ready, fake, configure, lander_pass):
    carried = _carry(repo, ready, fake, configure, lander_pass,
                     extra='bookkeeping = { checked_lockfiles = ["uv.lock"] }',
                     name="uv.lock", text=LOCK)
    assert carried["carried"] is True
    assert carried["shared"] == [] and carried["ignored"] == {"batch": [],
                                                              "main": ["uv.lock"]}
    assert len(fake.checks) == 1
    assert queue().member(ROUND, "B1").state == queue_file.LANDED


def test_a_checked_lockfile_both_sides_change_meets_on_nothing(
        repo, ready, fake, configure, lander_pass):
    repo.commit("uv.lock", LOCK)
    configure_with(configure, extra='bookkeeping = { checked_lockfiles = ["uv.lock"] }')
    ready(file="uv.lock", text=LOCK.replace('name = "alpha"', 'name = "alpha2"'))
    lander_pass()
    (repo.root / "uv.lock").write_text(LOCK + "# a line main adds at the end\n",
                                       encoding="utf-8")
    repo.git("add", "uv.lock")
    repo.git("commit", "-q", "-m", "main changes uv.lock")
    lander_pass()

    (carried,) = carry_events()
    assert carried["meeting"] == [] and carried["shared"] == []
    assert carried["ignored"] == {"batch": ["uv.lock"], "main": ["uv.lock"]}
    assert carried["carried"] is True
    assert queue().member(ROUND, "B1").state == queue_file.LANDED


def test_a_version_only_lockfile_on_mains_side_is_carried_where_version_only_names_it(
        repo, ready, fake, configure, lander_pass):
    repo.commit("uv.lock", LOCK)
    carried = _carry(repo, ready, fake, configure, lander_pass,
                     extra='bookkeeping = { version_only = ["uv.lock"] }', name="uv.lock",
                     text=LOCK.replace('"0.1.0"', '"0.1.1"'))
    assert carried["carried"] is True
    assert carried["ignored"] == {"batch": [], "main": ["uv.lock"]}


def test_a_lockfile_with_a_dependency_change_named_version_only_still_blocks(
        repo, ready, fake, configure, lander_pass):
    repo.commit("uv.lock", LOCK)
    carried = _carry(repo, ready, fake, configure, lander_pass,
                     extra='bookkeeping = { version_only = ["uv.lock"] }', name="uv.lock",
                     text=LOCK.replace('{ name = "beta" }', '{ name = "gamma" }'))
    assert carried["carried"] is False
    assert carried["why"] == "main's change holds a shared path: uv.lock"


def test_an_unlisted_lockfile_blocks_where_another_one_is_checked(
        repo, ready, fake, configure, lander_pass):
    carried = _carry(repo, ready, fake, configure, lander_pass,
                     extra='bookkeeping = { checked_lockfiles = ["uv.lock"] }',
                     name="package-lock.json")
    assert carried["carried"] is False
    assert carried["why"] == "main's change holds a shared path: package-lock.json"


def test_a_path_the_project_names_shared_blocks_the_carry(
        repo, ready, fake, configure, lander_pass):
    carried = _carry(repo, ready, fake, configure, lander_pass,
                     extra='shared_paths = ["notes.md"]', name="notes.md")
    assert carried["why"] == "main's change holds a shared path: notes.md"
    assert carried["shared"] == ["notes.md"]


def test_a_workflow_the_ci_setting_names_blocks_the_carry_whatever_the_list_says(
        repo, ready, fake, configure, lander_pass):
    carried = _carry(repo, ready, fake, configure, lander_pass,
                     extra='bookkeeping = { paths = ["*.md"] }', name="ci.yml")
    assert carried["why"] == "main's change holds a shared path: ci.yml"
    assert carried["shared"] == ["ci.yml"]


def test_paths_both_changes_hold_end_the_carry_before_a_merge_and_the_rebuild_ejects(
        repo, ready, fake, lander_pass, tmp_path):
    _base, _candidate, branch, _head = moved(repo, ready, lander_pass, name="work.txt",
                                             text="a different line")
    pushed = len(fake.pushes)
    lander_pass()

    (carried,) = carry_events()
    assert carried["carried"] is False
    assert carried["why"] == "the batch and main both change work.txt"
    assert carried["meeting"] == ["work.txt"] and carried["shared"] == []
    assert "commit" not in carried
    assert repo.git("branch", "--list", f"{branch}-carry") == ""
    assert queue().batches[-1].why == batching.MOVED_WHY
    lander_pass()
    assert len(fake.pushes) == pushed
    assert queue().member(ROUND, "B1").state == queue_file.EJECTED
    assert events(tmp_path, ROUND, "queue.ejected")[-1]["reason"].startswith("conflict")


def test_a_bookkeeping_path_both_sides_change_meets_on_nothing_and_merges_by_union(
        repo, ready, fake, configure, lander_pass):
    (repo.root / ".gitattributes").write_text("CHANGELOG.md merge=union\n",
                                              encoding="utf-8")
    repo.commit("CHANGELOG.md", "# changes")
    repo.git("add", ".gitattributes")
    repo.git("commit", "-q", "-m", "union changelog")
    configure_with(configure, extra='bookkeeping = { paths = ["CHANGELOG.md"] }')
    ready(file="CHANGELOG.md", text="# changes\n- the batch's line")
    lander_pass()
    repo.commit("CHANGELOG.md", "# changes\n- main's line")
    lander_pass()

    (carried,) = carry_events()
    assert carried["carried"] is True
    assert carried["meeting"] == []
    assert carried["ignored"] == {"batch": ["CHANGELOG.md"], "main": ["CHANGELOG.md"]}
    merged = repo.git("show", "main:CHANGELOG.md")
    assert "- the batch's line" in merged and "- main's line" in merged


def test_a_meeting_on_a_path_the_list_leaves_out_on_one_side_only_meets_on_nothing(
        repo, ready, fake, configure, lander_pass):
    repo.commit("uv.lock", LOCK)
    configure_with(configure, extra='bookkeeping = { version_only = ["uv.lock"] }')
    ready(file="uv.lock", text=LOCK.replace('"0.1.0"', '"0.1.1"'))
    lander_pass()
    (repo.root / "uv.lock").write_text(LOCK + "# main's line\n", encoding="utf-8")
    repo.git("add", "uv.lock")
    repo.git("commit", "-q", "-m", "main changes uv.lock")
    lander_pass()

    carried = carry_events()[-1]
    assert carried["ignored"]["batch"] == ["uv.lock"]
    assert carried["meeting"] == []
    assert carried["why"] == "main's change holds a shared path: uv.lock"


def _generated(repo, ready, configure, *, command: str) -> tuple[str, str]:
    """A project whose `out/*` a build script remakes from `src/a.txt` and `src/b.txt`,
    with `command` as its rebuild, and a round whose change to `a` meets main's change to
    `b` on the generated output alone. The base and the round's tip."""
    script = repo.root / "build.py"
    script.write_text(
        "import pathlib, shutil\n"
        "root = pathlib.Path('out')\n"
        "root.mkdir(exist_ok=True)\n"
        "for path in root.glob('artifact*'):\n"
        "    shutil.rmtree(path) if path.is_dir() else path.unlink()\n"
        "a = pathlib.Path('src/a.txt').read_text(encoding='utf-8')\n"
        "b = pathlib.Path('src/b.txt').read_text(encoding='utf-8')\n"
        "if 'round' in a:\n"
        "    artifact = root / 'artifact'\n"
        "    artifact.mkdir()\n"
        "    (artifact / 'a.gen').write_text(a.upper(), encoding='utf-8')\n"
        "    if 'main' in b:\n"
        "        (artifact / 'b.gen').write_text(b.upper(), encoding='utf-8')\n"
        "elif 'main' in b:\n"
        "    (root / 'artifact').write_text(b.upper(), encoding='utf-8')\n",
        encoding="utf-8")
    (repo.root / "src").mkdir()
    (repo.root / "src" / "a.txt").write_text("base a\n", encoding="utf-8")
    (repo.root / "src" / "b.txt").write_text("base b\n", encoding="utf-8")
    repo.git("add", "--all")
    repo.git("commit", "-q", "-m", "generated file fixture")
    base = repo.rev("main")
    repo.switch("side", new_from=base)
    (repo.root / "src" / "a.txt").write_text("round a\n", encoding="utf-8")
    subprocess.run([sys.executable, "build.py"], cwd=repo.root, check=True)
    repo.git("add", "--all")
    repo.git("commit", "-q", "-m", "round changes a")
    side = repo.rev()
    repo.switch("main")
    configure_with(configure, extra=(f"generated_files = {{ paths = [\"out/*\"], "
                                     f"commands = [{json.dumps(command)}] }}"))
    ready(base=side, file=None)
    return base, side


def _main_changes_b(repo) -> str:
    (repo.root / "src" / "b.txt").write_text("main b\n", encoding="utf-8")
    subprocess.run([sys.executable, "build.py"], cwd=repo.root, check=True)
    repo.git("add", "--all")
    repo.git("commit", "-q", "-m", "main changes b")
    return repo.rev("main")


def test_a_generated_only_carry_conflict_is_rebuilt_at_the_merge_and_carried(
        repo, ready, fake, configure, lander_pass, tmp_path):
    _generated(repo, ready, configure, command=shlex.join([sys.executable, "build.py"]))
    lander_pass()
    head = _main_changes_b(repo)
    pushed = len(fake.pushes)

    lander_pass()

    (carried,) = carry_events()
    assert carried["carried"] is True and carried["onto"] == head
    assert carried["meeting"] == [] and carried["shared"] == []
    rebuilt = carried["rebuilt"][f"{ROUND} B1"]
    assert "out/artifact/b.gen" in rebuilt
    assert all(path.startswith("out/artifact") for path in rebuilt)
    assert carried["check"]["kind"] == "scoped" and carried["check"]["same_tree"] is None
    assert queue().member(ROUND, "B1").state == queue_file.LANDED
    assert repo.git("show", "main:out/artifact/a.gen") == "ROUND A"
    assert repo.git("show", "main:out/artifact/b.gen") == "MAIN B"
    assert len(fake.pushes) == pushed


def test_a_rebuild_that_fails_at_the_carry_ends_it_and_leaves_the_worktree_clean(
        repo, ready, fake, configure, lander_pass):
    command = shlex.join([sys.executable, "-c",
                          "import pathlib, sys; pathlib.Path('stray.txt').write_text('x'); "
                          "sys.exit(3)"])
    _generated(repo, ready, configure, command=command)
    lander_pass()
    _main_changes_b(repo)
    lander_pass()

    (carried,) = carry_events()
    assert carried["carried"] is False
    assert carried["why"].startswith(f"merging {ROUND} B1 conflicted on out/artifact")
    assert "the rebuild of the generated files failed" in carried["why"]
    assert "rebuilt" not in carried
    place = batching.place_of(settings.load(), "proj-a")
    assert batching.QueueGit(place).run_git("status", "--porcelain")[1].strip() == ""
    assert fake.checks == []
    assert queue().batches[-1].why == batching.MOVED_WHY


def _carry_hook(repo) -> None:
    hook = repo.root / ".git" / "hooks" / "pre-merge-commit"
    hook.parent.mkdir(parents=True, exist_ok=True)
    hook.write_text(
        "#!/bin/sh\n"
        "branch=$(git rev-parse --abbrev-ref HEAD)\n"
        "case \"$branch\" in\n"
        "  *-carry) echo 'the carry merge is refused' >&2; exit 1 ;;\n"
        "esac\n",
        encoding="utf-8")
    hook.chmod(0o755)


def test_a_hook_that_refuses_only_the_carry_branch_ends_it_and_the_rebuild_runs(
        repo, ready, fake, lander_pass):
    _carry_hook(repo)
    _base, candidate, branch, head = moved(repo, ready, lander_pass)
    pushed = len(fake.pushes)
    lander_pass()

    (carried,) = carry_events()
    assert carried["carried"] is False
    assert carried["why"].startswith(f"a commit hook refused the merge of {ROUND} B1:")
    assert "commit" not in carried
    assert repo.git("branch", "--list", f"{branch}-carry") == ""
    assert queue().batches[-1].why == batching.MOVED_WHY
    lander_pass()
    running = queue().running()
    assert running is not None and running.main == head
    assert str(running.candidate) != candidate
    assert len(fake.pushes) > pushed
    assert fake.pushes[-1][0] == str(running.candidate)


def test_a_batch_file_under_a_path_main_replaced_with_a_file_ends_the_carry(
        repo, ready, fake, lander_pass):
    ready(file="dir/note.txt", text="a note")
    lander_pass()
    branch = queue().running().branch
    repo.commit("dir", "now a file")
    pushed = len(fake.pushes)
    lander_pass()

    (carried,) = carry_events()
    assert carried["carried"] is False
    assert carried["why"].startswith(f"merging {ROUND} B1 conflicted on ")
    assert "dir" in carried["why"]
    assert carried["meeting"] == [] and carried["shared"] == []
    assert repo.git("branch", "--list", f"{branch}-carry") == ""
    lander_pass()
    assert len(fake.pushes) == pushed
    assert queue().member(ROUND, "B1").state == queue_file.EJECTED


def test_a_check_that_fails_at_the_merge_ends_the_carry_and_the_batch_is_rebuilt(
        repo, ready, fake, lander_pass):
    _base, candidate, _branch, head = moved(repo, ready, lander_pass)
    fake.check_code = 1
    pushed = len(fake.pushes)
    lander_pass()

    (carried,) = carry_events()
    commit = carried["commit"]
    assert carried["carried"] is False
    assert carried["why"] == f"the check at {commit[:12]} exited 1"
    assert carried["check"]["exit_code"] == 1 and carried["check"]["ended"] == "exit"
    assert wait_events() == []
    assert queue().batches[-1].why == batching.MOVED_WHY
    lander_pass()
    running = queue().running()
    assert running.main == head and str(running.candidate) != candidate
    assert len(fake.pushes) > pushed


@pytest.mark.parametrize("fault, reason", [
    ({"check_refusal": "the line did not move"}, "got no place in the check line: "
                                                 "the line did not move"),
    ({"check_ended": "memory", "check_code": -9}, "ended for memory"),
    ({"check_ended": "time", "check_code": None}, "ran past its 3600 s limit"),
    ({"check_ended": "signal", "check_code": -15}, "ended by a signal"),
    ({"check_ended": "could not start", "check_code": 127}, "could not start"),
    ({"check_code": 75}, "exited 75, which says the machine failed it"),
])
def test_a_check_the_machine_ended_leaves_the_batch_and_the_third_refuses(
        repo, ready, fake, lander_pass, fault, reason):
    _base, _candidate, _branch, head = moved(repo, ready, lander_pass)
    for key, value in fault.items():
        setattr(fake, key, value)
    batch = queue().running()

    lander_pass()

    assert carry_events() == []
    (waited,) = wait_events()
    commit = waited["commit"]
    assert waited["onto"] == head
    assert waited["reason"] == f"the check at {commit[:12]} {reason}"
    assert waited["check"]["kind"] == "scoped"
    assert queue().running().id == batch.id
    assert queue().member(ROUND, "B1").state == queue_file.IN_BATCH

    lander_pass()
    assert len(wait_events()) == 2 and carry_events() == []
    assert len(fake.checks) == 2
    lander_pass()

    (carried,) = carry_events()
    assert carried["carried"] is False
    # Each pass merges again, so the third merge's hash differs from the first's once
    # the passes cross a second of the clock.
    commit = carried["commit"]
    assert carried["why"] == (f"the check at {commit[:12]} ended for the machine 3 times: "
                              f"the check at {commit[:12]} {reason}")
    assert queue().batch(batch.id).why == batching.MOVED_WHY


def _same_tree_as(repo, base: str, head: str, tip: str, *, text: str | None = None) -> str:
    """A commit off `head` whose tree is the carry's merge of `tip` onto it: the member's
    work.txt as `tip` has it, or `text` in its place."""
    holds = repo.git("show", f"{tip}:work.txt") + "\n" if text is None else text
    blob = subprocess.run(["git", "-C", str(repo.root), "hash-object", "-w", "--stdin"],
                          input=holds, capture_output=True, text=True,
                          check=True).stdout.strip()
    index = repo.root / ".git" / "same-tree-index"
    env = {**repo.env(), "GIT_INDEX_FILE": str(index)}
    run = lambda *args: subprocess.run(["git", "-C", str(repo.root), *args], env=env,  # noqa: E731
                                       capture_output=True, text=True, check=True).stdout
    run("read-tree", head)
    run("update-index", "--add", "--cacheinfo", f"100644,{blob},work.txt")
    tree = run("write-tree").strip()
    return run("commit-tree", tree, "-p", head, "-m", "same tree").strip()


def _main_read(word: str, head: str) -> None:
    queue_file.append("proj-a", {"event": word, "head": head, "run": ["909"],
                                 "covers": [], "workflows": []})


def test_a_merge_whose_tree_ci_read_green_runs_ci_local_in_place_of_the_scoped_check(
        repo, ready, fake, configure, lander_pass):
    configure_with(configure, 'ci = { workflows = ["ci.yml"], local = '
                              '{ command = "echo {base}", timeout_s = 30 } }')
    base, _candidate, _branch, head = moved(repo, ready, lander_pass)
    tip = queue().member(ROUND, "B1").tip
    green = _same_tree_as(repo, base, head, tip)
    _main_read(queue_file.GREEN, green)

    lander_pass()

    (carried,) = carry_events()
    assert carried["carried"] is True
    assert carried["check"]["kind"] == "local"
    assert carried["check"]["same_tree"] == green
    assert fake.checks == []
    assert fake.local_waits[-1] == batching.CARRY_WAIT_S
    assert fake.locals[-1] == carried["commit"]
    assert queue().member(ROUND, "B1").state == queue_file.LANDED


def test_a_merge_whose_tree_ci_read_green_with_no_local_runs_nothing(
        repo, ready, fake, lander_pass, tmp_path):
    ready()
    lander_pass()
    candidate = str(queue().running().candidate)
    repo.git("commit", "--allow-empty", "-q", "-m", "main moves with no change")
    lander_pass()

    (carried,) = carry_events()
    assert carried["carried"] is True
    assert carried["check"] == {"kind": "none", "same_tree": candidate}
    assert fake.checks == []
    read = events(tmp_path, ROUND, ci.READ)[-1]
    assert read["carried"]["check"] == {"kind": "none", "exit_code": None}


@pytest.mark.parametrize("word, text", [(queue_file.RED, None), (None, None),
                                        (queue_file.GREEN, "one byte off\n")])
def test_a_tree_read_red_unread_or_one_byte_off_runs_the_scoped_check(
        repo, ready, fake, lander_pass, word, text):
    base, _candidate, _branch, head = moved(repo, ready, lander_pass)
    tip = queue().member(ROUND, "B1").tip
    other = _same_tree_as(repo, base, head, tip, text=text)
    if word is not None:
        _main_read(word, other)

    lander_pass()

    (carried,) = carry_events()
    assert carried["check"]["kind"] == "scoped" and carried["check"]["same_tree"] is None
    assert len(fake.checks) == 1


def _stop_landing(monkeypatch):
    """Land no carry until the returned flag is turned off. A resume still lands."""
    real = batching._Pass.land
    flag = {"stop": True}

    def land(self, batch, *, target, resumed=False, onto=None, commit=None):
        if flag["stop"] and onto is not None and not resumed:
            return None
        return real(self, batch, target=target, resumed=resumed, onto=onto, commit=commit)

    monkeypatch.setattr(batching._Pass, "land", land)
    return flag


def test_a_carry_recorded_and_not_landed_lands_later_with_no_new_check(
        repo, ready, fake, lander_pass, monkeypatch):
    flag = _stop_landing(monkeypatch)
    _base, _candidate, branch, head = moved(repo, ready, lander_pass)
    lander_pass()

    assert queue().member(ROUND, "B1").state == queue_file.IN_BATCH
    assert f"carrying onto {head[:12]}" in "\n".join(
        queue_view.lines(queue(), lander_runs=False))
    assert repo.git("branch", "--list", f"{branch}-carry").strip()
    flag["stop"] = False
    lander_pass()
    assert queue().member(ROUND, "B1").state == queue_file.LANDED
    assert len(fake.checks) == 1
    assert len(carry_events()) == 1
    assert repo.git("branch", "--list", f"{branch}-carry") == ""


def test_a_carry_fast_forwarded_and_not_finished_is_resumed(
        repo, ready, fake, lander_pass, monkeypatch):
    flag = _stop_landing(monkeypatch)
    _base, _candidate, branch, _head = moved(repo, ready, lander_pass)
    tip = queue().member(ROUND, "B1").tip
    lander_pass()
    commit = carry_events()[-1]["commit"]
    repo.git("merge", "--ff-only", commit)
    flag["stop"] = False
    lander_pass()

    assert queue().member(ROUND, "B1").state == queue_file.LANDED
    assert repo.rev("main") == commit
    assert batching.QueueGit(repo.root).bringing_merge(tip, commit) == commit
    assert len(fake.checks) == 1
    assert len(carry_events()) == 1
    assert repo.git("branch", "--list", branch) == ""
    assert repo.git("branch", "--list", f"{branch}-carry") == ""


def test_a_target_that_moves_again_is_carried_onto_the_newer_head(
        repo, ready, fake, lander_pass, monkeypatch):
    again = {"done": False}
    real = batching._Pass.reread

    def reread(self, batch, target, *, onto=None):
        if onto is not None and not again["done"]:
            again["done"] = True
            repo.commit("again.txt", "main moved again")
        return real(self, batch, target, onto=onto)

    monkeypatch.setattr(batching._Pass, "reread", reread)
    base, _candidate, _branch, head = moved(repo, ready, lander_pass)
    lander_pass()

    assert queue().member(ROUND, "B1").state == queue_file.IN_BATCH
    assert len(carry_events()) == 1 and carry_events()[0]["onto"] == head
    later = repo.rev("main")
    lander_pass()

    assert queue().member(ROUND, "B1").state == queue_file.LANDED
    assert repo.git("rev-list", "--parents", "-n", "1", "main").split()[1:][0] == later
    assert [one["onto"] for one in carry_events()] == [head, later]
    assert carry_events()[-1]["paths"] == ["again.txt", "hand.txt"]
    assert [one["argv"][-1] for one in fake.checks] == [base, base]


def _pass_for(fake):
    from moxi_rounds import settings as own

    return batching._Pass("proj-a", settings=own.load(), candidate_ci=fake, env=None,
                          comms=None, say=lambda _line: None, clock=lambda: 0.0)


@pytest.mark.parametrize("recorded, ignored", [
    ({"ignored": {"batch": [], "main": ["CHANGELOG.md"]}}, ["CHANGELOG.md", "uv.lock"]),
    ({}, ["uv.lock"]),
])
def test_main_change_joins_a_carried_batch_below_and_its_recorded_bookkeeping(
        repo, ready, fake, configure, lander_pass, monkeypatch, recorded, ignored):
    configure_with(configure, extra='bookkeeping = { checked_lockfiles = ["uv.lock"] }')
    ready()
    lander_pass()
    built = queue().running()
    landed_at = repo.commit("landed.txt", "stands for a carried landing")
    repo.commit("later.txt", "a commit after the carry")
    later = repo.rev("main")
    passed = _pass_for(fake)
    monkeypatch.setattr(passed, "carried_below", lambda _base, _head: {
        "commit": landed_at, "paths": ["CHANGELOG.md", "code.py", "uv.lock"], **recorded})
    synthetic = dataclasses.replace(built, main="f" * 40)

    change, why = passed.main_change(synthetic, later)

    assert why is None
    assert change["paths"] == ["CHANGELOG.md", "code.py", "later.txt", "uv.lock"]
    assert change["ignored"] == ignored


def test_a_red_batch_whose_target_moved_is_not_carried(repo, ready, fake, lander_pass):
    fake.full_word = ci.ABSENT
    fake.word = ci.RED
    fake.failed = [{"job": "linux", "test": "tests/test_a.py::test_one"}]
    ready()
    lander_pass(0.0)
    lander_pass(0.0)
    lander_pass(batching.ABSENT_S)
    assert queue().member(ROUND, "B1").state == queue_file.HELD
    repo.commit("hand.txt", "a hand commit on main")
    lander_pass(batching.ABSENT_S)

    assert queue().batches[-1].why == batching.HELD_WHY
    assert carry_events() == [] and fake.checks == []


def test_a_red_spell_names_a_carried_landing_before_the_others(
        repo, ready, fake, tmp_path):
    fake.full_word = ci.ABSENT
    comms = FakeComms()

    def once(now: float = 0.0) -> None:
        batching.step("proj-a", candidate_ci=fake, comms=comms, say=lambda _line: None,
                      clock=lambda: now)

    ready()
    leads.mark(ROUND, "lead-a", by="planner")
    once()
    once()
    assert queue().member(ROUND, "B1").state == queue_file.LANDED
    normal = repo.rev("main")
    ready(OTHER, branch="other", file="other.txt")
    leads.mark(OTHER, "lead-b", by="planner")
    once()
    repo.commit("hand.txt", "a hand commit on main")
    head = repo.rev("main")
    once()
    assert queue().member(OTHER, "B1").state == queue_file.LANDED
    carried_at = repo.rev("main")
    fake.full_word = ci.RED
    fake.failed = [{"job": "linux", "test": "tests/test_a.py::test_one"}]
    once(0.0)
    once(batching.ABSENT_S)

    red = queue().mains[-1]
    assert red["event"] == queue_file.RED
    assert [one["round"] for one in red["covers"]] == [ROUND, OTHER]
    assert "carried" not in red["covers"][0]
    assert red["covers"][1]["carried"]["onto"] == head
    assert red["covers"][1]["carried"]["commit"] == carried_at
    assert (red["owner"], red["owning"]) == ("lead-a", [ROUND, "B1"])
    sentence = (
        f"The run covers: {OTHER} B1 at {carried_at[:12]} (carried onto {head[:12]}, "
        f"the scoped check of the merge passed in 2.5 s, lead lead-b); "
        f"{ROUND} B1 at {normal[:12]} (lead lead-a).")
    assert sentence in comms.to("lead-a")[-1]
    assert sentence in comms.to("lead-b")[-1]


# -- the carry's check through the machine's check lock -----------------------------------

def test_a_carrys_check_runs_its_words_under_the_check_lock_to_its_own_log(
        fenced, tmp_path):
    queue = local_ci(tmp_path, "print('local')")

    done = queue.check(tmp_path, (sys.executable, "-c", "print('checked')"), VALUES,
                       timeout_s=60)

    assert done.exit_code == 0 and done.ended == "exit"
    assert done.held["check_lock"] == 1
    assert done.output == str(tmp_path / "carry.log")
    assert "checked" in (tmp_path / "carry.log").read_text(encoding="utf-8")
    exit_75 = queue.check(tmp_path, (sys.executable, "-c", "raise SystemExit(75)"),
                          VALUES, timeout_s=60)
    assert (exit_75.exit_code, exit_75.ended) == (75, "exit")


def test_a_carrys_check_that_must_run_alone_says_so_and_names_its_place_as_its_root(
        fenced, tmp_path, monkeypatch):
    tickets, holders = recorded(monkeypatch)
    place = tmp_path / "place"
    place.mkdir()

    done = local_ci(tmp_path, "pass").check(place, (sys.executable, "-c", "pass"), VALUES,
                                            timeout_s=60, alone=True)

    assert done.exit_code == 0
    assert (tickets[0]["alone"], tickets[0]["cwd"]) == (True, str(place))
    assert (holders[0]["alone"], holders[0]["cwd"]) == (True, str(place))


@pytest.mark.parametrize("alone", [True, False])
def test_the_carry_runs_its_check_alone_when_the_projects_check_says_so(
        repo, ready, fake, write_config, lander_pass, alone):
    from test_queue_batch import FULL, SCOPED

    write_config(f"[projects.proj-a]\nland = \"queue\"\n"
                 f"check = {{ command = {json.dumps(FULL)}, "
                 f"scoped = {json.dumps(SCOPED)}, alone = {json.dumps(alone)} }}\n"
                 f'ci = {{ workflows = ["ci.yml"], local = "none" }}\n')
    moved(repo, ready, lander_pass)

    lander_pass()

    (checked,) = fake.checks
    assert checked["alone"] is alone


def test_a_carrys_check_given_wait_s_stops_waiting_for_a_held_line(
        fenced, holder, tmp_path):
    lock = checking.lock_file()
    held = holder(lock)
    queue = local_ci(tmp_path, "print('local')")
    release = threading.Timer(20.0, held.stdin.close)
    release.start()
    began = time.monotonic()

    try:
        with pytest.raises(check_line.NotFree) as caught:
            queue.check(tmp_path, (sys.executable, "-c", "pass"), VALUES, timeout_s=60,
                        wait_s=0.5)
        with pytest.raises(check_line.NotFree):
            queue.local(tmp_path, VALUES, wait_s=0.5)
    finally:
        release.cancel()
        held.stdin.close()

    assert caught.value.timed_out and 0.5 <= time.monotonic() - began < 20
    assert check_line.tickets(lock) == []


def test_a_carrys_check_says_how_it_ended(fenced, tmp_path, monkeypatch):
    queue = local_ci(tmp_path, "print('local')")
    argv = ("runner",)

    def timed_out(*_args, **_kwargs):
        raise subprocess.TimeoutExpired("runner", 30)

    monkeypatch.setattr(queue_ci.proc, "run", timed_out)
    timed = queue.check(tmp_path, argv, VALUES, timeout_s=30)
    assert timed.ended == "time" and timed.exit_code is None

    monkeypatch.setattr(queue_ci.proc, "run", lambda *_args, **_kwargs:
                        subprocess.CompletedProcess([], -9))
    assert queue.check(tmp_path, argv, VALUES, timeout_s=30).ended == "signal"

    def memory_end(*_args, **kwargs):
        Path(kwargs["output"]).write_text("runner: ended for memory\n", encoding="utf-8")
        return subprocess.CompletedProcess([], -9)

    monkeypatch.setattr(queue_ci.proc, "run", memory_end)
    assert queue.check(tmp_path, argv, VALUES, timeout_s=30).ended == "memory"

    def could_not_start(*_args, **_kwargs):
        raise OSError("missing")

    monkeypatch.setattr(queue_ci.proc, "run", could_not_start)
    missing = queue.check(tmp_path, argv, VALUES, timeout_s=30)
    assert missing.ended == "could not start" and missing.exit_code == 127


def test_the_queue_names_a_carry_in_progress_and_a_carried_landing():
    head, landing = "h" * 40, "k" * 40
    batch = {"event": queue_file.BATCH, "state": queue_file.BUILT, "id": "hhh-1", "n": 1,
             "main": "b" * 40, "branch": "queue-hhh-1", "candidate": "c" * 40,
             "members": [{"round": ROUND, "stage": "B1", "tip": "t" * 40}]}
    read = {"event": queue_file.RUN, "batch": "hhh-1", "kind": batching.READ,
            "reading": ci.GREEN, "runs": ["101"]}
    carry = {"event": queue_file.RUN, "batch": "hhh-1", "kind": batching.CARRY,
             "carried": True, "onto": head, "commit": landing}
    said = queue_view.lines(queue_file.fold("proj-a", [batch, read, carry]),
                            lander_runs=False)
    assert (f"batch hhh-1 on {'b' * 12}: 1 member(s), CI green, "
            f"carrying onto {head[:12]}") in said
    landed = {"event": queue_file.LANDED, "round": ROUND, "stage": "B1", "tip": "t" * 40,
              "batch": "hhh-1", "landing": landing,
              "carried": {"onto": head, "commit": landing, "candidate": "c" * 40}}
    line = queue_view.landing_line(queue_file.fold("proj-a", [batch, read, carry, landed]))
    assert line is not None
    assert (f"at {landing[:12]}, carried onto {head[:12]}, on its candidate's run 101"
            in line)


def test_a_legacy_drift_ignore_frees_its_paths_in_the_carry_as_bookkeeping(
        repo, ready, fake, configure, lander_pass):
    carried = _carry(repo, ready, fake, configure, lander_pass,
                     extra='drift_ignore = ["uv.lock"]', name="uv.lock")
    assert carried["carried"] is True
    assert carried["shared"] == [] and carried["ignored"] == {"batch": [],
                                                              "main": ["uv.lock"]}
