"""A green batch carried onto a target that moved: the tests that leave bookkeeping
out, the merge with generated files rebuilt, the check of the merge and how it ends, the
landing at the merge, the records, and each way a carry is refused. The reach command
the red path ranks by is read here too."""

from __future__ import annotations

import dataclasses
import json
import os
import shlex
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest
from moxi import proc
from moxi_dev.testing import PROC_WAIT_S, wait_for
from test_queue_batch import (  # noqa: F401 -- fixtures
    OTHER, ROUND, busy_round, configure, events, fake, lander_pass, queue, ready,
    release_busy, repo, through)
from test_queue_local import VALUES, local_ci, recorded
from test_queue_stack import configure_cap, make_stack, pass_obj
from test_queue_telling import FakeComms

from moxi_rounds import (batching, check_line, checking, ci, joining, lander, leads,
                         queue_ci, queue_file, queue_view, quiet, rebuilding, settings,
                         telling)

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

    assert queue().member(ROUND, "B1").state == queue_file.IN_BATCH
    assert repo.rev("main") == head and carry_events() == []
    (started,) = [one for one in queue().batches[0].runs
                  if one.get("kind") == batching.CARRY_CHECK]
    assert started["onto"] == head and started["base"] == base
    assert started["check_kind"] == "scoped"
    assert started["place"] == str(batching.carry_place_of(settings.load(), "proj-a"))
    assert started["tag"] == fake.started[0].tag

    lander_pass()

    assert queue().member(ROUND, "B1").state == queue_file.LANDED
    landed_at = repo.rev("main")
    assert started["commit"] == landed_at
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
    through(fake, lander_pass)
    batch = queue().running()
    repo.commit("hand.txt", "a hand commit on main")
    left = [4321]
    monkeypatch.setattr(rebuilding, "end_leftovers", lambda _place: left)

    said = through(fake, lander_pass)

    assert any("a process of an earlier rebuild of the generated files still runs "
               "there and could not be ended (pid 4321); the batch is carried at the "
               "next pass" in line for line in said)
    assert queue().running().id == batch.id
    assert carry_events() == [] and fake.checks == []

    left.clear()
    through(fake, lander_pass)
    assert queue().member(ROUND, "B1").state == queue_file.LANDED


def test_a_leftover_found_while_readying_the_carry_waits_without_an_event(
        repo, ready, fake, lander_pass, monkeypatch):
    ready()
    through(fake, lander_pass)
    batch = queue().running()
    repo.commit("hand.txt", "a hand commit on main")
    left = iter(([], [4321]))
    monkeypatch.setattr(rebuilding, "end_leftovers", lambda _place: next(left, []))

    said = through(fake, lander_pass)

    assert any("the batch is carried at the next pass" in line for line in said)
    assert queue().running().id == batch.id
    assert carry_events() == [] and fake.checks == []

    through(fake, lander_pass)
    assert queue().member(ROUND, "B1").state == queue_file.LANDED


def _installs(configure, tmp_path, *, code: str) -> Path:
    """Configure `generated_files` whose first command runs `code` with a log outside
    the repo as its argument, and whose second would fail if it ran; the log."""
    log = tmp_path / "install.log"
    first = shlex.join([sys.executable, "-c", code, str(log)])
    second = shlex.join([sys.executable, "-c", "import sys; sys.exit(9)"])
    configure_with(configure, extra=(f"generated_files = {{ paths = [\"out/*\"], "
                                     f"commands = [{json.dumps(first)}, "
                                     f"{json.dumps(second)}] }}"))
    return log


LOG_CWD = ("import pathlib, sys; "
           "open(sys.argv[1], 'a', encoding='utf-8').write(str(pathlib.Path.cwd()) + '\\n')")


def test_the_carry_installs_by_the_first_generated_command_before_its_check(
        repo, ready, fake, configure, lander_pass, tmp_path):
    log = _installs(configure, tmp_path, code=LOG_CWD)
    ready()
    through(fake, lander_pass)
    repo.commit("hand.txt", "a hand commit on main")

    through(fake, lander_pass)

    place = batching.carry_place_of(settings.load(), "proj-a")
    assert queue().member(ROUND, "B1").state == queue_file.LANDED
    assert [Path(one) for one in log.read_text(encoding="utf-8").splitlines()] == [place]
    assert (rebuilding.git_dir(place) / rebuilding.INSTALLED_FILE).exists()
    assert len(fake.checks) == 1


def test_a_failed_install_holds_the_carry_and_keeps_the_batch_and_its_run(
        repo, ready, fake, configure, lander_pass, tmp_path):
    gate = tmp_path / "install-works"
    code = (LOG_CWD + "; sys.exit(0 if pathlib.Path(" + repr(str(gate)) + ").exists() "
            "else 6)")
    log = _installs(configure, tmp_path, code=code)
    ready()
    through(fake, lander_pass)
    batch = queue().running()
    repo.commit("hand.txt", "a hand commit on main")

    said = through(fake, lander_pass)

    assert any("the first command of generated_files could not install in" in line
               and "exited 6" in line and "the check starts at a later pass" in line
               for line in said)
    assert queue().running().id == batch.id and queue().running().candidate == batch.candidate
    assert carry_events() == [] and fake.checks == []

    gate.write_text("", encoding="utf-8")
    through(fake, lander_pass)
    assert queue().member(ROUND, "B1").state == queue_file.LANDED
    assert len(log.read_text(encoding="utf-8").splitlines()) >= 2


def test_a_rewritten_target_ends_the_batch_with_no_check(repo, ready, fake, lander_pass):
    ready()
    through(fake, lander_pass)
    base = queue().running().main
    repo.git("checkout", "--quiet", "main")
    repo.git("commit", "--amend", "--allow-empty", "--quiet", "-m", "rewritten")
    through(fake, lander_pass)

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
    through(fake, lander_pass)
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
    through(fake, lander_pass)
    (repo.root / "uv.lock").write_text(LOCK + "# a line main adds at the end\n",
                                       encoding="utf-8")
    repo.git("add", "uv.lock")
    repo.git("commit", "-q", "-m", "main changes uv.lock")
    through(fake, lander_pass)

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
    through(fake, lander_pass)

    (carried,) = carry_events()
    assert carried["carried"] is False
    assert carried["why"] == "the batch and main both change work.txt"
    assert carried["meeting"] == ["work.txt"] and carried["shared"] == []
    assert "commit" not in carried
    assert repo.git("branch", "--list", f"{branch}-carry") == ""
    assert queue().batches[-1].why == batching.MOVED_WHY
    through(fake, lander_pass)
    assert len(fake.pushes) == pushed
    assert queue().member(ROUND, "B1").state == queue_file.EJECTED
    assert events(tmp_path, ROUND, "queue.ejected")[-1]["reason"].startswith("conflict")


def test_a_running_batch_main_s_move_meets_ends_at_once_and_is_built_again(
        repo, ready, fake, lander_pass):
    fake.word = ci.PENDING
    base, _candidate, _branch, head = moved(repo, ready, lander_pass, name="work.txt",
                                            text="a different line")
    pushed = len(fake.pushes)

    said = lander_pass()

    (carried,) = carry_events()
    assert carried["carried"] is False and carried["reading"] == ci.PENDING
    assert carried["why"] == "the batch and main both change work.txt"
    assert carried["onto"] == head and carried["base"] == base
    assert carried["meeting"] == ["work.txt"] and carried["shared"] == []
    assert queue().batches[0].why == batching.MOVED_WHY
    assert fake.checks == [] and fake.started == []
    assert any("can't be carried past the batch's" in line for line in said)
    lander_pass()
    assert len(fake.pushes) == pushed
    assert queue().member(ROUND, "B1").state == queue_file.EJECTED


def test_a_running_batch_main_s_move_holds_a_shared_path_ends_at_once(
        repo, ready, fake, configure, lander_pass):
    configure_with(configure, extra='bookkeeping = { paths = ["docs/*"] }')
    fake.word = ci.PENDING
    moved(repo, ready, lander_pass, name="uv.lock", text="main changes uv.lock")

    lander_pass()

    (carried,) = carry_events()
    assert carried["why"] == "main's change holds a shared path: uv.lock"
    assert carried["reading"] == ci.PENDING
    assert queue().batches[0].why == batching.MOVED_WHY


def test_a_running_batch_main_s_move_can_be_carried_past_waits_and_is_carried(
        repo, ready, fake, lander_pass):
    fake.word = ci.PENDING
    _base, _candidate, _branch, head = moved(repo, ready, lander_pass)

    lander_pass()
    lander_pass()

    assert carry_events() == []
    assert queue().batches[0].ended is False
    fake.word = ci.GREEN
    through(fake, lander_pass)
    (carried,) = carry_events()
    assert carried["carried"] is True and "reading" not in carried
    assert carried["onto"] == head
    assert queue().member(ROUND, "B1").state == queue_file.LANDED


def test_a_running_batch_on_a_rewritten_target_waits_for_its_run(
        repo, ready, fake, lander_pass):
    fake.word = ci.PENDING
    ready()
    lander_pass()
    repo.git("checkout", "--quiet", "main")
    repo.git("commit", "--amend", "--allow-empty", "--quiet", "-m", "rewritten")

    lander_pass()

    assert carry_events() == [] and queue().batches[0].ended is False
    fake.word = ci.GREEN
    through(fake, lander_pass)
    assert carry_events()[-1]["why"].startswith("the target was rewritten under ")


def test_a_running_batch_the_rule_cannot_read_goes_on(
        repo, ready, fake, lander_pass, monkeypatch):
    fake.word = ci.PENDING
    moved(repo, ready, lander_pass, name="work.txt", text="a different line")

    def unreadable(*_args, **_kwargs):
        raise batching.GitError(["git", "diff"], "exited 128")

    monkeypatch.setattr(batching._Pass, "carry_rule", unreadable)
    lander_pass()

    assert carry_events() == [] and queue().batches[0].ended is False


def test_a_bookkeeping_path_both_sides_change_meets_on_nothing_and_merges_by_union(
        repo, ready, fake, configure, lander_pass):
    (repo.root / ".gitattributes").write_text("CHANGELOG.md merge=union\n",
                                              encoding="utf-8")
    repo.commit("CHANGELOG.md", "# changes")
    repo.git("add", ".gitattributes")
    repo.git("commit", "-q", "-m", "union changelog")
    configure_with(configure, extra='bookkeeping = { paths = ["CHANGELOG.md"] }')
    ready(file="CHANGELOG.md", text="# changes\n- the batch's line")
    through(fake, lander_pass)
    repo.commit("CHANGELOG.md", "# changes\n- main's line")
    through(fake, lander_pass)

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
    through(fake, lander_pass)
    (repo.root / "uv.lock").write_text(LOCK + "# main's line\n", encoding="utf-8")
    repo.git("add", "uv.lock")
    repo.git("commit", "-q", "-m", "main changes uv.lock")
    through(fake, lander_pass)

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
    through(fake, lander_pass)
    head = _main_changes_b(repo)
    pushed = len(fake.pushes)

    through(fake, lander_pass)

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
    through(fake, lander_pass)
    _main_changes_b(repo)
    through(fake, lander_pass)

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
    said = through(fake, lander_pass)
    # Alone, no merge went through at the head: the batch stays and nobody is blamed.
    assert carry_events() == []
    assert queue().running().candidate == candidate
    assert any("no build's merge went through" in line for line in said)
    ready(OTHER, branch="other", file="other.txt")
    said = through(fake, lander_pass)
    assert any(f"a trial merge of {OTHER} B1 went through" in line for line in said)

    (carried,) = carry_events()
    assert carried["carried"] is False
    assert carried["why"].startswith(f"a commit hook refused the merge of {ROUND} B1:")
    assert "commit" not in carried
    assert repo.git("branch", "--list", f"{branch}-carry") == ""
    assert queue().batches[-1].why == batching.MOVED_WHY
    through(fake, lander_pass)
    running = queue().running()
    assert running is not None and running.main == head
    assert str(running.candidate) != candidate
    assert len(fake.pushes) > pushed
    assert fake.pushes[-1][0] == str(running.candidate)


def test_a_batch_file_under_a_path_main_replaced_with_a_file_ends_the_carry(
        repo, ready, fake, lander_pass):
    ready(file="dir/note.txt", text="a note")
    through(fake, lander_pass)
    branch = queue().running().branch
    repo.commit("dir", "now a file")
    pushed = len(fake.pushes)
    through(fake, lander_pass)

    (carried,) = carry_events()
    assert carried["carried"] is False
    assert carried["why"].startswith(f"merging {ROUND} B1 conflicted on ")
    assert "dir" in carried["why"]
    assert carried["meeting"] == [] and carried["shared"] == []
    assert repo.git("branch", "--list", f"{branch}-carry") == ""
    through(fake, lander_pass)
    assert len(fake.pushes) == pushed
    assert queue().member(ROUND, "B1").state == queue_file.EJECTED


def test_a_check_that_fails_at_the_merge_ends_the_carry_and_the_batch_is_rebuilt(
        repo, ready, fake, lander_pass):
    _base, candidate, _branch, head = moved(repo, ready, lander_pass)
    fake.check_code = 1
    pushed = len(fake.pushes)
    through(fake, lander_pass)

    (carried,) = carry_events()
    commit = carried["commit"]
    assert carried["carried"] is False
    assert carried["why"] == f"the check at {commit[:12]} exited 1"
    assert carried["check"]["exit_code"] == 1 and carried["check"]["ended"] == "exit"
    assert wait_events() == []
    assert queue().batches[0].why == batching.MOVED_WHY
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

    through(fake, lander_pass)

    assert carry_events() == []
    (waited,) = wait_events()
    commit = waited["commit"]
    assert waited["onto"] == head
    assert waited["reason"] == f"the check at {commit[:12]} {reason}"
    assert waited["check"]["kind"] == "scoped"
    assert queue().running().id == batch.id
    assert queue().member(ROUND, "B1").state == queue_file.IN_BATCH

    through(fake, lander_pass)
    assert len(wait_events()) == 2 and carry_events() == []
    assert len(fake.checks) == 2
    through(fake, lander_pass)

    (carried,) = carry_events()
    assert carried["carried"] is False
    # The merge is made once and kept: each pass checks that same commit again.
    assert carried["commit"] == commit
    assert {one["values"]["tip"] for one in fake.checks} == {commit}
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

    through(fake, lander_pass)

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
    through(fake, lander_pass)
    candidate = str(queue().running().candidate)
    repo.git("commit", "--allow-empty", "-q", "-m", "main moves with no change")
    through(fake, lander_pass)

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

    through(fake, lander_pass)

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
    through(fake, lander_pass)

    assert queue().member(ROUND, "B1").state == queue_file.IN_BATCH
    assert f"carrying onto {head[:12]}" in "\n".join(
        queue_view.lines(queue(), lander_runs=False))
    assert repo.git("branch", "--list", f"{branch}-carry").strip()
    flag["stop"] = False
    through(fake, lander_pass)
    assert queue().member(ROUND, "B1").state == queue_file.LANDED
    assert len(fake.checks) == 1
    assert len(carry_events()) == 1
    assert repo.git("branch", "--list", f"{branch}-carry") == ""


def test_a_busy_lock_holds_a_running_carry_until_a_free_pass_lands_it_with_no_new_check(
        repo, ready, fake, lander_pass, holder):
    _base, _candidate, branch, head = moved(repo, ready, lander_pass)
    gate = gated(fake)
    pushes = list(fake.pushes)
    lander_pass()
    (started,) = carry_checks()
    busy = busy_round(holder)
    try:
        lander_pass()
    finally:
        release_busy(busy)

    assert queue().member(ROUND, "B1").state == queue_file.IN_BATCH
    assert carry_checks() == [started] and ended_checks() == []
    assert carry_events() == [] and repo.rev("main") == head
    assert not fake.started[0].ended()

    gate.set()
    wait_for(fake.started[0].ended, PROC_WAIT_S)
    lander_pass()
    assert queue().member(ROUND, "B1").state == queue_file.LANDED
    assert len(fake.checks) == 1 and len(carry_events()) == 1
    assert repo.rev("main") == started["commit"] and fake.pushes == pushes
    assert repo.git("branch", "--list", f"{branch}-carry") == ""


def test_a_carry_fast_forwarded_and_not_finished_is_resumed(
        repo, ready, fake, lander_pass, monkeypatch):
    flag = _stop_landing(monkeypatch)
    _base, _candidate, branch, _head = moved(repo, ready, lander_pass)
    tip = queue().member(ROUND, "B1").tip
    through(fake, lander_pass)
    commit = carry_events()[-1]["commit"]
    repo.git("merge", "--ff-only", commit)
    flag["stop"] = False
    through(fake, lander_pass)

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
    through(fake, lander_pass)

    assert queue().member(ROUND, "B1").state == queue_file.IN_BATCH
    assert len(carry_events()) == 1 and carry_events()[0]["onto"] == head
    later = repo.rev("main")
    through(fake, lander_pass)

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
    through(fake, lander_pass)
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
    through(fake, once, 0.0)
    through(fake, once, 0.0)
    assert queue().member(ROUND, "B1").state == queue_file.LANDED
    normal = repo.rev("main")
    ready(OTHER, branch="other", file="other.txt")
    leads.mark(OTHER, "lead-b", by="planner")
    through(fake, once, 0.0)
    repo.commit("hand.txt", "a hand commit on main")
    head = repo.rev("main")
    through(fake, once, 0.0)
    assert queue().member(OTHER, "B1").state == queue_file.LANDED
    carried_at = repo.rev("main")
    fake.full_word = ci.RED
    fake.failed = [{"job": "linux", "test": "tests/test_a.py::test_one"}]
    through(fake, once, 0.0)
    through(fake, once, batching.ABSENT_S)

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

    through(fake, lander_pass)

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


# -- the carry's check in the background --------------------------------------------------

def gated(fake) -> threading.Event:
    """Hold every check `fake` starts until the returned event is set."""
    fake.check_gate = threading.Event()
    return fake.check_gate


def carry_checks(batch_id: str | None = None) -> list[dict]:
    batch = queue().batches[0] if batch_id is None else queue().batch(batch_id)
    return [one for one in batch.runs if one.get("kind") == batching.CARRY_CHECK]


def recording(monkeypatch, order: list[str], owner, name: str, said: str) -> None:
    """Note `said` in `order` each time `owner.name` is called, then call it."""
    real = getattr(owner, name)

    def call(*args, **kwargs):
        order.append(said)
        return real(*args, **kwargs)

    monkeypatch.setattr(owner, name, call)


def no_check_lock(monkeypatch) -> None:
    """Fail any step that asks for a place of the machine's check lock."""
    def refused(*_args, **_kwargs):
        raise AssertionError("a short pass asked for a place of the check lock")

    monkeypatch.setattr(check_line, "slot", refused)


def ended_checks(batch_id: str | None = None) -> list[dict]:
    batch = queue().batches[0] if batch_id is None else queue().batch(batch_id)
    return [one for one in batch.runs if one.get("kind") == batching.CARRY_CHECK_ENDED]


def test_a_background_carry_holds_its_own_quiet_ticket_until_a_pass_reads_its_end(
        repo, ready, fake, lander_pass, tmp_path):
    gate = gated(fake)
    moved(repo, ready, lander_pass)

    lander_pass()

    (handle,) = fake.started
    (ticket,) = quiet.live_tickets()
    assert ticket.verb == "carry check" and ticket.repo == "proj-a"
    assert fake.checks[-1]["command_env"] == {quiet.TICKET_ENV: str(ticket.path)}
    ran = tmp_path / "update-ran"
    with pytest.raises(quiet.QuietTimeout):
        quiet.run([sys.executable, "-c",
                   f"from pathlib import Path; Path({str(ran)!r}).touch()"],
                  patience_minutes=0, give_up_minutes=0, poll_s=0.01)
    assert not ran.exists()

    gate.set()
    assert handle.wait(fake.GATE_S)
    assert quiet.live_tickets() == [ticket]
    lander_pass()
    assert queue().member(ROUND, "B1").state == queue_file.LANDED
    assert quiet.live_tickets() == []


class Updating:
    """A lander of `proj-a` run until an install update stops it. Its first pass starts a
    carry's check; `quiet.run` then holds the lander back, in a thread, and `between` is
    called before the lander's next pass. `ran` holds what the queue said of the carry
    when the update's command ran, and `stopped` what the lander's run gave."""

    def __init__(self, fake, monkeypatch, between):
        self.ran: list[tuple[list[dict], list[dict], list[dict]]] = []
        self.said: list[str] = []
        self.ensured: list[bool] = []
        threads: list[threading.Thread] = []
        real_run = quiet._run_command
        monkeypatch.setattr(quiet, "_sleep", lambda _s: time.sleep(0.01))

        def command(words):
            self.ran.append((carry_events(), wait_events(), ended_checks()))
            return real_run(words)

        def ensure(repo, *, env=None, spawn=None):
            assert not lander.held(repo, env)
            self.ensured.append(bool(self.ran))

        monkeypatch.setattr(quiet, "_run_command", command)
        monkeypatch.setattr(lander, "ensure", ensure)

        def step(repo):
            batching.step(repo, candidate_ci=fake, comms=None, say=self.said.append,
                          clock=lambda: 0.0, lock_wait_s=0)

        def sleep(_s):
            assert not threads, "the lander ran a whole pass while the update waited"
            threads.append(threading.Thread(target=quiet.run, args=(
                [sys.executable, "-c", "pass"],), kwargs={
                    "patience_minutes": 0, "give_up_minutes": 1, "poll_s": 0.01}))
            threads[0].start()
            wait_for(lambda: quiet.live_pending() is not None, PROC_WAIT_S,
                     what="the waiting update")
            between()

        self.stopped = lander.run("proj-a", step=step, sleep=sleep, poll_s=0.05,
                                  say=self.said.append)
        for one in threads:
            one.join(PROC_WAIT_S)
            assert not one.is_alive()


def forget_carries() -> None:
    """What a new lander process starts with: no carry's or local check, no run in the
    check line and no tag it knows."""
    batching._CARRYING.clear()
    batching._KNOWN_TAGS.clear()
    batching._LOCAL_CHECKS.clear()
    batching._IN_LINE.clear()


@pytest.mark.parametrize("ends", ["before the next pass", "while the lander waits",
                                  "while the lander reads the target"])
def test_a_check_that_ends_while_an_update_waits_keeps_its_result(
        repo, ready, fake, lander_pass, monkeypatch, ends):
    gate = gated(fake)
    moved(repo, ready, lander_pass)

    def between():
        if ends == "before the next pass":
            gate.set()
            assert fake.started[0].wait(fake.GATE_S)
            return
        if ends == "while the lander reads the target":
            read_target = batching._Pass.batch_target

            def batch_target(*args, **kwargs):
                gate.set()
                assert fake.started[0].wait(fake.GATE_S)
                return read_target(*args, **kwargs)

            monkeypatch.setattr(batching._Pass, "batch_target", batch_target)
            return
        real = batching.read_carry

        def read_carry(*args, **kwargs):
            unread = real(*args, **kwargs)
            gate.set()
            return unread

        monkeypatch.setattr(batching, "read_carry", read_carry)

    update = Updating(fake, monkeypatch, between)

    assert update.stopped == "updated" and update.ensured == [True]
    ((carried, waits, stopped),) = update.ran
    assert [one["carried"] for one in carried] == [True]
    assert waits == [] and stopped == []
    assert quiet.live_tickets() == []
    assert queue().member(ROUND, "B1").state == queue_file.IN_BATCH
    forget_carries()

    lander_pass()

    assert queue().member(ROUND, "B1").state == queue_file.LANDED
    assert repo.rev("main") == carried[0]["commit"]
    assert len(fake.started) == len(fake.checks) == len(carry_checks()) == 1
    assert len(carry_events()) == 1 and ended_checks() == []


@pytest.mark.parametrize("code", [1, batching.MACHINE_EXIT])
def test_a_check_that_fails_while_an_update_waits_keeps_its_result(
        repo, ready, fake, lander_pass, monkeypatch, code):
    fake.check_code = code
    gate = gated(fake)
    moved(repo, ready, lander_pass)

    def between():
        gate.set()
        assert fake.started[0].wait(fake.GATE_S)

    update = Updating(fake, monkeypatch, between)

    assert update.stopped == "updated" and update.ensured == [True]
    ((carried, waits, stopped),) = update.ran
    if code == 1:
        assert [one["check"]["exit_code"] for one in carried] == [1] and waits == []
        assert queue().batches[0].ended
    else:
        assert [one["check"]["exit_code"] for one in waits] == [code] and carried == []
    assert stopped == [] and quiet.live_tickets() == []
    assert len(fake.started) == 1


def tickets_at(monkeypatch, at: dict[str, list[str]], name: str) -> None:
    """Note in `at` which quiet tickets stand when `_Pass.name` has done its writes."""
    real = getattr(batching._Pass, name)

    def call(self, *args, **kwargs):
        done = real(self, *args, **kwargs)
        kind = args[1] if name == "run_event" else name
        at.setdefault(kind, []).extend(one.verb for one in quiet.live_tickets())
        return done

    monkeypatch.setattr(batching._Pass, name, call)


def test_a_member_that_leaves_while_an_update_waits_ends_the_batch_before_the_update(
        repo, ready, fake, lander_pass, monkeypatch):
    gated(fake)
    moved(repo, ready, lander_pass)
    at: dict[str, list[str]] = {}

    def between():
        monkeypatch.setattr(batching._Pass, "read_member", gone)
        tickets_at(monkeypatch, at, "run_event")
        tickets_at(monkeypatch, at, "departed")

    def gone(_self, _member):
        raise batching._MemberGone("its tip moved")

    update = Updating(fake, monkeypatch, between)

    assert update.stopped == "updated" and fake.started[0].ended()
    ((_carried, _waits, stopped),) = update.ran
    assert [one["why"] for one in stopped] == ["a member left"]
    assert queue().batches[0].ended
    assert at[batching.CARRY_CHECK_ENDED] == at["departed"] == ["carry check"]
    assert quiet.live_tickets() == []


def test_a_round_lock_busy_at_the_second_read_never_ends_the_lander(
        repo, ready, fake, lander_pass, monkeypatch):
    gated(fake)
    moved(repo, ready, lander_pass)
    reads: list[str] = []

    def read_member(_self, member):
        reads.append(member.name)
        raise batching._MemberGone("its tip moved") if len(reads) == 1 \
            else batching._MemberWait(member)

    update = Updating(fake, monkeypatch, lambda: monkeypatch.setattr(
        batching._Pass, "read_member", read_member))

    assert update.stopped == "updated" and update.ensured == [True]
    assert any("waits for its round lock; the next lander reads it again" in line
               for line in update.said)
    assert [one["why"] for one in ended_checks()] == ["a member left"]
    assert quiet.live_tickets() == []


def test_a_target_that_moves_while_an_update_waits_ends_the_check_and_frees_the_update(
        repo, ready, fake, lander_pass, monkeypatch):
    gated(fake)
    at: dict[str, list[str]] = {}
    tickets_at(monkeypatch, at, "run_event")
    _base, _candidate, _branch, head = moved(repo, ready, lander_pass)

    update = Updating(fake, monkeypatch,
                      lambda: repo.commit("again.txt", "main moved again"))

    assert update.stopped == "updated" and fake.started[0].ended()
    ((carried, waits, stopped),) = update.ran
    assert carried == [] and waits == []
    assert [one["why"] for one in stopped] == [f"the target moved off {head[:12]}"]
    assert at[batching.CARRY_CHECK_ENDED] == ["carry check"]
    assert quiet.live_tickets() == []


def test_a_changed_install_gives_up_the_check_and_never_holds_the_update(
        repo, ready, fake, lander_pass, monkeypatch):
    gate = gated(fake)
    moved(repo, ready, lander_pass)

    def between():
        gate.set()
        assert fake.started[0].wait(fake.GATE_S)
        monkeypatch.setattr(quiet, "record_stamp", lambda **_more: quiet.RecordStamp(
            "done", "later", ("b" * 40,)))

    update = Updating(fake, monkeypatch, between)

    assert update.stopped == "updated" and update.ensured == [True]
    assert update.ran == [([], [], [])]
    assert not batching.holds_carry("proj-a") and quiet.live_tickets() == []


def test_an_update_ends_a_waiting_local_check_and_lets_its_ticket_go_before_the_lock(
        repo, ready, fake, lander_pass, configure, monkeypatch):
    configure('ci = { workflows = ["ci.yml"], local = { command = "ci-local" } }')
    fake.word = ci.PENDING
    fake.local_gate = threading.Event()
    ready()
    lander_pass()
    batch = queue().running()
    (waiting,) = fake.started
    released: list[tuple[bool, list, list[str]]] = []
    real_release = batching.release_local

    def release_local(repo_name, **more):
        real_release(repo_name, **more)
        try:
            lander.held(repo_name)
            mine = False
        except RuntimeError as exc:  # the lock is not re-entrant: this thread holds it
            mine = "locked by this thread" in str(exc)
        released.append((mine, [
            one.verb for one in quiet.live_tickets()], [
            str(one.get("why")) for one in queue().batch(batch.id).runs
            if one.get("kind") == batching.LOCAL_ENDED]))

    monkeypatch.setattr(batching, "release_local", release_local)

    update = Updating(fake, monkeypatch, lambda: None)

    assert update.stopped == "updated" and update.ensured == [True]
    assert released == [(True, [], [batching.UPDATE_WHY])]
    assert waiting.ended() and quiet.live_tickets() == []
    assert batching._LOCAL_CHECKS == {} and batching._IN_LINE == {}
    assert sum("ended the local check" in line for line in update.said) == 1
    forget_carries()
    fake.local_gate.set()

    lander_pass()

    starts = [one for one in queue().batch(batch.id).runs
              if one.get("kind") == batching.LOCAL_STARTED]
    assert len(starts) == 2 and starts[-1]["tag"] == fake.started[-1].tag != waiting.tag
    assert fake.started[-1].wait(fake.GATE_S)
    fake.word = ci.GREEN
    lander_pass()
    assert queue().member(ROUND, "B1").state == queue_file.LANDED
    assert [one["exit_code"] for one in queue().batch(batch.id).runs
            if one.get("kind") == batching.LOCAL] == [0]

def test_the_check_starts_at_the_carrys_step_and_the_rest_of_the_pass_builds_on_the_merge(
        repo, ready, fake, lander_pass, configure, monkeypatch):
    configure_cap(configure, 3)
    lower, upper = make_stack(ready, fake, lander_pass)
    gate = gated(fake)
    repo.commit("hand.txt", "main moved")
    head = repo.rev("main")
    fake.words[str(lower.candidate)] = ci.GREEN
    ready("proj-a/c-round", branch="third", file="third.txt")
    order: list[str] = []
    recording(monkeypatch, order, batching._Pass, "attempt_carry", "merge")
    recording(monkeypatch, order, fake, "start_check", "start")
    recording(monkeypatch, order, batching._Pass, "main_afterwards", "main afterwards")
    recording(monkeypatch, order, batching._Pass, "build", "build")
    no_check_lock(monkeypatch)
    built, pushes = len(queue().batches), len(fake.pushes)

    lander_pass(1.0)

    # The rest of the pass merges the upper batch onto the lower one's merge ahead, and
    # builds and pushes the waiting member on that; it takes no place of the check lock.
    assert order == ["merge", "start", "build", "main afterwards"]
    (started,) = carry_checks(lower.id)
    assert started["onto"] == head and not fake.started[0].ended()
    assert carry_events() == [] and wait_events() == []
    (ahead,) = [one for one in queue().batch(upper.id).runs
                if one.get("kind") == batching.CARRY_MERGE]
    assert ahead["onto"] == started["commit"] and ahead["base"] == lower.candidate
    assert (len(queue().batches), len(fake.pushes)) == (built + 1, pushes + 1)
    third = queue().batch(queue().member("proj-a/c-round", "B1").batch)
    assert third.on == upper.id and third.main == ahead["commit"]
    assert fake.pushes[-1][0] == third.candidate
    assert queue().member(ROUND, "B1").state == queue_file.IN_BATCH
    assert repo.rev("main") == head
    assert fake.checks[-1]["place"] == batching.carry_place_of(settings.load(), "proj-a")
    gate.set()


def test_a_short_pass_reads_ci_and_takes_the_red_paths_short_steps_with_short_bounds(
        repo, ready, fake, lander_pass, configure, monkeypatch):
    configure_cap(configure, 2)
    lower, upper = make_stack(ready, fake, lander_pass)
    configure_cap(configure, 1)  # at 1 nothing more stacks, during the check too
    gate = gated(fake)
    repo.commit("hand.txt", "main moved")
    fake.words[str(lower.candidate)] = ci.GREEN
    lander_pass(1.0)
    (handle,) = fake.started
    ready("proj-a/c-round", branch="third", file="third.txt")
    no_check_lock(monkeypatch)
    monkeypatch.setattr(batching._Pass, "rank", lambda *_args, **_kwargs: pytest.fail(
        "a short pass ranked a red batch"))
    built, pushes, locals_ = len(queue().batches), len(fake.pushes), len(fake.locals)
    fake.failed = [{"job": "linux", "test": "tests/test_one.py::test_one"}]

    fake.words[str(upper.candidate)] = ci.RED
    lander_pass(2.0)
    assert queue().batch(upper.id).runs[-2].get("reading") == ci.RED
    assert fake.bounds == [("rerun", 60)]
    fake.words[str(upper.candidate)] = ci.PENDING
    lander_pass(3.0)
    fake.words[str(upper.candidate)] = ci.RED
    fake.log_ran_out = True
    said = lander_pass(4.0)

    assert fake.bounds == [("rerun", 60), ("failures", 60)]
    assert any("gave no answer; reading it again at the next pass" in line for line in said)
    kinds = [one.get("kind") for one in queue().batch(upper.id).runs]
    assert batching.FAILURES not in kinds and batching.READ_FAILED not in kinds
    assert (len(queue().batches), len(fake.pushes), len(fake.locals)) == (
        built, pushes, locals_)
    assert queue().member("proj-a/c-round", "B1").state == queue_file.QUEUED
    assert not any(one.get("kind") == batching.RETEST
                   for batch in queue().batches for one in batch.runs)
    assert not handle.ended() and queue().member(ROUND, "B1").state == queue_file.IN_BATCH

    order: list[str] = []
    recording(monkeypatch, order, batching._Pass, "land", "land")
    recording(monkeypatch, order, telling.Teller, "retry", "retry")
    fake.log_ran_out = False
    gate.set()
    assert handle.wait(fake.GATE_S)
    lander_pass(5.0)

    assert order[:2] == ["land", "retry"]
    assert queue().member(ROUND, "B1").state == queue_file.LANDED
    assert ("failures", None) in fake.bounds[2:]
    assert batching.FAILURES in [one.get("kind") for one in queue().batch(upper.id).runs]


def test_back_to_back_carries_put_off_what_follows_each_start_until_a_pass_starts_none(
        repo, ready, fake, lander_pass, configure, monkeypatch):
    configure_cap(configure, 3)
    lower, upper = make_stack(ready, fake, lander_pass)
    configure_cap(configure, 1)  # at 1 nothing more stacks, during the checks too
    gate = gated(fake)
    repo.commit("hand.txt", "main moved")
    fake.words[str(lower.candidate)] = ci.GREEN
    fake.words[str(upper.candidate)] = ci.GREEN
    lander_pass(1.0)
    (handle,) = fake.started
    ready("proj-a/c-round", branch="third", file="third.txt")
    with monkeypatch.context() as patched:
        no_check_lock(patched)
        lander_pass(2.0)
    assert queue().member("proj-a/c-round", "B1").state == queue_file.QUEUED
    assert not handle.ended()

    gate.set()
    assert handle.wait(fake.GATE_S)
    gate.clear()
    order: list[str] = []
    recording(monkeypatch, order, batching._Pass, "land", "land")
    recording(monkeypatch, order, fake, "start_check", "start")
    recording(monkeypatch, order, batching._Pass, "build", "build")
    lander_pass(3.0)

    # The lower batch's landing, put off while its check ran, comes first; the upper
    # batch's carry then starts its check, and the waiting member is put off again.
    assert order[:2] == ["land", "start"] and "build" not in order
    assert queue().member(ROUND, "B1").state == queue_file.LANDED
    assert queue().member("proj-a/c-round", "B1").state == queue_file.QUEUED
    (started,) = carry_checks(upper.id)
    assert started["onto"] == repo.rev("main")

    order.clear()
    gate.set()
    assert fake.started[-1].wait(fake.GATE_S)
    lander_pass(4.0)

    assert order[0] == "land" and "build" in order and "start" not in order
    assert queue().member(OTHER, "B1").state == queue_file.LANDED
    third = queue().batch(queue().member("proj-a/c-round", "B1").batch)
    assert third.main == repo.rev("main")


LOCAL_STACK = ('batches_at_once = 2\n'
               'ci = { workflows = ["ci.yml"], local = { command = "ci-local" } }')


def kinds_of(batch_id: str) -> list[str]:
    return [str(one.get("kind")) for one in queue().batch(batch_id).runs]


def local_stack(ready, fake, lander_pass, configure, **upper_ci):
    """`make_stack` with `ci.local` declared, the upper batch built and pushed while
    `fake` has `upper_ci`'s attributes set."""
    configure(LOCAL_STACK)
    fake.word = ci.PENDING
    ready()
    lander_pass()
    ready(OTHER, branch="other", file="other.txt")
    kept = {name: getattr(fake, name) for name in upper_ci}
    for name, value in upper_ci.items():
        setattr(fake, name, value)
    lander_pass()
    for name, value in kept.items():
        setattr(fake, name, value)
    lower, upper = queue().running_batches()
    assert upper.on == lower.id and batching.PUSHED in kinds_of(upper.id)
    return lower, upper


def test_a_short_pass_reads_ci_and_starts_no_local_check_for_a_batch_that_owes_one(
        repo, ready, fake, lander_pass, configure):
    lower, upper = local_stack(ready, fake, lander_pass, configure,
                               local_refusal="the line was not free in time")
    assert batching.LOCAL not in kinds_of(upper.id)
    gate = gated(fake)
    repo.commit("hand.txt", "main moved")
    fake.words[str(lower.candidate)] = ci.GREEN
    fake.words[str(upper.candidate)] = ci.GREEN

    lander_pass(1.0)

    assert carry_checks(lower.id)
    assert fake.locals.count(str(upper.candidate)) == 1
    assert batching.LOCAL not in kinds_of(upper.id)
    assert batching.LOCAL_WAIT in kinds_of(upper.id)
    assert batching.READ in kinds_of(upper.id)
    assert kinds_of(upper.id).count(batching.LOCAL_STARTED) == 1
    gate.set()
    assert fake.started[-1].wait(fake.GATE_S)
    lander_pass(2.0)
    assert queue().member(ROUND, "B1").state == queue_file.LANDED
    assert fake.locals.count(str(upper.candidate)) == 2
    lander_pass(3.0)
    assert batching.LOCAL in kinds_of(upper.id)


def test_a_short_pass_asks_cis_rerun_and_starts_no_second_local_run(
        repo, ready, fake, lander_pass, configure):
    lower, upper = local_stack(ready, fake, lander_pass, configure, local_code=1)
    assert batching.LOCAL not in kinds_of(upper.id)
    gate = gated(fake)
    repo.commit("hand.txt", "main moved")
    fake.words[str(lower.candidate)] = ci.GREEN
    fake.words[str(upper.candidate)] = ci.RED
    ran = len(fake.locals)

    lander_pass(2.0)

    (local,) = [one for one in queue().batch(upper.id).runs
                if one.get("kind") == batching.LOCAL]
    assert local["exit_code"] == 1
    assert carry_checks(lower.id)
    assert fake.reruns == [(("101",), True)] and len(fake.locals) == ran
    (rerun,) = [one for one in queue().batch(upper.id).runs
                if one.get("kind") == batching.RERUN]
    assert rerun["local"] is True and rerun["runs"] == ["101"]
    gate.set()
    assert fake.started[-1].wait(fake.GATE_S)
    lander_pass(3.0)
    assert queue().member(ROUND, "B1").state == queue_file.LANDED
    assert len(fake.locals) == ran + 1
    assert len([one for one in queue().batch(upper.id).runs
                if one.get("kind") == batching.RERUN]) == 1


def test_a_lone_members_eject_and_its_notice_go_out_in_a_short_pass(
        repo, ready, fake, lander_pass):
    ready()
    lander_pass()
    batch = dataclasses.replace(queue().running(), role=batching.CONFIRMATION)
    member = queue().member(ROUND, "B1")
    short = pass_obj(fake)
    short.short = True
    failure = {"job": "linux", "test": "tests/test_one.py::test_one"}

    short.decide(batch, queue_ci.Read(ci.RED, ("101",)), target="main", members=[member],
                 compared=[{"failure": failure, "result": "new"}])

    assert queue().member(ROUND, "B1").state == queue_file.EJECTED
    assert queue().batch(batch.id).why == batching.RED_WHY
    assert [str(one.get("key")) for one in queue().told
            if str(one.get("key")).startswith(f"{queue_file.EJECTED}:{ROUND} B1:")]


def test_a_target_that_moves_while_the_check_runs_ends_it_and_carries_again(
        repo, ready, fake, lander_pass, monkeypatch):
    gate = gated(fake)
    _base, _candidate, _branch, head = moved(repo, ready, lander_pass)
    lander_pass()
    (first,) = fake.started
    pushes = len(fake.pushes)
    ended: list[str] = []
    real = rebuilding.end_tagged
    monkeypatch.setattr(rebuilding, "end_tagged",
                        lambda tag: ended.append(tag) or real(tag))
    repo.commit("again.txt", "main moved again")
    later = repo.rev("main")

    said = lander_pass()

    assert first.ended() and ended and set(ended) == {first.tag}
    assert sum("ended the check at" in line and "the target moved off" in line
               for line in said) == 1
    assert carry_events() == [] and wait_events() == []
    (stopped,) = ended_checks()
    assert (stopped["tag"], stopped["onto"]) == (first.tag, head)
    assert stopped["why"] == f"the target moved off {head[:12]}"
    assert [one["onto"] for one in carry_checks()] == [head, later]
    assert len(fake.pushes) == pushes
    assert not fake.started[-1].ended()
    gate.set()
    assert fake.started[-1].wait(fake.GATE_S)
    lander_pass()
    assert queue().member(ROUND, "B1").state == queue_file.LANDED
    assert carry_events()[-1]["onto"] == later


def test_a_member_that_leaves_while_the_check_runs_ends_it_and_the_batch(
        repo, ready, fake, lander_pass):
    gate = gated(fake)
    moved(repo, ready, lander_pass)
    lander_pass()
    (handle,) = fake.started
    batch = queue().running()
    joining.leave(ROUND, "B1", by="coder")

    lander_pass()

    assert handle.ended()
    assert queue().batch(batch.id).why == "a member left"
    assert carry_events() == [] and wait_events() == []
    assert [(one["tag"], one["why"]) for one in ended_checks()] == [
        (handle.tag, "a member left")]
    gate.set()


def a_new_lander(fake, gate) -> dict:
    """The carry's check `fake` started let go and ended, then forgotten as a lander
    that ended forgets it: its `carry check` start, with no end after it."""
    (first,) = fake.started
    gate.set()
    assert first.wait(fake.GATE_S)
    gate.clear()
    forget_carries()
    (started,) = carry_checks()
    return started


@pytest.mark.skipif(sys.platform == "win32",
                    reason="Windows ends a run's processes with its job, not by its tag")
def test_a_check_an_ended_lander_left_running_is_ended_and_the_batch_carried_again(
        repo, ready, fake, lander_pass):
    gate = gated(fake)
    _base, _candidate, _branch, head = moved(repo, ready, lander_pass)
    lander_pass()
    started = a_new_lander(fake, gate)
    place = batching.carry_place_of(settings.load(), "proj-a")
    tag_file = rebuilding.git_dir(place) / rebuilding.TAG_FILE
    tag_file.write_text(started["tag"] + "\n", encoding="utf-8")
    stray = place / "stray.txt"
    stray.write_text("left by the killed check", encoding="utf-8")
    left = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(600)"],
                            env={**os.environ, proc.RUN_TAG_ENV: started["tag"]})
    try:
        wait_for(lambda: (proc.process_env(left.pid) or {}).get(proc.RUN_TAG_ENV)
                 == started["tag"], PROC_WAIT_S, what="the left check's environment")

        said = lander_pass()

        assert left.wait(timeout=PROC_WAIT_S) is not None
    finally:
        if left.poll() is None:
            left.kill()
            left.wait()
    assert sum("has no end recorded" in line for line in said) == 1
    assert carry_events() == [] and wait_events() == []
    (swept,) = ended_checks()
    assert (swept["tag"], swept["why"]) == (started["tag"], batching.LANDER_ENDED_WHY)
    assert "left" not in swept
    again = carry_checks()
    assert len(again) == 2 and again[-1]["tag"] != started["tag"]
    assert again[-1]["onto"] == head
    assert not stray.exists()
    assert not fake.started[-1].ended()
    assert not any("has no end recorded" in line for line in lander_pass())
    gate.set()
    assert fake.started[-1].wait(fake.GATE_S)
    lander_pass()
    assert queue().member(ROUND, "B1").state == queue_file.LANDED
    assert [one["carried"] for one in carry_events()] == [True]


def test_a_process_an_ended_landers_check_left_that_cant_be_ended_holds_the_carry(
        repo, ready, fake, lander_pass, monkeypatch):
    gate = gated(fake)
    moved(repo, ready, lander_pass)
    lander_pass()
    started = a_new_lander(fake, gate)
    gate.set()
    left = [4321]
    monkeypatch.setattr(rebuilding, "end_tagged",
                        lambda tag: list(left) if tag == started["tag"] else [])
    merges: list[str] = []
    recording(monkeypatch, merges, batching._Pass, "merge_onto", "merge")

    said = lander_pass() + lander_pass()

    assert sum("could not be ended (pid 4321)" in line for line in said) == 1
    assert merges == [] and len(fake.started) == 1 and len(carry_checks()) == 1
    assert carry_events() == [] and wait_events() == []
    assert [(one["tag"], one["left"]) for one in ended_checks()] == [(started["tag"], [4321])]
    assert queue().member(ROUND, "B1").state == queue_file.IN_BATCH

    batching._KNOWN_TAGS.clear()
    said = lander_pass()
    assert not any("could not be ended" in line or "has ended" in line for line in said)
    assert merges == []
    left.clear()
    said = lander_pass()

    assert sum("the last process of the check at" in line and "has ended" in line
               for line in said) == 1
    assert [one.get("left") for one in ended_checks()] == [[4321], None]
    # The check starts again at the merge the first one was given, merged no second time.
    assert merges == [] and len(carry_checks()) == 2
    assert len({one["commit"] for one in carry_checks()}) == 1
    assert fake.started[-1].wait(fake.GATE_S)
    lander_pass()
    assert queue().member(ROUND, "B1").state == queue_file.LANDED
    assert wait_events() == []


def test_a_background_check_runs_todays_held_run_under_its_tag(fenced, git_repo, tmp_path):
    candidate_ci = local_ci(tmp_path, "print('local')")
    tag_file = rebuilding.git_dir(git_repo.root) / rebuilding.TAG_FILE
    probe = "import pathlib, sys; print(pathlib.Path(sys.argv[1]).read_text())"

    handle = candidate_ci.start_check(git_repo.root, (sys.executable, "-c", probe,
                                                   str(tag_file)), VALUES, timeout_s=60)

    assert handle.wait(60)
    done = handle.result()
    assert (done.exit_code, done.ended, done.held["check_lock"]) == (0, "exit", 1)
    assert done.argv == handle.argv
    assert done.output == str(tmp_path / "carry.log")
    assert handle.tag in (tmp_path / "carry.log").read_text(encoding="utf-8")
    assert not tag_file.exists()


def test_a_background_local_run_runs_todays_held_run_under_its_tag(
        fenced, git_repo, tmp_path):
    tag_file = rebuilding.git_dir(git_repo.root) / rebuilding.TAG_FILE
    code = ("import os, pathlib; "
            f"print(pathlib.Path({str(tag_file)!r}).read_text().strip(), "
            f"os.environ[{proc.RUN_TAG_ENV!r}])")
    candidate_ci = local_ci(tmp_path, code)

    handle = candidate_ci.start_local(git_repo.root, VALUES, wait_s=60)

    assert handle.wait(60)
    done = handle.result()
    assert isinstance(done, queue_ci.Local)
    assert (done.exit_code, done.ended, done.held["check_lock"]) == (0, "exit", 1)
    assert done.argv == handle.argv
    assert done.output == str(tmp_path / "local.log")
    assert f"{handle.tag} {handle.tag}" in (tmp_path / "local.log").read_text(
        encoding="utf-8")
    assert not tag_file.exists()


def _written(path: Path) -> bool:
    """Whether `path` holds something: a child's write_text makes the file before it
    writes to it."""
    try:
        return bool(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return False


def test_ending_a_background_check_ends_its_process_and_frees_its_place(
        fenced, git_repo, tmp_path):
    candidate_ci = local_ci(tmp_path, "pass")
    began = tmp_path / "began"
    code = (f"import os, pathlib, time; pathlib.Path({str(began)!r}).write_text("
            "str(os.getpid())); time.sleep(120)")
    handle = candidate_ci.start_check(git_repo.root, (sys.executable, "-c", code), VALUES,
                                   timeout_s=300)
    deadline = time.monotonic() + 60
    while not _written(began) and time.monotonic() < deadline:
        time.sleep(0.05)
    me = proc.identity(int(began.read_text(encoding="utf-8")))
    assert me is not None
    asked = time.monotonic()

    assert handle.end() == []

    assert time.monotonic() - asked < 30 and handle.ended()
    assert handle.result().duration_s < 60
    # Windows signals an ended process's object in its own time after its exit.
    wait_for(lambda: not proc.alive(me), timeout=PROC_WAIT_S,
             what=f"the check's process {me.pid} to end")
    assert check_line.tickets(checking.lock_file()) == []
    assert not (rebuilding.git_dir(git_repo.root) / rebuilding.TAG_FILE).exists()


def test_ending_a_background_check_that_waits_for_its_place_leaves_the_line(
        fenced, holder, git_repo, tmp_path):
    lock = checking.lock_file()
    held = holder(lock)
    try:
        handle = local_ci(tmp_path, "pass").start_check(
            git_repo.root, (sys.executable, "-c", "pass"), VALUES, timeout_s=60)
        deadline = time.monotonic() + 30
        while not check_line.tickets(lock) and time.monotonic() < deadline:
            time.sleep(0.05)
        assert check_line.tickets(lock)

        assert handle.end() == []

        with pytest.raises(queue_ci.Ended):
            handle.result()
        assert check_line.tickets(lock) == []
    finally:
        held.stdin.close()


def _failing_run(error: BaseException):
    def call(_running: queue_ci.Background) -> object:
        raise error
    return call


def test_a_background_run_that_raises_ends_with_its_cause(fenced, git_repo):
    cause = OSError("the check lock's folder could not be made")
    handle = queue_ci.Background(git_repo.root, ("check",), _failing_run(cause))

    assert handle.wait(30) and handle.ended()
    with pytest.raises(OSError) as raised:
        handle.result()
    assert raised.value is cause
    assert not (rebuilding.git_dir(git_repo.root) / rebuilding.TAG_FILE).exists()
    assert handle.end(timeout_s=5) == [] and handle.stopped


def test_a_background_run_that_raises_the_unnamed_is_reported_and_kept(
        fenced, git_repo, monkeypatch):
    reported: list[BaseException | None] = []
    monkeypatch.setattr(threading, "excepthook", lambda args: reported.append(args.exc_value))
    cause = TypeError("a fault in the run itself")
    handle = queue_ci.Background(git_repo.root, ("check",), _failing_run(cause))

    assert handle.wait(30) and handle.ended()
    with pytest.raises(TypeError) as raised:
        handle.result()
    assert raised.value is cause
    handle._thread.join(30)
    assert reported == [cause]
    assert not (rebuilding.git_dir(git_repo.root) / rebuilding.TAG_FILE).exists()
    assert handle.end(timeout_s=5) == [] and handle.stopped


def test_a_rerun_a_failure_log_and_a_removal_take_the_bound_they_are_given(
        fenced, tmp_path, monkeypatch):
    candidate_ci = local_ci(tmp_path, "pass")
    bounds: list[tuple[str, float]] = []
    out = {"ran_out": False}

    def said(argv, *, cwd, timeout_s):
        bounds.append((argv[1], timeout_s))
        if "--log-failed" in argv and out["ran_out"]:
            return queue_ci.Said(1, "gave no answer", ran_out=True)
        return queue_ci.Said(0, "")

    monkeypatch.setattr(queue_ci, "_said", said)
    monkeypatch.setattr(queue_ci.ci, "run_jobs", lambda *_args, **_kwargs: (
        (), [{"name": "linux", "conclusion": "failure"}]))
    monkeypatch.setattr(queue_ci.failing, "failed_of", lambda jobs, _names: list(jobs))
    read = queue_ci.Read(ci.RED, ("7",))

    candidate_ci.rerun(tmp_path, ["7"], failed=True)
    candidate_ci.rerun(tmp_path, ["7"], failed=True, timeout_s=60)
    candidate_ci.failures(tmp_path, "c" * 40, read)
    candidate_ci.failures(tmp_path, "c" * 40, read, timeout_s=60)
    candidate_ci.remove(tmp_path, "ci/x")
    candidate_ci.remove(tmp_path, "ci/x", timeout_s=60)
    out["ran_out"] = True
    with pytest.raises(queue_ci.RanOut) as caught:
        candidate_ci.failures(tmp_path, "c" * 40, read, timeout_s=60)

    assert isinstance(caught.value, ci.ReadFailed)
    assert [bound for _what, bound in bounds] == [
        queue_ci.PUSH_TIMEOUT_S, 60, queue_ci.PUSH_TIMEOUT_S, 60, queue_ci.PUSH_TIMEOUT_S,
        60, 60]
    assert queue_ci.PUSH_TIMEOUT_S == 300
