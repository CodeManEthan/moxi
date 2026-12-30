"""A check in the cloud run in two parts (`cloud_check.split`): the setting and its
refusals, the split request read as a request by every question about requests, and an
older rounds that keeps the record in its history and takes it for none."""

from __future__ import annotations

from pathlib import Path

import pytest
from moxi.config import ConfigError
from quiet_kit import comes_with_the_place  # noqa: F401 -- a fixture
from test_check_by_ci import made  # noqa: F401 -- fixture
from test_check_in_cloud import CHECK, ROUND, ask, configure, events  # noqa: F401
from test_ci import bare_remote  # noqa: F401 -- used by the made fixture
from test_queue_join import no_lander_process, repo  # noqa: F401 -- fixtures

from moxi_rounds import board, builds, checking, cloud_check, log, settings
from moxi_rounds import events as types
from moxi_rounds import state as states

SPLIT = 'split = { parts = 2, with = ["launcher", "ui"], start = "check-part" }'
CLOUD = f'[projects.proj-a]\nland = "queue"\ncheck_by = "cloud"\n{CHECK}'


def split_request(path: Path, tip: str, base: str, *, n: int = 1) -> dict:
    """Append a split request of B1 at `tip`, the `n`th there, as the sender records one."""
    branch = cloud_check.branch_of(settings.CLOUD_CHECK_KEYS["branch"], name=ROUND,
                                   stage="B1", tip=tip, n=n)
    return log.append(path, cloud_check.SPLIT_REQUESTED, {
        "stage": "B1", "commit": tip, "merge_base": base, "branch": branch, "format": 1,
        "pick": ["launcher", "ui"], "deadline": "2099-01-01T00:00:00Z",
        "parts": [{"part": "1/2", "branch": f"{branch}-p1"},
                  {"part": "2/2", "branch": f"{branch}-p2"}]}, by="coder")


def fold(path: Path) -> states.State:
    return states.fold(log.read_round(path))


# -- the setting -------------------------------------------------------------------------

def test_the_split_reads_as_given_and_as_none_without_it(write_config):
    write_config(f"{CLOUD}cloud_check = {{ {SPLIT} }}\n")
    read = settings.load()

    assert settings.cloud_split(read, "proj-a") == {
        "parts": 2, "with": ["launcher", "ui"], "start": "check-part"}

    write_config(CLOUD)
    assert settings.cloud_split(settings.load(), "proj-a") is None
    write_config(f"{CLOUD}cloud_check = {{ split = {{}} }}\n")
    assert settings.cloud_split(settings.load(), "proj-a") is None


@pytest.mark.parametrize("split, key, said", [
    ('{ parts = 3, with = ["ui"], start = "p" }', "split.parts", "2 parts alone"),
    ('{ parts = 1, with = ["ui"], start = "p" }', "split.parts", "2 parts alone"),
    ('{ parts = true, with = ["ui"], start = "p" }', "split.parts", "2 parts alone"),
    ('{ parts = "2", with = ["ui"], start = "p" }', "split.parts", "2 parts alone"),
    ('{ parts = 2.0, with = ["ui"], start = "p" }', "split.parts", "2 parts alone"),
    ('{ parts = 2, with = [], start = "p" }', "split.with", "is empty"),
    ('{ parts = 2, with = "ui", start = "p" }', "split.with", "list of packages"),
    ('{ parts = 2, with = [""], start = "p" }', "split.with", "list of packages"),
    ('{ parts = 2, with = ["ui"], start = "" }', "split.start", "task's name"),
    ('{ parts = 2, with = ["ui"], start = 1 }', "split.start", "task's name"),
    ('{ parts = 2, with = ["ui"] }', "split.start", "is missing"),
    ('{ with = ["ui"], start = "p" }', "split.parts", "is missing"),
    ('{ parts = 2, start = "p" }', "split.with", "is missing"),
    ('{ parts = 2, with = ["ui"], start = "p", lanes = 2 }', "split.lanes", "not a key"),
    ('"launcher"', "cloud_check.split", "not a table"),
])
def test_the_config_check_refuses_a_split_it_can_t_take_with_the_reason(split, key, said):
    with pytest.raises(ConfigError) as caught:
        settings.check_text(f"{CLOUD}cloud_check = {{ split = {split} }}\n")

    assert key in str(caught.value) and said in str(caught.value)


def test_an_unknown_key_of_cloud_check_names_split_among_those_it_takes():
    with pytest.raises(ConfigError) as caught:
        settings.check_text(f'{CLOUD}cloud_check = {{ lanes = 2 }}\n')

    assert "push_env, split" in str(caught.value)


# -- the record ----------------------------------------------------------------------------

def test_the_split_request_is_a_type_every_table_of_types_knows():
    declared = types.TYPES[cloud_check.SPLIT_REQUESTED]

    assert set(types.TYPES[cloud_check.REQUESTED].fields) < set(declared.fields)
    assert {"format", "pick", "deadline", "parts"} <= set(declared.fields)
    assert {"branch", "format", "parts"} <= set(declared.required)
    assert cloud_check.SPLIT_REQUESTED in states._HANDLERS
    assert board.EVENT_STEPS[cloud_check.SPLIT_REQUESTED] == board.EVENT_STEPS[
        cloud_check.REQUESTED]
    assert builds.READINGS[cloud_check.SPLIT_REQUESTED] == ("commit", "merge_base")


def test_an_older_rounds_keeps_the_split_request_and_takes_it_for_no_request(
        made, configure, repo, monkeypatch):  # noqa: F811 -- fixtures
    path, tree, _bare = made()
    split_request(path, tree.rev(), repo.rev("main"))
    monkeypatch.delitem(states._HANDLERS, cloud_check.SPLIT_REQUESTED)
    monkeypatch.setattr(cloud_check, "REQUEST_TYPES", (cloud_check.REQUESTED,))

    state = fold(path)

    assert [one["type"] for one in state.history][-1] == cloud_check.SPLIT_REQUESTED
    assert cloud_check.requests(state, "B1") == []
    assert cloud_check.open_request(state, "B1") is None


# -- every question about requests ---------------------------------------------------------

def test_a_split_request_is_a_request_to_every_question_about_requests(
        made, configure, repo):  # noqa: F811 -- fixtures
    path, tree, _bare = made()
    asked = split_request(path, tree.rev(), repo.rev("main"))
    state = fold(path)

    assert cloud_check.requests(state, "B1") == [asked]
    assert cloud_check.is_split(asked)
    assert cloud_check.asked_at(state, "B1", tip=tree.rev(), base=repo.rev("main")) == asked
    assert cloud_check.open_request(state, "B1") == asked
    assert cloud_check.unfinished(state, "B1") is None
    [listed] = cloud_check.every_open_request()["requests"]
    assert (listed["branch"], [one["part"] for one in listed["parts"]]) == (
        asked["branch"], ["1/2", "2/2"])


def test_an_ordinary_request_is_listed_with_no_parts(made, configure):  # noqa: F811
    made()
    ask()

    [listed] = cloud_check.every_open_request()["requests"]
    assert "parts" not in listed


def test_a_second_waiter_joins_the_split_request_and_asks_for_nothing(
        made, configure, repo):  # noqa: F811 -- fixtures
    path, tree, _bare = made()
    asked = split_request(path, tree.rev(), repo.rev("main"))

    done = ask()

    assert (done.state, done.branch) == (cloud_check.PENDING, asked["branch"])
    assert events(path, cloud_check.REQUESTED) == []
    assert len(events(path, cloud_check.SPLIT_REQUESTED)) == 1


def test_an_unfinished_pair_ends_its_request_and_again_asks_under_the_next_number(
        made, configure, repo):  # noqa: F811 -- fixtures
    path, tree, _bare = made()
    asked = split_request(path, tree.rev(), repo.rev("main"))
    log.append(path, cloud_check.UNFINISHED_EVENT, {
        "stage": "B1", "commit": tree.rev(), "merge_base": repo.rev("main"),
        "branch": asked["branch"], "result_commit": None, "result_exit": None,
        "why": "part 2/2 gave no result by the deadline", "place": checking.BY_CLOUD,
        "cause": cloud_check.DEAD}, by="coder")
    state = fold(path)

    assert cloud_check.open_request(state, "B1") is None
    assert cloud_check.unfinished(state, "B1")["branch"] == asked["branch"]
    assert cloud_check.unfinished(state, "B1", tip=tree.rev()) is not None

    fresh = checking.check(ROUND, "B1", by="coder", ask_again=True)

    assert (fresh.state, fresh.branch) == (cloud_check.ASKED, f"{asked['branch']}-r2")
    [ordinary] = events(path, cloud_check.REQUESTED)
    assert ordinary["branch"] == f"{asked['branch']}-r2"
    assert cloud_check.open_request(fold(path), "B1") == ordinary


def test_a_split_request_after_an_ordinary_one_takes_the_next_number(
        made, configure, repo):  # noqa: F811 -- fixtures
    path, tree, _bare = made()
    first = ask().branch
    log.append(path, cloud_check.UNFINISHED_EVENT, {
        "stage": "B1", "commit": tree.rev(), "merge_base": repo.rev("main"),
        "branch": first, "result_commit": None, "result_exit": None, "why": "cut",
        "place": checking.BY_CLOUD, "cause": cloud_check.DEAD}, by="coder")

    asked = split_request(path, tree.rev(), repo.rev("main"), n=2)

    state = fold(path)
    assert [one["branch"] for one in cloud_check.requests(state, "B1")] == [
        first, f"{first}-r2"]
    assert cloud_check.open_request(state, "B1") == asked

