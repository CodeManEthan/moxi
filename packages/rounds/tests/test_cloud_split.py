"""A check in the cloud run in two parts (`cloud_check.split`): the setting and its
refusals, the split request read as a request by every question about requests, and an
older rounds that keeps the record in its history and takes it for none."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from moxi.config import ConfigError
from quiet_kit import comes_with_the_place  # noqa: F401 -- a fixture
from test_check_by_ci import made  # noqa: F401 -- fixture
from test_check_in_cloud import CHECK, ROUND, ask, configure, events  # noqa: F401
from test_ci import bare_remote  # noqa: F401 -- used by the made fixture
from test_queue_join import no_lander_process, repo  # noqa: F401 -- fixtures

from moxi_rounds import board, builds, checking, cloud_check, cloud_split, log, settings
from moxi_rounds import events as types
from moxi_rounds import state as states
from moxi_rounds.errors import Refused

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


# -- the intake of a pair --------------------------------------------------------------------

def session(package: str, role: str, collected: int, part: str, **fields) -> dict:
    """A receipt's entry for a session of `part` that ran every test its stride gives."""
    k = int(part[0])
    selected = len(range(k - 1, collected, 2))
    return {"package": package, "role": role, "files": [],
            "selector": {"changed": True, "findings": [], "leave_out": [], "marks": None,
                         "part": part, "tiers": "plain", "timed": "hold"},
            "browser": None, "collected": collected, "digest": f"d-{package}-{role}",
            "selected": selected, "ran": selected, "omitted": {}, "agree": True,
            "empty": selected == 0, "exit": 0 if selected else 5, "cut": False, **fields}


def receipt(tip: str, base: str, part: str, *, sessions: list | None = None,
            **fields) -> dict:
    steps = {name: "pass" for name in ("lock", "tags", "names", "ruff", "stamps", "sync")}
    return {"format": 1, "tip": tip, "base": base, "part": part,
            "packages": ["launcher", "ui"], "steps": {**steps, "lint": "pass"},
            "complete": True,
            "sessions": sessions if sessions is not None else [
                session("launcher", "suite", 5, part), session("ui", "suite", 4, part),
                session("rounds", "readers", 1, part)], **fields}


def part_data(request: dict, part: str, **fields) -> dict:
    return {"format": 1, "request": request["n"], "part": part,
            "receipt": receipt(request["commit"], request["merge_base"], part),
            "exit": 0, "packages": {"launcher": "passed", "ui": "passed"},
            "failed_ids": [], "flaky": [], "environment_failures": [], **fields}


def request_of(tip: str = "a" * 40, base: str = "b" * 40, **fields) -> dict:
    return {"n": 7, "type": cloud_check.SPLIT_REQUESTED, "stage": "B1", "commit": tip,
            "merge_base": base, "branch": "cc-b1", "format": 1,
            "pick": ["launcher", "ui"], "deadline": "2099-01-01T00:00:00Z",
            "parts": [{"part": "1/2", "branch": "cc-b1-p1"},
                      {"part": "2/2", "branch": "cc-b1-p2"}], **fields}


def got(data: dict, head: str) -> cloud_check.Read:
    return cloud_check.Read(cloud_check.RESULT, head, (), data)


NOW_S = 1_000_000_000.0


def pair_of(request: dict, first: dict | None, second: dict | None, *,
            now_s: float = NOW_S) -> cloud_split.Pair:
    reads = {}
    for part, data, head in (("1/2", first, "1" * 40), ("2/2", second, "2" * 40)):
        reads[part] = (cloud_check.Read(cloud_check.PENDING) if data is None
                       else got(data, head))
    return cloud_split.judge(request, reads, now_s=now_s)


def test_a_good_pair_is_green_and_names_both_parts():
    request = request_of()

    pair = pair_of(request, part_data(request, "1/2"), part_data(request, "2/2"))

    assert (pair.state, pair.why, pair.result_commit) == (cloud_check.GREEN, (), "1" * 40)
    assert pair.data["packages"] == {"launcher": "passed", "ui": "passed"}
    assert [(row["part"], row["branch"], row["status"])
            for row in cloud_split.outcome_parts(pair, request)] == [
        ("1/2", "cc-b1-p1", cloud_split.READ), ("2/2", "cc-b1-p2", cloud_split.READ)]


def test_a_part_that_is_complete_and_red_makes_the_pair_red():
    request = request_of()
    red = part_data(request, "2/2", exit=1, failed_ids=["t::broken"],
                    packages={"launcher": "failed", "ui": "passed"})
    assert red["receipt"]["complete"] is True

    pair = pair_of(request, part_data(request, "1/2"), red)

    assert pair.state == cloud_check.RED
    assert pair.data["failed_ids"] == ["t::broken"]
    assert [row["status"] for row in pair.parts] == [cloud_split.READ, cloud_check.RED]


def test_red_with_the_peer_missing_is_red_before_the_deadline():
    request = request_of()
    red = part_data(request, "1/2", exit=1, failed_ids=["t::broken"])

    pair = pair_of(request, red, None)

    assert pair.state == cloud_check.RED
    assert [(row["status"], row["result_commit"]) for row in
            cloud_split.outcome_parts(pair, request)] == [
        (cloud_check.RED, "1" * 40), (cloud_split.MISSING, None)]


def test_a_failed_common_step_is_red_before_any_test_was_collected():
    request = request_of()
    first = part_data(request, "1/2")
    first["receipt"] = receipt(request["commit"], request["merge_base"], "1/2",
                               sessions=None, steps={"lock": "pass", "ruff": "fail"})
    first["receipt"]["sessions"] = None

    pair = pair_of(request, first, None)

    assert pair.state == cloud_check.RED
    assert "ruff fail" in pair.why[0]


def test_a_missing_part_is_waited_for_until_the_deadline_then_unfinished():
    request = request_of(deadline="2001-09-09T01:46:40Z")
    first = part_data(request, "1/2")

    waiting = pair_of(request, first, None, now_s=NOW_S - 1)
    late = pair_of(request, first, None, now_s=NOW_S + 1)

    assert waiting.state == cloud_check.PENDING
    assert (late.state, late.cause) == (cloud_check.UNFINISHED, cloud_check.DEAD)
    assert "2/2 gave no result by the deadline" in late.why[0]


def test_a_part_cut_or_unusable_makes_the_pair_unfinished():
    request = request_of()
    cut = part_data(request, "2/2", exit=124, packages={})

    assert pair_of(request, part_data(request, "1/2"), cut).state == cloud_check.UNFINISHED
    reads = {"1/2": got(part_data(request, "1/2"), "1" * 40),
             "2/2": cloud_check.Read(cloud_check.UNUSABLE, "2" * 40, ("other code",))}
    pair = cloud_split.judge(request, reads, now_s=NOW_S)
    assert pair.state == cloud_check.UNFINISHED and "other code" in pair.why[0]


def _differ(request: dict, part: str, how: str) -> dict:
    data = part_data(request, part)
    found = data["receipt"]
    if how == "tip":
        found["tip"] = "c" * 40
    elif how == "base":
        found["base"] = "c" * 40
    elif how == "packages":
        found["packages"] = ["launcher"]
    elif how == "sessions":
        found["sessions"] = found["sessions"][:2]
    elif how == "count":
        found["sessions"][0]["collected"] = 7
    elif how == "digest":
        found["sessions"][0]["digest"] = "other"
    elif how == "ran":
        found["sessions"][0]["ran"] -= 1
    elif how == "browser":
        found["sessions"][1]["browser"] = "left out"
    elif how == "selector":
        found["sessions"][1]["selector"]["marks"] = "not slow"
    elif how == "empty":
        found["sessions"][2]["empty"] = False
    elif how == "agree":
        found["sessions"][0]["agree"] = False
    elif how == "step":
        found["steps"]["sync"] = "not run"
    return data


@pytest.mark.parametrize("how, said", [
    ("tip", "names the tip"), ("base", "names the base"),
    ("packages", "picked other packages"), ("sessions", "list 3 and 2 sessions"),
    ("count", "differs in collected"), ("digest", "differs in digest"),
    ("ran", "ran 1 of 2 selected"), ("browser", "differs in browser"),
    ("selector", "differs in its selector"), ("empty", "proves no empty half"),
    ("agree", "collected differently"), ("step", "did not all pass"),
])
def test_a_receipt_that_differs_makes_the_pair_unfinished_and_names_how(how, said):
    request = request_of()

    pair = pair_of(request, part_data(request, "1/2"), _differ(request, "2/2", how))

    assert pair.state == cloud_check.UNFINISHED
    assert any(said in one for one in pair.why), pair.why


def test_a_pair_whose_packages_are_not_the_request_s_pick_is_unfinished():
    request = request_of(pick=["launcher", "ui", "rounds"])

    pair = pair_of(request, part_data(request, "1/2"), part_data(request, "2/2"))

    assert pair.state == cloud_check.UNFINISHED
    assert "not the request's pick" in pair.why[0]


def test_an_equal_browser_omission_is_allowed():
    request = request_of()
    first, second = part_data(request, "1/2"), part_data(request, "2/2")
    for data in (first, second):
        data["receipt"]["sessions"][1]["browser"] = "left out"

    assert pair_of(request, first, second).state == cloud_check.GREEN


def test_the_ordinary_rules_apply_after_the_coverage_rule():
    request = request_of()
    flaky = part_data(request, "1/2", exit=1, flaky=["t::flaky"])

    assert pair_of(request, flaky, part_data(request, "2/2")).state == cloud_check.GREEN
    bus = part_data(request, "2/2", exit=1, environment_failures=[
        {"id": "t::bus", "kind": "no-system-bus", "rerun": "failed"}])
    pair = pair_of(request, part_data(request, "1/2"), bus)
    assert pair.state == cloud_check.RED and "t::bus" in pair.why[0]


# -- the record --------------------------------------------------------------------------------

def part_push(tree, repo, tmp_path, bare, path: Path | None, branch: str,  # noqa: F811
              data: dict, *, seeded: bool = False) -> str:
    """What a part's session pushes: the seed (the tip's tree on the tip), unless the
    branch is `seeded` already, its send recorded in the round's log at `path` as the
    sender records one, and on top of it the part's file alone."""
    from test_check_in_cloud import lane_push

    if not seeded:
        sent(path, branch, lane_push(tree, branch))
    clone = tmp_path / f"part-{len(list(tmp_path.glob('part-*')))}"
    repo.git("clone", "-q", "--branch", branch, str(bare), str(clone))
    session_repo = type(repo)(clone)
    (clone / cloud_split.PART_FILE).write_text(json.dumps(data))
    session_repo.git("add", "-A")
    session_repo.git("-c", "user.name=s", "-c", "user.email=s@example.test", "commit",
                     "-q", "-m", "cloud check part [skip ci]")
    session_repo.git("push", "-q", "origin", f"HEAD:{branch}")
    return session_repo.rev()


def sent(path: Path, branch: str, commit: str) -> dict:
    """Record in the round's log at `path` that `commit` was sent to the part's `branch`
    of the newest split request, as the sender's `check.sending` does."""
    asked = [one for one in log.read_round(path)
             if one["type"] == cloud_check.SPLIT_REQUESTED][-1]
    return log.append(path, "check.sending", {
        "stage": asked["stage"], "commit": asked["commit"],
        "merge_base": asked["merge_base"], "branch": branch, "push_commit": commit},
        by="coder")


def seeds(path: Path, asked: dict, part: dict) -> set[str]:
    return cloud_split.seeds_of(fold(path), asked, part)


def outcomes(path: Path) -> list[dict]:
    return [one for one in log.read_round(path)
            if one["type"] in (checking.RAN, cloud_check.UNFINISHED_EVENT)]


def test_intake_of_a_good_pair_records_one_green_check_ran_for_two_waiters(
        made, configure, repo, tmp_path):  # noqa: F811 -- fixtures
    path, tree, bare = made()
    asked = split_request(path, tree.rev(), repo.rev("main"))
    [one, two] = asked["parts"]
    heads = [part_push(tree, repo, tmp_path, bare, path, one["branch"], part_data(asked, "1/2")),
             part_push(tree, repo, tmp_path, bare, path, two["branch"], part_data(asked, "2/2"))]

    done = ask()
    again = ask()

    [ran] = outcomes(path)
    assert (ran["type"], ran["exit_code"], ran["by"], ran["branch"], ran["result_commit"]) == (
        checking.RAN, 0, checking.BY_CLOUD, asked["branch"], heads[0])
    assert [(row["request"], row["part"], row["result_commit"], row["status"])
            for row in ran["parts"]] == [(asked["n"], "1/2", heads[0], cloud_split.READ),
                                         (asked["n"], "2/2", heads[1], cloud_split.READ)]
    assert (done.state, done.passed) == (cloud_check.GREEN, True)
    assert (again.state, again.already) == (cloud_check.GREEN, True)
    state = fold(path)
    assert cloud_check.open_request(state, "B1") is None
    assert cloud_check.why_not(state, "B1", tip=tree.rev()) is None


def test_a_pair_with_a_part_missing_records_nothing_until_its_deadline(
        made, configure, repo, tmp_path, monkeypatch):  # noqa: F811 -- fixtures
    path, tree, bare = made()
    asked = split_request(path, tree.rev(), repo.rev("main"))
    part_push(tree, repo, tmp_path, bare, path, asked["parts"][0]["branch"],
              part_data(asked, "1/2"))

    waiting = ask()

    assert waiting.state == cloud_check.PENDING and "2/2 has no result" in waiting.why[0]
    assert outcomes(path) == []
    monkeypatch.setattr(cloud_check, "_now", lambda: 4_102_444_800.0 + 1)
    late = ask()

    [cut] = outcomes(path)
    assert (late.state, cut["type"], cut["cause"], cut["branch"]) == (
        cloud_check.UNFINISHED, cloud_check.UNFINISHED_EVENT, cloud_check.DEAD,
        asked["branch"])
    assert [row["status"] for row in cut["parts"]] == [cloud_split.READ,
                                                        cloud_split.MISSING]
    assert cloud_check.unfinished(fold(path), "B1")["n"] == cut["n"]


def test_red_with_the_peer_missing_is_recorded_once_as_the_check(
        made, configure, repo, tmp_path):  # noqa: F811 -- fixtures
    path, tree, bare = made()
    asked = split_request(path, tree.rev(), repo.rev("main"))
    part_push(tree, repo, tmp_path, bare, path, asked["parts"][1]["branch"],
              part_data(asked, "2/2", exit=1, failed_ids=["t::broken"],
                        packages={"launcher": "failed", "ui": "passed"}))

    done = ask()

    [ran] = outcomes(path)
    assert (done.state, ran["exit_code"], ran["failed_ids"]) == (
        cloud_check.RED, 1, ["t::broken"])
    assert [row["status"] for row in ran["parts"]] == [cloud_split.MISSING, cloud_check.RED]


def test_a_read_git_can_t_make_records_nothing_and_the_retry_records_once(
        made, configure, repo, tmp_path, monkeypatch):  # noqa: F811 -- fixtures
    path, tree, bare = made()
    asked = split_request(path, tree.rev(), repo.rev("main"))
    for one in asked["parts"]:
        part_push(tree, repo, tmp_path, bare, path, one["branch"], part_data(asked, one["part"]))
    calls = []
    real = cloud_split.read_part

    def flaky_read(*args, **kwargs):
        calls.append(args[2]["part"])
        if len(calls) == 2:
            raise cloud_check.ReadFailed(["git", "fetch"], "no answer")
        return real(*args, **kwargs)

    monkeypatch.setattr(cloud_split, "read_part", flaky_read)
    with pytest.raises(Refused):
        ask()
    assert outcomes(path) == []

    assert ask().state == cloud_check.GREEN
    assert len(outcomes(path)) == 1


def test_an_older_rounds_reads_the_outcome_with_parts_as_an_ordinary_check(
        made, configure, repo, tmp_path, monkeypatch):  # noqa: F811 -- fixtures
    path, tree, bare = made()
    asked = split_request(path, tree.rev(), repo.rev("main"))
    for one in asked["parts"]:
        part_push(tree, repo, tmp_path, bare, path, one["branch"], part_data(asked, one["part"]))
    ask()
    older = types.EventType(checking.RAN, tuple(
        one for one in types.TYPES[checking.RAN].fields if one != "parts"))
    monkeypatch.setitem(types.TYPES, checking.RAN, older)
    monkeypatch.delitem(states._HANDLERS, cloud_check.SPLIT_REQUESTED)
    monkeypatch.setattr(cloud_check, "REQUEST_TYPES", (cloud_check.REQUESTED,))

    state = fold(path)

    decides = checking.deciding(state, "B1", tip=tree.rev())
    assert (decides["exit_code"], decides["by"]) == (0, checking.BY_CLOUD)
    assert cloud_check.why_not(state, "B1", tip=tree.rev()) is None


# -- reading a part's branch by its commit id ------------------------------------------------

def test_two_readers_of_different_parts_in_one_worktree_each_read_their_own_part(
        made, configure, repo, tmp_path, monkeypatch):  # noqa: F811 -- fixtures
    path, tree, bare = made()
    asked = split_request(path, tree.rev(), repo.rev("main"))
    [one, two] = asked["parts"]
    heads = [part_push(tree, repo, tmp_path, bare, path, one["branch"], part_data(asked, "1/2")),
             part_push(tree, repo, tmp_path, bare, path, two["branch"], part_data(asked, "2/2"))]
    real, second = cloud_check._git, []

    def git(argv, cwd, **options):
        answer = real(argv, cwd, **options)
        if "fetch" in argv and argv[-1] == f"refs/heads/{one['branch']}" and not second:
            # The second waiter's fetch lands between the first's fetch and its read.
            second.append(cloud_split.read_part(tree.root, asked, two, remote="origin",
                                                        seeds=seeds(path, asked, two)))
        return answer

    monkeypatch.setattr(cloud_check, "_git", git)
    first = cloud_split.read_part(tree.root, asked, one, remote="origin",
                                  seeds=seeds(path, asked, one))

    assert len(second) == 1
    assert (first.state, first.head, first.data["part"]) == (cloud_check.RESULT, heads[0],
                                                             "1/2")
    assert (second[0].state, second[0].head, second[0].data["part"]) == (
        cloud_check.RESULT, heads[1], "2/2")
    assert not (tree.root / ".git" / "FETCH_HEAD").exists()


def test_a_branch_that_moves_between_its_listing_and_its_fetch_reads_pending_then_its_result(
        made, configure, repo, tmp_path, monkeypatch):  # noqa: F811 -- fixtures
    from test_check_in_cloud import lane_push

    path, tree, bare = made()
    asked = split_request(path, tree.rev(), repo.rev("main"))
    one = asked["parts"][0]
    seed = lane_push(tree, one["branch"])
    sent(path, one["branch"], seed)
    real, moved = cloud_check._git, []

    def git(argv, cwd, **options):
        answer = real(argv, cwd, **options)
        if "ls-remote" in argv and not moved:
            moved.append(part_push(tree, repo, tmp_path, bare, path, one["branch"],
                                   part_data(asked, "1/2"), seeded=True))
        return answer

    monkeypatch.setattr(cloud_check, "_git", git)
    before = cloud_split.read_part(tree.root, asked, one, remote="origin",
                                  seeds=seeds(path, asked, one))
    after = cloud_split.read_part(tree.root, asked, one, remote="origin",
                                  seeds=seeds(path, asked, one))

    assert (before.state, before.head) == (cloud_check.PENDING, seed)
    assert (after.state, after.head) == (cloud_check.RESULT, moved[0])


def test_a_head_the_fetch_did_not_bring_is_a_failed_read_never_unusable(
        made, configure, repo, tmp_path, monkeypatch):  # noqa: F811 -- fixtures
    path, tree, bare = made()
    asked = split_request(path, tree.rev(), repo.rev("main"))
    one = asked["parts"][0]
    part_push(tree, repo, tmp_path, bare, path, one["branch"], part_data(asked, "1/2"))
    real = cloud_check._git

    def git(argv, cwd, **options):
        if "fetch" in argv:
            return 0, ""
        return real(argv, cwd, **options)

    monkeypatch.setattr(cloud_check, "_git", git)
    with pytest.raises(cloud_check.ReadFailed, match="not in the repo"):
        cloud_split.read_part(tree.root, asked, one, remote="origin",
                                  seeds=seeds(path, asked, one))


# -- what a pair must hold before it is green ---------------------------------------------

def _both(request: dict, change) -> tuple[dict, dict]:
    first, second = part_data(request, "1/2"), part_data(request, "2/2")
    for data in (first, second):
        change(data)
    return first, second


def _no_sessions(data: dict) -> None:
    data["receipt"]["sessions"] = []


def _no_suite_of_ui(data: dict) -> None:
    data["receipt"]["sessions"] = [one for one in data["receipt"]["sessions"]
                                   if one["package"] != "ui"]


def _no_outcome_of_ui(data: dict) -> None:
    del data["packages"]["ui"]


def _a_session_ended_one(data: dict) -> None:
    data["receipt"]["sessions"][0]["exit"] = 1


def _a_suite_not_picked(data: dict) -> None:
    data["receipt"]["sessions"].append(session("rounds", "suite", 2, data["part"]))


@pytest.mark.parametrize("change, said", [
    (_no_sessions, "lists no session"),
    (_no_suite_of_ui, "lists 0 suite sessions of ui, not one"),
    (_no_outcome_of_ui, "names no outcome of ui"),
    (_a_session_ended_one, "names no failed or rerun test"),
    (_a_suite_not_picked, "runs the suite of rounds, which it did not pick"),
])
def test_a_pair_that_does_not_hold_its_plan_is_never_green(change, said):
    request = request_of()

    pair = pair_of(request, *_both(request, change))

    assert pair.state == cloud_check.UNFINISHED
    assert any(said in one for one in pair.why), pair.why


def test_parts_that_ran_other_common_steps_are_unfinished():
    request = request_of()
    first, second = part_data(request, "1/2"), part_data(request, "2/2")
    del second["receipt"]["steps"]["sync"]

    pair = pair_of(request, first, second)

    assert pair.state == cloud_check.UNFINISHED
    assert any("ran other common steps" in one for one in pair.why), pair.why


def test_an_empty_list_of_common_steps_is_never_green():
    request = request_of()

    pair = pair_of(request, *_both(request, lambda data: data["receipt"].update(steps={})))

    assert pair.state == cloud_check.UNFINISHED
    assert any("names no common step" in one for one in pair.why), pair.why


def test_a_session_that_ended_one_with_a_rerun_named_stays_green():
    request = request_of()

    def rerun(data: dict) -> None:
        _a_session_ended_one(data)
        data.update(exit=1, flaky=[f"t::flaky-{data['part']}"])

    assert pair_of(request, *_both(request, rerun)).state == cloud_check.GREEN


@pytest.mark.parametrize("where, value", [
    ("selector", ["part", "1/2"]), ("selector", "1/2"), ("sessions", {"a": 1}),
    ("sessions", ["not a table"]), ("steps", ["lock"]), ("steps", {"lock": 0}),
    ("packages", "launcher"), ("packages", [1, 2]),
])
def test_a_receipt_of_another_shape_is_unusable_and_never_raises(where, value):
    request = request_of()
    second = part_data(request, "2/2")
    if where == "selector":
        second["receipt"]["sessions"][0]["selector"] = value
    else:
        second["receipt"][where] = value

    pair = pair_of(request, part_data(request, "1/2"), second)

    assert pair.state == cloud_check.UNFINISHED
    assert [row["status"] for row in pair.parts] == [cloud_split.READ,
                                                     cloud_check.UNUSABLE]


def _red_but(request: dict, how: str) -> dict:
    red = part_data(request, "1/2", exit=1, failed_ids=["t::broken"],
                    packages={"launcher": "failed", "ui": "passed"})
    if how == "file part":
        red["part"] = "2/2"
    elif how == "request":
        red["request"] = request["n"] + 1
    else:
        red["receipt"][how] = {"tip": "c" * 40, "base": "c" * 40, "part": "2/2",
                               "format": 2}[how]
    return red


@pytest.mark.parametrize("how", ["tip", "base", "part", "format", "file part", "request"])
def test_red_of_a_receipt_that_is_not_the_part_s_decides_nothing(how):
    request = request_of()

    pair = pair_of(request, _red_but(request, how), None)

    assert pair.state == cloud_check.PENDING
    assert [row["status"] for row in pair.parts] == [cloud_check.UNUSABLE,
                                                     cloud_split.MISSING]


def test_a_cut_part_waits_for_its_missing_peer_whose_red_decides_the_pair():
    request = request_of(deadline="2001-09-09T01:46:40Z")
    cut = part_data(request, "1/2", exit=124, packages={})
    red = part_data(request, "2/2", exit=1, failed_ids=["t::broken"],
                    packages={"launcher": "failed", "ui": "passed"})

    waiting = pair_of(request, cut, None, now_s=NOW_S - 1)
    decided = pair_of(request, cut, red, now_s=NOW_S - 1)
    late = pair_of(request, cut, None, now_s=NOW_S + 1)

    assert waiting.state == cloud_check.PENDING
    assert (decided.state, decided.data["failed_ids"]) == (cloud_check.RED, ["t::broken"])
    assert decided.result_commit == "2" * 40
    assert (late.state, late.cause) == (cloud_check.UNFINISHED, cloud_check.DEAD)
    assert any("1/2" in one for one in late.why) and any("2/2" in one for one in late.why)


def test_an_unusable_part_waits_for_its_missing_peer_too():
    request = request_of()
    reads = {"1/2": cloud_check.Read(cloud_check.UNUSABLE, "1" * 40, ("other code",)),
             "2/2": cloud_check.Read(cloud_check.PENDING)}

    pair = cloud_split.judge(request, reads, now_s=NOW_S)

    assert pair.state == cloud_check.PENDING and "other code" in pair.why[-1]


def unsupported_part(request: dict, part: str) -> dict:
    return {"format": 1, "request": request["n"], "part": part,
            cloud_split.UNSUPPORTED_KEY: "error: unrecognized arguments: --part --receipt"}


def test_a_part_whose_command_takes_no_parts_ends_the_pair_at_once_and_says_so():
    request = request_of()

    alone = pair_of(request, unsupported_part(request, "1/2"), None)
    both = pair_of(request, unsupported_part(request, "1/2"),
                   unsupported_part(request, "2/2"))

    for pair in (alone, both):
        assert (pair.state, pair.cause) == (cloud_check.UNFINISHED, cloud_check.UNFINISHED)
        assert "takes no parts at this tip" in pair.why[0]
        assert "unrecognized arguments" in pair.why[0]
    assert [row["status"] for row in cloud_split.outcome_parts(alone, request)] == [
        cloud_split.UNSUPPORTED, cloud_split.MISSING]


def test_a_mark_of_another_request_is_unusable_and_waits():
    request = request_of()
    mark = {**unsupported_part(request, "1/2"), "request": request["n"] + 1}

    assert pair_of(request, mark, None).state == cloud_check.PENDING


def test_a_red_peer_is_red_beside_a_part_that_takes_no_parts():
    request = request_of()
    red = part_data(request, "2/2", exit=1, failed_ids=["t::broken"],
                    packages={"launcher": "failed", "ui": "passed"})

    assert pair_of(request, unsupported_part(request, "1/2"), red).state == cloud_check.RED


# -- the commit a part's result stands on --------------------------------------------------

def test_a_result_on_a_same_tree_commit_that_was_not_sent_is_never_green(
        made, configure, repo, tmp_path):  # noqa: F811 -- fixtures
    path, tree, bare = made()
    asked = split_request(path, tree.rev(), repo.rev("main"))
    [one, two] = asked["parts"]
    part_push(tree, repo, tmp_path, bare, path, two["branch"], part_data(asked, "2/2"))
    tip = tree.rev()
    sent(path, one["branch"], tree.git("commit-tree", f"{tip}^{{tree}}", "-p", tip, "-m",
                                       f"cloud check of {tip} [skip ci]"))
    other = tree.git("commit-tree", f"{tip}^{{tree}}", "-m", "same tree, other history")
    tree.git("push", "-q", "origin", f"{other}:refs/heads/{one['branch']}")
    part_push(tree, repo, tmp_path, bare, path, one["branch"], part_data(asked, "1/2"),
              seeded=True)

    done = ask()

    [cut] = outcomes(path)
    assert (done.state, cut["type"]) == (cloud_check.UNFINISHED,
                                         cloud_check.UNFINISHED_EVENT)
    assert [row["status"] for row in cut["parts"]] == [cloud_check.UNUSABLE,
                                                        cloud_split.READ]
    assert "is not the commit sent to" in cut["parts"][0]["reason"]


def test_a_result_with_no_send_on_record_is_unusable(
        made, configure, repo, tmp_path):  # noqa: F811 -- fixtures
    from test_check_in_cloud import lane_push

    path, tree, bare = made()
    asked = split_request(path, tree.rev(), repo.rev("main"))
    one = asked["parts"][0]
    lane_push(tree, one["branch"])
    part_push(tree, repo, tmp_path, bare, None, one["branch"], part_data(asked, "1/2"),
              seeded=True)

    read = cloud_split.read_part(tree.root, asked, one, remote="origin",
                                 seeds=seeds(path, asked, one))

    assert read.state == cloud_check.UNUSABLE
    assert "nothing sent is on record" in read.why[0]


# -- where the outcome of a pair is read ---------------------------------------------------

def test_the_read_line_and_show_name_the_part_s_file_and_branch(
        made, configure, repo, tmp_path, capsys):  # noqa: F811 -- fixtures
    from moxi_rounds import showing
    from moxi_rounds.cli import main

    path, tree, bare = made()
    asked = split_request(path, tree.rev(), repo.rev("main"))
    [one, two] = asked["parts"]
    heads = [part_push(tree, repo, tmp_path, bare, path, one["branch"],
                       part_data(asked, "1/2")),
             part_push(tree, repo, tmp_path, bare, path, two["branch"],
                       part_data(asked, "2/2"))]
    capsys.readouterr()

    assert main(["check", ROUND, "B1"]) == 0

    said = capsys.readouterr().out
    assert (f"read: {cloud_split.PART_FILE} of part 1/2 on {one['branch']} at "
            f"{heads[0][:12]}") in said
    assert f"{cloud_check.RESULT_FILE} at" not in said
    [ran] = outcomes(path)
    assert showing._run_source(ran) == (
        f"result {heads[0][:12]} on {one['branch']} (part 1/2 of {asked['branch']}) in a "
        "cloud session")


def test_an_ordinary_outcome_is_still_read_on_its_own_branch():
    ran = {"by": checking.BY_CLOUD, "branch": "cc-b1", "result_commit": "1" * 40}

    assert cloud_split.result_place(ran) == (cloud_check.RESULT_FILE, "cc-b1", None)


def test_a_pair_that_ended_for_a_part_that_takes_no_parts_or_is_gone_is_no_cut_of_a_place():
    def cut(status: str) -> dict:
        return {"parts": [{"status": cloud_split.READ}, {"status": status}]}

    assert not cloud_split.counts_as_cut(cut(cloud_split.UNSUPPORTED))
    assert not cloud_split.counts_as_cut(cut(cloud_split.GONE))
    assert cloud_split.counts_as_cut(cut(cloud_split.MISSING))
    assert cloud_split.counts_as_cut({"cause": cloud_check.DEAD})


def test_gone_parts_end_the_pair_at_once_unless_a_peer_may_still_bring_a_red():
    request = request_of()
    gone = {"1/2": "its start was refused"}
    red = part_data(request, "2/2", exit=1, failed_ids=["t::broken"],
                    packages={"launcher": "failed", "ui": "passed"})

    alone = cloud_split.judge(request, {"1/2": cloud_check.Read(cloud_check.PENDING),
                                        "2/2": got(part_data(request, "2/2"), "2" * 40)},
                              now_s=NOW_S, gone=gone)
    waiting = cloud_split.judge(request, {"1/2": cloud_check.Read(cloud_check.PENDING),
                                          "2/2": cloud_check.Read(cloud_check.PENDING)},
                                now_s=NOW_S, gone=gone)
    decided = cloud_split.judge(request, {"1/2": cloud_check.Read(cloud_check.PENDING),
                                          "2/2": got(red, "2" * 40)}, now_s=NOW_S, gone=gone)

    assert (alone.state, [row["status"] for row in alone.parts]) == (
        cloud_check.UNFINISHED, [cloud_split.GONE, cloud_split.READ])
    assert "its start was refused" in alone.why[0]
    assert waiting.state == cloud_check.PENDING
    assert decided.state == cloud_check.RED

