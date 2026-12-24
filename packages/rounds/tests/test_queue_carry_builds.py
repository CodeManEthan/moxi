"""A carry's merge made once and kept: the `carry merge` record, the same commit after a
machine's end of its check and a new lander, the path rule asked again with the settings
of the pass that uses it, and a run of failed CI reads that the record does not break."""

from __future__ import annotations

from test_queue_batch import (  # noqa: F401 -- fixtures
    ROUND, configure, fake, lander_pass, queue, ready, repo, through)
from test_queue_carry import configure_with, forget_carries, moved, recording

from moxi_rounds import batching, queue_file


def merges(batch_id: str) -> list[dict]:
    return [one for one in queue().batch(batch_id).runs
            if one.get("kind") == batching.CARRY_MERGE]


def test_the_merge_is_made_once_and_kept_across_a_machine_end_and_a_new_lander(
        repo, ready, fake, lander_pass, monkeypatch):
    base, _candidate, _branch, head = moved(repo, ready, lander_pass)
    batch = queue().running()
    calls: list[str] = []
    recording(monkeypatch, calls, batching._Pass, "merge_onto", "merge")
    fake.check_code = batching.MACHINE_EXIT

    through(fake, lander_pass)

    (kept,) = merges(batch.id)
    commit = kept["commit"]
    assert (kept["onto"], kept["base"], kept["paths"]) == (head, base, ["hand.txt"])
    assert (kept["shared"], kept["meeting"]) == ([], [])
    assert kept["ignored"] == {"batch": [], "main": []}
    assert [one["commit"] for one in queue().batch(batch.id).runs
            if one.get("kind") == batching.CARRY_WAIT] == [commit]

    forget_carries()
    fake.check_code = 0
    through(fake, lander_pass, 1.0)

    assert calls == ["merge"]
    assert len(merges(batch.id)) == 1
    assert [one["values"]["tip"] for one in fake.checks] == [commit, commit]
    assert queue().member(ROUND, "B1").state == queue_file.LANDED
    assert repo.rev("main") == commit


def test_a_kept_merge_asks_the_path_rule_with_the_settings_of_its_pass(
        repo, ready, fake, lander_pass, configure):
    moved(repo, ready, lander_pass)
    batch = queue().running()
    fake.check_code = batching.MACHINE_EXIT
    through(fake, lander_pass)
    assert len(merges(batch.id)) == 1

    configure_with(configure, extra='shared_paths = ["hand.txt"]')
    fake.check_code = 0
    through(fake, lander_pass, 1.0)

    (carried,) = [one for one in queue().batch(batch.id).runs
                  if one.get("kind") == batching.CARRY]
    assert carried["carried"] is False
    assert carried["why"] == "main's change holds a shared path: hand.txt"
    assert queue().batch(batch.id).why == batching.MOVED_WHY
    assert len(fake.checks) == 1


def test_a_merge_made_ahead_between_failed_reads_keeps_their_count():
    failed = {"kind": batching.READ_FAILED, "said": "no answer"}
    runs = [{"kind": batching.PUSHED}, *[failed] * 4,
            {"kind": batching.CARRY_MERGE, "onto": "h" * 40, "commit": "k" * 40}, failed]

    assert len(batching._failed_reads(runs)) == 5
