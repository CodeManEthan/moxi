"""The lander's candidate build in a repo with generated files: a member whose merge
conflicts on generated files alone is rebuilt into the candidate, and a failed rebuild
ejects it for the conflict with the worktree cleaned before the next member."""

from __future__ import annotations

import json
import sys

import generated_kit as kit
import pytest
from test_queue_batch import (OTHER, ROUND, configure, events, fake,  # noqa: F401 -- fixtures
                              lander_pass, queue, ready, repo)

from moxi_rounds import batching, queue_file, rebuilding, settings

THIRD = "proj-a/c-round"
CI = 'ci = { workflows = ["ci.yml"], local = "none" }'


def with_generated_files(configure, *modes: str) -> None:
    table = kit.generated_files(*modes)
    configure(f"{CI}\ngenerated_files = {{ paths = {json.dumps(table['paths'])}, "
              f"commands = {json.dumps(table['commands'])} }}")


def branches(repo, *names: str) -> list[str]:
    """For each source of `names`, a commit off `main` that changes it and rebuilds;
    `main` checked out after."""
    kit.start(repo)
    main = repo.rev()
    made = []
    for name in names:
        repo.switch(f"pre-{name}", new_from=main)
        made.append(kit.edit(repo, f"{name}.txt", f"round {name}"))
    repo.switch("main")
    return made


def test_a_member_conflicting_on_generated_files_alone_is_rebuilt_and_lands(
        repo, ready, configure, fake, lander_pass, tmp_path):
    with_generated_files(configure)
    first, second = branches(repo, "a", "b")
    ready(base=first, file=None)
    ready(OTHER, branch="other", base=second, file=None)
    lander_pass()
    assert [one[:2] for one in queue().running().members] == [(ROUND, "B1"),
                                                             (OTHER, "B1")]
    assert "rebuilt" not in events(tmp_path, ROUND, "queue.batch")[-1]
    assert events(tmp_path, OTHER, "queue.batch")[-1]["rebuilt"] == [kit.STAMP]
    lander_pass()
    assert queue().member(OTHER, "B1").state == queue_file.LANDED
    repo.git("checkout", "-q", "--force", "main")
    stamp = (repo.root / kit.STAMP).read_bytes()
    kit.build(repo)
    assert (repo.root / kit.STAMP).read_bytes() == stamp
    assert kit.status(repo) == ""


def test_a_failed_rebuild_ejects_for_the_conflict_and_leaves_nothing_for_the_next(
        repo, ready, configure, fake, lander_pass, tmp_path):
    with_generated_files(configure, "fail-on-b")
    first, second, third = branches(repo, "a", "b", "c")
    ready(base=first, file=None)
    ready(OTHER, branch="other", base=second, file=None)
    ready(THIRD, branch="third", base=third, file=None)
    lander_pass()
    ejected = events(tmp_path, OTHER, "queue.ejected")[-1]
    assert ejected["blocker"] == f"{ROUND} B1"
    assert ("merge main into the branch (moxi rounds merge-target in the build's "
            "worktree)") in ejected["reason"]
    assert ejected["reason"].endswith(
        f"; the rebuild of the generated files failed at its commands step: "
        f"{kit.command('fail-on-b')!r} exited 4: b does not build, so settle the generated "
        "files of that merge by hand")
    assert "b does not build" in ejected["output"]
    assert [one[:2] for one in queue().running().members] == [(ROUND, "B1"),
                                                             (THIRD, "B1")]
    assert events(tmp_path, THIRD, "queue.batch")[-1]["rebuilt"] == [kit.STAMP]
    candidate = queue().running().candidate
    assert "out/junk.gen" not in repo.git("ls-tree", "-r", "--name-only", candidate)
    place = batching.place_of(settings.load(), "proj-a")
    assert kit.place_status(place) == ""


@pytest.mark.parametrize("autocrlf", [False, True], ids=["as-configured", "autocrlf"])
def test_a_rebuild_that_raises_ejects_the_member_in_the_same_pass(
        repo, ready, configure, fake, lander_pass, tmp_path, monkeypatch, autocrlf):
    if autocrlf:
        # rounds' git converts line endings on checkout, as Git for Windows' own config
        # sets it; the test's home holds the account config that git reads.
        kit.product_git("config", "--global", "core.autocrlf", "true")
    with_generated_files(configure)
    first, second = branches(repo, "a", "b")
    ready(base=first, file=None)
    ready(OTHER, branch="other", base=second, file=None)

    def unwritable(place, generated_files):
        raise PermissionError(13, "Permission denied", "the tag file")

    monkeypatch.setattr(rebuilding, "run_commands", unwritable)
    lander_pass()
    ejected = events(tmp_path, OTHER, "queue.ejected")[-1]
    assert ejected["blocker"] == f"{ROUND} B1"
    assert ejected["reason"].endswith(
        "; the rebuild of the generated files failed at its commands step: the rebuild "
        "could not read or write a file: [Errno 13] Permission denied: 'the tag file', so "
        "settle the generated files of that merge by hand")
    assert [one[:2] for one in queue().running().members] == [(ROUND, "B1")]
    place = batching.place_of(settings.load(), "proj-a")
    assert kit.place_status(place) == ""


@pytest.mark.skipif(sys.platform == "win32",
                    reason="the test's hook is a script git runs by its #! line")
def test_a_rebuild_whose_commit_a_hook_refuses_is_a_failed_merge_not_a_conflict(
        repo, ready, configure, fake, lander_pass, tmp_path):
    with_generated_files(configure)
    first, second = branches(repo, "a", "b")
    ready(base=first, file=None)
    ready(OTHER, branch="other", base=second, file=None)
    # git merge runs pre-merge-commit; only the rebuild's own commit runs pre-commit.
    kit.hook(repo, "pre-commit", 'import sys\nprint("signing failed: no key")\nsys.exit(1)')
    lander_pass()
    # Refused only on top of the first: at the base it merges, so it waits uncounted.
    assert [one[:2] for one in queue().running().members] == [(ROUND, "B1")]
    assert queue().member(OTHER, "B1").state == queue_file.QUEUED
    assert not events(tmp_path, OTHER, "queue.ejected")
    lander_pass()
    assert queue().member(ROUND, "B1").state == queue_file.LANDED
    # Alone on the new head its rebuilt commit is refused, and no merge went through.
    done = batching.step("proj-a", candidate_ci=fake, comms=None, say=lambda line: None,
                         lock_wait_s=0)
    assert done.failed[0] == batching.MERGE_STEP
    assert "signing failed: no key" in done.failed[1]
    assert queue().member(OTHER, "B1").state == queue_file.QUEUED
    assert not events(tmp_path, OTHER, "queue.ejected")


def test_a_source_conflict_is_ejected_as_today_naming_merge_target(
        repo, ready, configure, fake, lander_pass, tmp_path):
    with_generated_files(configure)
    kit.start(repo)
    ready(file="src/a.txt", text="the first")
    ready(OTHER, branch="other", file="src/a.txt", text="the second")
    lander_pass()
    ejected = events(tmp_path, OTHER, "queue.ejected")[-1]
    assert ejected["reason"] == (
        f"conflict with {ROUND} B1: once that has landed or left, merge main into the "
        "branch (moxi rounds merge-target in the build's worktree), run moxi rounds "
        "check, make any drift re-check owed, and finish again")
    assert "output" not in ejected


def test_a_leftover_that_cant_be_ended_holds_the_build_and_is_said(
        repo, ready, configure, fake, lander_pass, monkeypatch):
    with_generated_files(configure)
    ready()
    monkeypatch.setattr(rebuilding, "end_leftovers", lambda place: [4321])
    said = lander_pass()
    assert any("a process of an earlier rebuild of the generated files still runs "
               "there and could not be ended (pid 4321); the batch is built at the next "
               "pass" in line for line in said)
    assert queue().running() is None
