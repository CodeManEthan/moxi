"""The stateless join of pre-check parts."""

from __future__ import annotations

import itertools
import json
from io import StringIO

import pytest

from moxi_dev import passes


def test_parts_are_read_one_object_per_line_and_bad_input_is_refused():
    assert passes.read(StringIO('\n{"kind":"stamps"}\n')) == [{"kind": "stamps"}]
    with pytest.raises(passes.PartsError, match="line 1 is not JSON"):
        passes.read(StringIO("no\n"))
    with pytest.raises(passes.PartsError, match="line 1 is not an object"):
        passes.read(StringIO("[]\n"))


def test_only_the_tip_and_base_count_and_a_later_part_supersedes():
    entries = [
        {"base": "b", "commit": "t", "entry": {"kind": "stamps", "ok": True},
         "part": "stamps"},
        {"base": "other", "commit": "t", "entry": {"kind": "stamps", "ok": True},
         "part": "stamps"},
        {"base": "b", "commit": "t", "entry": {"kind": "stamps", "ok": False},
         "part": "stamps"},
    ]
    found = passes.at(entries, "t", "b")
    assert found == [{"kind": "stamps", "ok": False}]
    assert not passes.passed(found, "stamps")


def _entry(k: int, n: int, state: str) -> dict:
    return {"base": "b", "browser": "ran", "cut": state == "cut", "kind": "tests",
            "ok": state == "pass", "package": "p", "selected": 1, "shard": f"{k}/{n}"}


@pytest.mark.parametrize("n", [1, 2, 4, 8])
def test_shards_pass_exactly_when_passing_entries_cover_every_residue(n):
    states = ("pass", "fail", "cut")
    for row in itertools.product(states, repeat=n):
        entries = [_entry(k, n, state) for k, state in enumerate(row, 1)]
        assert passes.tests_passed(entries, "p", "b") is all(state == "pass" for state in row)


def test_coarser_shards_cover_finer_residues_and_bad_runs_do_not_pass():
    entries = [_entry(1, 2, "pass"), _entry(2, 4, "pass"), _entry(4, 4, "pass")]
    assert passes.tests_passed(entries, "p", "b")
    for change in ({"base": "other"}, {"browser": "left out: no Chromium"},
                   {"selected": None}):
        changed = [dict(entry) for entry in entries]
        changed[0].update(change)
        assert not passes.tests_passed(changed, "p", "b")


def test_lint_requires_a_passing_row_for_every_package():
    entry = {"kind": "lint", "ok": True,
             "packages": [{"commands": 2, "ok": True, "package": "a"},
                          {"commands": 0, "ok": True, "package": "b"}]}
    assert passes.lint_passed([entry], ["a", "b"])
    assert not passes.lint_passed([entry], ["a", "c"])


def test_part_ids_are_stable_and_json_round_trips():
    entries = [{"kind": "static", "step": "ruff"}, {"kind": "stamps"},
               {"kind": "lint"},
               {"kind": "tests", "package": "rounds", "shard": "2/4"}]
    assert [passes.part_id(json.loads(json.dumps(entry))) for entry in entries] == [
        "static:ruff", "stamps", "lint", "tests:rounds:2/4"]


def test_a_shard_a_split_left_empty_covers_its_residue():
    entries = [_entry(1, 2, "pass"), {**_entry(2, 2, "pass"), "selected": 0}]
    assert passes.tests_passed(entries, "p", "b")
    entries[1]["selected"] = True
    assert not passes.tests_passed(entries, "p", "b")


def test_a_package_with_no_selected_tests_does_not_pass():
    entries = [{**_entry(k, 2, "pass"), "selected": 0} for k in (1, 2)]
    assert not passes.tests_passed(entries, "p", "b")


def test_a_package_with_every_test_held_passes():
    entries = [{**_entry(1, 1, "pass"), "selected": 0}]
    assert passes.tests_passed(entries, "p", "b")
