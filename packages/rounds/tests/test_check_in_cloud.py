"""A queue project's check in a cloud session (`check_by = "cloud"`): the setting and its
refusals, the request and its listing, the read of a result from the request's branch
and the green rule, a fresh request, the wait, the check step reading the result, and
no pre-check for such a build."""

from __future__ import annotations

import json
import shlex
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest
from moxi.config import ConfigError
from quiet_kit import comes_with_the_place, update  # noqa: F401 -- a fixture
from test_check_by_ci import made, marker_command  # noqa: F401 -- fixture
from test_ci import bare_remote  # noqa: F401 -- used by the made fixture
from test_gitreads import ODD_NAME, with_files
from test_queue_join import no_lander_process, repo  # noqa: F401 -- fixtures

from moxi_rounds import (checking, cloud_check, commission_block, log, prechecking,
                         queue_count, quiet, settings, showing, step_launch, steps)
from moxi_rounds import state as states
from moxi_rounds.errors import BadArgument

ROUND = "proj-a/a-round"
PY = sys.executable
CHECK = 'check = { command = "make check", scoped = "make check --base {base}" }\n'


@pytest.fixture
def configure(write_config, tmp_path):
    """A queue project checked in a cloud session, whose scoped check writes a marker
    file when it runs."""
    full = shlex.join([PY, "-c", "print('full ran')"])
    scoped = marker_command(tmp_path / "scoped-ran", "--base", "{base}")
    write_config(f'[projects.proj-a]\nland = "queue"\ncheck_by = "cloud"\n'
                 f"check = {{ command = {json.dumps(full)}, "
                 f"scoped = {json.dumps(scoped)}, precheck = \"false\", "
                 f'precheck_run = "false", settings = "false" }}\n')


def events(path: Path, kind: str) -> list[dict]:
    return [one for one in log.read_round(path) if one["type"] == kind]


def check_step(path: Path) -> steps.Step:
    state = states.fold(log.read_round(path))
    seen = checking.seen_of(state, ROUND, settings=settings.load())
    return steps.one(state, "check", "B1", name=ROUND, seen=seen)


def ask() -> cloud_check.CloudChecked:
    return checking.check(ROUND, "B1", by="coder")


def lane_push(tree, branch: str) -> str:
    """What a lane pushes: a commit whose parent is the tip and whose tree is the tip's."""
    tip = tree.rev()
    code = tree.git("commit-tree", f"{tip}^{{tree}}", "-p", tip, "-m",
                    f"cloud check of {tip} [skip ci]")
    tree.git("push", "-q", "origin", f"{code}:refs/heads/{branch}")
    return code


def session_push(repo, tmp_path, bare, branch, data, *, more: str | None = None,  # noqa: F811
                 message: str = "cloud check result [skip ci]") -> str:
    """What a cloud session pushes: the result file on top of the lane's commit, with
    `more` a second file it changes too."""
    clone = tmp_path / f"session-{len(list(tmp_path.glob('session-*')))}"
    repo.git("clone", "-q", "--branch", branch, str(bare), str(clone))
    session = type(repo)(clone)
    (clone / cloud_check.RESULT_FILE).write_text(json.dumps(data))
    if more is not None:
        (clone / more).write_text("changed")
    session.git("add", "-A")
    session.git("-c", "user.name=s", "-c", "user.email=s@example.test", "commit", "-q",
                "-m", message)
    session.git("push", "-q", "origin", f"HEAD:{branch}")
    return session.rev()


def result(tree, repo, **fields) -> dict:  # noqa: F811 -- repo is a fixture
    return {"tip": tree.rev(), "base": repo.rev("main"), "command": "check", "exit": 0,
            "packages": {"rounds": "passed"}, "failed_ids": [], "flaky": [],
            "environment_failures": [], **fields}


# -- the setting -------------------------------------------------------------------------

def test_check_by_cloud_reads_with_the_cloud_check_defaults(write_config):
    write_config(f'[projects.proj-a]\nland = "queue"\ncheck_by = "cloud"\n{CHECK}')
    read = settings.load()

    assert checking.by_cloud(read, "proj-a") and not checking.by_ci(read, "proj-a")
    assert settings.cloud_check(read, "proj-a") == {
        "branch": "claude/cloud-check-{slug}-{stage}-{tip8}", "wait_s": 4500,
        "full_wait_s": 1800, "remote": "origin", "packages_max": 0, "not_packages": (),
        "start": "", "at_once": 2, "push_env": {}}


@pytest.mark.parametrize("table, key, said", [
    (f'check_by = "cloud"\n{CHECK}', "check_by", 'whose land is not "queue"'),
    (f'land = "queue"\n{CHECK}cloud_check = {{ wait_s = 60 }}\n', "cloud_check",
     "check_by is not"),
    (f'land = "queue"\ncheck_by = "cloud"\n{CHECK}cloud_check = {{ lane = "x" }}\n',
     "cloud_check.lane", "not a key"),
    (f'land = "queue"\ncheck_by = "cloud"\n{CHECK}cloud_check = {{ branch = "c/{{slug}}" }}\n',
     "cloud_check.branch", "no {tip8}"),
    (f'land = "queue"\ncheck_by = "cloud"\n{CHECK}'
     'cloud_check = { branch = "c/{tip8}-{who}" }\n', "cloud_check.branch", "names who"),
    (f'land = "queue"\ncheck_by = "cloud"\n{CHECK}'
     'cloud_check = { branch = "ci/{tip8}" }\n', "cloud_check.branch", "another workflow"),
    (f'land = "queue"\ncheck_by = "cloud"\n{CHECK}cloud_check = {{ wait_s = 0 }}\n',
     "cloud_check.wait_s", "above 0"),
    *((f'land = "queue"\ncheck_by = "cloud"\n{CHECK}cloud_check = {{ packages_max = '
       f'{bad} }}\n', "cloud_check.packages_max", "0 or more")
      for bad in ("-1", "true", "1.5", '"3"')),
    *((f'land = "queue"\ncheck_by = "cloud"\n{CHECK}cloud_check = {{ not_packages = '
       f'{bad} }}\n', "cloud_check.not_packages", "list of packages")
      for bad in ('"core"', "[1]", '[""]')),
    *((f'land = "queue"\ncheck_by = "cloud"\n{CHECK}cloud_check = {{ {key} = {bad} }}\n',
       f"cloud_check.{key}", said)
      for key, bad, said in (
          ("start", "1", "task's name"), ("start", "true", "task's name"),
          ("at_once", "0", "1 or more"), ("at_once", "true", "1 or more"),
          ("at_once", "2.0", "1 or more"), ("at_once", '"2"', "1 or more"),
          ("full_wait_s", "-1", "0 or more"), ("full_wait_s", "true", "0 or more"),
          ("full_wait_s", '"30"', "0 or more"),
          ("push_env", '"A=b"', "environment variables"),
          ("push_env", "{ A = 1 }", "environment variables"),
          ("push_env", '{ "A=B" = "c" }', "environment variables"),
          ("push_env", '{ "" = "c" }', "environment variables"))),
])
def test_the_config_check_refuses_a_check_in_the_cloud_it_can_t_read(table, key, said):
    with pytest.raises(ConfigError) as caught:
        settings.check_text(f"[projects.proj-a]\n{table}")

    assert key in str(caught.value) and said in str(caught.value)


@pytest.mark.parametrize("bad", ["-0.5", "false", '"1800"'])
def test_a_full_wait_s_that_is_no_number_of_seconds_is_refused_with_its_fix(bad):
    with pytest.raises(ConfigError) as caught:
        settings.check_text(f'[projects.proj-a]\nland = "queue"\ncheck_by = "cloud"\n{CHECK}'
                            f"cloud_check = {{ full_wait_s = {bad} }}\n")

    assert "cloud_check.full_wait_s" in str(caught.value)
    assert "1800 by default, 0 to ask them at once" in str(caught.value)


@pytest.mark.parametrize("given", ["0", "0.0", "30", "2.5"])
def test_a_full_wait_s_of_0_or_more_is_read(write_config, given):
    write_config(f'[projects.proj-a]\nland = "queue"\ncheck_by = "cloud"\n{CHECK}'
                 f"cloud_check = {{ full_wait_s = {given} }}\n")

    assert settings.cloud_check(settings.load(), "proj-a")["full_wait_s"] == float(given)


def test_the_branch_is_filled_in_and_counts_its_runs():
    template = settings.CLOUD_CHECK_KEYS["branch"]
    tip = "0123456789abcdef" * 2 + "01234567"

    assert cloud_check.branch_of(template, name=ROUND, stage="B3", tip=tip) == (
        "claude/cloud-check-a-round-b3-01234567")
    assert cloud_check.branch_of(template, name=ROUND, stage="B3", tip=tip, n=2) == (
        "claude/cloud-check-a-round-b3-01234567-r2")


# -- asking, and the listing ---------------------------------------------------------------

def test_a_check_asks_records_the_request_and_lists_it_open(
        made, configure, repo, tmp_path):  # noqa: F811 -- fixtures
    path, tree, _bare = made()

    done = ask()

    branch = f"claude/cloud-check-a-round-b1-{tree.rev()[:8]}"
    [request] = events(path, cloud_check.REQUESTED)
    assert (request["commit"], request["merge_base"], request["branch"]) == (
        tree.rev(), repo.rev("main"), branch)
    assert (done.state, done.passed, done.branch) == (cloud_check.ASKED, False, branch)
    assert not (tmp_path / "scoped-ran").exists()
    assert events(path, checking.RAN) == []
    [listed] = cloud_check.every_open_request()["requests"]
    assert (listed["round"], listed["stage"], listed["tip"], listed["branch"]) == (
        ROUND, "B1", tree.rev(), branch)
    [build] = showing.data(showing.show(ROUND, refresh=False))["builds"]
    assert build["check_request"]["branch"] == branch
    assert check_step(path).owes == (
        f"in the cloud: the check asked at {tree.rev()[:12]} on {branch} has no result on "
        "record yet",)


def test_a_read_before_the_lane_or_the_session_pushed_is_pending(
        made, configure, repo):  # noqa: F811 -- fixtures
    path, tree, _bare = made()
    branch = ask().branch

    assert ask().state == cloud_check.PENDING
    lane_push(tree, branch)
    again = ask()

    assert (again.state, again.passed) == (cloud_check.PENDING, False)
    assert "no result yet" in again.why[0]
    assert len(events(path, cloud_check.REQUESTED)) == 1
    assert events(path, checking.RAN) == []


# -- a check that didn't run to its end --------------------------------------------------------

def rerun(said: str) -> list[dict]:
    return [{"id": "t::bus", "kind": "no-system-bus", "why": "no bus", "rerun": said}]


@pytest.mark.parametrize("fields, unfinished", [
    ({"exit": 2, "notes": "tree mismatch"}, True),
    ({"exit": 3, "packages": {}}, True),
    ({"exit": 75, "packages": {"rounds": "not run"}}, True),
    ({"exit": 124, "failed_ids": None}, True),
    ({"exit": 124, "failed_ids": "t::broken"}, True),
    ({"exit": 124, "environment_failures": rerun("failed")}, True),
    ({"exit": 124, "failed_ids": ["t::broken"]}, False),
    ({"exit": None}, True),
    ({"exit": "0"}, True),
    ({"exit": True}, True),
    ({"exit": None, "failed_ids": ["t::broken"]}, False),
    ({"exit": 0, "packages": {}}, True),
    ({"exit": 0, "packages": {}, "failed_ids": ["t::broken"]}, False),
    ({"exit": 1, "packages": None}, True),
    ({"exit": 0, "packages": {"rounds": "failed"}}, False),
    ({"exit": 0, "failed_ids": None}, True),
    ({"exit": 1, "failed_ids": None, "packages": {"rounds": "failed"}}, False),
    ({"exit": 1}, True),
    ({"exit": 1, "packages": {"rounds": "not run"}}, False),
    ({"exit": 1, "environment_failures": rerun("failed")}, False),
    ({"exit": 1, "environment_failures": rerun("not run")}, False),
    ({"exit": 1, "environment_failures": "none"}, True),
    ({"exit": 1, "failed_ids": ["t::broken"]}, False),
    ({"exit": 1, "environment_failures": rerun("passed")}, False),
    ({"exit": 1, "flaky": ["t::flaky"]}, False),
    ({}, False),
])
def test_a_result_that_names_nothing_that_failed_is_unfinished(fields, unfinished):
    data = {"exit": 0, "packages": {"rounds": "passed"}, "failed_ids": [], "flaky": [],
            "environment_failures": [], **fields}

    assert cloud_check.is_unfinished(data) == unfinished
    assert not (unfinished and cloud_check.not_green(data) == [])


def test_a_result_with_no_exit_or_no_failed_list_at_all_is_unfinished():
    assert cloud_check.is_unfinished({"packages": {"rounds": "passed"}, "failed_ids": []})
    assert cloud_check.is_unfinished({"exit": 0, "packages": {"rounds": "passed"}})
    assert cloud_check.is_unfinished({})


def test_the_session_s_notes_are_kept_on_one_line_and_cut_at_their_bound():
    data = {"exit": 124, "packages": {}, "failed_ids": [], "notes": "cut\n by  the bound"}

    assert cloud_check.why_unfinished(data) == (
        "the check exited 124; it names no package it checked; the session's notes: cut "
        "by the bound")
    said = cloud_check.why_unfinished({**data, "notes": "x" * 5000})
    assert said.endswith("x...") and said.count("x") == cloud_check.NOTES_CHARS + 1


def cut_result(tree, repo, tmp_path, bare, branch) -> str:  # noqa: F811
    lane_push(tree, branch)
    return session_push(repo, tmp_path, bare, branch, result(
        tree, repo, exit=124, packages={}, notes="cut by the run's bound"))


def test_an_unfinished_check_ends_its_request_and_leaves_the_step_owed(
        made, configure, repo, tmp_path, capsys):  # noqa: F811 -- fixtures
    from moxi_rounds import api, next_step
    from moxi_rounds.cli import main

    path, tree, bare = made()
    branch = ask().branch
    head = cut_result(tree, repo, tmp_path, bare, branch)
    capsys.readouterr()

    assert main(["check", ROUND, "B1"]) == 1

    said = capsys.readouterr().out
    assert "in a cloud session: unfinished" in said
    assert "the session's notes: cut by the run's bound" in said
    assert (f"next: moxi rounds check {ROUND} B1 --again, then moxi rounds check {ROUND} "
            "B1 --wait") in said
    assert f"or: moxi rounds check {ROUND} B1 --local" in said
    assert events(path, checking.RAN) == []
    [cut] = events(path, cloud_check.UNFINISHED_EVENT)
    assert (cut["stage"], cut["commit"], cut["merge_base"], cut["branch"],
            cut["result_commit"], cut["result_exit"]) == (
        "B1", tree.rev(), repo.rev("main"), branch, head, 124)
    assert "cut by the run's bound" in cut["why"]

    state = states.fold(log.read_round(path))
    assert cloud_check.open_request(state, "B1") is None
    assert cloud_check.every_open_request()["requests"] == []
    assert api.check_requests()["requests"] == []
    step = check_step(path)
    assert step.state == steps.READY
    assert "didn't run to its end" in step.owes[0]
    assert "--again and then --wait" in step.owes[0] and "--local" in step.owes[0]
    group = next(one for one in next_step.read(ROUND)["groups"] if one["step"] == "check")
    assert group["owes"] == list(step.owes)
    assert "asks a cloud session" in group["then"][0]
    shown = showing.show(ROUND, refresh=False)
    [build] = showing.data(shown)["builds"]
    assert (build["check"], build["check_request"]) == (None, None)
    assert build["check_unfinished"]["result_exit"] == 124
    assert "didn't run to its end" in showing.as_text(shown)

    before = ask()
    assert (before.state, before.already, before.passed) == (
        cloud_check.UNFINISHED, True, False)
    assert len(events(path, cloud_check.UNFINISHED_EVENT)) == 1


def test_a_fresh_request_after_an_unfinished_check_is_open_and_can_pass(
        made, configure, repo, tmp_path):  # noqa: F811 -- fixtures
    path, tree, bare = made()
    first = ask().branch
    cut_result(tree, repo, tmp_path, bare, first)
    assert ask().state == cloud_check.UNFINISHED

    fresh = checking.check(ROUND, "B1", by="coder", ask_again=True)

    assert (fresh.state, fresh.branch) == (cloud_check.ASKED, f"{first}-r2")
    [listed] = cloud_check.every_open_request()["requests"]
    assert listed["branch"] == fresh.branch
    assert "no result on record yet" in check_step(path).owes[0]
    [build] = showing.data(showing.show(ROUND, refresh=False))["builds"]
    assert build["check_unfinished"] is None
    lane_push(tree, fresh.branch)
    session_push(repo, tmp_path, bare, fresh.branch, result(tree, repo))
    assert ask().state == cloud_check.GREEN
    assert check_step(path).state == steps.DONE


def test_an_unfinished_check_takes_no_green_away_and_a_local_pass_meets_the_step(
        made, configure, repo, tmp_path):  # noqa: F811 -- fixtures
    path, tree, bare = made()
    first = ask().branch
    lane_push(tree, first)
    session_push(repo, tmp_path, bare, first, result(tree, repo))
    assert ask().state == cloud_check.GREEN
    fresh = checking.check(ROUND, "B1", by="coder", ask_again=True)
    cut_result(tree, repo, tmp_path, bare, fresh.branch)

    assert ask().state == cloud_check.UNFINISHED
    assert check_step(path).state == steps.DONE

    tree.commit("more.txt", "more work")
    cut_result(tree, repo, tmp_path, bare, ask().branch)
    assert ask().state == cloud_check.UNFINISHED
    assert check_step(path).state == steps.READY
    assert checking.check(ROUND, "B1", by="coder", local=True).passed
    assert check_step(path).state == steps.DONE
    [build] = showing.data(showing.show(ROUND, refresh=False))["builds"]
    assert build["check_unfinished"] is None


# -- reading a result ------------------------------------------------------------------------

@pytest.mark.parametrize("fields, state", [
    ({}, cloud_check.GREEN),
    ({"exit": 1, "flaky": ["t::flaky"]}, cloud_check.GREEN),
    ({"exit": 1, "environment_failures": [
        {"id": "t::bus", "kind": "no-system-bus", "why": "no bus", "rerun": "passed"}]},
     cloud_check.GREEN),
    ({"exit": 1, "environment_failures": [
        {"id": "t::bus", "kind": "no-system-bus", "why": "no bus", "rerun": "not run"}]},
     cloud_check.RED),
    ({"exit": 1, "environment_failures": [
        {"id": "t::git", "kind": "old-git", "why": "git 2.43", "rerun": "failed"}]},
     cloud_check.RED),
    ({"exit": 1, "failed_ids": ["t::broken"]}, cloud_check.RED),
    ({"exit": 1, "environment_failures": [{"id": "t::odd", "why": "?", "rerun": "failed"}]},
     cloud_check.RED),
    ({"exit": 124, "failed_ids": ["t::broken"], "notes": "cut"}, cloud_check.RED),
    ({"exit": 1, "packages": {"rounds": "failed"}}, cloud_check.RED),
    ({"exit": 0, "packages": {"rounds": "failed"}}, cloud_check.RED),
])
def test_a_result_is_recorded_green_or_red_by_the_rule(
        made, configure, repo, tmp_path, fields, state):  # noqa: F811 -- fixtures
    path, tree, bare = made()
    branch = ask().branch
    lane_push(tree, branch)
    head = session_push(repo, tmp_path, bare, branch, result(tree, repo, **fields))

    done = ask()

    [ran] = events(path, checking.RAN)
    green = state == cloud_check.GREEN
    assert (done.state, done.passed) == (state, green)
    assert (ran["by"], ran["step"], ran["commit"], ran["exit_code"], ran["branch"],
            ran["result_commit"]) == ("cloud", "check", tree.rev(), 0 if green else 1,
                                      branch, head)
    assert ran["place"] == "cloud" and "argv" not in ran and "declared" not in ran
    assert (check_step(path).state == steps.DONE) == green
    assert cloud_check.every_open_request()["requests"] == []
    again = ask()
    assert (again.state, again.already) == (state, True)
    assert len(events(path, checking.RAN)) == 1


def test_a_red_result_shows_only_the_reasons_that_hold(
        made, configure, repo, tmp_path):  # noqa: F811 -- fixtures
    _path, tree, bare = made()
    branch = ask().branch
    lane_push(tree, branch)
    session_push(repo, tmp_path, bare, branch, result(
        tree, repo, exit=1, packages={"rounds": "failed", "core": "failed"},
        flaky=["packages/rounds/tests/a::t"]))

    done, again = ask(), ask()

    assert (done.state, again.state, again.already) == (cloud_check.RED,) * 2 + (True,)
    for each in (done, again):
        assert each.why == ("the package rounds is 'failed', not 'passed'",
                            "the package core is 'failed', not 'passed'"), each.why


def bus(test_id: str, rerun: str = "passed") -> dict:
    return {"id": test_id, "kind": "no-system-bus", "why": "no bus", "rerun": rerun}


@pytest.mark.parametrize("fields, said", [
    ({"packages": {"rounds": "passed", "moxi": "passed"}}, None),
    ({"exit": 1}, "nothing in flaky or environment_failures accounts for it"),
    ({"exit": 1, "packages": {"rounds": "failed"}}, "the package rounds is 'failed'"),
    ({"exit": 0, "packages": {"rounds": "failed"}}, "the package rounds is 'failed'"),
    ({"exit": 1, "packages": {"rounds": "not run", "moxi": "passed"},
      "flaky": ["packages/moxi/tests/t.py::x"]},
     "the package rounds is 'not run'"),
    ({"exit": 1, "packages": {"rounds": "passed", "moxi": "passed"},
      "flaky": ["packages/rounds/tests/test_a.py::x", "tests/test_b.py::y"]}, None),
    ({"exit": 1, "packages": {"rounds": "passed"},
      "environment_failures": [bus("tests/test_a.py::x")]}, None),
    ({"exit": 1, "packages": {"rounds": "failed"}, "flaky": ["tests/test_a.py::x"]},
     "the package rounds is 'failed'"),
    ({"exit": 1, "packages": {"rounds": "failed"},
      "environment_failures": [bus("tests/test_a.py::x")]},
     "the package rounds is 'failed'"),
    ({"exit": 1, "packages": {"rounds": "failed", "cloud": "passed"},
      "flaky": ["packages/rounds/tests/a.py::t"]}, "the package rounds is 'failed'"),
    ({"exit": 1, "packages": {"rounds": "failed", "moxi": "failed"},
      "flaky": ["packages/rounds/tests/test_a.py::x"],
      "environment_failures": [bus("packages\\moxi\\tests\\test_b.py::y")]},
     "the package moxi is 'failed'"),
    ({"exit": 1, "packages": {"rounds": "passed"},
      "environment_failures": [bus("tests/test_a.py::x", "not run")]},
     "did not pass its rerun"),
    ({"exit": 1, "packages": {"rounds": "failed", "moxi": "passed"},
      "failed_ids": ["tests/test_a.py::x"]}, "1 failed: tests/test_a.py::x"),
])
def test_a_package_not_passed_is_red_and_an_exit_of_one_needs_an_account(fields, said):
    why = cloud_check.not_green({"exit": 0, "packages": {"rounds": "passed"},
                                 "failed_ids": [], "flaky": [],
                                 "environment_failures": [], **fields})

    assert (why == []) == (said is None)
    assert said is None or any(said in line for line in why), why


def test_show_names_a_cloud_result_s_commit_and_branch(
        made, configure, repo, tmp_path):  # noqa: F811 -- fixtures
    _path, tree, bare = made()
    branch = ask().branch
    lane_push(tree, branch)
    head = session_push(repo, tmp_path, bare, branch, result(tree, repo))
    assert ask().state == cloud_check.GREEN

    text = showing.as_text(showing.show(ROUND, refresh=False))

    assert (f"check passed at {tree.rev()[:7]}, result {head[:12]} on {branch} in a cloud "
            "session") in text
    assert "output None" not in text
    [build] = showing.data(showing.show(ROUND, refresh=False))["builds"]
    assert (build["check"]["by"], build["check"]["result_commit"]) == ("cloud", head)


@pytest.mark.parametrize("change, said", [
    ({"more": "work.txt"}, "not CLOUD-CHECK.json alone"),
    ({"message": "cloud check result"}, "no [skip ci]"),
    ({"tip": "f" * 40}, "names the tip"),
])
def test_a_result_of_the_wrong_shape_is_unusable_and_recorded_not(
        made, configure, repo, tmp_path, change, said):  # noqa: F811 -- fixtures
    path, tree, bare = made()
    branch = ask().branch
    lane_push(tree, branch)
    more = {key: change[key] for key in ("more", "message") if key in change}
    data = result(tree, repo, **{key: value for key, value in change.items()
                                 if key not in more})
    session_push(repo, tmp_path, bare, branch, data, **more)

    done = ask()

    assert done.state == cloud_check.UNUSABLE and not done.passed
    assert any(said in line for line in done.why)
    assert events(path, checking.RAN) == []


LONE = "\ud800"


@pytest.mark.parametrize("fields, kind, kept", [
    ({"exit": 124, "notes": f"cut {LONE}"}, cloud_check.UNFINISHED_EVENT,
     lambda one: one["why"].endswith("notes: cut \ufffd")),
    ({"exit": f"x{LONE}"}, cloud_check.UNFINISHED_EVENT,
     lambda one: one["result_exit"] == "x\ufffd" and "x\ufffd" in one["why"]),
    ({"exit": f"x{LONE}", "failed_ids": ["t::x"]}, checking.RAN,
     lambda one: one["result_exit"] == "x\ufffd"),
    ({"exit": 1, "failed_ids": [f"t::{LONE}"]}, checking.RAN,
     lambda one: one["failed_ids"] == ["t::\ufffd"]),
    ({"exit": 1, "flaky": [f"t::{LONE}"]}, checking.RAN,
     lambda one: one["flaky"] == ["t::\ufffd"] and one["exit_code"] == 0),
    ({"packages": {f"p{LONE}": "failed", "p\udfff": "passed", "q": f"n{LONE}"}},
     checking.RAN, lambda one: one["exit_code"] == 1 and one["packages"] == {
         "p\ufffd": "failed", "p\ufffd\ufffd": "passed", "q": "n\ufffd"}),
    *(({"exit": 1, "environment_failures": [
        {"id": "t::bus", "kind": "k", "why": "w", "rerun": "failed", key: f"v{LONE}"}]},
       checking.RAN, lambda one, key=key: one["environment_failures"][0][key] == "v\ufffd")
      for key in ("id", "kind", "why", "rerun")),
    ({"exit": 1, "environment_failures": [f"t::{LONE}"]}, checking.RAN,
     lambda one: one["environment_failures"] == ["t::\ufffd"]),
])
def test_a_character_that_can_t_be_stored_is_replaced_in_every_field_kept(
        made, configure, repo, tmp_path, capsys, fields, kind, kept):  # noqa: F811
    from moxi_rounds.cli import main

    path, tree, bare = made()
    branch = ask().branch
    lane_push(tree, branch)
    session_push(repo, tmp_path, bare, branch, result(tree, repo, **fields))

    main(["check", ROUND, "B1"])

    [one] = events(path, kind)
    assert kept(one), one
    capsys.readouterr().out.encode()
    assert ask().already


def test_a_tip_that_can_t_be_stored_and_a_file_nested_too_deep_are_unusable(
        made, configure, repo, tmp_path, monkeypatch):  # noqa: F811 -- fixtures
    path, tree, bare = made()
    branch = ask().branch
    lane_push(tree, branch)
    session_push(repo, tmp_path, bare, branch, result(tree, repo, tip=f"x{LONE}"))

    done = ask()

    assert done.state == cloud_check.UNUSABLE
    "".join(done.why).encode()

    fresh = checking.check(ROUND, "B1", by="coder", ask_again=True).branch
    lane_push(tree, fresh)
    monkeypatch.setattr(json, "dumps", lambda _data: "[" * 200_000)
    session_push(repo, tmp_path, bare, fresh, {})
    monkeypatch.undo()

    assert ask().state == cloud_check.UNUSABLE
    assert events(path, checking.RAN) == []


def test_a_byte_of_the_result_file_that_is_not_utf_8_is_replaced(
        made, configure, repo, tmp_path, monkeypatch):  # noqa: F811 -- fixtures
    path, tree, bare = made()
    branch = ask().branch
    lane_push(tree, branch)
    monkeypatch.setattr(Path, "write_text", lambda file, text: file.write_bytes(
        text.replace("BYTE", "\xff").encode("latin-1")))
    session_push(repo, tmp_path, bare, branch, result(
        tree, repo, exit=1, failed_ids=["t::BYTE"]))
    monkeypatch.undo()

    assert ask().state == cloud_check.RED
    [ran] = events(path, checking.RAN)
    assert ran["failed_ids"] == ["t::\ufffd"]


def test_a_result_commit_adding_a_file_whose_name_is_not_utf_8_is_unusable_and_names_it(
        made, configure, repo):  # noqa: F811 -- fixtures
    _path, tree, _bare = made()
    branch = ask().branch
    code = lane_push(tree, branch)
    head = with_files(tree, code, {
        cloud_check.RESULT_FILE.encode(): json.dumps(result(tree, repo)).encode(),
        ODD_NAME: b"odd\n"}, message="cloud check result [skip ci]")
    tree.git("push", "-q", "origin", f"{head}:refs/heads/{branch}")

    found = cloud_check.read_result(tree.root, remote="origin", branch=branch,
                                    tip=tree.rev(), base=repo.rev("main"))

    assert found.state == cloud_check.UNUSABLE
    assert found.why == (f"the result commit changes {cloud_check.RESULT_FILE}, "
                         f"caf\\xe9.txt, not {cloud_check.RESULT_FILE} alone",)


def test_a_result_on_other_code_is_unusable(made, configure, repo, tmp_path):  # noqa: F811
    path, tree, bare = made()
    branch = ask().branch
    tree.git("push", "-q", "origin", f"{repo.rev('main')}:refs/heads/{branch}")
    session_push(repo, tmp_path, bare, branch, result(tree, repo))

    done = ask()

    assert done.state == cloud_check.UNUSABLE
    assert any("does not hold the tip's tree" in line for line in done.why)


def test_again_asks_a_fresh_run_on_its_own_branch_after_a_red_result(
        made, configure, repo, tmp_path):  # noqa: F811 -- fixtures
    path, tree, bare = made()
    first = ask().branch
    lane_push(tree, first)
    session_push(repo, tmp_path, bare, first, result(tree, repo, exit=1,
                                                     failed_ids=["t::x"]))
    assert ask().state == cloud_check.RED

    fresh = checking.check(ROUND, "B1", by="coder", ask_again=True)

    assert (fresh.state, fresh.branch) == (cloud_check.ASKED, f"{first}-r2")
    lane_push(tree, fresh.branch)
    session_push(repo, tmp_path, bare, fresh.branch, result(tree, repo))
    assert ask().state == cloud_check.GREEN
    assert check_step(path).state == steps.DONE


@pytest.mark.parametrize("rerun", ["not run", "failed"])
def test_a_sandbox_failure_not_passed_on_rerun_prints_the_local_fix(
        made, configure, repo, tmp_path, capsys, rerun):  # noqa: F811 -- fixtures
    from moxi_rounds.cli import main

    path, tree, bare = made()
    branch = ask().branch
    lane_push(tree, branch)
    session_push(repo, tmp_path, bare, branch, result(tree, repo, exit=1, failed_ids=[],
                 environment_failures=[{"id": "t::bus", "kind": "no-system-bus",
                                        "why": "no bus", "rerun": rerun}]))
    capsys.readouterr()

    assert main(["check", ROUND, "B1"]) == 1

    said = capsys.readouterr().out
    assert "in a cloud session: red" in said
    assert "not run in the cloud: t::bus" in said
    assert f"fix: moxi rounds check {ROUND} B1 --local runs" in said
    assert "--again for a fresh run" not in said
    assert "check --local" in check_step(path).owes[0]


def test_local_runs_the_scoped_check_here_and_meets_the_step(
        made, configure, repo, tmp_path):  # noqa: F811 -- fixtures
    path, tree, _bare = made()

    done = checking.check(ROUND, "B1", by="coder", local=True)

    assert isinstance(done, checking.Ran) and done.passed
    assert (tmp_path / "scoped-ran").read_text() == "ran"
    assert done.argv[-2:] == ("--base", repo.rev("main"))
    [ran] = events(path, checking.RAN)
    assert (ran["commit"], ran.get("by"), ran["place"]) == (tree.rev(), None, "here")
    assert events(path, cloud_check.REQUESTED) == []
    assert check_step(path).state == steps.DONE


@pytest.mark.parametrize("more", [{"full": True}, {"ask_again": True},
                                  {"wait_for_result": True}])
def test_local_is_refused_with_full_again_or_wait(made, configure, more):  # noqa: F811
    made()

    with pytest.raises(BadArgument, match="--local"):
        checking.check(ROUND, "B1", by="coder", local=True, **more)


def test_local_is_refused_for_a_check_that_is_not_in_the_cloud(
        made, configure, write_config, tmp_path):  # noqa: F811 -- fixtures
    made()
    write_config(f'[projects.proj-a]\nland = "queue"\n{CHECK}')

    with pytest.raises(BadArgument, match="check_by") as caught:
        checking.check(ROUND, "B1", by="coder", local=True)

    assert "runs here already" in str(caught.value)
    assert not (tmp_path / "scoped-ran").exists()


def test_wait_reads_again_until_the_result_is_there(
        made, configure, repo, tmp_path, monkeypatch):  # noqa: F811 -- fixtures
    _path, tree, bare = made()
    branch = ask().branch
    lane_push(tree, branch)
    clock = [0.0]
    said: list[str] = []

    def sleep(seconds):
        clock[0] += seconds
        session_push(repo, tmp_path, bare, branch, result(tree, repo))

    monkeypatch.setattr(cloud_check, "_monotonic", lambda: clock[0])
    monkeypatch.setattr(cloud_check, "_sleep", sleep)

    done = checking.check(ROUND, "B1", by="coder", wait_for_result=True, say=said.append)

    assert done.state == cloud_check.GREEN and done.waited_s == cloud_check.POLL_S
    assert len(said) == 1 and branch in said[0]


def failing_reads(monkeypatch, times: int | None) -> list[int]:
    """Make the first `times` reads of a branch fail as git would (every read with None),
    counting each read in the list returned."""
    real, reads = cloud_check.read_result, []

    def read(*args, **kwargs):
        reads.append(1)
        if times is None or len(reads) <= times:
            raise cloud_check.ReadFailed(["git", "fetch"], "could not resolve host")
        return real(*args, **kwargs)

    monkeypatch.setattr(cloud_check, "read_result", read)
    return reads


def test_wait_reads_again_through_a_failed_git_read_and_says_it_once(
        made, configure, repo, tmp_path, monkeypatch):  # noqa: F811 -- fixtures
    _path, tree, bare = made()
    branch = ask().branch
    lane_push(tree, branch)
    clock = [0.0]
    said: list[str] = []
    reads = failing_reads(monkeypatch, 2)

    def sleep(seconds):
        clock[0] += seconds
        if len(reads) == 2:
            session_push(repo, tmp_path, bare, branch, result(tree, repo))

    monkeypatch.setattr(cloud_check, "_monotonic", lambda: clock[0])
    monkeypatch.setattr(cloud_check, "_sleep", sleep)

    done = checking.check(ROUND, "B1", by="coder", wait_for_result=True, say=said.append)

    assert done.state == cloud_check.GREEN and len(reads) == 3
    assert len(said) == 1 and "could not resolve host" in said[0]
    assert "reading it again every 60 s" in said[0]


def test_wait_refuses_a_branch_git_still_can_t_read_when_the_time_runs_out(
        made, configure, monkeypatch):  # noqa: F811 -- fixtures
    from moxi_rounds.errors import Refused

    path, tree, _bare = made()
    branch = ask().branch
    lane_push(tree, branch)
    clock = [0.0]
    said: list[str] = []
    reads = failing_reads(monkeypatch, None)
    monkeypatch.setattr(cloud_check, "_monotonic", lambda: clock[0])
    monkeypatch.setattr(cloud_check, "_sleep", lambda seconds: clock.__setitem__(
        0, clock[0] + seconds))
    real = settings.cloud_check
    monkeypatch.setattr(settings, "cloud_check",
                        lambda read, repo: {**real(read, repo), "wait_s": 200})

    with pytest.raises(Refused, match="could not resolve host"):
        checking.check(ROUND, "B1", by="coder", wait_for_result=True, say=said.append)

    assert len(reads) == 4 and len(said) == 1
    assert events(path, checking.RAN) == []

    with pytest.raises(Refused, match="could not resolve host"):
        checking.check(ROUND, "B1", by="coder")
    assert len(reads) == 5


def test_again_and_wait_are_refused_for_a_check_that_is_not_in_the_cloud(
        made, configure, write_config):  # noqa: F811 -- fixtures
    made()
    write_config(f'[projects.proj-a]\nland = "queue"\n{CHECK}')

    with pytest.raises(BadArgument):
        checking.check(ROUND, "B1", by="coder", ask_again=True)


# -- which builds stay here ------------------------------------------------------------------

@pytest.fixture
def picking(write_config, tmp_path):
    """`picking(pick, **cloud)`: the project of `configure`, whose pick prints `pick` (a
    list), runs the Python `pick` (a text) or is not declared (None), counting each run in
    a file, with `cloud` as its `cloud_check` table. Returns how often the pick ran."""
    ran = tmp_path / "pick-ran"

    def write(pick, **cloud):
        said = pick if isinstance(pick, str) else (
            f"print({json.dumps(json.dumps({'packages': pick}))})")
        command = shlex.join([PY, "-c", f"open({str(ran)!r}, 'a').write('x'); {said}"])
        declared = "" if pick is None else (
            f", pick = {{ command = {json.dumps(command)} }}")
        table = ", ".join(f"{key} = {json.dumps(value)}" for key, value in cloud.items())
        scoped = marker_command(tmp_path / "scoped-ran", "--base", "{base}")
        write_config(f'[projects.proj-a]\nland = "queue"\ncheck_by = "cloud"\n'
                     f"cloud_check = {{ {table} }}\n"
                     f"check = {{ command = \"true\", scoped = {json.dumps(scoped)}"
                     f"{declared} }}\n")
        return lambda: len(ran.read_text()) if ran.exists() else 0

    return write


KEPT = [
    (["a", "b", "c"], {"packages_max": 2}, "holds 3 packages, more than"),
    (["a", "b"], {"not_packages": ["b", "z"]}, "holds b, which cloud_check.not_packages"),
    ([], {}, "holds no package"),
    ([], {"packages_max": 2, "not_packages": ["b"]}, "holds no package"),
]


@pytest.mark.parametrize("how", [
    {}, {"wait_for_result": True}, {"ask_again": True},
    {"ask_again": True, "wait_for_result": True}, {"if_due": True}])
@pytest.mark.parametrize("pick, cloud, why", KEPT)
def test_a_build_its_pick_keeps_here_runs_its_check_here_on_every_path(
        made, configure, picking, repo, tmp_path, pick, cloud, why, how):  # noqa: F811
    path, tree, _bare = made()
    picking(pick, **cloud)
    said: list[str] = []

    done = checking.check(ROUND, "B1", by="coder", say=said.append, **how)

    assert isinstance(done, checking.Ran) and done.passed
    assert done.argv[-2:] == ("--base", repo.rev("main"))
    assert (tmp_path / "scoped-ran").read_text() == "ran"
    assert events(path, cloud_check.REQUESTED) == []
    [ran] = events(path, checking.RAN)
    assert (ran["commit"], ran.get("by"), ran["pick"]) == (tree.rev(), None, pick)
    assert why in said[0] and "runs here, as --local runs it" in said[0]
    assert check_step(path).state == steps.DONE


@pytest.mark.parametrize("pick, cloud", [
    (["a", "b"], {"packages_max": 2}),
    (["a", "b"], {"packages_max": 0, "not_packages": ["c"]}),
    (["a", "b"], {}),
])
def test_a_pick_within_the_limits_goes_to_the_cloud(
        made, configure, picking, tmp_path, pick, cloud):  # noqa: F811 -- fixtures
    path, _tree, _bare = made()
    picking(pick, **cloud)
    said: list[str] = []

    done = checking.check(ROUND, "B1", by="coder", say=said.append)

    assert (done.state, said) == (cloud_check.ASKED, [])
    assert not (tmp_path / "scoped-ran").exists()
    assert len(events(path, cloud_check.REQUESTED)) == 1


@pytest.mark.parametrize("pick, cloud, words", [
    ("raise SystemExit(1)", {"packages_max": 1}, ["the pick could not be read (exited 1)"]),
    ("raise SystemExit(1)", {}, ["the pick could not be read (exited 1)"]),
    (None, {"not_packages": ["a"]}, ["declares no pick"]),
    (None, {}, []),
])
@pytest.mark.parametrize("how", [{}, {"wait_for_result": True}, {"ask_again": True}])
def test_a_pick_that_fails_or_is_not_there_goes_to_the_cloud_and_says_so_once(
        made, configure, picking, tmp_path, monkeypatch, pick, cloud, words,
        how):  # noqa: F811 -- fixtures
    path, _tree, _bare = made()
    ran = picking(pick, wait_s=200, **cloud)
    clock = [0.0]
    monkeypatch.setattr(cloud_check, "_monotonic", lambda: clock[0])
    monkeypatch.setattr(cloud_check, "_sleep", lambda seconds: clock.__setitem__(
        0, clock[0] + seconds))
    said: list[str] = []

    done = checking.check(ROUND, "B1", by="coder", say=said.append, **how)

    assert done.state == (cloud_check.PENDING if "wait_for_result" in how
                          else cloud_check.ASKED)
    assert ran() == (0 if pick is None else 1)
    of_pick = [line for line in said if "pick" in line]
    assert len(of_pick) == len(words)
    assert all(word in line for word, line in zip(words, of_pick, strict=True))
    assert not (tmp_path / "scoped-ran").exists()
    assert len(events(path, cloud_check.REQUESTED)) == 1


def test_the_pick_is_read_after_the_gates_and_keeps_a_build_asked_before(
        made, configure, picking, tmp_path):  # noqa: F811 -- fixtures
    from moxi_rounds.errors import Refused

    path, tree, _bare = made()
    assert ask().state == cloud_check.ASKED
    ran = picking(["a"], not_packages=["a"])
    (tree.root / "loose.txt").write_text("not committed")

    with pytest.raises(Refused, match="not committed"):
        ask()

    assert ran() == 0
    (tree.root / "loose.txt").unlink()
    assert isinstance(ask(), checking.Ran)
    assert len(events(path, cloud_check.REQUESTED)) == 1


@pytest.mark.parametrize("ask_again, count", [(False, 1), (True, 2)])
def test_a_check_joins_the_request_another_made_while_its_pick_ran(
        made, configure, picking, monkeypatch, ask_again, count):  # noqa: F811
    path, _tree, _bare = made()
    picking(["a"])
    run_pick, others = checking.run_pick, []

    def overlapped(look, **more):
        if not others:
            others.append(None)
            others[0] = ask()
        return run_pick(look, **more)

    monkeypatch.setattr(checking, "run_pick", overlapped)

    done = checking.check(ROUND, "B1", by="coder", ask_again=ask_again)

    asked = events(path, cloud_check.REQUESTED)
    assert others[0].state == cloud_check.ASKED and len(asked) == count
    assert done.branch == asked[-1]["branch"]
    if not ask_again:
        assert (done.state, done.request["n"]) == (cloud_check.PENDING, asked[0]["n"])
        assert "asked for by another check" in done.why[0]


# -- a check that yields to a run on record ---------------------------------------------------

def due(**more):
    return checking.check(ROUND, "B1", by="coder", if_due=True, **more)


@pytest.fixture
def clocked(monkeypatch):
    """`clocked(on_sleep)`: a clock that moves by each sleep of a wait, which then calls
    `on_sleep` with how many there were. Returns the clock, a list of one."""
    clock, sleeps = [0.0], []

    def write(on_sleep=lambda n: None) -> list[float]:
        def sleep(seconds):
            clock[0] += seconds
            sleeps.append(seconds)
            on_sleep(len(sleeps))

        monkeypatch.setattr(cloud_check, "_monotonic", lambda: clock[0])
        monkeypatch.setattr(cloud_check, "_sleep", sleep)
        return clock

    return write


def test_if_due_with_nothing_asked_asks_and_waits_for_the_result(
        made, configure, repo, tmp_path, clocked):  # noqa: F811 -- fixtures
    path, tree, bare = made()

    def on_sleep(n):
        if n == 2:
            [request] = events(path, cloud_check.REQUESTED)
            lane_push(tree, request["branch"])
            session_push(repo, tmp_path, bare, request["branch"], result(tree, repo))

    clocked(on_sleep)

    done = due()

    assert (done.state, done.waited_s) == (cloud_check.GREEN, 2 * cloud_check.POLL_S)
    assert len(events(path, cloud_check.REQUESTED)) == 1


def test_if_due_joins_a_request_that_is_running_and_ends_with_its_time(
        made, configure, picking, clocked, capsys):  # noqa: F811 -- fixtures
    from moxi_rounds.cli import main

    path, tree, _bare = made()
    lane_push(tree, ask().branch)
    picking(None, wait_s=150)
    clocked()
    capsys.readouterr()

    assert main(["check", ROUND, "B1", "--if-due"]) == 1

    said = capsys.readouterr().out
    assert "in a cloud session: pending" in said and "waited: 120 s" in said
    assert len(events(path, cloud_check.REQUESTED)) == 1


@pytest.mark.parametrize("fields, code", [({}, 0), ({"exit": 1, "failed_ids": ["t::x"]}, 1)])
def test_if_due_yields_to_a_cloud_result_at_the_tip_with_its_exit(
        made, configure, repo, tmp_path, clocked, fields, code):  # noqa: F811
    path, tree, bare = made()
    branch = ask().branch
    lane_push(tree, branch)
    session_push(repo, tmp_path, bare, branch, result(tree, repo, **fields))
    ask()
    before = len(log.read_round(path))
    clock = clocked()

    done = due()

    assert isinstance(done, checking.NotRun) and done.exit_code == code
    assert clock == [0.0] and len(log.read_round(path)) == before


def test_if_due_yields_to_a_run_here_at_the_tip_before_it_reads_the_pick(
        made, configure, picking, clocked):  # noqa: F811 -- fixtures
    path, tree, _bare = made()
    assert checking.check(ROUND, "B1", by="coder", local=True).passed
    ran = picking([])
    clocked()

    done = due()

    assert isinstance(done, checking.NotRun)
    assert (done.commit, done.exit_code, ran()) == (tree.rev(), 0, 0)
    assert events(path, cloud_check.REQUESTED) == []


@pytest.mark.parametrize("fields", [{}, {"exit": 1, "failed_ids": ["t::x"]}])
def test_if_due_asks_afresh_when_a_later_green_here_no_longer_counts(
        made, configure, write_config, repo, tmp_path, clocked, fields):  # noqa: F811
    path, tree, bare = made()
    first = ask().branch

    def answered(branch, **more):
        lane_push(tree, branch)
        session_push(repo, tmp_path, bare, branch, result(tree, repo, **more))

    answered(first, **fields)
    ask()
    assert checking.check(ROUND, "B1", by="coder", local=True).passed
    write_config('[projects.proj-a]\nland = "queue"\ncheck_by = "cloud"\n'
                 'check = { command = "make other", scoped = "make other --base {base}" }\n')
    assert step_launch.check_due(ROUND, "B1")["due"]
    assert ask().already and len(events(path, cloud_check.REQUESTED)) == 1
    clocked(lambda n: answered(f"{first}-r2") if n == 1 else None)

    done = due()

    assert (done.state, done.branch) == (cloud_check.GREEN, f"{first}-r2")
    assert step_launch.check_due(ROUND, "B1")["reason"] == "check-passed-at-tip"
    assert isinstance(due(), checking.NotRun)
    assert len(events(path, cloud_check.REQUESTED)) == 2


def test_if_due_says_an_unfinished_check_and_asks_for_nothing(
        made, configure, repo, tmp_path, clocked, capsys):  # noqa: F811 -- fixtures
    from moxi_rounds.cli import main

    path, tree, bare = made()
    cut_result(tree, repo, tmp_path, bare, ask().branch)
    assert ask().state == cloud_check.UNFINISHED
    before = len(log.read_round(path))
    clock = clocked()
    capsys.readouterr()

    assert main(["check", ROUND, "B1", "--if-due"]) == 1

    assert "in a cloud session: unfinished" in capsys.readouterr().out
    assert clock == [0.0] and len(log.read_round(path)) == before


def test_if_due_runs_a_build_kept_here_though_its_cloud_check_did_not_finish(
        made, configure, picking, repo, tmp_path, clocked):  # noqa: F811 -- fixtures
    _path, tree, bare = made()
    cut_result(tree, repo, tmp_path, bare, ask().branch)
    assert ask().state == cloud_check.UNFINISHED
    picking(["a"], not_packages=["a"])
    clocked()

    assert isinstance(due(), checking.Ran)
    assert isinstance(due(), checking.NotRun)


@pytest.mark.parametrize("wait", [False, True])
def test_again_beside_if_due_or_wait_asks_afresh_and_waits_only_when_told(
        made, configure, picking, repo, tmp_path, clocked, wait):  # noqa: F811
    path, tree, bare = made()
    first = ask().branch
    lane_push(tree, first)
    session_push(repo, tmp_path, bare, first, result(tree, repo))
    assert ask().state == cloud_check.GREEN
    picking(None, wait_s=150)
    clock = clocked()

    done = due(ask_again=True, wait_for_result=wait)

    assert done.branch == f"{first}-r2"
    assert done.state == (cloud_check.PENDING if wait else cloud_check.ASKED)
    assert clock == [120.0 if wait else 0.0]
    assert len(events(path, cloud_check.REQUESTED)) == 2


# -- no pre-check ----------------------------------------------------------------------------

def test_a_build_checked_in_the_cloud_owes_no_pre_check(made, configure):  # noqa: F811
    made()

    done = prechecking.precheck(ROUND, "B1", by="coder")

    assert (done.exit_code, done.not_needed) == (prechecking.PASSED,
                                                 "its check runs in a cloud session")
    assert not commission_block._gated(settings.load(), "proj-a", "main")
    assert ask().state == cloud_check.ASKED


# -- an update of the install ----------------------------------------------------------------

def goes_first(update, **options) -> None:  # noqa: F811 -- the fixture's value
    """Run the check of B1, which waits for `update` with nothing held and starts again."""
    with pytest.raises(quiet.Restarted) as raised:
        checking.check(ROUND, "B1", by="coder", **options)
    assert raised.value.code == update.code and update.was_met()


@pytest.mark.parametrize("comes", ["before", "with the ticket"])
def test_nothing_is_asked_while_an_update_is_pending(
        made, configure, update, monkeypatch, comes):  # noqa: F811 -- fixtures
    path, _tree, _bare = made()
    if comes == "before":
        update.start()
    else:
        comes_with_the_place(monkeypatch, update)
    goes_first(update)
    assert events(path, cloud_check.REQUESTED) == []


@pytest.mark.parametrize("unread", [False, True], ids=["pending", "a failed read"])
def test_an_update_during_the_wait_for_a_result_goes_first(
        made, configure, update, clocked, monkeypatch, unread):  # noqa: F811 -- fixtures
    path, tree, _bare = made()
    lane_push(tree, ask().branch)
    if unread:
        failing_reads(monkeypatch, None)
    clocked(lambda n: update.start() if n == 2 else None)
    goes_first(update, wait_for_result=True)
    assert len(events(path, cloud_check.REQUESTED)) == 1
    assert events(path, checking.RAN) == []


@pytest.fixture
def restarted_as(monkeypatch) -> list[list[str]]:
    """The words of each fresh start of a check begun as `moxi rounds check ... --again
    --wait`, its `--again` cut short."""
    found: list[list[str]] = []
    monkeypatch.setattr(sys, "orig_argv", ["python", "-m", "moxi", "rounds", "check", ROUND,
                                           "B1", "--aga", "--wait", "--as", "coder"])
    monkeypatch.setattr(quiet, "_WINDOWS", True)
    monkeypatch.setattr(quiet, "_run_child", lambda words, _env: found.append(words) or 0)
    return found


@pytest.mark.parametrize("sleep, asked, again, unread", [
    (None, 1, True, False), (2, 2, False, False), (2, 2, False, True)],
    ids=["before it asks", "as it waits", "as it waits, git refusing each read"])
def test_a_check_with_again_that_starts_again_asks_no_second_session(
        made, configure, update, clocked, restarted_as, monkeypatch,  # noqa: F811
        sleep, asked, again, unread):
    path, tree, _bare = made()
    lane_push(tree, ask().branch)
    reads = failing_reads(monkeypatch, None) if unread else []
    clocked(lambda n: update.start() if n == sleep else None)
    if sleep is None:
        update.start()

    with pytest.raises(quiet.Restarted):
        checking.check(ROUND, "B1", by="coder", ask_again=True, wait_for_result=True)

    [words] = restarted_as
    assert words[1:] == ["-m", "moxi", "rounds", "check", ROUND, "B1",
                         *(["--aga"] if again else []), "--wait", "--as", "coder"]
    assert len(events(path, cloud_check.REQUESTED)) == asked
    assert bool(reads) == unread


def test_a_waiting_check_holds_a_ticket_for_each_read_and_its_record_alone(
        made, configure, repo, tmp_path, clocked, monkeypatch):  # noqa: F811 -- fixtures
    path, tree, bare = made()
    branch = ask().branch
    lane_push(tree, branch)
    seen: list[tuple[str, int]] = []
    read_result, remove = cloud_check.read_result, quiet.remove

    def read(*args, **options):
        seen.append(("read", len(quiet.live_tickets())))
        return read_result(*args, **options)

    def removed(ticket_path):
        seen.append(("let go", len(events(path, checking.RAN))))
        return remove(ticket_path)

    def on_sleep(_n):
        seen.append(("sleep", len(quiet.live_tickets())))
        session_push(repo, tmp_path, bare, branch, result(tree, repo))

    monkeypatch.setattr(cloud_check, "read_result", read)
    monkeypatch.setattr(quiet, "remove", removed)
    clocked(on_sleep)
    done = checking.check(ROUND, "B1", by="coder", wait_for_result=True)
    assert done.state == cloud_check.GREEN and quiet.live_tickets() == []
    assert seen == [("read", 1), ("let go", 0), ("sleep", 0), ("read", 1), ("let go", 1)]


def test_a_waiting_check_leaves_the_queue_s_count_once_and_never_comes_back(
        made, configure, update, clocked, monkeypatch):  # noqa: F811 -- fixtures
    made()
    calls: list[tuple] = []
    count = SimpleNamespace(leave=lambda waits_on: calls.append(("leave", waits_on)),
                            end=lambda: calls.append(("end",)))
    monkeypatch.setattr(queue_count, "found",
                        lambda *_args, wait=True, **_options: count if wait else None)

    def on_sleep(n):
        calls.append(("sleep",))
        if n == 2:
            update.start()

    clocked(on_sleep)
    ask()
    assert calls == []
    goes_first(update, wait_for_result=True)
    assert calls == [("leave", "a cloud session"), ("sleep",), ("sleep",), ("end",)]
