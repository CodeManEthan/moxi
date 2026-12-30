"""The proof that a pull ran no model turn, and the stop file. Nothing here runs `claude`."""

from __future__ import annotations

import json

import pytest
from moxi import files

from moxi_sessions import cloud, cloudstop

KEY = "session_01AbCdEfGhIjKlMnOpQr"
NOW = 1_796_000_000.0
FREE = {"num_turns": 0, "total_cost_usd": 0, "modelUsage": {}, "result": "made-up"}


def test_an_answer_with_three_zeros_is_free():
    assert cloudstop.proof_of(json.dumps(FREE), exit_code=0).free


@pytest.mark.parametrize("changes", [
    {"num_turns": 1}, {"total_cost_usd": 0.0034}, {"modelUsage": {"model-x": {}}},
])
def test_any_of_the_three_not_zero_is_spent(changes):
    proof = cloudstop.proof_of(json.dumps({**FREE, **changes}), exit_code=0)
    assert not proof.free and proof.spent


@pytest.mark.parametrize("name", ["num_turns", "total_cost_usd", "modelUsage"])
@pytest.mark.parametrize("value", ["missing", None, "0", False, [], -1])
def test_any_of_the_three_missing_or_of_another_type_is_not_free(name, value):
    doc = {**FREE, name: value}
    if value == "missing":
        del doc[name]
    proof = cloudstop.proof_of(json.dumps(doc), exit_code=0)
    assert not proof.free and name in proof.why


def test_only_a_refusal_with_no_answer_and_no_transcript_is_free():
    def free(stdout="", **options):
        return cloudstop.proof_of(stdout, **{"exit_code": 1, **options}).free

    assert free() and free(exit_code=None)
    assert not free("not json") and not free(exit_code=0)
    assert not free(has_transcript=True)
    assert not free(exit_code=-9) and not free(exit_code=137)
    assert not free(json.dumps(FREE), was_ended=True, wait_s=5)


def test_a_pull_that_never_came_back_is_a_stop_and_one_at_work_is_not():
    assert cloudstop.stopped() is None
    with files.lock(cloud.pull_lock_path()):
        cloudstop.begin(KEY, now=NOW)
        assert cloudstop.stopped() is None
    assert cloudstop.stopped()["session"] == KEY
    assert cloudstop.NEVER_CAME_BACK in cloudstop.words(cloudstop.stopped())


def test_a_kept_stop_says_what_was_spent_and_only_end_removes_it():
    with files.lock(cloud.pull_lock_path()):
        begun = cloudstop.begin(KEY, now=NOW)
        kept = cloudstop.keep(begun, cloudstop.proof_of(json.dumps(
            {**FREE, "num_turns": 1, "total_cost_usd": 0.0034, "modelUsage": {"model-x": {}}}),
            exit_code=0))
        assert cloudstop.stopped() == kept
    said = cloudstop.words(kept)
    assert "used a model: 1 turn, $0.0034, on model-x" in said
    assert cloud.link(KEY) in said and cloudstop.ENABLE_COMMAND in said
    assert not cloudstop.end(begun)
    assert cloudstop.end(kept) and cloudstop.stopped() is None


def test_a_damaged_stop_file_still_stops():
    files.private_dir(cloud.state_dir())
    cloudstop.stop_path().write_text("{cut", encoding="utf-8")
    assert cloudstop.stopped() == {}
    assert "Moxi stopped copying" in cloudstop.words({})
