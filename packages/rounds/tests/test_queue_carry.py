"""A green batch carried onto a target that moved: the reach command, the carry, the
landing at the merge, the records, and each way a carry is refused."""

from __future__ import annotations

import dataclasses
import json
import shlex
import subprocess
import sys
from pathlib import Path

from test_queue_batch import (  # noqa: F401 -- fixtures
    OTHER, ROUND, configure, events, fake, lander_pass, queue, ready, repo, round_log_of)
from test_queue_telling import FakeComms

from moxi_rounds import batching, checking, ci, leads, log, queue_file, queue_view, rebuilding
from moxi_rounds import state as states

REACH_PY = """
import json
import subprocess
import sys

base, log, answers = sys.argv[1:]
head = subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip()
with open(log, "a", encoding="utf-8") as handle:
    handle.write(f"{head} {base}\\n")
found = json.loads(open(answers, encoding="utf-8").read())
key = f"{head} {base}"
packages = found.get(key, found.get(head, found.get("*", ["unexpected"])))
print(json.dumps({"packages": packages}))
"""


def install_reach(tmp_path: Path, configure, *, timeout_s: int = 30,
                  local: str = '"none"', extra: str = "") -> tuple[Path, Path]:
    """Point the project's `reach` at a script that logs each run and answers from a
    JSON file, so a test can name packages after it knows the commits."""
    script = tmp_path / "reach.py"
    log = tmp_path / "reach.log"
    answers = tmp_path / "reach.json"
    script.write_text(REACH_PY, encoding="utf-8")
    answers.write_text("{}", encoding="utf-8")
    command = shlex.join([sys.executable, str(script), "{base}", str(log), str(answers)])
    configure(f'ci = {{ workflows = ["ci.yml"], local = {local}, '
              f'reach = {{ command = {json.dumps(command)}, timeout_s = {timeout_s} }} }}\n'
              f'{extra}')
    return log, answers


def set_answers(path: Path, mapping: dict) -> None:
    path.write_text(json.dumps(mapping), encoding="utf-8")


def carry_events() -> list[dict]:
    batch = queue().batches[0]
    return [one for one in batch.runs if one.get("kind") == "carry"]


def reach_events() -> list[dict]:
    batch = queue().batches[0]
    return [one for one in batch.runs if one.get("kind") == "reach"]


def test_a_disjoint_batch_is_carried_onto_the_new_head(
        repo, ready, fake, configure, tmp_path):
    log, answers = install_reach(tmp_path, configure)
    comms = FakeComms()

    def lander_pass(now: float = 0.0) -> None:
        batching.step("proj-a", candidate_ci=fake, comms=comms, say=lambda _line: None,
                      clock=lambda: now)

    ready()
    leads.mark(ROUND, "lead-a", by="planner")
    lander_pass()
    built = queue().running()
    base, candidate = built.main, str(built.candidate)
    branch = built.branch
    tip = queue().member(ROUND, "B1").tip
    repo.commit("hand.txt", "a hand commit on main")
    head = repo.rev("main")
    set_answers(answers, {f"{candidate} {base}": ["batch-pkg"],
                          f"{head} {base}": ["main-pkg"]})

    lander_pass()

    assert queue().member(ROUND, "B1").state == queue_file.LANDED
    landed_at = repo.rev("main")
    assert landed_at not in (candidate, head)
    assert repo.git("rev-list", "--parents", "-n", "1", "main").split()[1:] == [
        head, tip]
    assert batching.QueueGit(repo.root).bringing_merge(tip, landed_at) == landed_at
    landed = next(one for one in reversed(queue().events)
                  if one.get("event") == queue_file.LANDED)
    assert landed["landing"] == landed_at
    assert landed["carried"] == {"onto": head, "commit": landed_at, "candidate": candidate}
    assert events(tmp_path, ROUND, "queue.landed")[-1]["carried"] == landed["carried"]
    (reached,) = reach_events()
    assert reached["reach"] == ["batch-pkg"] and reached["commit"] == candidate
    assert reached["at"] != candidate
    (carried,) = carry_events()
    assert carried["carried"] is True
    assert carried["onto"] == head and carried["base"] == base
    assert carried["commit"] == landed_at
    assert carried["paths"] == ["hand.txt"]
    assert carried["shared"] == [] and carried["meeting"] == []
    assert carried["reach"] == {"batch": ["batch-pkg"], "main": ["main-pkg"]}
    assert (f"carried onto {head[:12]}") in queue_view.landing_line(queue())
    notice = comms.to("lead-a")[-1]
    assert f"It was carried onto {head[:12]} with no new run." in notice
    assert ("The batch's reach names batch-pkg; main's reach names main-pkg."
            in notice)
    assert repo.git("branch", "--list", branch) == ""
    assert repo.git("branch", "--list", f"{branch}-carry") == ""
    assert log.read_text(encoding="utf-8").splitlines() == [
        f"{candidate} {base}", f"{head} {base}"]


def reach_declared(argv: tuple[str, ...], timeout_s: float | None = 30) -> ci.Declared:
    """A `ci` setting whose only interesting part is `reach`."""
    return ci.Declared(workflows=(), local=None, local_timeout_s=None, remote=None,
                       status=(), ids=(), status_timeout_s=1, reach=argv,
                       reach_timeout_s=timeout_s)


def test_a_reach_that_prints_nothing_usable_fails(tmp_path):
    def ran(code: str, timeout_s: float = 30):
        return ci.run_reach(reach_declared((sys.executable, "-c", code), timeout_s),
                            cwd=tmp_path, base="b")

    bare = reach_declared(())
    bare = dataclasses.replace(bare, reach=None, reach_timeout_s=None)
    assert ci.run_reach(bare, cwd=tmp_path, base="b") == (
        None, "the project declares no reach")
    assert ran("print('nope')") == (None, "printed no JSON object")
    assert ran('print("{\\"packages\\": 1}")') == (None, "printed no packages list")
    assert ran('import json; print(json.dumps({"packages": [], "note": "kept"}))') == (
        [], None)
    missing, why = ci.run_reach(reach_declared(("/no/such/reach-command",)), cwd=tmp_path,
                                base="b")
    assert missing is None and why is not None and why.startswith("could not run:")
    _packages, why = ran("import time; time.sleep(30)", 1)
    assert why == "ran past its limit of 1 s"


def test_a_moved_target_with_no_reach_ends_the_batch_and_rebuilds(
        repo, ready, fake, lander_pass):
    ready()
    lander_pass()
    repo.commit("hand.txt", "a hand commit on main")
    hand = repo.rev("main")
    pushed = len(fake.pushes)
    lander_pass()

    moved = queue().batches[-1]
    assert moved.why == batching.MOVED_WHY
    assert not any(one.get("kind") in ("reach", "carry") for one in moved.runs)
    lander_pass()
    assert queue().running().main == hand
    assert len(fake.pushes) > pushed


def test_a_leftover_rebuild_process_holds_the_carry_until_the_next_pass(
        repo, ready, fake, configure, lander_pass, tmp_path, monkeypatch):
    _log, answers = install_reach(tmp_path, configure)
    ready()
    lander_pass()
    batch = queue().running()
    base, candidate = batch.main, str(batch.candidate)
    repo.commit("hand.txt", "a hand commit on main")
    head = repo.rev("main")
    set_answers(answers, {f"{candidate} {base}": ["batch-pkg"],
                          f"{head} {base}": ["main-pkg"]})
    left = [4321]
    monkeypatch.setattr(rebuilding, "end_leftovers", lambda _place: left)

    said = lander_pass()

    assert any("a process of an earlier rebuild of the generated files still runs "
               "there and could not be ended (pid 4321); the batch is carried at the "
               "next pass" in line for line in said)
    assert queue().running().id == batch.id
    assert carry_events() == [] and reach_events() == []

    left.clear()
    lander_pass()
    assert queue().member(ROUND, "B1").state == queue_file.LANDED


def test_a_leftover_found_while_readying_the_carry_waits_without_an_event(
        repo, ready, fake, configure, lander_pass, tmp_path, monkeypatch):
    _log, answers = install_reach(tmp_path, configure)
    ready()
    lander_pass()
    batch = queue().running()
    base, candidate = batch.main, str(batch.candidate)
    repo.commit("hand.txt", "a hand commit on main")
    head = repo.rev("main")
    set_answers(answers, {f"{candidate} {base}": ["batch-pkg"],
                          f"{head} {base}": ["main-pkg"]})
    left = iter(([], [4321]))
    monkeypatch.setattr(rebuilding, "end_leftovers", lambda _place: next(left, []))

    said = lander_pass()

    assert any("the batch is carried at the next pass" in line for line in said)
    assert queue().running().id == batch.id
    assert carry_events() == []
    assert len(reach_events()) == 1

    lander_pass()
    assert queue().member(ROUND, "B1").state == queue_file.LANDED


def test_a_reach_that_exits_nonzero_ends_the_batch_with_nothing_to_reuse(
        repo, ready, fake, configure, lander_pass):
    command = shlex.join([sys.executable, "-c", "import sys; sys.exit(1)"])
    configure(f'ci = {{ workflows = ["ci.yml"], local = "none", '
              f'reach = {{ command = {json.dumps(command)}, timeout_s = 30 }} }}')
    ready()
    lander_pass()
    candidate = str(queue().running().candidate)
    repo.commit("hand.txt", "a hand commit on main")
    pushed = len(fake.pushes)
    lander_pass()

    (carried,) = carry_events()
    assert carried["carried"] is False
    assert carried["why"] == f"the reach at {candidate[:12]} failed: exited 1"
    assert reach_events() == []
    assert queue().batches[-1].why == batching.MOVED_WHY
    lander_pass()
    assert len(fake.pushes) > pushed


def test_a_reach_past_its_limit_ends_the_batch(repo, ready, fake, configure, lander_pass):
    command = shlex.join([sys.executable, "-c", "import time; time.sleep(30)"])
    configure(f'ci = {{ workflows = ["ci.yml"], local = "none", '
              f'reach = {{ command = {json.dumps(command)}, timeout_s = 1 }} }}')
    ready()
    lander_pass()
    candidate = str(queue().running().candidate)
    repo.commit("hand.txt", "a hand commit on main")
    lander_pass()

    (carried,) = carry_events()
    assert carried["carried"] is False
    assert carried["why"] == (f"the reach at {candidate[:12]} failed: "
                              "ran past its limit of 1 s")
    assert reach_events() == []
    assert queue().batches[-1].why == batching.MOVED_WHY


def test_a_rewritten_target_records_the_batch_reach_and_does_not_run_mains(
        repo, ready, fake, configure, lander_pass, tmp_path):
    log, answers = install_reach(tmp_path, configure)
    ready()
    lander_pass()
    built = queue().running()
    base, candidate = built.main, str(built.candidate)
    set_answers(answers, {f"{candidate} {base}": ["batch-pkg"]})
    repo.git("checkout", "--quiet", "main")
    repo.git("commit", "--amend", "--allow-empty", "--quiet", "-m", "rewritten")
    lander_pass()

    (carried,) = carry_events()
    assert carried["carried"] is False
    assert carried["why"] == f"the target was rewritten under {base[:12]}"
    assert carried["reach"] == {"batch": ["batch-pkg"]}
    assert "paths" not in carried
    (reached,) = reach_events()
    assert reached["commit"] == candidate and reached["reach"] == ["batch-pkg"]
    assert reached["at"] != candidate
    assert log.read_text(encoding="utf-8").splitlines() == [f"{candidate} {base}"]
    assert queue().batches[-1].why == batching.MOVED_WHY


def _block(repo, ready, fake, configure, lander_pass, tmp_path, *, extra: str,
           name: str) -> dict:
    """Build a green batch, move main by committing `name`, and carry. The carry event."""
    _log, answers = install_reach(tmp_path, configure, extra=extra)
    ready()
    lander_pass()
    built = queue().running()
    base, candidate = built.main, str(built.candidate)
    repo.commit(name, f"main changes {name}")
    head = repo.rev("main")
    set_answers(answers, {f"{candidate} {base}": ["batch-pkg"],
                          f"{head} {base}": ["main-pkg"]})
    lander_pass()
    return carry_events()[-1]


def test_a_lockfile_blocks_the_carry_even_when_drift_ignores_it(
        repo, ready, fake, configure, lander_pass, tmp_path):
    carried = _block(repo, ready, fake, configure, lander_pass, tmp_path,
                     extra='drift_ignore = ["uv.lock"]\n', name="uv.lock")
    assert carried["carried"] is False
    assert carried["why"] == "main's change holds a shared path: uv.lock"
    assert carried["shared"] == ["uv.lock"] and carried["meeting"] == []
    assert carried["reach"] == {"batch": ["batch-pkg"], "main": ["main-pkg"]}
    assert queue().batches[-1].why == batching.MOVED_WHY


def test_a_path_the_project_names_shared_blocks_the_carry(
        repo, ready, fake, configure, lander_pass, tmp_path):
    carried = _block(repo, ready, fake, configure, lander_pass, tmp_path,
                     extra='shared_paths = ["notes.md"]\n', name="notes.md")
    assert carried["why"] == "main's change holds a shared path: notes.md"
    assert carried["shared"] == ["notes.md"]


def test_a_workflow_the_ci_setting_names_blocks_the_carry(
        repo, ready, fake, configure, lander_pass, tmp_path):
    carried = _block(repo, ready, fake, configure, lander_pass, tmp_path, extra="",
                     name="ci.yml")
    assert carried["why"] == "main's change holds a shared path: ci.yml"
    assert carried["shared"] == ["ci.yml"]


def test_paths_both_changes_hold_end_the_carry_before_a_merge_and_the_rebuild_ejects(
        repo, ready, fake, configure, lander_pass, tmp_path):
    _log, answers = install_reach(tmp_path, configure)
    ready()
    lander_pass()
    built = queue().running()
    base, candidate, branch = built.main, str(built.candidate), built.branch
    repo.commit("work.txt", "a different line")
    head = repo.rev("main")
    set_answers(answers, {f"{candidate} {base}": ["batch-pkg"],
                          f"{head} {base}": ["main-pkg"]})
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


def test_a_generated_only_carry_conflict_is_rebuilt_for_a_new_run(
        repo, ready, fake, configure, lander_pass, tmp_path):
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
    command = shlex.join([sys.executable, "build.py"])
    extra = (f"generated_files = {{ paths = [\"out/*\"], "
             f"commands = [{json.dumps(command)}] }}\n")
    _log, answers = install_reach(tmp_path, configure, extra=extra)
    ready(base=side, file=None)
    lander_pass()
    built = queue().running()
    candidate = str(built.candidate)
    (repo.root / "src" / "b.txt").write_text("main b\n", encoding="utf-8")
    subprocess.run([sys.executable, "build.py"], cwd=repo.root, check=True)
    repo.git("add", "--all")
    repo.git("commit", "-q", "-m", "main changes b")
    head = repo.rev("main")
    set_answers(answers, {f"{candidate} {base}": ["batch-pkg"],
                          f"{head} {base}": ["main-pkg"]})
    pushed = len(fake.pushes)

    lander_pass()

    (carried,) = carry_events()
    assert carried["carried"] is False
    assert carried["meeting"] == [] and carried["shared"] == []
    assert carried["why"].startswith(f"merging {ROUND} B1 conflicted on out/artifact")
    assert queue().batches[-1].why == batching.MOVED_WHY

    lander_pass()
    rebuilt = queue().running()
    assert rebuilt is not None and rebuilt.main == head
    assert str(rebuilt.candidate) != candidate and len(fake.pushes) > pushed
    rebuilt_paths = events(tmp_path, ROUND, "queue.batch")[-1]["rebuilt"]
    assert "out/artifact/b.gen" in rebuilt_paths
    assert all(path.startswith("out/artifact") for path in rebuilt_paths)
    assert repo.git("show", f"{rebuilt.candidate}:out/artifact/a.gen") == "ROUND A"
    assert repo.git("show", f"{rebuilt.candidate}:out/artifact/b.gen") == "MAIN B"

    lander_pass()
    assert queue().member(ROUND, "B1").state == queue_file.LANDED
    assert events(tmp_path, ROUND, "ci.read")[-1]["candidate"] == rebuilt.candidate


def test_reaches_that_name_one_package_end_the_carry(
        repo, ready, fake, configure, lander_pass, tmp_path):
    _log, answers = install_reach(tmp_path, configure)
    ready()
    lander_pass()
    built = queue().running()
    base, candidate, branch = built.main, str(built.candidate), built.branch
    repo.commit("hand.txt", "a hand commit on main")
    head = repo.rev("main")
    set_answers(answers, {f"{candidate} {base}": ["batch-pkg", "common"],
                          f"{head} {base}": ["main-pkg", "common"]})
    lander_pass()

    (carried,) = carry_events()
    assert carried["carried"] is False
    assert carried["why"] == "the batch's reach and main's reach both name common"
    assert carried["reach"] == {"batch": ["batch-pkg", "common"],
                                "main": ["main-pkg", "common"]}
    assert carried["shared"] == [] and carried["meeting"] == []
    assert repo.git("branch", "--list", f"{branch}-carry") == ""
    assert queue().batches[-1].why == batching.MOVED_WHY


def test_a_main_reach_that_fails_is_why_and_its_paths_are_still_recorded(
        repo, ready, fake, configure, lander_pass, tmp_path):
    script = tmp_path / "reach.py"
    log = tmp_path / "reach.log"
    fail = tmp_path / "fail.txt"
    fail.write_text("", encoding="utf-8")
    script.write_text(
        "import subprocess, sys\n"
        "base, log, fail = sys.argv[1:]\n"
        "head = subprocess.check_output(['git', 'rev-parse', 'HEAD'], text=True).strip()\n"
        "open(log, 'a', encoding='utf-8').write(f'{head} {base}\\n')\n"
        "failed = open(fail, encoding='utf-8').read().split()\n"
        "sys.exit(1) if head in failed else print('{\"packages\": [\"pkg\"]}')\n",
        encoding="utf-8")
    command = shlex.join([sys.executable, str(script), "{base}", str(log), str(fail)])
    configure(f'ci = {{ workflows = ["ci.yml"], local = "none", '
              f'reach = {{ command = {json.dumps(command)}, timeout_s = 30 }} }}')
    ready()
    lander_pass()
    built = queue().running()
    base, candidate = built.main, str(built.candidate)
    repo.commit("hand.txt", "a hand commit on main")
    head = repo.rev("main")
    fail.write_text(head, encoding="utf-8")
    lander_pass()

    (carried,) = carry_events()
    assert carried["carried"] is False
    assert carried["why"] == f"the reach at {head[:12]} failed: exited 1"
    assert carried["reach"] == {"batch": ["pkg"]}
    assert carried["paths"] == ["hand.txt"]
    assert log.read_text(encoding="utf-8").splitlines() == [
        f"{candidate} {base}", f"{head} {base}"]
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
        repo, ready, fake, configure, lander_pass, tmp_path):
    _carry_hook(repo)
    _log, answers = install_reach(tmp_path, configure)
    ready()
    lander_pass()
    built = queue().running()
    base, candidate, branch = built.main, str(built.candidate), built.branch
    repo.commit("hand.txt", "a hand commit on main")
    head = repo.rev("main")
    set_answers(answers, {f"{candidate} {base}": ["batch-pkg"],
                          f"{head} {base}": ["main-pkg"]})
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
        repo, ready, fake, configure, lander_pass, tmp_path):
    _log, answers = install_reach(tmp_path, configure)
    ready(file="dir/note.txt", text="a note")
    lander_pass()
    built = queue().running()
    base, candidate, branch = built.main, str(built.candidate), built.branch
    repo.commit("dir", "now a file")
    head = repo.rev("main")
    set_answers(answers, {f"{candidate} {base}": ["batch-pkg"],
                          f"{head} {base}": ["main-pkg"]})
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


def test_a_local_run_that_fails_at_the_merge_keeps_the_commit_and_ends_the_carry(
        repo, ready, fake, configure, lander_pass, tmp_path):
    _log, answers = install_reach(
        tmp_path, configure, local='{ command = "echo {base}", timeout_s = 30 }')
    ready()
    lander_pass()
    built = queue().running()
    base, candidate = built.main, str(built.candidate)
    repo.commit("hand.txt", "a hand commit on main")
    head = repo.rev("main")
    set_answers(answers, {f"{candidate} {base}": ["batch-pkg"],
                          f"{head} {base}": ["main-pkg"]})
    fake.local_code = 1
    lander_pass()

    (carried,) = carry_events()
    commit = carried["commit"]
    assert carried["carried"] is False
    assert carried["why"] == f"ci.local at {commit[:12]} exited 1"
    assert carried["exit_code"] == 1
    assert [one.get("kind") for one in queue().batches[0].runs].count("local") == 1
    assert queue().batches[-1].why == batching.MOVED_WHY


def test_a_local_run_past_its_limit_at_the_merge_says_so(
        repo, ready, fake, configure, lander_pass, tmp_path):
    _log, answers = install_reach(
        tmp_path, configure, local='{ command = "echo {base}", timeout_s = 30 }')
    ready()
    lander_pass()
    built = queue().running()
    base, candidate = built.main, str(built.candidate)
    repo.commit("hand.txt", "a hand commit on main")
    head = repo.rev("main")
    set_answers(answers, {f"{candidate} {base}": ["batch-pkg"],
                          f"{head} {base}": ["main-pkg"]})
    fake.local_code = None
    lander_pass()

    (carried,) = carry_events()
    assert carried["carried"] is False
    assert carried["why"] == f"ci.local at {carried['commit'][:12]} ran past its limit"
    assert carried["exit_code"] is None
    assert "commit" in carried


def test_a_local_run_at_the_merge_is_recorded_on_the_carry_and_the_check_names_the_candidate(
        repo, ready, fake, configure, lander_pass, tmp_path):
    _log, answers = install_reach(
        tmp_path, configure, local='{ command = "echo {base}", timeout_s = 30 }')
    ready()
    lander_pass()
    built = queue().running()
    base, candidate, branch = built.main, str(built.candidate), built.branch
    tip = queue().member(ROUND, "B1").tip
    repo.commit("hand.txt", "a hand commit on main")
    head = repo.rev("main")
    set_answers(answers, {f"{candidate} {base}": ["batch-pkg"],
                          f"{head} {base}": ["main-pkg"]})
    lander_pass()

    landed_at = repo.rev("main")
    assert [one["base"] for one in fake.local_values] == [base, head]
    assert [one["tip"] for one in fake.local_values] == [candidate, landed_at]
    assert fake.local_values[1]["branch"] == branch
    (carried,) = carry_events()
    assert carried["carried"] is True and carried["commit"] == landed_at
    assert carried["exit_code"] == 0 and carried["check_lock"] == 1
    assert [one.get("kind") for one in queue().batches[0].runs].count("local") == 1
    read = events(tmp_path, ROUND, ci.READ)[-1]
    assert read["candidate"] == candidate and read["commit"] == tip
    assert read["carried"] == {"onto": head, "commit": landed_at, "local": 0}
    ran = events(tmp_path, ROUND, checking.RAN)[-1]
    assert ran["candidate"] == candidate and ran["commit"] == tip
    state = states.fold(log.read_round(round_log_of(tmp_path, ROUND)))
    assert ci.candidate_why_not(state, "B1", tip=tip, has_local=True) is None


def test_reaches_that_name_nothing_still_carry(repo, ready, fake, configure, tmp_path):
    log, answers = install_reach(tmp_path, configure)
    comms = FakeComms()

    def once(now: float = 0.0) -> None:
        batching.step("proj-a", candidate_ci=fake, comms=comms, say=lambda _line: None,
                      clock=lambda: now)

    ready()
    leads.mark(ROUND, "lead-a", by="planner")
    once()
    built = queue().running()
    base, candidate = built.main, str(built.candidate)
    repo.commit("hand.txt", "a hand commit on main")
    head = repo.rev("main")
    set_answers(answers, {f"{candidate} {base}": [], f"{head} {base}": []})
    once()

    assert queue().member(ROUND, "B1").state == queue_file.LANDED
    (carried,) = carry_events()
    assert carried["carried"] is True
    assert carried["reach"] == {"batch": [], "main": []}
    assert ("The batch's reach names nothing; main's reach names nothing."
            in comms.to("lead-a")[-1])
    assert log.read_text(encoding="utf-8").splitlines() == [
        f"{candidate} {base}", f"{head} {base}"]


def test_a_target_that_moves_again_is_carried_onto_the_newer_head(
        repo, ready, fake, configure, lander_pass, tmp_path, monkeypatch):
    log, answers = install_reach(tmp_path, configure)
    moved = {"done": False}
    real = batching._Pass.reread

    def reread(self, batch, target, *, onto=None):
        if onto is not None and not moved["done"]:
            moved["done"] = True
            repo.commit("again.txt", "main moved again")
        return real(self, batch, target, onto=onto)

    monkeypatch.setattr(batching._Pass, "reread", reread)
    ready()
    lander_pass()
    built = queue().running()
    base, candidate = built.main, str(built.candidate)
    repo.commit("hand.txt", "a hand commit on main")
    head = repo.rev("main")
    set_answers(answers, {f"{candidate} {base}": ["batch-pkg"],
                          f"{head} {base}": ["main-pkg"]})
    lander_pass()

    assert queue().running() is not None
    assert queue().member(ROUND, "B1").state == queue_file.IN_BATCH
    assert len(carry_events()) == 1 and carry_events()[0]["carried"] is True
    assert carry_events()[0]["onto"] == head
    later = repo.rev("main")
    set_answers(answers, {f"{candidate} {base}": ["batch-pkg"],
                          f"{head} {base}": ["main-pkg"],
                          f"{later} {base}": ["later-pkg"]})
    lander_pass()

    assert queue().member(ROUND, "B1").state == queue_file.LANDED
    assert repo.git("rev-list", "--parents", "-n", "1", "main").split()[1:][0] == later
    assert len(reach_events()) == 1
    assert [one["onto"] for one in carry_events()] == [head, later]
    assert carry_events()[-1]["carried"] is True
    assert carry_events()[-1]["reach"]["main"] == ["later-pkg"]
    assert log.read_text(encoding="utf-8").splitlines() == [
        f"{candidate} {base}", f"{head} {base}", f"{later} {base}"]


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


def test_a_carry_recorded_and_not_landed_lands_later_with_no_new_reach(
        repo, ready, fake, configure, lander_pass, tmp_path, monkeypatch):
    log, answers = install_reach(tmp_path, configure)
    flag = _stop_landing(monkeypatch)
    ready()
    lander_pass()
    built = queue().running()
    base, candidate, branch = built.main, str(built.candidate), built.branch
    repo.commit("hand.txt", "a hand commit on main")
    head = repo.rev("main")
    set_answers(answers, {f"{candidate} {base}": ["batch-pkg"],
                          f"{head} {base}": ["main-pkg"]})
    lander_pass()

    assert queue().member(ROUND, "B1").state == queue_file.IN_BATCH
    assert f"carrying onto {head[:12]}" in "\n".join(
        queue_view.lines(queue(), lander_runs=False))
    assert repo.git("branch", "--list", f"{branch}-carry").strip()
    recorded = log.read_text(encoding="utf-8")
    flag["stop"] = False
    lander_pass()
    assert queue().member(ROUND, "B1").state == queue_file.LANDED
    assert log.read_text(encoding="utf-8") == recorded
    assert len(carry_events()) == 1
    assert repo.git("branch", "--list", f"{branch}-carry") == ""


def test_a_carry_fast_forwarded_and_not_finished_is_resumed(
        repo, ready, fake, configure, lander_pass, tmp_path, monkeypatch):
    log, answers = install_reach(tmp_path, configure)
    flag = _stop_landing(monkeypatch)
    ready()
    lander_pass()
    built = queue().running()
    base, candidate, branch = built.main, str(built.candidate), built.branch
    tip = queue().member(ROUND, "B1").tip
    repo.commit("hand.txt", "a hand commit on main")
    head = repo.rev("main")
    set_answers(answers, {f"{candidate} {base}": ["batch-pkg"],
                          f"{head} {base}": ["main-pkg"]})
    lander_pass()
    commit = carry_events()[-1]["commit"]
    repo.git("merge", "--ff-only", commit)
    recorded = log.read_text(encoding="utf-8")
    flag["stop"] = False
    lander_pass()

    assert queue().member(ROUND, "B1").state == queue_file.LANDED
    assert repo.rev("main") == commit
    assert batching.QueueGit(repo.root).bringing_merge(tip, commit) == commit
    assert log.read_text(encoding="utf-8") == recorded
    assert len(carry_events()) == 1
    assert repo.git("branch", "--list", branch) == ""
    assert repo.git("branch", "--list", f"{branch}-carry") == ""


def test_main_change_joins_a_carried_batch_below(
        repo, ready, fake, configure, lander_pass, tmp_path):
    log, answers = install_reach(tmp_path, configure)
    ready()
    lander_pass()
    built = queue().running()
    base, candidate = built.main, str(built.candidate)
    repo.commit("hand.txt", "a hand commit on main")
    head = repo.rev("main")
    set_answers(answers, {f"{candidate} {base}": ["batch-pkg"],
                          f"{head} {base}": ["main-pkg"]})
    lander_pass()
    assert queue().member(ROUND, "B1").state == queue_file.LANDED
    landed_at = repo.rev("main")
    repo.commit("later.txt", "a commit after the carry")
    later = repo.rev("main")
    set_answers(answers, {f"{candidate} {base}": ["batch-pkg"],
                          f"{head} {base}": ["main-pkg"],
                          f"{later} {landed_at}": ["later-pkg"]})
    git = batching.QueueGit(repo.root)
    assert not git.is_ancestor(candidate, later)
    assert git.is_ancestor(landed_at, later)

    from moxi_rounds import settings as own
    passed = batching._Pass("proj-a", settings=own.load(), candidate_ci=fake, env=None,
                            comms=None, say=lambda _line: None, clock=lambda: 0.0)
    synthetic = dataclasses.replace(queue().batches[0], main=candidate)
    change, why = passed.main_change(synthetic, later)
    assert why is None and change is not None
    assert change["reach_base"] == landed_at
    assert change["paths"] == ["hand.txt", "later.txt"]
    assert change["recorded_reach"] == ["main-pkg"]
    packages, detail = passed.run_main_reach(
        later, change["reach_base"], change["recorded_reach"])
    assert detail is None and packages == ["main-pkg", "later-pkg"]
    assert log.read_text(encoding="utf-8").splitlines()[-1] == f"{later} {landed_at}"


def test_a_red_batch_whose_target_moved_is_not_carried(
        repo, ready, fake, configure, lander_pass, tmp_path):
    install_reach(tmp_path, configure)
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
    assert reach_events() == [] and carry_events() == []


def test_a_red_spell_names_a_carried_landing_before_the_others(
        repo, ready, fake, configure, tmp_path):
    log, answers = install_reach(tmp_path, configure)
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
    built = queue().running()
    base, candidate = built.main, str(built.candidate)
    repo.commit("hand.txt", "a hand commit on main")
    head = repo.rev("main")
    set_answers(answers, {f"{candidate} {base}": ["batch-pkg"],
                          f"{head} {base}": ["main-pkg"]})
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
        f"batch reach batch-pkg, main reach main-pkg, lead lead-b); "
        f"{ROUND} B1 at {normal[:12]} (lead lead-a).")
    assert sentence in comms.to("lead-a")[-1]
    assert sentence in comms.to("lead-b")[-1]
    assert log.read_text(encoding="utf-8").splitlines() == [
        f"{candidate} {base}", f"{head} {base}"]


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
