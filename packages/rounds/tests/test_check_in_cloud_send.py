"""A check in a cloud session that rounds sends itself (`cloud_check.start`): a request's
state by the log and its branch, one send and what each answer makes of it, the turn, the
count of sessions and the wait, an install meanwhile, and asking afresh."""

from __future__ import annotations

import errno
import json
import os
import shlex
import shutil
import signal
import subprocess
import sys
import textwrap
import time
from pathlib import Path
from types import SimpleNamespace

import pytest
from test_check_by_ci import made  # noqa: F401 -- fixture
from test_check_in_cloud import ROUND, ask, configure, events, lane_push, result, session_push  # noqa: F401 -- configure is a fixture
from test_check_parked import COMES_BACK, LEAVES, park, release, set_level
from test_queue_join import no_lander_process, repo  # noqa: F401 -- fixtures

from moxi import files, proc
from moxi_rounds import (check_line, checking, cloud_check, cloud_send, folders, log, paths,
                         quiet, settings, write)
from moxi_rounds import state as states
from moxi_rounds.cli import main
from moxi_rounds.errors import Locked, Refused

CODE, OTHER = "c" * 40, "d" * 40
WAIT_S = 1000.0


# -- a request's state -----------------------------------------------------------------------

def read(state: str, head: str | None = None) -> cloud_check.Read:
    return cloud_check.Read(state, head)


ABSENT = read(cloud_check.PENDING)
OURS = read(cloud_check.PENDING, CODE)
THEIRS = read(cloud_check.PENDING, OTHER)
REFUSED, STARTED, UNCLEAR = cloud_send.REFUSED, cloud_send.STARTED, cloud_send.UNCLEAR
#: A send with no outcome on record.
CUT = None


def on_record(path, request, *outcomes, retry=None, at=None) -> None:
    """Append a send of `request` for each of `outcomes`, `CUT` for one with none, each
    outcome with `retry` and made `at` a stamp."""
    fields = {key: request[key] for key in ("stage", "commit", "merge_base", "branch")}
    fields["push_commit"] = CODE
    for outcome in outcomes:
        log.append(path, cloud_send.SENDING, fields, by="coder")
        if outcome is not CUT:
            log.append(path, cloud_send.SENT, {**fields, "outcome": outcome, "retry": retry},
                       by="coder", at=at)


@pytest.mark.parametrize("outcomes, held, state, since", [
    ((), ABSENT, "unsent", None),
    ((), THEIRS, "running", cloud_check.REQUESTED),
    ((), read(cloud_check.RESULT, OTHER), "answered", None),
    ((), read(cloud_check.UNUSABLE, OTHER), "unusable", None),
    ((CUT,), ABSENT, "unsent", None),
    ((CUT,), OURS, "running", cloud_send.SENDING),
    ((CUT,), THEIRS, "running", cloud_check.REQUESTED),
    ((CUT,), read(cloud_check.RESULT, OTHER), "answered", None),
    ((REFUSED,), ABSENT, "unsent", None),
    ((REFUSED,), OURS, "unsent", None),
    ((REFUSED,), THEIRS, "running", cloud_check.REQUESTED),
    ((STARTED,), OURS, "running", cloud_send.SENDING),
    ((STARTED,), ABSENT, "running", cloud_send.SENDING),
    ((STARTED,), THEIRS, "running", cloud_send.SENDING),
    ((STARTED,), read(cloud_check.RESULT, OTHER), "answered", None),
    ((STARTED,), read(cloud_check.UNUSABLE, OTHER), "unusable", None),
    ((UNCLEAR,), OURS, "running", cloud_send.SENDING),
    ((UNCLEAR,), ABSENT, "running", cloud_send.SENDING),
    ((REFUSED, CUT), OURS, "running", cloud_send.SENDING),
    ((REFUSED, CUT), ABSENT, "unsent", None),
    ((CUT, REFUSED), OURS, "unsent", None),
    ((REFUSED, STARTED), OURS, "running", cloud_send.SENDING),
    ((STARTED, REFUSED), OURS, "running", cloud_send.SENDING),
])
def test_a_request_s_state_is_read_from_the_log_and_its_branch(
        made, configure, outcomes, held, state, since):  # noqa: F811 -- fixtures
    path, _tree, _bare = made()
    ask()
    [request] = events(path, cloud_check.REQUESTED)
    on_record(path, request, *outcomes)
    folded = states.fold(log.read_round(path))

    def at(passed_s):
        return cloud_send.standing(folded, "B1", request, held, wait_s=WAIT_S,
                                   passed_s=lambda _event: passed_s)

    now, late = at(WAIT_S - 1), at(WAIT_S)
    assert now.state == state
    assert (None if now.since is None else now.since["type"]) == since
    assert late.state == ("dead" if state == "running" else state)


def test_a_request_with_a_result_on_record_is_done_and_the_newest_request_counts(
        made, configure, repo, tmp_path):  # noqa: F811 -- fixtures
    path, tree, bare = made()
    branch = ask().branch
    lane_push(tree, branch)
    session_push(repo, tmp_path, bare, branch, result(tree, repo, exit=124, packages={}))
    ask()
    [request] = events(path, cloud_check.REQUESTED)
    on_record(path, request, STARTED)
    folded = states.fold(log.read_round(path))

    found = cloud_send.standing(folded, "B1", request, None, wait_s=WAIT_S,
                                passed_s=lambda _event: 0.0)

    assert (found.state, found.ended["type"]) == ("done", cloud_check.UNFINISHED_EVENT)
    assert cloud_send.standing(folded, "B1", None, None, wait_s=WAIT_S,
                               passed_s=lambda _event: 0.0).state == "none"


def test_the_refusals_in_a_row_count_from_the_first_of_them(
        made, configure):  # noqa: F811 -- fixtures
    path, _tree, _bare = made()
    ask()
    [request] = events(path, cloud_check.REQUESTED)

    def refused(ago_s, *, retry=True):
        on_record(path, request, REFUSED, retry=retry, at=log.stamp(time.time() - ago_s))
        return events(path, cloud_send.SENT)[-1]

    def since():
        return cloud_send.refused_since(states.fold(log.read_round(path)), "B1", request,
                                        wait_s=WAIT_S)

    assert since() is None
    refused(5000)
    first = refused(3900)  # too long after the one before to be one row with it
    assert since() == first
    refused(3000)
    assert since() == first
    refused(2900, retry=False)  # one a person had to fix ends the row
    assert since() is None
    first = refused(2800)
    refused(2700)
    assert since() == first
    on_record(path, request, CUT)
    assert since() is None


def test_a_clock_counts_a_time_ahead_as_now_and_then_the_time_waited(monkeypatch):
    wall, own = [1_000_000.0], [50.0]
    monkeypatch.setattr(cloud_send, "_now", lambda: wall[0])
    monkeypatch.setattr(cloud_send, "_monotonic", lambda: own[0])
    clock = cloud_send.Clock()
    old = {"n": 4, "at": log.stamp(wall[0] - 300)}
    ahead = {"n": 5, "at": log.stamp(wall[0] + 9000)}

    assert (clock.passed_s(old), clock.passed_s(ahead)) == (300.0, 0.0)

    wall[0] += 100_000  # the clock is set forward while the process waits
    own[0] += 60
    assert (clock.passed_s(old), clock.passed_s(ahead)) == (360.0, 60.0)


# -- one try ---------------------------------------------------------------------------------

LINK = "https://claude.example/session/1"


def answer(**fields):
    """What cloud's fire gives, with the fields its answers differ in."""
    return SimpleNamespace(**{"ok": False, "session": None, "refused": None, "ready": True,
                              "sent": True, "status": None, "retry_after_s": None, **fields})


def started(link: str = LINK):
    return answer(ok=True, session=link, status=200)


class StandIn:
    """Cloud's API as a send uses it: `fires` holds the task and the text of each start, and
    `answers` what the next ones give, a function being called; a start past them starts a
    session."""

    def __init__(self):
        self.fires: list[tuple[str, str]] = []
        self.answers: list = []

    def fire(self, task: str, text: str):
        self.fires.append((task, text))
        given = self.answers.pop(0) if self.answers else started()
        return given() if callable(given) else given

    @property
    def branches(self) -> list[str]:
        return [text.rsplit("branch: ", 1)[1] for _task, text in self.fires]


@pytest.fixture
def cloud(monkeypatch):
    """A cloud module that gives interface 3 and starts nothing."""
    api = StandIn()
    load = cloud_send.modules.load

    def loaded(name, *, interface=None):
        if name != "cloud":
            return load(name, interface=interface)
        assert interface == 3
        return SimpleNamespace(ok=True, api=api, state="ok", reason="")

    monkeypatch.setattr(cloud_send.modules, "load", loaded)
    return api


@pytest.fixture
def start_set(write_config, configure):  # noqa: F811 -- configure is a fixture
    """`start_set(**cloud)`: the project of `configure` whose `cloud_check` starts the task
    `check`, with the keys given."""

    def write(**table):
        said = ", ".join(f"{key} = {toml(value)}" for key, value in
                         {"start": "check", "wait_s": 1000, **table}.items())
        write_config(f'[projects.proj-a]\nland = "queue"\ncheck_by = "cloud"\n'
                     f"cloud_check = {{ {said} }}\n"
                     f"check = {{ command = {toml(PASSES)}, scoped = {toml(FAILS)} }}\n")

    return write


#: Commands that pass and fail wherever the tests run.
PASSES, FAILS = (shlex.join([Path(sys.executable).as_posix(), "-c", f"raise SystemExit({code})"])
                 for code in (0, 1))


def toml(value) -> str:
    if isinstance(value, dict):
        return "{ " + ", ".join(f"{key} = {toml(one)}" for key, one in value.items()) + " }"
    return json.dumps(value)


@pytest.fixture
def one_try(made, start_set, cloud):  # noqa: F811 -- made is a fixture
    """A build with a request, and `send()`, one try to send it."""
    path, tree, bare = made()
    start_set()
    ask()

    def send(request=None):
        read = settings.load()
        check = cloud_send.Checked(ROUND, "B1", repo="proj-a", by="coder", settings=read,
                                   home=folders.home("proj-a", read), slug="a-round",
                                   stamp=quiet.record_stamp())
        check.see()
        return check.send_once(events(path, cloud_check.REQUESTED)[-1]
                               if request is None else request)

    return SimpleNamespace(path=path, tree=tree, bare=bare, send=send, cloud=cloud,
                           branch=events(path, cloud_check.REQUESTED)[0]["branch"])


def head(one) -> str | None:
    return cloud_send.remote_head(one.tree.root, remote="origin", branch=one.branch)


def test_a_send_is_on_record_before_the_push_and_its_outcome_after_the_start(
        one_try, repo):  # noqa: F811 -- repo is a fixture
    seen = []

    def fired():
        seen.append((len(events(one_try.path, cloud_send.SENDING)),
                     len(events(one_try.path, cloud_send.SENT)), head(one_try)))
        return started()

    one_try.cloud.answers = [fired]

    done = one_try.send()

    [sending] = events(one_try.path, cloud_send.SENDING)
    [sent] = events(one_try.path, cloud_send.SENT)
    tree, commit = one_try.tree, sending["push_commit"]
    assert (done.outcome, done.session) == ("started", LINK)
    assert seen == [(1, 0, commit)]
    assert (sent["outcome"], sent["session"], sent["why"]) == ("started", LINK, None)
    assert {key: sending[key] for key in ("stage", "commit", "merge_base", "branch")} == {
        "stage": "B1", "commit": tree.rev(), "merge_base": repo.rev("main"),
        "branch": one_try.branch}
    assert tree.git("rev-parse", f"{commit}^@") == tree.rev()
    assert tree.git("rev-parse", f"{commit}^{{tree}}") == tree.git("rev-parse", "HEAD^{tree}")
    assert tree.git("log", "-1", "--format=%B", commit).strip() == (
        f"cloud check of {tree.rev()} [skip ci]")
    assert one_try.cloud.fires == [("check", "\n".join((
        f"round: {ROUND}", "stage: B1", f"tip: {tree.rev()}", f"base: {repo.rev('main')}",
        f"branch: {one_try.branch}")))]


@pytest.mark.parametrize("given, outcome, later, retry_after_s, fixed", [
    (started(), "started", False, None, False),
    (answer(refused="no answer"), "unclear", False, None, False),
    (answer(status=500), "unclear", False, None, False),
    (answer(status=502), "unclear", False, None, False),
    (answer(status=504), "unclear", False, None, False),
    (answer(status=200, refused="no link"), "unclear", False, None, False),
    (answer(status=202), "unclear", False, None, False),
    (answer(ok=True, status=200), "unclear", False, None, False),
    (answer(status=199), "unclear", False, None, False),
    (answer(ready=None, sent=None), "unclear", False, None, False),
    (answer(status=429, retry_after_s=7), "refused", True, 7, False),
    (answer(status=429), "refused", True, None, False),
    (answer(status=503, retry_after_s=90), "refused", True, 90, False),
    (answer(sent=False, refused="no such host"), "refused", True, None, False),
    (answer(status=302), "refused", False, None, True),
    (answer(status=400), "refused", False, None, True),
    (answer(status=401), "refused", False, None, True),
    (answer(status=404), "refused", False, None, True),
    (answer(ready=False, sent=False, refused="no token"), "refused", False, None, True),
])
def test_each_answer_of_a_start_is_recorded_as_what_it_means(
        one_try, given, outcome, later, retry_after_s, fixed):
    one_try.cloud.answers = [given]

    done = one_try.send()

    [sent] = events(one_try.path, cloud_send.SENT)
    assert (sent["outcome"], done.outcome, done.later, done.retry_after_s,
            done.fix is not None) == (outcome, outcome, later, retry_after_s, fixed)
    assert sent["session"] == (LINK if outcome == "started" else None)
    assert sent["retry"] is (later if outcome == "refused" else None)
    counted = json.loads(cloud_send.sessions_file("proj-a").read_text())
    rows = [key for key, value in counted.items() if isinstance(value, int | float)]
    assert rows == ([] if outcome == "refused" else [one_try.branch])
    if rows:
        named = counted[f"{cloud_send.REQUEST_FOR}{one_try.branch}"]
        assert (named["round"], named["stage"], named["n"]) == (
            ROUND, "B1", events(one_try.path, cloud_check.REQUESTED)[-1]["n"])
        assert isinstance(named["mark"], str) and named["mark"]
    assert len(one_try.cloud.fires) == 1


def test_a_start_that_breaks_may_have_started_a_session(one_try):
    def broken():
        raise RuntimeError("broke halfway \ud800")

    one_try.cloud.answers = [broken]

    assert one_try.send().outcome == "unclear"
    [sent] = events(one_try.path, cloud_send.SENT)
    assert "broke halfway \ufffd" in sent["why"]
    with pytest.raises(cloud_send._Moved):
        one_try.send()


def pushes(monkeypatch, instead) -> list[dict]:
    """Have `instead(n, run)` stand for the `n`th `git push`, `run()` making it; returns the
    environment each git call was given, by its verb."""
    real, seen, count = proc.run, [], [0]

    def run(argv, **options):
        verb = None
        if Path(argv[0]).stem.lower() == "git":
            verb = argv[3] if argv[1] == "-C" else argv[1]
            seen.append({"verb": verb, "env": options.get("env") or {}})
        if verb != "push":
            return real(argv, **options)
        count[0] += 1
        return instead(count[0], lambda: real(argv, **options))

    monkeypatch.setattr(proc, "run", run)
    return seen


def failed(said: str = "a hook said no"):
    return subprocess.CompletedProcess([], 1, b"", said.encode())


def test_a_push_refused_twice_with_a_remote_that_answers_is_a_person_s_to_fix(
        one_try, monkeypatch):
    made_ = []
    pushes(monkeypatch, lambda n, run: made_.append(n) or failed())

    done = one_try.send()

    [sent] = events(one_try.path, cloud_send.SENT)
    assert (made_, done.outcome, done.later) == ([1, 2], "refused", False)
    assert "a hook said no" in sent["why"] and "push_env" in done.fix
    assert (one_try.cloud.fires, head(one_try)) == ([], None)


def test_a_push_s_words_that_are_no_utf_8_are_kept_as_they_can_be(one_try, monkeypatch):
    pushes(monkeypatch, lambda n, run: subprocess.CompletedProcess([], 1, b"", b"n\xe3o"))

    one_try.send()

    assert "n\ufffdo" in events(one_try.path, cloud_send.SENT)[0]["why"]


def test_a_push_that_fails_once_is_made_again_and_goes_on(one_try, monkeypatch):
    pushes(monkeypatch, lambda n, run: failed() if n == 1 else run())

    assert one_try.send().outcome == "started"
    assert len(one_try.cloud.fires) == 1


def test_a_push_that_arrived_though_git_said_it_failed_goes_on_to_the_start(
        one_try, monkeypatch):
    made_ = []

    def arrives(n, run):
        made_.append(n)
        run()
        return failed("the connection broke")

    pushes(monkeypatch, arrives)

    assert (one_try.send().outcome, made_) == ("started", [1])


def test_a_push_whose_remote_gives_no_answer_is_worth_trying_again(one_try, monkeypatch):
    def unread(*_args, **_options):
        raise cloud_check.ReadFailed(["git", "ls-remote"], "no route")

    pushes(monkeypatch, lambda n, run: failed())
    monkeypatch.setattr(cloud_send, "remote_head", unread)

    done = one_try.send()

    assert (done.outcome, done.later, one_try.cloud.fires) == ("refused", True, [])
    assert "never reached" in events(one_try.path, cloud_send.SENT)[0]["why"]


def test_a_push_cut_at_its_time_limit_is_tried_again_and_its_arrival_found(
        one_try, monkeypatch):
    def cut(n, run):
        run()
        raise subprocess.TimeoutExpired(["git", "push"], checking.PUSH_TIMEOUT_S)

    seen = pushes(monkeypatch, cut)

    done = one_try.send()
    assert (done.outcome, done.later, one_try.cloud.fires) == ("refused", True, [])
    assert "ran past 300 s" in done.why

    again = one_try.send()
    commits = {one["push_commit"] for one in events(one_try.path, cloud_send.SENDING)}
    assert (again.outcome, commits) == ("started", {head(one_try)})
    assert [one["verb"] for one in seen].count("push") == 1


def test_a_push_past_its_limit_gives_the_command(one_try, start_set, monkeypatch):
    start_set(push_env={"PUSH_WORD": "said"})

    def cut(n, run):
        raise subprocess.TimeoutExpired(["git", "push"], checking.PUSH_TIMEOUT_S)

    pushes(monkeypatch, cut)

    done = one_try.send()
    assert (done.outcome, done.later) == ("refused", True)
    lead, _, command = done.why.partition(
        "; push it once by hand, which has no time limit, with PUSH_WORD set as "
        "cloud_check.push_env gives it: ")
    assert lead.endswith("ran past 300 s") and "said" not in command
    assert command.startswith(f"git -C {checking._pasted(str(one_try.tree.root))} push ")
    monkeypatch.undo()
    ran = subprocess.run(command, shell=True, check=False, capture_output=True,
                         env={**os.environ, "PUSH_WORD": "said"})
    assert ran.returncode == 0, ran.stderr
    [sending] = events(one_try.path, cloud_send.SENDING)
    assert head(one_try) == sending["push_commit"]


def test_a_refused_push_s_record_keeps_the_hook_s_line(one_try, monkeypatch):
    said = ("checking 1,200 commits for origin; " + "this can take minutes. " * 20
            + "\nchecked 200 of 1,200 commits\nrepo: a made-up gate refused the push\n")
    pushes(monkeypatch, lambda n, run: failed(said))

    one_try.send()

    why = events(one_try.path, cloud_send.SENT)[0]["why"]
    assert why.startswith("git or a hook refused the push: repo: a made-up gate refused")


def test_a_branch_someone_else_pushed_meanwhile_starts_nothing(one_try, monkeypatch):
    theirs = []

    def first(n, run):
        theirs.append(lane_push(one_try.tree, one_try.branch))
        return run()

    pushes(monkeypatch, first)

    done = one_try.send()

    assert (done.outcome, done.theirs, one_try.cloud.fires) == ("refused", True, [])
    assert events(one_try.path, cloud_send.SENT)[0]["retry"] is None
    assert head(one_try) == theirs[0]
    with pytest.raises(cloud_send._Moved):
        one_try.send()
    assert len(events(one_try.path, cloud_send.SENDING)) == 1


def test_a_push_sends_the_check_s_branch_and_nothing_else_whatever_git_s_config_says(
        one_try):
    git = one_try.tree.git
    git("config", "push.followTags", "true")
    git("config", "push.recurseSubmodules", "on-demand")
    git("tag", "-a", "v9-unpublished", "-m", "not published")
    before = set(git("ls-remote", "origin").splitlines())

    assert one_try.send().outcome == "started"

    new = set(git("ls-remote", "origin").splitlines()) - before
    assert [line.split()[1] for line in new] == [f"refs/heads/{one_try.branch}"]


def another_s_send(one) -> None:
    """Put a send of the newest request on record, as another process makes one."""
    on_record(one.path, events(one.path, cloud_check.REQUESTED)[-1], CUT)


def test_a_send_that_is_not_the_newest_after_its_push_starts_nothing(one_try, monkeypatch):
    pushes(monkeypatch, lambda n, run: (run(), another_s_send(one_try))[0])

    with pytest.raises(cloud_send._Taken):
        one_try.send()

    assert one_try.cloud.fires == [] and events(one_try.path, cloud_send.SENT) == []
    # The row in the count is the other's now.
    counted = json.loads(cloud_send.sessions_file("proj-a").read_text())
    assert [key for key, value in counted.items() if isinstance(value, int | float)] == [
        one_try.branch]


def test_a_branch_that_came_after_the_state_was_read_is_another_s_to_start(
        one_try, monkeypatch):
    another_s_send(one_try)
    real = cloud_send.Checked._record_sending

    def pushed_meanwhile(self, *args):
        lane_push(one_try.tree, one_try.branch)
        return real(self, *args)

    monkeypatch.setattr(cloud_send.Checked, "_record_sending", pushed_meanwhile)
    seen = pushes(monkeypatch, lambda n, run: run())

    with pytest.raises(cloud_send._Taken):
        one_try.send()

    assert one_try.cloud.fires == [] and "push" not in [one["verb"] for one in seen]


def test_a_refusal_is_never_recorded_as_another_send_s(one_try, monkeypatch):
    monkeypatch.setattr(cloud_send, "push", lambda *_a, **_o: (
        another_s_send(one_try), cloud_send.Answer(REFUSED, why="a hook", fix="fix it"))[1])

    with pytest.raises(cloud_send._Taken):
        one_try.send()

    assert events(one_try.path, cloud_send.SENT) == [] and one_try.cloud.fires == []


def test_a_refusal_never_hides_a_start_recorded_after_it(one_try):
    [request] = events(one_try.path, cloud_check.REQUESTED)
    on_record(one_try.path, request, CUT, REFUSED)
    sent = events(one_try.path, cloud_send.SENT)[0]
    log.append(one_try.path, cloud_send.SENT, {
        **{key: sent[key] for key in ("stage", "commit", "merge_base", "branch",
                                      "push_commit", "retry")},
        "outcome": STARTED, "session": LINK}, by="coder")

    with pytest.raises(cloud_send._Moved):
        one_try.send()
    assert one_try.cloud.fires == []


def test_the_last_look_waits_for_a_round_s_lock_that_is_held(one_try, monkeypatch):
    real, held = write.look, [0]
    pushes(monkeypatch, lambda n, run: (held.__setitem__(0, 2), run())[1])

    def look(where, **options):
        if held[0]:
            held[0] -= 1
            raise Locked(one_try.path, 1, 30)
        return real(where, **options)

    monkeypatch.setattr(write, "look", look)

    assert one_try.send().outcome == "started" and held == [0]


def test_push_env_reaches_the_push_and_no_other_git_call(one_try, start_set, monkeypatch):
    start_set(push_env={"PUSH_WORD": "said"})
    seen = pushes(monkeypatch, lambda n, run: run())

    one_try.send()

    assert [one["verb"] for one in seen if one["env"].get("PUSH_WORD") == "said"] == ["push"]
    assert len(seen) > 1


def test_a_send_goes_through_the_repo_s_own_push_hook(one_try, start_set):
    hooks = one_try.tree.git("rev-parse", "--path-format=absolute", "--git-path", "hooks")
    hook = one_try.tree.root.joinpath(hooks, "pre-push")
    hook.parent.mkdir(exist_ok=True)
    hook.write_text('#!/bin/sh\n[ "$PUSH_WORD" = said ] || { echo "no word" >&2; exit 1; }\n')
    hook.chmod(0o755)

    assert "no word" in one_try.send().why
    start_set(push_env={"PUSH_WORD": "said"})
    assert one_try.send().outcome == "started"


class Killed(BaseException):
    """The process ended here."""


def kill(monkeypatch, where, name: str, *, before: bool) -> None:
    """End the process at the next call of `where.name`, before or after it does its work."""
    real = getattr(where, name)

    def ended(*args, **options):
        monkeypatch.setattr(where, name, real)
        if not before:
            real(*args, **options)
        raise Killed

    monkeypatch.setattr(where, name, ended)


CUTS = {
    "the session counted, the send not on record": (
        cloud_send.Checked, "_record_sending", True, True),
    "the send on record, the push not made": (cloud_send, "push", True, True),
    "the code pushed, nothing started": (cloud_send, "push", False, False),
    "the last look made, nothing started": (
        cloud_send.Checked, "_look_before_start", False, False),
    "a session started, its outcome not on record": (
        cloud_send.Checked, "_record_sent", True, False),
    "the outcome on record": (cloud_send.Checked, "_record_sent", False, False),
}
#: The cuts after which no session was started and none is, since one may have been.
NEVER_STARTED = {cut for cut in CUTS if cut.endswith("pushed, nothing started")
                 or cut.endswith("look made, nothing started")}


@pytest.mark.parametrize("cut", CUTS)
def test_a_send_cut_anywhere_never_starts_a_second_session(one_try, monkeypatch, cut):
    where, name, before, sent_again = CUTS[cut]
    with monkeypatch.context() as patched:
        # What a killed process leaves counted stays counted.
        patched.setattr(cloud_send.Sessions, "remove", lambda self, branch: None)
        kill(patched, where, name, before=before)
        with pytest.raises(Killed):
            one_try.send()
    fired = len(one_try.cloud.fires)

    if sent_again:
        assert (fired, one_try.send().outcome) == (0, "started")
    with pytest.raises(cloud_send._Moved):
        one_try.send()

    assert len(one_try.cloud.fires) == (1 if sent_again else fired) <= 1


def test_a_send_is_left_alone_once_its_request_isn_t_the_newest_or_the_tip_moved(one_try):
    [old] = events(one_try.path, cloud_check.REQUESTED)
    log.append(one_try.path, cloud_check.REQUESTED, {
        **{key: old[key] for key in ("stage", "commit", "merge_base")},
        "branch": f"{old['branch']}-r2"}, by="coder")

    with pytest.raises(cloud_send._Moved):
        one_try.send(old)
    (one_try.tree.root / "work.txt").write_text("changed, not committed")
    with pytest.raises(Refused):
        one_try.send()

    assert one_try.cloud.fires == [] and events(one_try.path, cloud_send.SENDING) == []


def test_a_build_that_moves_as_the_send_is_recorded_sends_nothing(one_try, monkeypatch):
    real = cloud_send.Checked._record_sending

    def moved(self, *args):
        one_try.tree.commit("more.txt", "more work")
        return real(self, *args)

    monkeypatch.setattr(cloud_send.Checked, "_record_sending", moved)

    with pytest.raises(Refused, match="moved from"):
        one_try.send()

    assert (one_try.cloud.fires, head(one_try)) == ([], None)
    assert events(one_try.path, cloud_send.SENDING) == []
    assert json.loads(cloud_send.sessions_file("proj-a").read_text()) == {}


@pytest.mark.parametrize("found", [
    SimpleNamespace(ok=False, api=None, state="absent", reason="moxi-cloud is not installed"),
    SimpleNamespace(ok=False, api=None, state="broken", reason="offers interfaces 1 and 2"),
])
def test_without_a_cloud_that_says_what_it_answered_nothing_is_pushed(
        one_try, monkeypatch, found):
    load = cloud_send.modules.load
    monkeypatch.setattr(cloud_send.modules, "load", lambda name, *, interface=None: (
        found if name == "cloud" else load(name, interface=interface)))

    with pytest.raises(Refused, match="moxi install cloud") as caught:
        one_try.send()

    assert found.reason in str(caught.value)
    assert events(one_try.path, cloud_send.SENDING) == [] and head(one_try) is None


def test_the_outcome_waits_for_a_round_s_lock_that_is_held(one_try, monkeypatch):
    real, held = write.record, [2]

    def record(where, **options):
        entry = None if "gates" in options else options["event"](None, None)
        if entry is not None and entry.type == cloud_send.SENT and held[0]:
            held[0] -= 1
            raise Locked(one_try.path, 1, 30)
        return real(where, **options)

    monkeypatch.setattr(write, "record", record)

    assert one_try.send().outcome == "started"
    assert len(events(one_try.path, cloud_send.SENT)) == 1


# -- the count of sessions ---------------------------------------------------------------------

def unwritable(monkeypatch):
    """Have the disk hold no more of any count of sessions."""
    real = cloud_send.files.update

    def update(path, *args, **options):
        if cloud_send.SESSIONS_DIR in Path(path).parts:
            raise OSError(errno.ENOSPC, "no space left", str(path))
        return real(path, *args, **options)

    monkeypatch.setattr(cloud_send.files, "update", update)


def test_a_session_counts_until_it_is_removed_or_its_wait_ends(monkeypatch):
    now = [1000.0]
    monkeypatch.setattr(cloud_send, "_now", lambda: now[0])
    counted = cloud_send.Sessions("proj-a")

    assert counted.add("a", wait_s=100, at_once=2) and counted.add("b", wait_s=500, at_once=2)
    assert not counted.add("c", wait_s=100, at_once=2)
    assert counted.add("a", wait_s=100, at_once=2)  # its own row never counts against it

    def others(branch):
        return counted.others(branch, wait_s=500)

    assert (others("a"), others("c")) == (1, 2)
    counted.remove("b")
    assert others("c") == 1
    now[0] += 100
    assert others("c") == 0
    counted.file.write_text("not json")
    assert others("c") == 0 and counted.add("c", wait_s=1, at_once=1)
    assert cloud_send.Sessions("proj-b").others("c", wait_s=500) == 0


def test_a_session_counted_while_the_clock_was_ahead_counts_no_longer_than_its_wait(
        monkeypatch):
    now = [1000.0 + 30 * 86400]
    monkeypatch.setattr(cloud_send, "_now", lambda: now[0])
    counted = cloud_send.Sessions("proj-a")
    counted.add("a", wait_s=100, at_once=2)
    now[0] = 1000.0  # the clock is put right

    assert counted.others("b", wait_s=100) == 1
    now[0] += 60
    assert counted.others("b", wait_s=100) == 1
    now[0] += 40
    assert counted.others("b", wait_s=100) == 0

    now[0] += 30 * 86400
    counted.add("a", wait_s=100, at_once=2)
    now[0] = 1000.0
    counted.add("b", wait_s=100, at_once=2)  # an add writes it down too
    now[0] += 100
    assert counted.others("c", wait_s=100) == 0


def test_a_count_that_can_t_be_written_holds_no_place_and_removes_nothing_aloud(monkeypatch):
    now, said = [1000.0 + 30 * 86400], []
    monkeypatch.setattr(cloud_send, "_now", lambda: now[0])
    counted = cloud_send.Sessions("proj-a", say=said.append)
    counted.add("ahead", wait_s=100, at_once=9)
    now[0] = 1000.0
    counted.add("b", wait_s=50, at_once=9)
    counted.file.write_text(json.dumps({"ahead": 1000.0 + 30 * 86400, "b": 1050.0}))
    unwritable(monkeypatch)

    assert counted.others("c", wait_s=100) == 1
    counted.remove("b")
    assert "no space left" in said[0]
    with pytest.raises(cloud_send.NoResult, match="no space left"):
        counted.add("c", wait_s=100, at_once=9)


def counted_rows(repo: str = "proj-a") -> dict:
    """The session rows of `repo`: each branch whose value is a time still in the future,
    as a Moxi that knows no request key counts them."""
    file = cloud_send.sessions_file(repo)
    if not file.exists():
        return {}
    now_s = cloud_send._now()
    return {key: value for key, value in json.loads(file.read_text()).items()
            if isinstance(value, int | float) and value > now_s}


def counted_request(branch: str, repo: str = "proj-a") -> dict | None:
    file = cloud_send.sessions_file(repo)
    if not file.exists():
        return None
    found = json.loads(file.read_text()).get(f"{cloud_send.REQUEST_FOR}{branch}")
    return found if isinstance(found, dict) else None


def test_a_booking_counted_again_while_it_is_read_keeps_its_place(monkeypatch):
    now = [1000.0]
    monkeypatch.setattr(cloud_send, "_now", lambda: now[0])
    counted = cloud_send.Sessions("proj-a")
    request = {"round": ROUND, "stage": "B1", "n": 4}
    assert counted.add("a", wait_s=100, at_once=2, request=request)
    mark = counted_request("a")["mark"]

    def prove(named):
        assert counted.add("a", wait_s=100, at_once=2, request=request)
        assert named["mark"] == mark
        return True

    counted.give_away(prove, branch="b", at_once=1, wait_s=100)

    assert counted.others("b", wait_s=100) == 1
    assert counted_request("a")["mark"] != mark


def test_a_free_place_is_not_looked_for_and_at_once_is_not_passed(monkeypatch):
    now = [1000.0]
    monkeypatch.setattr(cloud_send, "_now", lambda: now[0])
    counted = cloud_send.Sessions("proj-a")
    one = {"round": ROUND, "stage": "B1", "n": 1}
    two = {"round": ROUND, "stage": "B1", "n": 2}
    assert counted.add("a", wait_s=100, at_once=2, request=one)
    assert counted.add("b", wait_s=100, at_once=2, request=two)
    seen = []

    def prove(named):
        seen.append(named["n"])
        return True

    counted.give_away(prove, branch="c", at_once=2, wait_s=100)

    assert seen == [1]
    assert set(counted_rows()) == {"b"}
    assert counted.add("c", wait_s=100, at_once=2, request={"round": ROUND, "stage": "B1",
                                                            "n": 3})
    assert not counted.add("d", wait_s=100, at_once=2)


def test_a_row_an_older_moxi_wrote_counts_until_its_time(monkeypatch):
    now = [1000.0]
    monkeypatch.setattr(cloud_send, "_now", lambda: now[0])
    counted = cloud_send.Sessions("proj-a")
    counted.file.parent.mkdir(parents=True, exist_ok=True)
    counted.file.write_text(json.dumps({
        "a": 1100.0, f"{cloud_send.REQUEST_FOR}a": "dropped by an older write"}))
    looked = []

    counted.give_away(lambda named: looked.append(named) or True, branch="b", at_once=1,
                      wait_s=100)

    assert looked == [] and set(counted_rows()) == {"a"}
    now[0] = 1100.0
    assert counted.others("b", wait_s=100) == 0


def test_a_row_that_names_no_request_counts_until_its_time(monkeypatch):
    now = [1000.0]
    monkeypatch.setattr(cloud_send, "_now", lambda: now[0])
    counted = cloud_send.Sessions("proj-a")
    assert counted.add("a", wait_s=100, at_once=2)
    looked = []

    counted.give_away(lambda named: looked.append(named) or True, branch="b", at_once=1,
                      wait_s=100)

    assert looked == [] and set(counted_rows()) == {"a"}
    now[0] = 1100.0
    assert counted.others("b", wait_s=100) == 0


def test_an_older_write_drops_the_request_and_the_row_stays(monkeypatch):
    now = [1000.0]
    monkeypatch.setattr(cloud_send, "_now", lambda: now[0])
    counted = cloud_send.Sessions("proj-a")
    assert counted.add("a", wait_s=100, at_once=2,
                       request={"round": ROUND, "stage": "B1", "n": 1})
    raw = json.loads(counted.file.read_text())
    kept = {key: value for key, value in raw.items()
            if isinstance(value, int | float) or key == cloud_send.TAKES_NOTHING}
    counted.file.write_text(json.dumps(kept))
    looked = []

    counted.give_away(lambda named: looked.append(named) or True, branch="b", at_once=1,
                      wait_s=100)

    assert looked == [] and counted_request("a") is None and set(counted_rows()) == {"a"}


# -- a waiting check ---------------------------------------------------------------------------

@pytest.fixture
def waits(monkeypatch, made, start_set, cloud, tmp_path, repo):  # noqa: F811 -- made, repo
    """A build with nothing asked, and a clock that moves by each sleep of a wait, which
    then calls `on_sleep(n)`, by `read_s` seconds at each read of the round's log, and by
    no real time, so what a test sees doesn't hang on how fast the machine is. `run()` is a waiting check; `answer(**fields)` pushes a result
    to the branch of the newest start, or to `branch`."""
    path, tree, bare = made()
    start_set()
    passed, sleeps, said = [0.0], [], []
    one = SimpleNamespace(path=path, tree=tree, bare=bare, cloud=cloud, said=said,
                          passed=passed, sleeps=sleeps, on_sleep=lambda n: None, read_s=0.0)
    began = float(int(time.time()))  # a record's time holds whole seconds

    def sleep(wait_s):
        passed[0] += wait_s
        sleeps.append(wait_s)
        assert len(sleeps) < 400, "the check waits without end"
        one.on_sleep(len(sleeps))

    def look(where, **options):
        passed[0] += one.read_s
        return real_look(where, **options)

    real_look, stamp = write.look, log.stamp
    monkeypatch.setattr(write, "look", look)
    monkeypatch.setattr(cloud_send, "_now", lambda: began + passed[0])
    monkeypatch.setattr(log, "stamp", lambda when_s=None: stamp(
        began + passed[0] if when_s is None else when_s))
    monkeypatch.setattr(cloud_send, "_monotonic", lambda: passed[0])
    monkeypatch.setattr(cloud_send, "_sleep", sleep)

    def run(**options):
        return checking.check(ROUND, "B1", by="coder", say=said.append,
                              **{"wait_for_result": True, **options})

    def answer(branch=None, **fields):
        return session_push(repo, tmp_path, bare, branch or cloud.branches[-1],
                            result(tree, repo, **fields))

    one.run, one.answer = run, answer
    one.kinds = lambda: [event["type"] for event in log.read_round(path)
                         if event["type"].startswith("check.")]
    return one


def at_sleep(n: int, act):
    return lambda count: act() if count == n else None


@pytest.mark.parametrize("fields, state, kind", [
    ({}, "green", "check.ran"),
    ({"exit": 1, "failed_ids": ["t::broken"]}, "red", "check.ran"),
    ({"exit": 124, "packages": {}}, "unfinished", "check.unfinished"),
])
def test_one_waiting_check_asks_sends_waits_and_records(waits, fields, state, kind):
    waits.on_sleep = at_sleep(2, lambda: waits.answer(**fields))

    done = waits.run()

    assert (done.state, done.passed) == (state, state == "green")
    assert waits.kinds() == ["check.requested", "check.sending", "check.sent", kind]
    assert waits.sleeps == [cloud_send.POLL_S] * 2
    assert len(waits.cloud.fires) == 1
    assert [line for line in waits.said if LINK in line] == [
        line for line in waits.said if "waiting for the result" in line]
    assert len([line for line in waits.said if LINK in line]) == 1
    assert cloud_send.Sessions("proj-a").others("", wait_s=WAIT_S) == 0

    again = waits.run()
    assert (again.state, again.already, len(waits.cloud.fires)) == (state, True, 1)


def test_a_count_that_can_t_be_written_never_decides_how_a_result_ends(
        waits, monkeypatch, capsys):
    waits.on_sleep = at_sleep(1, lambda: (waits.answer(), unwritable(monkeypatch)))

    assert main(["check", ROUND, "B1", "--wait"]) == 0

    assert waits.kinds()[-1] == "check.ran" and "no space left" in capsys.readouterr().err


def test_a_count_that_can_t_be_written_sends_nothing_and_is_worth_running_again(
        waits, monkeypatch, capsys):
    with monkeypatch.context() as patched:
        unwritable(patched)
        assert main(["check", ROUND, "B1", "--wait"]) == 75

    said = capsys.readouterr().err
    assert "no space left" in said and "Traceback" not in said
    assert waits.kinds() == ["check.requested"] and waits.cloud.fires == []
    waits.on_sleep = at_sleep(1, waits.answer)
    assert waits.run().state == "green" and len(waits.cloud.fires) == 1


def test_a_refusal_whose_count_can_t_be_written_is_tried_again(waits, monkeypatch):
    def refused():
        unwritable(patched)
        return answer(status=429, refused="busy")

    waits.cloud.answers = [refused]
    with monkeypatch.context() as patched:
        def slept(n):
            patched.undo() if n == 1 else waits.answer()

        waits.on_sleep = slept
        assert waits.run().state == "green"
    assert len(waits.cloud.fires) == 2
    assert [line for line in waits.said if "no space left" in line]


def test_if_due_sends_and_waits_and_yields_to_a_run_on_record(waits):
    waits.on_sleep = at_sleep(1, waits.answer)

    done = waits.run(wait_for_result=False, if_due=True)
    again = waits.run(wait_for_result=False, if_due=True)

    assert (done.state, len(waits.cloud.fires)) == ("green", 1)
    assert isinstance(again, checking.NotRun) and again.exit_code == 0


def test_if_due_asks_and_sends_afresh_when_a_later_green_here_no_longer_counts(
        waits, start_set, write_config):
    waits.on_sleep = lambda n: waits.answer()
    assert waits.run().state == "green"
    write_config('[projects.proj-a]\nland = "queue"\ncheck_by = "cloud"\n'
                 f"check = {{ command = {toml(FAILS)}, scoped = {toml(PASSES + ' now')} }}\n")
    assert checking.check(ROUND, "B1", by="coder", local=True).passed
    start_set()
    assert waits.run().already and len(waits.cloud.fires) == 1

    done = waits.run(wait_for_result=False, if_due=True)
    again = waits.run(wait_for_result=False, if_due=True)

    assert (done.state, done.already, len(waits.cloud.fires)) == ("green", False, 2)
    assert isinstance(again, checking.NotRun) and again.exit_code == 0
    assert waits.kinds().count("check.requested") == 2


def test_a_plain_check_asks_and_reads_and_never_sends(waits):
    first, second = waits.run(wait_for_result=False), waits.run(wait_for_result=False)

    assert (first.state, second.state) == (cloud_check.ASKED, cloud_check.PENDING)
    assert waits.cloud.fires == [] and waits.kinds() == ["check.requested"]


def test_a_build_the_pick_keeps_here_is_never_sent(waits, start_set, monkeypatch):
    monkeypatch.setattr(checking, "run_pick", lambda look, *, settings: ([], "{name}", None))

    done = waits.run()

    assert isinstance(done, checking.Ran) and waits.cloud.fires == []
    assert waits.kinds() == ["check.ran"]


def test_a_start_the_service_puts_off_is_tried_again_after_what_it_says(waits):
    waits.cloud.answers = [answer(status=429, retry_after_s=130, refused="busy"),
                           answer(status=503, refused="busy")]
    waits.on_sleep = at_sleep(5, waits.answer)

    done = waits.run()

    assert done.state == "green"
    assert waits.sleeps == [60.0, 60.0, 10.0, 60.0, 60.0]
    assert [one["outcome"] for one in events(waits.path, cloud_send.SENT)] == [
        "refused", "refused", "started"]
    assert len({one["push_commit"] for one in events(waits.path, cloud_send.SENDING)}) == 1
    assert len(events(waits.path, cloud_check.REQUESTED)) == 1


def test_a_service_that_puts_every_start_off_ends_with_75_after_wait_s(waits, capsys):
    waits.cloud.answers = [lambda: answer(status=429, retry_after_s=700, refused="busy")] * 9

    assert main(["check", ROUND, "B1", "--wait"]) == 75

    assert "busy" in capsys.readouterr().err
    assert waits.passed[0] == 1000  # never past what is left of wait_s
    assert len(waits.cloud.fires) == 3 and len(events(waits.path, cloud_check.REQUESTED)) == 1
    waits.cloud.answers = []
    waits.on_sleep = at_sleep(len(waits.sleeps) + 1, waits.answer)
    assert waits.run().state == "green"
    assert len(events(waits.path, cloud_check.REQUESTED)) == 1


@pytest.mark.parametrize("retry_after_s", [700, 1000, 5000])
@pytest.mark.parametrize("read_s", [0, 2, 40])
def test_a_service_that_puts_every_start_off_ends_in_wait_s_whatever_it_says(
        waits, retry_after_s, read_s):
    waits.read_s = read_s
    waits.cloud.answers = [lambda: answer(status=429, retry_after_s=retry_after_s,
                                          refused="busy")] * 99

    with pytest.raises(cloud_send.NoResult, match="could not be sent"):
        waits.run()

    # Past wait_s it makes its last try, whose own reads take time too.
    assert 1000 <= waits.passed[0] < 1000 + 20 * read_s + 60
    assert len(waits.cloud.fires) <= 3
    assert check_line.holder(cloud_send.turn_lock("proj-a")) is None


def test_an_earlier_run_s_refusals_in_the_same_row_count_and_its_older_ones_don_t(waits):
    def cut_at(n):
        def ended():
            raise Killed
        waits.on_sleep = at_sleep(len(waits.sleeps) + n, ended)
        with pytest.raises(Killed):
            waits.run()
        waits.on_sleep = lambda _n: None

    waits.cloud.answers = [lambda: answer(status=429, retry_after_s=250, refused="busy")] * 99
    cut_at(5)
    waits.passed[0] += 100
    began = waits.passed[0]
    with pytest.raises(cloud_send.NoResult):
        waits.run()
    assert waits.passed[0] - began == 650  # 350 of the row had passed

    waits.passed[0] += 5000
    cut_at(1)
    waits.passed[0] += 1001
    began = waits.passed[0]
    with pytest.raises(cloud_send.NoResult):
        waits.run()
    assert waits.passed[0] - began == 1000


def test_a_read_that_fails_after_a_newer_request_is_not_measured_by_the_older_one_s_time(
        waits, monkeypatch):
    real, broken = cloud_check.read_result, [False]

    def read_(*args, **options):
        if broken[0]:
            broken[0] = False
            raise cloud_check.ReadFailed(["git", "ls-remote"], "no route")
        return real(*args, **options)

    def slept(n):
        if n == 16:
            checking.check(ROUND, "B1", by="coder", ask_again=True)
        if n == 18:
            waits.answer()

    def slow_start():
        waits.passed[0] += 100
        broken[0] = True  # the read right after it fails
        return started()

    waits.cloud.answers = [started(), slow_start]
    monkeypatch.setattr(cloud_check, "read_result", read_)
    waits.on_sleep = slept

    done = waits.run()

    assert done.state == "green" and waits.passed[0] > 1000
    assert len(waits.cloud.fires) == 2


def test_a_read_that_fails_once_another_check_asked_afresh_is_measured_afresh(
        waits, monkeypatch):
    real, broken = cloud_check.read_result, [0]

    def read_(*args, **options):
        if broken[0]:
            broken[0] -= 1
            raise cloud_check.ReadFailed(["git", "ls-remote"], "no route")
        return real(*args, **options)

    def slept(n):
        if n == 15:
            checking.check(ROUND, "B1", by="coder", ask_again=True)
            broken[0] = 5
        if n == 22:
            waits.answer()

    monkeypatch.setattr(cloud_check, "read_result", read_)
    waits.on_sleep = slept

    assert waits.run().state == "green" and waits.passed[0] > 1000


@pytest.mark.parametrize("given", [answer(status=401, refused="a bad token"),
                                   answer(ready=False, sent=False, refused="a bad token")])
def test_a_send_a_person_must_fix_ends_with_3_and_the_next_run_sends_it(
        waits, capsys, given):
    waits.cloud.answers = [given]

    assert main(["check", ROUND, "B1", "--wait"]) == 3

    assert "a bad token" in capsys.readouterr().err and waits.sleeps == []
    waits.on_sleep = at_sleep(1, waits.answer)
    assert waits.run().state == "green"
    assert len(events(waits.path, cloud_check.REQUESTED)) == 1


def test_an_old_refusal_never_ends_a_fresh_one_s_tries(waits):
    waits.cloud.answers = [answer(status=401, refused="a bad token")]
    with pytest.raises(Refused):
        waits.run()
    waits.cloud.answers = [lambda: answer(status=429, retry_after_s=250, refused="busy")] * 99
    waits.passed[0] += 5000

    with pytest.raises(cloud_send.NoResult):
        waits.run()
    first = sum(waits.sleeps)
    waits.passed[0] += 5000
    with pytest.raises(cloud_send.NoResult):
        waits.run()

    assert (first, sum(waits.sleeps) - first) == (1000, 1000)


def test_no_result_in_wait_s_ends_with_75_and_three_requests_are_the_most(waits, capsys):
    links = [f"https://claude.example/session/{n}" for n in range(4)]
    waits.cloud.answers = [started(link) for link in links]

    for n in range(1, 4):
        assert main(["check", ROUND, "B1", "--wait"]) == 75
        assert len(waits.cloud.fires) == len(events(waits.path, cloud_check.REQUESTED)) == n
        assert links[n - 1] in capsys.readouterr().err
    assert main(["check", ROUND, "B1", "--wait"]) == 3
    refused = capsys.readouterr().err
    assert all(link in refused for link in links[:3]) and "--again" in refused
    assert len(waits.cloud.fires) == 3

    checking.check(ROUND, "B1", by="coder", ask_again=True)
    waits.on_sleep = at_sleep(len(waits.sleeps) + 1, waits.answer)
    assert waits.run().state == "green"
    assert len(waits.cloud.fires) == 4 and waits.cloud.branches[3].endswith("-r4")


def test_a_late_result_of_a_dead_request_is_recorded_and_starts_nothing(waits):
    with pytest.raises(cloud_send.NoResult):
        waits.run()
    waits.passed[0] += 50_000
    waits.answer()

    done = waits.run()

    assert (done.state, len(waits.cloud.fires)) == ("green", 1)
    assert len(events(waits.path, cloud_check.REQUESTED)) == 1


def test_a_result_the_reader_refuses_ends_the_check_and_asks_for_nothing(waits):
    waits.on_sleep = at_sleep(1, lambda: waits.answer(tip="0" * 40))

    done, again = waits.run(), waits.run()

    assert (done.state, again.state) == (cloud_check.UNUSABLE,) * 2
    assert waits.kinds() == ["check.requested", "check.sending", "check.sent"]


def test_a_branch_someone_else_pushed_is_waited_for_and_never_sent(waits):
    branch = ask().branch
    lane_push(waits.tree, branch)
    waits.on_sleep = at_sleep(3, lambda: waits.answer(branch))

    assert waits.run().state == "green"
    assert waits.cloud.fires == [] and len(waits.sleeps) == 3


def test_someone_else_s_branch_with_no_result_is_waited_for_from_the_request(waits):
    lane_push(waits.tree, ask().branch)
    waits.passed[0] += 400

    with pytest.raises(cloud_send.NoResult):
        waits.run()

    assert sum(waits.sleeps) == 600 and waits.cloud.fires == []


def test_a_request_asked_afresh_meanwhile_is_the_one_waited_for(waits):
    def afresh():
        checking.check(ROUND, "B1", by="coder", ask_again=True)

    waits.on_sleep = lambda n: {1: afresh, 2: waits.answer}.get(n, lambda: None)()

    done = waits.run()

    assert done.state == "green" and done.branch.endswith("-r2")
    assert [branch.endswith("-r2") for branch in waits.cloud.branches] == [False, True]


def test_a_request_asked_afresh_during_the_push_is_the_one_started(waits, monkeypatch):
    def push_then_ask(n, run):
        done = run()
        if n == 1:
            checking.check(ROUND, "B1", by="coder", ask_again=True)
        return done

    pushes(monkeypatch, push_then_ask)
    waits.on_sleep = at_sleep(1, waits.answer)

    assert waits.run().state == "green"
    assert [branch.endswith("-r2") for branch in waits.cloud.branches] == [True]


def test_a_result_a_plain_check_recorded_meanwhile_ends_the_wait(waits):
    def overtaken():
        waits.answer(exit=1, failed_ids=["t::broken"])
        waits.run(wait_for_result=False)

    waits.on_sleep = at_sleep(1, overtaken)

    done = waits.run()

    assert (done.state, done.already, len(waits.cloud.fires)) == ("red", True, 1)
    assert waits.kinds().count("check.ran") == 1


def test_a_build_that_moves_while_it_waits_records_nothing_and_asks_for_nothing(waits):
    waits.on_sleep = at_sleep(1, lambda: waits.tree.commit("more.txt", "more"))

    with pytest.raises(Refused, match="moved from"):
        waits.run()

    assert waits.kinds() == ["check.requested", "check.sending", "check.sent"]


# -- changes not committed beside a session that was sent ----------------------------------

#: What the build's gate says of a worktree that holds changes not committed.
UNCOMMITTED = "holds changes not committed"


def unsaved(tree) -> None:
    """A change to a tracked file of the build's worktree, not committed."""
    (tree.root / "work.txt").write_text("changed, not committed\n")


def gone_while_waiting(waits) -> None:
    """A waiting check that started a session ends here, with the session going."""

    def ends():
        raise Killed

    waits.on_sleep = at_sleep(1, ends)
    with pytest.raises(Killed):
        waits.run()
    waits.on_sleep = lambda _n: None


@pytest.mark.parametrize("fields, code", [({}, 0), ({"exit": 1, "failed_ids": ["t::x"]}, 1)],
                         ids=["green", "red"])
def test_a_result_that_comes_after_the_worktree_changed_is_recorded(waits, fields, code):
    waits.on_sleep = lambda n: {1: lambda: unsaved(waits.tree),
                                3: lambda: waits.answer(**fields)}.get(n, lambda: None)()

    assert main(["check", ROUND, "B1", "--wait"]) == code

    assert waits.kinds() == ["check.requested", "check.sending", "check.sent", "check.ran"]
    assert len(waits.cloud.fires) == 1 and len(waits.sleeps) == 3
    assert cloud_send.Sessions("proj-a").others("", wait_s=WAIT_S) == 0


def test_a_check_started_again_beside_a_changed_worktree_records_the_result(waits):
    gone_while_waiting(waits)
    unsaved(waits.tree)
    waits.answer()

    done = waits.run()

    assert (done.state, done.already, len(waits.cloud.fires)) == ("green", False, 1)
    assert waits.kinds().count("check.requested") == 1
    assert waits.kinds()[-1] == "check.ran"


def test_a_check_started_again_beside_a_changed_worktree_waits_for_the_session(waits):
    gone_while_waiting(waits)
    unsaved(waits.tree)
    waits.on_sleep = at_sleep(len(waits.sleeps) + 2, waits.answer)

    done = waits.run()

    assert (done.state, len(waits.cloud.fires)) == ("green", 1)
    assert waits.kinds().count("check.requested") == 1
    assert any("waiting for the result" in said for said in waits.said[-3:])


def test_a_plain_check_records_a_result_that_is_there_beside_a_changed_worktree(waits):
    gone_while_waiting(waits)
    unsaved(waits.tree)
    waits.answer()

    done = waits.run(wait_for_result=False)

    assert (done.state, len(waits.cloud.fires)) == ("green", 1)
    assert waits.kinds()[-1] == "check.ran"


@pytest.mark.parametrize("options", [{}, {"wait_for_result": False}], ids=["--wait", "plain"])
def test_a_changed_worktree_with_no_request_is_refused_and_nothing_is_asked(waits, options):
    unsaved(waits.tree)

    with pytest.raises(Refused, match=UNCOMMITTED):
        waits.run(**options)

    assert waits.kinds() == [] and waits.cloud.fires == []


def test_a_changed_worktree_refuses_a_request_asked_and_not_sent(waits):
    branch = ask().branch
    unsaved(waits.tree)

    with pytest.raises(Refused, match=UNCOMMITTED):
        waits.run()

    assert waits.kinds() == ["check.requested"] and waits.cloud.fires == []
    assert cloud_send.remote_head(waits.tree.root, remote="origin", branch=branch) is None


def test_a_changed_worktree_refuses_the_push_of_a_send_cut_before_it(waits):
    on_record(waits.path, ask().request, CUT)  # the send on record, nothing pushed
    unsaved(waits.tree)

    with pytest.raises(Refused, match=UNCOMMITTED):
        waits.run()

    assert waits.kinds() == ["check.requested", "check.sending"] and waits.cloud.fires == []
    assert cloud_send.Sessions("proj-a").others("", wait_s=WAIT_S) == 0


def test_a_changed_worktree_refuses_a_fresh_request_beside_a_session_that_goes(waits):
    gone_while_waiting(waits)
    unsaved(waits.tree)

    with pytest.raises(Refused, match=UNCOMMITTED):
        checking.check(ROUND, "B1", by="coder", ask_again=True)

    assert waits.kinds().count("check.requested") == 1 and len(waits.cloud.fires) == 1


def test_a_tip_that_moves_after_the_worktree_changed_records_nothing(waits):
    waits.on_sleep = lambda n: {1: lambda: unsaved(waits.tree),
                                2: lambda: waits.tree.commit("work.txt", "committed now"),
                                3: waits.answer}.get(n, lambda: None)()

    with pytest.raises(Refused, match="moved from") as caught:
        waits.run()

    assert "while its check was in the cloud, so nothing is recorded" in str(caught.value)
    assert waits.kinds() == ["check.requested", "check.sending", "check.sent"]


def test_a_request_asked_meanwhile_is_taken_and_no_second_one_recorded(waits, monkeypatch):
    real = cloud_send.Checked.ask

    def overtaken(self, *args, **options):
        monkeypatch.setattr(cloud_send.Checked, "ask", real)
        ask()
        assert real(self, *args, **options) is None

    monkeypatch.setattr(cloud_send.Checked, "ask", overtaken)
    waits.on_sleep = at_sleep(1, waits.answer)

    assert waits.run().state == "green"
    assert waits.kinds().count("check.requested") == len(waits.cloud.fires) == 1


@pytest.mark.parametrize("cut", ["asked", *CUTS])
def test_a_check_ended_after_any_step_and_run_again_starts_one_session(
        waits, monkeypatch, start_set, cut):
    start_set(at_once=1)
    where, name, before, _again = (cloud_send.Checked, "ask", False, True) if (
        cut == "asked") else CUTS[cut]
    with monkeypatch.context() as patched:
        patched.setattr(cloud_send.Sessions, "remove", lambda self, branch: None)
        kill(patched, where, name, before=before)
        with pytest.raises(Killed):
            waits.run()
    fired = len(waits.cloud.fires)
    slept = len(waits.sleeps)

    if cut in NEVER_STARTED:
        # Whether a session started can't be known: it is waited for, and dies.
        with pytest.raises(cloud_send.NoResult):
            waits.run()
        assert waits.cloud.fires == []
        slept = len(waits.sleeps)
    branch = events(waits.path, cloud_check.REQUESTED)[-1]["branch"]
    waits.on_sleep = at_sleep(slept + 1, lambda: waits.answer(
        waits.cloud.branches[-1] if waits.cloud.branches else branch))
    done = waits.run()

    assert done.state == "green" and fired <= 1
    assert len(waits.cloud.fires) == len(set(waits.cloud.branches)) == 1


def test_a_third_session_waits_until_one_of_two_ends(waits):
    counted = cloud_send.Sessions("proj-a")
    # The checks that started them are gone; what they started still counts.
    counted.add("one", wait_s=5000, at_once=2)
    counted.add("two", wait_s=150, at_once=2)
    sent_at = []

    def fired():
        sent_at.append(waits.passed[0])
        return started()

    waits.cloud.answers = [fired]
    waits.on_sleep = at_sleep(4, waits.answer)

    assert waits.run().state == "green"
    assert sent_at == [180.0]
    assert [line for line in waits.said if "waiting to send" in line] == [
        "waiting to send: 2 of proj-a's cloud sessions going, at most 2 at once; 0 checks "
        "ahead"]


#: The branch a planted booking counts, and the later request a full cloud keeps from sending.
BOOKED, NEXT = "claude/cloud-check-booked", "claude/cloud-check-next"


def open_check(waits) -> cloud_send.Checked:
    """A check of the build `waits` opened, past the read of that build."""
    read = settings.load()
    one = cloud_send.Checked(
        ROUND, "B1", repo="proj-a", by="coder", settings=read,
        home=folders.home("proj-a", read), slug="a-round", stamp=quiet.record_stamp(),
        say=waits.said.append)
    one.read_build(write.look(one.where, wait_s=30))
    return one


def push_unusable(repo, tmp_path, bare, branch: str) -> None:
    """Push `branch` holding neither the tip's tree nor a result."""
    clone = tmp_path / "not-a-result"
    repo.git("clone", "-q", str(bare), str(clone))
    other = type(repo)(clone)
    other.commit("not-the-tip.txt", "no")
    other.git("push", "-q", "origin", f"HEAD:refs/heads/{branch}")


def plant(waits, repo, tmp_path, kind: str) -> str:  # noqa: F811 -- repo is a fixture
    """Count a session for an older request that reads as `kind`, then record a newer
    unsent request on `NEXT`. The booking is `BOOKED`."""
    path, tree = waits.path, waits.tree
    tip, base = tree.rev(), repo.rev("main")
    fields = {"stage": "B1", "commit": tip, "merge_base": base, "branch": BOOKED}
    old = log.append(path, cloud_check.REQUESTED, fields, by="coder")
    if kind == "refused":
        on_record(path, old, REFUSED)
    elif kind == "done":
        log.append(path, "check.ran", {
            "stage": "B1", "step": "check", "by": "cloud", "branch": BOOKED,
            "commit": tip, "merge_base": base, "exit_code": 0}, by="coder")
    elif kind == "answered":
        lane_push(tree, BOOKED)
        session_push(repo, tmp_path, waits.bare, BOOKED, result(tree, repo))
    elif kind == "running":
        on_record(path, old, STARTED)
        lane_push(tree, BOOKED)
    elif kind == "between":
        on_record(path, old, CUT)
        lane_push(tree, BOOKED)
    elif kind == "unusable":
        push_unusable(repo, tmp_path, waits.bare, BOOKED)
    elif kind == "dead":
        ago = log.stamp(cloud_send._now() - WAIT_S - 5)
        sending = {**fields, "push_commit": CODE}
        log.append(path, cloud_send.SENDING, sending, by="coder", at=ago)
        log.append(path, cloud_send.SENT,
                   {**sending, "outcome": STARTED, "retry": None}, by="coder", at=ago)
    elif kind != "unsent":
        raise AssertionError(kind)
    log.append(path, cloud_check.REQUESTED, {**fields, "branch": NEXT}, by="coder")
    assert cloud_send.Sessions("proj-a").add(
        BOOKED, wait_s=5000.0 if kind == "dead" else WAIT_S, at_once=9,
        request={"round": ROUND, "stage": "B1", "n": old["n"]})
    return BOOKED


def book(waits, repo, branches) -> list[str]:  # noqa: F811 -- repo is a fixture
    """Record an unsent request on each of `branches`, then one on `NEXT`, and count a
    session for each of `branches`, in that order."""
    tip, base = waits.tree.rev(), repo.rev("main")
    fields = {"stage": "B1", "commit": tip, "merge_base": base}
    asked = [log.append(waits.path, cloud_check.REQUESTED, {**fields, "branch": branch},
                        by="coder") for branch in branches]
    log.append(waits.path, cloud_check.REQUESTED, {**fields, "branch": NEXT}, by="coder")
    for branch, one in zip(branches, asked, strict=True):
        assert cloud_send.Sessions("proj-a").add(
            branch, wait_s=WAIT_S, at_once=9,
            request={"round": ROUND, "stage": "B1", "n": one["n"]})
    return list(branches)


def request_state(waits, branch: str) -> str:
    """How the request `branch`'s booking names stands, as the check that gives it away reads it."""
    one = open_check(waits)
    view = write.look(one.where, wait_s=30)
    request = cloud_send._request_numbered(view.state, "B1", counted_request(branch)["n"])
    table = one.table()
    read = None
    if cloud_check.result_of(view.state, "B1", request) is None:
        read = cloud_check.read_result(
            one.look.worktree, remote=str(table["remote"]), branch=str(request["branch"]),
            tip=str(request["commit"]), base=str(request["merge_base"]))
    return cloud_send.standing(
        view.state, "B1", request, read, wait_s=float(table["wait_s"]),
        passed_s=one.clock.passed_s).state


def drop_git_locks(tree) -> None:
    """Remove lock files a killed git left in `tree`, so a later push in the test can run."""
    for args in (("--absolute-git-dir",), ("--path-format=absolute", "--git-common-dir")):
        root = Path(tree.git("rev-parse", *args))
        if root.is_dir():
            for lock in root.rglob("*.lock"):
                lock.unlink(missing_ok=True)


@pytest.mark.parametrize("kind", ["unsent", "refused", "done", "answered"])
def test_a_booking_nothing_is_going_for_is_given_to_the_next_check(
        waits, repo, tmp_path, start_set, kind):  # noqa: F811 -- repo is a fixture
    start_set(at_once=1)
    old = plant(waits, repo, tmp_path, kind)
    asked = events(waits.path, cloud_check.REQUESTED)
    assert counted_request(old)["n"] == asked[0]["n"] != asked[-1]["n"]
    waits.on_sleep = at_sleep(2, waits.answer)

    assert waits.run().state == "green"

    assert waits.sleeps == [cloud_send.POLL_S] * 2 and waits.cloud.branches == [NEXT]
    assert old not in counted_rows()


@pytest.mark.parametrize("kind", ["running", "between"])
def test_a_booking_that_may_still_be_going_stays_until_its_branch_holds_a_result(
        waits, repo, tmp_path, start_set, kind):  # noqa: F811 -- repo is a fixture
    start_set(at_once=1)
    old = plant(waits, repo, tmp_path, kind)
    sent_at = []

    def fired():
        sent_at.append(waits.passed[0])
        return started()

    def on_sleep(n):
        if n == 2:
            session_push(repo, tmp_path, waits.bare, old, result(waits.tree, repo))
        elif n == 3:
            waits.answer()

    waits.cloud.answers, waits.on_sleep = [fired], on_sleep

    assert waits.run().state == "green"

    assert sent_at == [2 * cloud_send.POLL_S] and waits.passed[0] < WAIT_S
    assert len(waits.cloud.fires) == 1 and old not in counted_rows()


@pytest.mark.parametrize("kind, state", [
    ("unusable", cloud_check.UNUSABLE), ("dead", cloud_send.DEAD)])
def test_a_booking_left_unusable_or_dead_stays_until_its_time(
        waits, repo, tmp_path, start_set, kind, state):  # noqa: F811 -- repo is a fixture
    start_set(at_once=1)
    old = plant(waits, repo, tmp_path, kind)

    assert request_state(waits, old) == state
    open_check(waits)._give_idle_bookings(NEXT)

    assert old in counted_rows()
    waits.passed[0] += 5000
    assert cloud_send.Sessions("proj-a").others(NEXT, wait_s=WAIT_S) == 0


def test_a_full_cloud_is_looked_over_no_more_often_than_a_poll(
        waits, repo, tmp_path, start_set, monkeypatch):  # noqa: F811 -- repo is a fixture
    start_set(at_once=1)
    old = plant(waits, repo, tmp_path, "running")
    reads = []
    real = cloud_check.read_result

    def read_(*args, **options):
        reads.append(options.get("branch"))
        return real(*args, **options)

    monkeypatch.setattr(cloud_check, "read_result", read_)
    one = open_check(waits)
    one._give_idle_bookings(NEXT)
    one._give_idle_bookings(NEXT)

    assert reads.count(old) == 1 and old in counted_rows()
    waits.passed[0] += cloud_send.POLL_S
    one._give_idle_bookings(NEXT)
    assert reads.count(old) == 2


def test_a_remote_that_gives_no_answer_keeps_the_booking_and_says_nothing(
        waits, repo, tmp_path, start_set, monkeypatch):  # noqa: F811 -- repo is a fixture
    start_set(at_once=1)
    old = plant(waits, repo, tmp_path, "unsent")

    def read_(*_args, **_options):
        raise cloud_check.ReadFailed(["git", "ls-remote"], "no route")

    monkeypatch.setattr(cloud_check, "read_result", read_)
    open_check(waits)._give_idle_bookings(NEXT)

    assert old in counted_rows()
    assert not any("no route" in line for line in waits.said)


def test_a_look_ends_at_a_read_that_fails_and_the_next_starts_after_it(
        waits, repo, tmp_path, start_set, monkeypatch):  # noqa: F811 -- repo is a fixture
    start_set(at_once=1)
    failing, idle = book(waits, repo, [f"{BOOKED}-a", f"{BOOKED}-b"])
    reads = []
    real = cloud_check.read_result

    def read_(*args, **options):
        reads.append(options["branch"])
        assert 0 < options["within_s"] <= cloud_send.LOOK_S
        if options["branch"] == failing:
            raise cloud_check.ReadFailed(["git", "ls-remote"], "no answer")
        return real(*args, **options)

    monkeypatch.setattr(cloud_check, "read_result", read_)
    one = open_check(waits)
    one._give_idle_bookings(NEXT)

    assert reads == [failing] and set(counted_rows()) == {failing, idle}
    waits.passed[0] += cloud_send.POLL_S
    one._give_idle_bookings(NEXT)

    assert reads == [failing, idle, failing] and set(counted_rows()) == {failing}
    assert not any("no answer" in line for line in waits.said)


def test_a_look_gives_the_remote_no_longer_than_its_time(
        waits, repo, tmp_path, start_set, monkeypatch):  # noqa: F811 -- repo is a fixture
    start_set(at_once=1)
    booked = book(waits, repo, [f"{BOOKED}-a", f"{BOOKED}-b", f"{BOOKED}-c"])
    given = []

    def hangs(argv, cwd, *, ok=(0,), timeout_s=cloud_check.FETCH_TIMEOUT_S):
        given.append((argv[-1], timeout_s))
        raise cloud_check.ReadFailed(argv, f"gave no answer in {timeout_s:g} s")

    monkeypatch.setattr(cloud_check, "_git", hangs)
    one = open_check(waits)
    for _look in booked:
        one._give_idle_bookings(NEXT)
        waits.passed[0] += cloud_send.POLL_S

    assert [ref for ref, _s in given] == [f"refs/heads/{branch}" for branch in booked]
    assert all(0 < timeout_s <= cloud_send.LOOK_S for _ref, timeout_s in given)
    assert cloud_send.LOOK_S < check_line.TICKET_STALE_S
    assert set(counted_rows()) == set(booked)


REQUEST_HOLDER = textwrap.dedent("""\
    import sys
    from pathlib import Path
    from moxi import files
    with files.lock(Path(sys.argv[1])):
        print("held", flush=True)
        sys.stdin.read()
    """)


def test_a_held_request_lock_keeps_the_booking_until_the_lock_is_free(
        waits, repo, tmp_path, start_set):  # noqa: F811 -- repo is a fixture
    start_set(at_once=1)
    old = plant(waits, repo, tmp_path, "unsent")
    one = open_check(waits)
    lock = cloud_send.request_lock("proj-a", ROUND, "B1")
    holder = subprocess.Popen(
        [sys.executable, "-c", REQUEST_HOLDER, str(lock)], text=True,
        stdin=subprocess.PIPE, stdout=subprocess.PIPE)
    try:
        assert holder.stdout.readline().strip() == "held"
        one._give_idle_bookings(NEXT)
        assert old in counted_rows()
    finally:
        holder.stdin.close()
        holder.wait(timeout=15)
    waits.passed[0] += cloud_send.POLL_S
    one._give_idle_bookings(NEXT)

    assert old not in counted_rows()
    assert not any("locked" in line for line in waits.said)


KILLED_CHECK = textwrap.dedent("""\
    import sys
    from types import SimpleNamespace
    from moxi import modules
    from moxi_rounds import checking

    real = modules.load

    def load(name, *, interface=None):
        if name == "cloud":
            return SimpleNamespace(
                ok=True, api=SimpleNamespace(fire=lambda task, text: None),
                state="ok", reason="")
        return real(name, interface=interface)

    modules.load = load
    checking.check(sys.argv[1], "B1", by="coder", wait_for_result=True)
    """)


def kill_group(proc: subprocess.Popen) -> None:
    """End `proc` and the group it leads. A group already gone is left."""
    if proc.poll() is not None:
        return
    try:
        os.killpg(proc.pid, signal.SIGKILL)
    except ProcessLookupError:
        return
    proc.wait(timeout=15)


@pytest.mark.skipif(sys.platform == "win32",
                    reason="ending the push's process group is POSIX's")
def test_a_process_killed_during_its_push_gives_its_place_to_the_next_check(
        waits, repo, tmp_path, start_set):  # noqa: F811 -- repo is a fixture
    start_set(at_once=1)
    ready = tmp_path / "push-ready"
    hooks = waits.tree.git("rev-parse", "--path-format=absolute", "--git-path", "hooks")
    hook = Path(waits.tree.root).joinpath(hooks, "pre-push")
    hook.parent.mkdir(exist_ok=True)
    hook.write_text("#!/bin/sh\nprintf x > " + shlex.quote(str(ready)) + "\nsleep 120\n")
    hook.chmod(0o755)
    script = tmp_path / "killed-check.py"
    script.write_text(KILLED_CHECK)
    err = tmp_path / "killed-err.txt"
    with err.open("w") as err_fh:
        proc = subprocess.Popen(
            [sys.executable, str(script), ROUND], start_new_session=True,
            stderr=err_fh, stdout=subprocess.DEVNULL)
        try:
            deadline = time.monotonic() + 45
            while not ready.exists() and time.monotonic() < deadline:
                if proc.poll() is not None:
                    break
                time.sleep(0.05)
            reached = ready.exists()
            if reached:
                kill_group(proc)
        finally:
            kill_group(proc)
            hook.unlink(missing_ok=True)
    assert reached, err.read_text()[-2000:]
    drop_git_locks(waits.tree)
    killed = events(waits.path, cloud_check.REQUESTED)[-1]

    assert events(waits.path, cloud_send.SENDING)
    assert events(waits.path, cloud_send.SENT) == []
    assert cloud_send.remote_head(
        waits.tree.root, remote="origin", branch=killed["branch"]) is None
    assert killed["branch"] in counted_rows()
    named = counted_request(killed["branch"])
    assert (named["round"], named["stage"], named["n"]) == (ROUND, "B1", killed["n"])

    log.append(waits.path, cloud_check.REQUESTED, {
        "stage": "B1", "commit": waits.tree.rev(), "merge_base": repo.rev("main"),
        "branch": killed["branch"] + "-next"}, by="coder")
    waits.on_sleep = at_sleep(2, waits.answer)

    assert waits.run().state == "green"

    assert sum(waits.sleeps) < WAIT_S
    assert waits.cloud.branches == [killed["branch"] + "-next"]
    assert killed["branch"] not in counted_rows()


def test_at_once_is_read_again_at_each_poll(waits, start_set):
    cloud_send.Sessions("proj-a").add("one", wait_s=5000, at_once=9)
    start_set(at_once=1)
    waits.on_sleep = lambda n: {2: lambda: start_set(at_once=2),
                                3: waits.answer}.get(n, lambda: None)()

    assert waits.run().state == "green"


def test_a_remote_that_can_t_be_read_is_read_again_and_ends_with_75(waits, monkeypatch):
    real, broken = cloud_check.read_result, [2]

    def read_(*args, **options):
        if broken[0]:
            broken[0] -= 1
            raise cloud_check.ReadFailed(["git", "ls-remote"], "no route")
        return real(*args, **options)

    monkeypatch.setattr(cloud_check, "read_result", read_)
    waits.on_sleep = at_sleep(3, waits.answer)
    assert waits.run().state == "green"
    assert len([line for line in waits.said if "no route" in line]) == 1

    checking.check(ROUND, "B1", by="coder", ask_again=True)
    broken[0], began = 10_000, waits.passed[0]
    with pytest.raises(cloud_send.NoResult, match="no route"):
        waits.run()
    assert 1000 <= waits.passed[0] - began <= 1060 and len(waits.cloud.fires) == 1


def test_a_round_s_lock_that_is_held_is_waited_for_and_ends_with_75(waits, monkeypatch):
    real, held = write.look, [3]

    def look(where, **options):
        if held[0]:
            held[0] -= 1
            raise Locked(waits.path, 1, 30)
        return real(where, **options)

    monkeypatch.setattr(write, "look", look)
    waits.on_sleep = at_sleep(4, waits.answer)
    assert waits.run().state == "green"
    held[0] = 10_000
    assert main(["check", ROUND, "B1", "--wait"]) == 75


def test_a_lock_held_as_the_builds_level_is_read_is_waited_for_too(waits, monkeypatch):
    real, looks = write.look, [0]

    def look(where, **options):
        looks[0] += 1
        if looks[0] == 2:
            raise Locked(waits.path, 1, 30)
        return real(where, **options)

    monkeypatch.setattr(write, "look", look)
    waits.on_sleep = at_sleep(2, waits.answer)
    assert waits.run().state == "green"
    assert len([line for line in waits.said if "trying again every" in line]) == 1


def held_from(waits, monkeypatch, for_s: float) -> dict:
    """The round's lock as another process holds it for `for_s` seconds from the time
    `held["from"]` is set to; each ask in that time takes the whole of its wait."""
    held = {"from": None, "asks": 0}

    def behind(real):
        def act(where, **options):
            began = held["from"]
            if began is not None and waits.passed[0] < began + for_s:
                held["asks"] += 1
                assert held["asks"] < 400, "the lock is asked for without end"
                waits.passed[0] += options["wait_s"]
                raise Locked(waits.path, 1, options["wait_s"])
            return real(where, **options)
        return act

    monkeypatch.setattr(write, "look", behind(write.look))
    monkeypatch.setattr(write, "record", behind(write.record))
    return held


def hold_after_push(waits, monkeypatch, for_s: float, *, nth: int = 1) -> dict:
    """`held_from`, from the last look of the `nth` try, just after its push."""
    held, tries = held_from(waits, monkeypatch, for_s), [0]
    real = cloud_send.Checked._look_before_start

    def look(self, *args, **options):
        tries[0] += 1
        if tries[0] == nth:
            held["from"] = waits.passed[0]
        return real(self, *args, **options)

    monkeypatch.setattr(cloud_send.Checked, "_look_before_start", look)
    return held


@pytest.mark.parametrize("for_s", [400, 900])
def test_a_lock_held_long_after_the_push_and_then_free_gives_one_start(
        waits, monkeypatch, for_s):
    hold_after_push(waits, monkeypatch, for_s)
    waits.on_sleep = at_sleep(1, waits.answer)

    assert waits.run().state == "green"

    assert len(waits.cloud.fires) == 1 and waits.passed[0] < for_s + 100
    assert waits.kinds() == ["check.requested", "check.sending", "check.sent", "check.ran"]
    assert len([line for line in waits.said if "not started yet" in line]) == 1


def test_a_lock_held_after_the_push_until_wait_s_ends_with_75_and_says_nothing_started(
        waits, monkeypatch, capsys):
    held = hold_after_push(waits, monkeypatch, 10_000)

    assert main(["check", ROUND, "B1", "--wait"]) == 75

    said = capsys.readouterr().err
    assert "no session was started" in said and "waiting for the result" not in said
    assert waits.cloud.fires == [] and waits.sleeps == []
    assert 1000 <= waits.passed[0] <= 1030
    assert check_line.holder(cloud_send.turn_lock("proj-a")) is None
    assert cloud_send.Sessions("proj-a").others("", wait_s=WAIT_S) == 0

    # The next run waits for nothing that never was: it asks afresh at once.
    held["from"], began = None, waits.passed[0]
    waits.on_sleep = at_sleep(1, waits.answer)
    assert waits.run().state == "green"
    assert len(waits.cloud.fires) == 1 and waits.passed[0] - began == cloud_send.POLL_S


def test_the_lock_held_in_a_row_of_refusals_counts_against_the_same_wait_s(
        waits, monkeypatch):
    waits.cloud.answers = [lambda: answer(status=429, retry_after_s=600, refused="busy")]
    hold_after_push(waits, monkeypatch, 10_000, nth=2)

    with pytest.raises(cloud_send.NoResult, match="no session was started"):
        waits.run()

    assert 1000 <= waits.passed[0] <= 1030 and len(waits.cloud.fires) == 1


def test_the_time_the_lock_took_counts_against_the_refusals_that_follow(waits, monkeypatch):
    waits.cloud.answers = [lambda: answer(status=429, refused="busy")] * 99
    hold_after_push(waits, monkeypatch, 600)

    with pytest.raises(cloud_send.NoResult, match="could not be sent"):
        waits.run()

    assert 1000 <= waits.passed[0] <= 1060


def refused_behind_the_lock(waits, monkeypatch, for_s: float, **fields) -> dict:
    """`held_from`, from the service's first answer, a refusal."""
    held = held_from(waits, monkeypatch, for_s)

    def refuse():
        held["from"] = waits.passed[0]
        return answer(refused="not now", **fields)

    waits.cloud.answers = [refuse]
    return held


def test_a_refusal_the_lock_kept_off_the_record_is_recorded_and_tried_again(
        waits, monkeypatch):
    refused_behind_the_lock(waits, monkeypatch, 400, status=429)
    waits.on_sleep = at_sleep(2, waits.answer)

    assert waits.run().state == "green"

    assert [one["outcome"] for one in events(waits.path, cloud_send.SENT)] == [
        REFUSED, STARTED]
    assert len(waits.cloud.fires) == 2 and waits.passed[0] < 600


@pytest.mark.parametrize("status", [429, 401])
def test_a_refusal_that_can_t_be_recorded_in_wait_s_ends_with_75_and_waits_for_no_session(
        waits, monkeypatch, capsys, status):
    refused_behind_the_lock(waits, monkeypatch, 10_000, status=status)

    assert main(["check", ROUND, "B1", "--wait"]) == 75

    said = capsys.readouterr().err
    assert "no session was started (not now)" in said
    assert "waiting for the result" not in said
    assert len(waits.cloud.fires) == 1 and waits.sleeps == []
    assert 1000 <= waits.passed[0] <= 1030


@pytest.mark.parametrize("table, option", [
    ("", "if_due"), ('check_by = "cloud"\n', "if_due"),
    ('check_by = "cloud"\n', "wait_for_result")])
def test_a_held_lock_refuses_a_check_rounds_doesn_t_send_at_once_whatever_others_set(
        waits, write_config, monkeypatch, table, option):
    check = f"check = {{ command = {toml(PASSES)}, scoped = {toml(PASSES)} }}\n"
    write_config(f'[projects.proj-a]\nland = "queue"\n{table}{check}'
                 f'[projects.proj-b]\nland = "queue"\ncheck_by = "cloud"\n{check}'
                 'cloud_check = { start = "check", wait_s = 1000 }\n')

    def held(where, **options):
        raise Locked(waits.path, 1, 30)

    monkeypatch.setattr(write, "look", held)

    with pytest.raises(Locked):
        waits.run(**{"wait_for_result": False, option: True})
    assert waits.sleeps == []


def test_a_waiting_check_leaves_the_queue_s_count_once_and_never_comes_back(
        waits, monkeypatch):
    calls = []
    count = SimpleNamespace(leave=lambda waits_on: calls.append(("leave", waits_on)),
                            end=lambda: calls.append(("end",)))
    monkeypatch.setattr(cloud_send.queue_count, "found", lambda *a, **o: count)
    waits.on_sleep = lambda n: (calls.append(("sleep",)),
                                waits.answer() if n == 2 else None)

    waits.run()

    assert calls == [("leave", "a cloud session"), ("sleep",), ("sleep",), ("end",)]


# -- the build's level in the line for the turn ----------------------------------------------

@pytest.fixture
def ahead(monkeypatch):
    """`ahead(**fields)`: another check's ticket in the line for proj-a's turn to send,
    taken before this one's, with `fields` (none: a ticket as an older Moxi took it, with
    no level). `ahead.polls(act)` calls `act(n)` at the line's `n`-th poll, and the line's
    polls take no real time; the level is read again at every poll."""
    monkeypatch.setattr(checking, "LEVEL_READ_S", 0.0)
    turn = cloud_send.turn_lock("proj-a")
    taken, polls, acts = [], [0], [lambda n: None]

    def take(**fields):
        taken.append(check_line.take(turn, {**check_line.me(), write.ROUND: "proj-a/other",
                                            "stage": "B1", "step": "send", **fields}))
        return taken[-1]

    def poll(_wait_s) -> None:
        polls[0] += 1
        assert polls[0] < 400, "the check waits without end"
        acts[0](polls[0])

    monkeypatch.setattr(check_line, "_sleep", poll)
    take.polls = lambda act: acts.__setitem__(0, act)
    take.turn, take.count = turn, polls
    yield take
    for ticket in taken:
        check_line.leave(turn, ticket)


def mine(turn: Path) -> dict:
    """The fields of this check's ticket in the line for the turn."""
    return next(dict(one.fields) for one in check_line.tickets(turn)
                if one.fields.get(write.ROUND) == ROUND)


@pytest.mark.parametrize("level, theirs, waited", [
    (None, {}, True),
    (None, {"level_order": -1, "rank": 5}, True),
    ((-1, 5), {}, False),
    ((-1, 5), {"level_order": -1, "rank": 5}, True),
    ((-1, 5), {"level_order": -1, "rank": 2}, False),
])
def test_a_check_waits_for_the_turn_at_its_builds_level_and_rank(
        waits, ahead, level, theirs, waited):
    """A ticket with no level stands at the plain level, rank 0, as an older Moxi's does;
    a plain check behind one still gets its turn once it is gone."""
    if level is not None:
        set_level(waits.path, "priority", side="before", rank=level[1])
    other, seen = ahead(**theirs), []

    def at_poll(n: int) -> None:
        seen.append(mine(ahead.turn))
        check_line.leave(ahead.turn, other)

    ahead.polls(at_poll)
    waits.on_sleep = at_sleep(1, waits.answer)

    assert waits.run().state == "green"
    assert bool(seen) is waited
    if seen:
        stands = {key: seen[0].get(key) for key in ("level_order", "rank")}
        assert stands == ({"level_order": None, "rank": None} if level is None
                          else {"level_order": -1, "rank": 5})


def test_a_level_set_while_the_check_waits_for_the_turn_moves_its_ticket(waits, ahead):
    other = ahead()
    ahead.polls(lambda n: set_level(waits.path, "priority", side="before", rank=5)
                if n == 1 else None)
    waits.on_sleep = at_sleep(1, waits.answer)

    assert waits.run().state == "green"
    assert check_line.ticket_at(other) is not None  # it was gone past, never waited out
    assert any("so its ticket moves there in the check line" in line for line in waits.said)


def test_a_level_that_moves_leaves_a_ticket_taken_at_the_checks_number_in_the_turns_line(
        waits, ahead, monkeypatch):
    """The check's ticket is gone and another check has its number as its level is read."""
    ahead()
    real, theirs = checking._LevelWatch.read, []

    def read(watch) -> None:
        real(watch)
        if watch.stands() != (0, 0) and not theirs:
            [own] = [one.path for one in check_line.tickets(ahead.turn)
                     if one.fields.get(write.ROUND) == ROUND]
            check_line.remove(own)
            assert ahead() == own
            theirs.append((own, check_line.ticket_at(own).fields))

    monkeypatch.setattr(checking._LevelWatch, "read", read)
    ahead.polls(lambda n: set_level(waits.path, "priority", side="before", rank=5)
                if n == 1 else None)
    waits.on_sleep = at_sleep(1, waits.answer)

    assert waits.run().state == "green"
    [(path, fields)] = theirs
    assert check_line.ticket_at(path).fields == fields


def test_a_build_parked_while_its_check_waits_for_the_turn_leaves_the_line(
        waits, ahead, monkeypatch):
    other, out = ahead(), []

    def released(_wait_s) -> None:
        out.append(check_line.tickets(ahead.turn))
        release(waits.path)
        check_line.leave(ahead.turn, other)

    monkeypatch.setattr(checking, "_sleep", released)
    ahead.polls(lambda n: park(waits.path) if n == 1 else None)
    waits.on_sleep = at_sleep(1, waits.answer)

    assert waits.run().state == "green"
    assert [[one.path for one in tickets] for tickets in out] == [[other]]
    assert any(LEAVES in line for line in waits.said)
    assert any(COMES_BACK in line for line in waits.said)


def test_first_goes_ahead_in_the_line_for_the_turn_without_check_places(waits, ahead):
    ahead(priority=2)
    waits.on_sleep = at_sleep(1, waits.answer)

    assert waits.run(first=True).state == "green"
    assert ahead.count[0] == 0
    assert all("check ahead" not in line for line in waits.said)


# -- an update of the install ------------------------------------------------------------------

@pytest.fixture
def install(monkeypatch, waits):
    """`install.begin()` has an update of the install pending. A check that waits for it
    finds it done and starts again with exit 99, `restarts` of them so far; `held` is what
    was still held as each began to wait, and `kinds` what was on record then."""
    one = SimpleNamespace(restarts=0, held=[], kinds=[],
                          begin=lambda: quiet.write_pending(["update"]))
    turn = cloud_send.turn_lock("proj-a")

    def wait_clear(*, env=None, prefix=None, poll_s=0):
        requests = cloud_send.request_lock("proj-a", "a-round", "B1")
        with files.lock(requests, timeout_s=0):
            one.held.append((quiet.live_tickets(), check_line.holder(turn),
                             check_line.tickets(turn), quiet.ticket_name()))
        one.kinds.append(waits.kinds())
        quiet.remove(quiet.pending_file())

    def restart(argv=None, *, env=None):
        one.restarts += 1
        return 99

    monkeypatch.setattr(quiet, "wait_clear", wait_clear)
    monkeypatch.setattr(quiet, "restart", restart)

    def through(**options):
        with pytest.raises(quiet.Restarted) as raised:
            waits.run(**options)
        assert raised.value.code == 99
        assert one.held[-1] == (([], None, [], None))

    one.through = through
    return one


def finish_after(waits, sleeps: int = 1) -> None:
    waits.on_sleep = at_sleep(len(waits.sleeps) + sleeps, waits.answer)


@pytest.mark.parametrize("options", [{}, {"wait_for_result": False},
                                     {"wait_for_result": False, "if_due": True},
                                     {"wait_for_result": False, "ask_again": True}])
def test_nothing_is_asked_while_an_install_is_pending(waits, install, options):
    install.begin()

    install.through(**options)

    assert install.kinds == [[]] and waits.cloud.fires == []
    finish_after(waits)
    waits.run(**options)
    assert waits.kinds().count("check.requested") == 1
    assert install.restarts == 1


def test_an_install_pending_before_the_send_goes_first(waits, install):
    ask()
    install.begin()

    install.through()

    assert install.kinds == [["check.requested"]] and waits.cloud.fires == []
    assert not cloud_send.sessions_file("proj-a").exists()
    finish_after(waits)
    assert waits.run().state == "green" and len(waits.cloud.fires) == 1


def test_an_install_during_the_wait_goes_first_and_the_session_is_joined(waits, install):
    waits.on_sleep = at_sleep(2, install.begin)

    install.through()

    sent = ["check.requested", "check.sending", "check.sent"]
    assert install.kinds == [sent] and len(waits.sleeps) == 2
    assert cloud_send.Sessions("proj-a").others("", wait_s=WAIT_S) == 1  # its session still goes on
    finish_after(waits)
    assert waits.run().state == "green"
    assert waits.kinds() == [*sent, "check.ran"] and len(waits.cloud.fires) == 1


@pytest.mark.parametrize("read_first", [False, True])
def test_an_install_as_a_result_arrives_goes_first_and_the_result_is_recorded_after(
        waits, install, monkeypatch, read_first):
    if read_first:
        real = cloud_send.Checked._record

        def recording(self):
            monkeypatch.setattr(cloud_send.Checked, "_record", real)
            install.begin()
            return real(self)

        monkeypatch.setattr(cloud_send.Checked, "_record", recording)
        finish_after(waits)
    else:
        waits.on_sleep = at_sleep(1, lambda: (waits.answer(), install.begin()))

    install.through()

    assert "check.ran" not in install.kinds[0]
    assert waits.run().state == "green"
    assert waits.kinds().count("check.ran") == len(waits.cloud.fires) == 1


def test_an_install_in_the_wait_after_a_429_goes_first(waits, install):
    waits.cloud.answers = [answer(status=429, retry_after_s=300, refused="busy")]
    waits.on_sleep = at_sleep(1, install.begin)

    install.through()

    assert waits.kinds() == ["check.requested", "check.sending", "check.sent"]
    assert (len(waits.cloud.fires), len(waits.sleeps)) == (1, 1)
    finish_after(waits)
    assert waits.run().state == "green"
    assert [one["outcome"] for one in events(waits.path, cloud_send.SENT)] == [
        "refused", "started"]


def test_an_install_while_a_check_waits_for_a_free_session_goes_first(waits, install):
    counted = cloud_send.Sessions("proj-a")
    counted.add("one", wait_s=5000, at_once=2)
    counted.add("two", wait_s=5000, at_once=2)
    waits.on_sleep = at_sleep(1, install.begin)

    install.through()

    assert waits.kinds() == ["check.requested"] and counted.others("", wait_s=WAIT_S) == 2


HOLDER = """
import sys
from pathlib import Path
from moxi_rounds import check_line
with check_line.slot(Path(sys.argv[1]), {**check_line.me(), "step": "send"}):
    print("held", flush=True)
    sys.stdin.read()
"""


def test_an_install_while_a_check_is_in_the_line_goes_first(waits, install, monkeypatch):
    turn = cloud_send.turn_lock("proj-a")
    monkeypatch.setattr(check_line, "_sleep", lambda _s: install.begin())
    monkeypatch.setattr(quiet, "wait_clear", lambda **_o: quiet.remove(quiet.pending_file()))

    with subprocess.Popen([sys.executable, "-c", HOLDER, str(turn)], text=True,
                          stdin=subprocess.PIPE, stdout=subprocess.PIPE) as other:
        try:
            assert other.stdout.readline().strip() == "held"
            with pytest.raises(quiet.Restarted):
                waits.run()
            assert check_line.tickets(turn) == [] and quiet.live_tickets() == []
        finally:
            other.stdin.close()

    assert waits.kinds() == ["check.requested"] and waits.cloud.fires == []


def test_an_install_made_while_a_check_slept_starts_it_again(waits, install, monkeypatch):
    stamp = [quiet.RecordStamp("done", "first", ("a" * 40,))]
    monkeypatch.setattr(quiet, "record_stamp", lambda **_o: stamp[0])
    waits.on_sleep = at_sleep(1, lambda: stamp.__setitem__(
        0, quiet.RecordStamp("done", "second", ("b" * 40,))))

    install.through()

    finish_after(waits)
    assert waits.run().state == "green" and len(waits.cloud.fires) == 1


def test_a_module_an_install_left_half_done_refuses_nothing(waits, install, monkeypatch):
    load = cloud_send.modules.load
    ask()

    def broken(name, *, interface=None):
        if name != "cloud":
            return load(name, interface=interface)
        install.begin()
        return SimpleNamespace(ok=False, api=None, state="broken", reason="half there")

    with monkeypatch.context() as patched:
        patched.setattr(cloud_send.modules, "load", broken)
        install.through()

    assert waits.kinds() == ["check.requested"]


def test_an_install_while_a_check_waits_for_the_round_s_lock_goes_first(
        waits, install, monkeypatch):
    def locked(where, **options):
        raise Locked(waits.path, 1, 30)

    # The lock stays held, so only a look between two tries of it finds the install.
    monkeypatch.setattr(write, "look", locked)
    waits.on_sleep = at_sleep(2, install.begin)

    install.through()

    assert waits.kinds() == [] and waits.sleeps == [cloud_send.POLL_S] * 2


def test_a_check_inside_another_s_live_ticket_waits_for_no_install(
        waits, install, monkeypatch):
    outer = quiet.write_ticket("finish", round_name=ROUND, stage="B1")
    monkeypatch.setenv(quiet.TICKET_ENV, str(outer.path))
    install.begin()
    waits.on_sleep = at_sleep(1, waits.answer)

    assert waits.run().state == "green"
    assert install.restarts == 0 and outer.path.is_file()


def test_a_check_holds_a_ticket_while_it_works_and_none_while_it_waits(waits, monkeypatch):
    working, waiting = [], []
    seen = pushes(monkeypatch, lambda n, run: run())

    def fired():
        working.extend(quiet.live_tickets())
        return started()

    def slept(n):
        waiting.append((quiet.live_tickets(), quiet.ticket_name()))
        if n == 2:
            waits.answer()

    waits.cloud.answers, waits.on_sleep = [fired], slept

    waits.run()

    [ticket] = working
    assert (ticket.verb, ticket.round_name, ticket.stage) == ("check", ROUND, "B1")
    assert [one["env"][quiet.TICKET_ENV] for one in seen if one["verb"] == "push"][0] == str(
        ticket.path)
    assert waiting == [([], None)] * 2 and quiet.live_tickets() == []


def test_a_check_gives_back_its_count_mark_before_it_waits_for_an_install(
        waits, install, monkeypatch):
    calls = []
    count = SimpleNamespace(leave=lambda _on: calls.append("leave"),
                            end=lambda: calls.append("end"))
    monkeypatch.setattr(cloud_send.queue_count, "found", lambda *a, **o: count)
    monkeypatch.setattr(quiet, "wait_clear", lambda **_o: calls.append("wait"))
    waits.on_sleep = at_sleep(1, install.begin)

    with pytest.raises(quiet.Restarted):
        waits.run()

    assert calls[:3] == ["leave", "end", "wait"]


@pytest.mark.parametrize("cut", ["asked", *CUTS, "the result on record"])
def test_a_check_ended_after_any_step_then_restarted_by_an_install_starts_one_session(
        waits, install, monkeypatch, start_set, cut):
    start_set(at_once=1)
    where, name, before, _again = {
        "asked": (cloud_send.Checked, "ask", False, True),
        "the result on record": (cloud_send.Checked, "_record", False, False),
        **CUTS}[cut]
    if cut == "the result on record":
        finish_after(waits)
    with monkeypatch.context() as patched:
        patched.setattr(cloud_send.Sessions, "remove", lambda self, branch: None)
        kill(patched, where, name, before=before)
        with pytest.raises(Killed):
            waits.run()

    if cut != "the result on record":
        # An install in the next run's wait, and one more in the wait of the run after.
        waits.on_sleep = at_sleep(len(waits.sleeps) + 1, install.begin)
        install.through()
        fired = len(waits.cloud.fires)
        waits.on_sleep = at_sleep(len(waits.sleeps) + 1, install.begin)
        install.through()
        assert len(waits.cloud.fires) == fired
        waits.on_sleep = at_sleep(len(waits.sleeps) + 1, lambda: waits.answer(
            events(waits.path, cloud_check.REQUESTED)[-1]["branch"]))

    assert waits.run().state == "green"
    # A push with no start on record may have started one, so none is started after it.
    assert len(waits.cloud.fires) == (0 if cut in NEVER_STARTED else 1)
    assert len(events(waits.path, cloud_check.REQUESTED)) == 1


# -- asking afresh ---------------------------------------------------------------------------

@pytest.mark.parametrize("beside", ["--wait", "--if-due"])
def test_again_beside_a_check_that_waits_is_refused_and_names_the_two_commands(
        waits, capsys, monkeypatch, beside):
    monkeypatch.setattr(checking, "run_pick", lambda *_a, **_o: pytest.fail("picked"))

    assert main(["check", ROUND, "B1", "--again", beside]) == 2

    said = capsys.readouterr().err
    check = f"moxi rounds check {ROUND} B1"
    assert f"{check} --again, then {check} --wait" in said
    assert waits.kinds() == [] and waits.cloud.fires == []


def test_again_run_twice_asks_once_and_one_waiting_check_sends_it(waits, capsys):
    assert main(["check", ROUND, "B1", "--again"]) == 1
    first = capsys.readouterr().out
    assert main(["check", ROUND, "B1", "--again"]) == 1
    second = capsys.readouterr().out

    assert "asked: request" in first and "not sent yet" in second
    for said in (first, second):
        assert f"moxi rounds check {ROUND} B1 --wait sends it" in said and "lane" not in said
    assert waits.kinds() == ["check.requested"] and waits.cloud.fires == []
    finish_after(waits)
    assert waits.run().state == "green" and len(waits.cloud.fires) == 1


def test_again_over_a_result_not_recorded_yet_asks_for_nothing(waits, capsys):
    def answered_and_ended():
        waits.answer()
        raise Killed

    waits.on_sleep = at_sleep(1, answered_and_ended)
    with pytest.raises(Killed):
        waits.run()

    assert main(["check", ROUND, "B1", "--again"]) == 1
    assert "is there already and not on record yet" in capsys.readouterr().out
    assert waits.kinds().count("check.requested") == 1
    assert waits.run().state == "green" and len(waits.cloud.fires) == 1


@pytest.mark.parametrize("fields", [{"exit": 1, "failed_ids": ["t::broken"]},
                                    {"exit": 124, "packages": {}}, {"tip": "0" * 40}])
def test_again_after_an_end_that_is_not_green_asks_for_one_fresh_session(waits, fields):
    waits.on_sleep = at_sleep(1, lambda: waits.answer(**fields))
    assert not waits.run().passed

    done = waits.run(wait_for_result=False, ask_again=True)

    assert (done.state, done.branch.endswith("-r2")) == (cloud_check.ASKED, True)
    finish_after(waits)
    assert waits.run().state == "green" and len(waits.cloud.fires) == 2


def test_again_over_a_session_still_going_asks_for_another(waits):
    waits.on_sleep = at_sleep(1, lambda: waits.run(wait_for_result=False, ask_again=True))
    with pytest.raises(cloud_send.NoResult):
        waits.run()

    assert waits.kinds().count("check.requested") == len(waits.cloud.fires) == 2


@pytest.mark.parametrize("ended", [False, True])
def test_again_yields_to_what_another_check_recorded_meanwhile(waits, monkeypatch, ended):
    def ended_here():
        raise Killed

    waits.on_sleep = at_sleep(1, ended_here)
    with pytest.raises(Killed):
        waits.run()
    waits.on_sleep = lambda _n: None
    real = cloud_send.Checked.ask

    def overtaken(self, *args, **options):
        monkeypatch.setattr(cloud_send.Checked, "ask", real)
        if ended:
            waits.answer(exit=1, failed_ids=["t::broken"])
            waits.run(wait_for_result=False)
        else:
            waits.run(wait_for_result=False, ask_again=True)
        return real(self, *args, **options)

    monkeypatch.setattr(cloud_send.Checked, "ask", overtaken)

    done = waits.run(wait_for_result=False, ask_again=True)

    if ended:
        assert (done.state, done.already) == ("red", True)
    else:
        assert done.state == cloud_check.PENDING and "asked for" in done.why[0]
    assert waits.kinds().count("check.requested") == (1 if ended else 2)


def test_again_with_a_remote_that_can_t_be_read_is_refused_and_asks_for_nothing(
        waits, monkeypatch):
    ask()

    def unread(*_args, **_options):
        raise cloud_check.ReadFailed(["git", "ls-remote"], "no route")

    monkeypatch.setattr(cloud_check, "read_result", unread)

    with pytest.raises(Refused, match="no route"):
        waits.run(wait_for_result=False, ask_again=True)
    assert waits.kinds() == ["check.requested"]


def test_again_then_a_check_restarted_run_again_and_overtaken_starts_one_session(
        waits, install):
    waits.run(wait_for_result=False, ask_again=True)
    waits.on_sleep = at_sleep(1, install.begin)
    install.through()

    def overtaken():
        waits.answer()
        waits.run(wait_for_result=False)

    waits.on_sleep = at_sleep(len(waits.sleeps) + 1, overtaken)
    done, again = waits.run(), waits.run()

    assert (done.state, again.state, again.already) == ("green", "green", True)
    assert waits.kinds().count("check.requested") == len(waits.cloud.fires) == 1


@pytest.mark.parametrize("option", ["ask_again", "wait_for_result"])
def test_a_build_kept_here_runs_here_with_either_flag_and_records_no_request(
        waits, monkeypatch, option):
    monkeypatch.setattr(checking, "run_pick", lambda look, *, settings: ([], "{name}", None))

    done = waits.run(**{"wait_for_result": False, option: True})

    assert isinstance(done, checking.Ran) and waits.kinds() == ["check.ran"]


# -- what a user reads -------------------------------------------------------------------------

def test_every_way_on_names_the_wait_that_sends(waits, capsys):
    check = f"moxi rounds check {ROUND} B1"
    assert main(["check", ROUND, "B1"]) == 1
    asked = capsys.readouterr().out
    assert main(["check", ROUND, "B1"]) == 1
    pending = capsys.readouterr().out
    waits.on_sleep = at_sleep(1, lambda: waits.answer(exit=1, failed_ids=["t::broken"]))
    assert main(["check", ROUND, "B1", "--wait"]) == 1
    red = capsys.readouterr().out

    assert all(f"{check} --wait sends it" in said for said in (asked, pending))
    assert f"commit, then {check} --wait; or {check} --again, then {check} --wait, for" in red
    assert not any("lane" in said for said in (asked, pending, red))
    main(["next", ROUND])
    assert f"{check} --wait" in capsys.readouterr().out


# -- two processes at once ---------------------------------------------------------------------

CHILD = """
import json, sys, time
from pathlib import Path
from types import SimpleNamespace
from moxi_rounds import checking, cloud_check, cloud_send, cli, quiet

shared, me = Path(sys.argv[1]), sys.argv[2]
load = cloud_send.modules.load

def until(name):
    while not (shared / name).exists():
        time.sleep(0.02)

def fire(task, text):
    (shared / f"fired-{me}-{time.time_ns()}").write_text(text)
    if (shared / f"hold-{me}").exists():
        until(f"go-{me}")
    refused = shared / f"refuse-{me}"
    if refused.exists():
        return SimpleNamespace(ok=False, session=None, refused="no token", ready=False,
                               sent=False, status=None, retry_after_s=None)
    return SimpleNamespace(ok=True, session="https://claude.example/session/" + me,
                           refused=None, ready=True, sent=True, status=200,
                           retry_after_s=None)

def held_at(step, where, name, *, after=False):
    real = getattr(where, name)
    def held(*args, **options):
        done = real(*args, **options) if after else None
        if (shared / f"hold-{me}-{step}").exists():
            (shared / f"at-{me}-{step}").write_text("")
            until(f"go-{me}-{step}")
        return done if after else real(*args, **options)
    setattr(where, name, held)

held_at("read", cloud_send.Checked, "_record_sending")
held_at("recorded", cloud_send, "push")
held_at("pushed", cloud_send, "push", after=True)
held_at("looked", cloud_send.Checked, "_start")
held_at("answered", cloud_send.Checked, "_record_sent")
held_at("ended", cloud_send.Checked, "_record_sent", after=True)

cloud_send.modules.load = lambda name, *, interface=None: (
    SimpleNamespace(ok=True, api=SimpleNamespace(fire=fire), state="ok", reason="")
    if name == "cloud" else load(name, interface=interface))
cloud_send.POLL_S = 0.2
quiet._sleep = lambda _s: time.sleep(0.1)
(shared / f"began-{me}-{time.time_ns()}").write_text("")
pick = checking.run_pick

def slow_pick(look, *, settings):
    (shared / f"picking-{me}").write_text("")
    if (shared / "overlap").exists():
        until("picking-a"), until("picking-b")
    return pick(look, settings=settings)

checking.run_pick = slow_pick
sys.exit(cli.main(["check", "proj-a/a-round", "B1", "--wait"]))
"""


@pytest.fixture
def two(made, start_set, tmp_path, repo):  # noqa: F811 -- made, repo
    """`start(me)` runs a waiting check in a process of its own, named `me`; every one is
    ended with the test."""
    path, tree, bare = made()
    start_set(wait_s=600)
    shared = tmp_path / "shared"
    shared.mkdir()
    (tmp_path / "child.py").write_text(CHILD)
    running = []

    def start(me):
        out = (shared / f"out-{me}").open("w")
        running.append(subprocess.Popen(
            [sys.executable, str(tmp_path / "child.py"), str(shared), me],
            stdout=out, stderr=subprocess.STDOUT, cwd=tree.root))
        out.close()
        return running[-1]

    def until(found, timeout_s=60):
        deadline = time.monotonic() + timeout_s
        while not found():
            assert time.monotonic() < deadline, "\n".join(
                f"{one.name}: {one.read_text()}" for one in shared.glob("out-*"))
            time.sleep(0.05)

    one = SimpleNamespace(
        path=path, start=start, until=until, shared=shared,
        fired=lambda: sorted(shared.glob("fired-*")),
        said=lambda me: (shared / f"out-{me}").read_text(),
        answer=lambda: session_push(repo, tmp_path, bare,
                                    events(path, cloud_check.REQUESTED)[-1]["branch"],
                                    result(tree, repo)))
    yield one
    for process in running:
        process.kill()
        process.wait()


def test_two_checks_whose_picks_overlap_make_one_request_and_one_start(two):
    (two.shared / "overlap").write_text("")
    first, second = two.start("a"), two.start("b")

    two.until(lambda: all("waiting for the result" in two.said(me) for me in "ab"))
    two.answer()

    assert (first.wait(60), second.wait(60)) == (0, 0)
    assert len(events(two.path, cloud_check.REQUESTED)) == len(two.fired()) == 1
    assert len(events(two.path, checking.RAN)) == 1


def test_a_second_check_joins_one_between_its_push_and_its_start(two):
    (two.shared / "hold-a").write_text("")
    first = two.start("a")
    two.until(two.fired)
    second = two.start("b")
    two.until(lambda: "waiting for the result" in two.said("b"))
    (two.shared / "go-a").write_text("")
    two.until(lambda: "waiting for the result" in two.said("a"))
    two.answer()

    assert (first.wait(60), second.wait(60), len(two.fired())) == (0, 0, 1)


def lose_locks() -> None:
    """Remove every lock file of rounds, those a process holds included."""
    shutil.rmtree(paths.locks_dir())


#: A lock file that is open can't be removed there.
keeps_open_files = pytest.mark.skipif(sys.platform == "win32",
                                      reason="Windows removes no file that is open")


def hold(two, me: str, step: str):
    """Hold the process `me` at `step` of its try; what is returned lets it go on."""
    (two.shared / f"hold-{me}-{step}").write_text("")
    return lambda: (two.shared / f"go-{me}-{step}").write_text("")


def reached(two, me: str, step: str) -> None:
    two.until((two.shared / f"at-{me}-{step}").exists)


def one_start(two, *processes) -> None:
    """See every process wait for the one session, and end green on its result."""
    two.until(lambda: all("waiting for the result" in two.said(me) for me in "ab"))
    two.answer()
    assert [one.wait(60) for one in processes] == [0] * len(processes)
    assert len(two.fired()) == len(events(two.path, cloud_check.REQUESTED)) == 1


@keeps_open_files
@pytest.mark.parametrize("step", ["read", "recorded", "pushed", "looked", "answered", "ended"])
def test_the_locks_lost_at_any_step_of_a_try_start_no_second_session(two, step):
    go_on = hold(two, "a", step)
    first = two.start("a")
    reached(two, "a", step)
    lose_locks()
    second = two.start("b")
    two.until(lambda: "waiting for the result" in two.said("b"))
    go_on()

    one_start(two, first, second)


@keeps_open_files
@pytest.mark.parametrize("on_record_first", [False, True])
def test_a_check_that_read_before_another_s_push_starts_nothing_after_it(
        two, on_record_first):
    push_a, record_b = hold(two, "a", "recorded"), hold(two, "b", "read")
    answer_a = hold(two, "a", "answered")
    first = two.start("a")
    reached(two, "a", "recorded")
    lose_locks()
    second = two.start("b")
    reached(two, "b", "read")
    push_a()
    reached(two, "a", "answered")  # its session is started, and not on record
    if on_record_first:
        answer_a()
        two.until(lambda: events(two.path, cloud_send.SENT))
    record_b()
    two.until(lambda: "waiting for the result" in two.said("b"))
    answer_a()

    one_start(two, first, second)


@keeps_open_files
def test_two_checks_with_their_sends_on_record_before_either_push_start_one_session(two):
    push_a, push_b = hold(two, "a", "recorded"), hold(two, "b", "recorded")
    first = two.start("a")
    reached(two, "a", "recorded")
    lose_locks()
    second = two.start("b")
    reached(two, "b", "recorded")
    push_a(), push_b()

    one_start(two, first, second)


def test_a_second_check_goes_on_when_the_first_one_s_start_is_refused(two):
    (two.shared / "hold-a").write_text("")
    (two.shared / "refuse-a").write_text("")
    first = two.start("a")
    two.until(two.fired)
    second = two.start("b")
    two.until(lambda: "waiting for the result" in two.said("b"))
    (two.shared / "go-a").write_text("")

    assert first.wait(60) == 3
    two.until(lambda: "session/b" in two.said("b"))
    two.answer()

    assert second.wait(60) == 0
    assert len(events(two.path, cloud_check.REQUESTED)) == 1
    assert [one["outcome"] for one in events(two.path, cloud_send.SENT)] == [
        "refused", "started"]


def test_a_real_process_that_waits_holds_no_install_up_and_starts_itself_again(two):
    first = two.start("a")
    two.until(lambda: "waiting for the result" in two.said("a"))
    pending = quiet.write_pending(["update"])
    try:
        time.sleep(1)  # several of its reads
        assert first.poll() is None and quiet.live_tickets() == []
        assert check_line.holder(cloud_send.turn_lock("proj-a")) is None
        assert len(list(two.shared.glob("began-a-*"))) == 1
        two.answer()
        time.sleep(0.5)
        assert events(two.path, checking.RAN) == []
    finally:
        quiet.remove(pending.path)

    assert first.wait(60) == 0
    assert len(list(two.shared.glob("began-a-*"))) == 2
    assert len(two.fired()) == len(events(two.path, cloud_check.REQUESTED)) == 1
    assert len(events(two.path, checking.RAN)) == 1


# -- the cloud as one of a project's places ------------------------------------------------------

@pytest.fixture
def offers(waits):
    """`offers.check(**options)`: a check whose cloud is one of its project's places, with
    the request `ask` recorded read; and `offers.offer(**options)`, its one offer of it."""
    waits.run(wait_for_result=False)

    def check(**options):
        read = settings.load()
        one = cloud_send.Checked(
            ROUND, "B1", repo="proj-a", by="coder", settings=read, at=None,
            home=folders.home("proj-a", read), slug="a-round", say=waits.said.append,
            stamp=quiet.record_stamp(), among_places=True, **options)
        one.see()
        return one

    waits.check = check
    waits.request = lambda: events(waits.path, cloud_check.REQUESTED)[-1]
    waits.offer = lambda **options: check().offer(waits.request(), **options)
    waits.branch = waits.request()["branch"]
    return waits


def the_note() -> dict | None:
    file = cloud_send.sessions_file("proj-a")
    return json.loads(file.read_text()).get(cloud_send.TAKES_NOTHING) if file.exists() else None


def the_turn_is_free() -> bool:
    lock_path = cloud_send.turn_lock("proj-a")
    return check_line.holder(lock_path) is None and not check_line.tickets(lock_path)


def a_run_here(one, **fields) -> None:
    """A whole check of B1 here, recorded at the tip."""
    log.append(one.path, checking.RAN, {
        "stage": "B1", "step": checking.CHECK, "place": checking.HERE,
        "commit": one.tree.rev(), "merge_base": one.request()["merge_base"],
        "argv": ["check"], "exit_code": 1, "duration_s": 1.0, "output": "check.log",
        **fields}, by="coder")


def cut_push(_n, _run):
    raise subprocess.TimeoutExpired(["git", "push"], checking.PUSH_TIMEOUT_S)


def no_remote(monkeypatch) -> None:
    """Have the remote give no answer to a push or a read."""
    real = cloud_check._git

    def git(argv, *args, **options):
        if argv[1] == "ls-remote":
            raise cloud_check.ReadFailed(argv, "no route to the remote")
        return real(argv, *args, **options)

    monkeypatch.setattr(cloud_check, "_git", git)
    pushes(monkeypatch, lambda *_args, **_options: failed("no route to the remote"))


@pytest.mark.parametrize("answers, left_s, why", [
    ({"status": 429, "refused": "too many", "retry_after_s": 30}, 30, "too many"),
    ({"status": 503, "refused": "away"}, 60, "away"),
    ({"status": 429, "refused": "tomorrow", "retry_after_s": 86400}, WAIT_S, "tomorrow"),
    ({"sent": False, "refused": "no connection"}, 60, "no connection"),
])
def test_a_cloud_that_puts_a_start_off_is_noted_for_the_project_and_the_turn_given_back(
        offers, answers, left_s, why):
    offers.cloud.answers = [answer(**answers)]

    found = offers.offer()

    assert (found.why, found.left_s) == (why, left_s)
    assert the_note()["why"] == why and the_turn_is_free() and not offers.sleeps
    assert offers.offer().left_s == left_s and len(offers.cloud.fires) == 1  # nothing tried
    offers.passed[0] += left_s
    assert offers.offer() is None and len(offers.cloud.fires) == 2
    assert the_note() is None
    assert cloud_send.Sessions("proj-a").others("", wait_s=WAIT_S) == 1


@pytest.mark.parametrize("breaks, why", [
    (lambda patch: pushes(patch, cut_push), "ran past"),
    (no_remote, "no route to the remote"),
])
def test_a_push_that_is_cut_and_a_remote_that_gives_no_answer_are_noted_too(
        offers, monkeypatch, breaks, why):
    check = offers.check()
    with monkeypatch.context() as patch:
        breaks(patch)
        found = check.offer(offers.request())

    assert why in found.why and found.left_s == cloud_send.POLL_S
    assert why in the_note()["why"] and the_turn_is_free() and not offers.cloud.fires
    offers.passed[0] += found.left_s
    assert offers.offer() is None and len(offers.cloud.fires) == 1


def test_a_send_a_person_must_fix_is_no_word_of_the_project_s_cloud(offers):
    offers.cloud.answers = [answer(status=401, refused="no token")]

    with pytest.raises(Refused, match="no token"):
        offers.offer()
    assert the_note() is None and the_turn_is_free()


def test_a_check_with_no_list_of_places_writes_no_note(waits):
    waits.cloud.answers = [answer(status=429, refused="too many")]
    noted = []
    waits.on_sleep = lambda n: noted.append(the_note()) or (waits.answer() if n == 3 else None)

    assert waits.run().state == "green" and set(noted) == {None}


def test_the_note_stays_beside_the_sessions_and_counts_as_none(monkeypatch):
    now = [1000.0]
    monkeypatch.setattr(cloud_send, "_now", lambda: now[0])
    counted = cloud_send.Sessions("proj-a")
    counted.add("a", wait_s=500, at_once=9)
    counted.note_nothing_taken("away", after_s=60, wait_s=500)

    assert counted.others("", wait_s=500) == 1
    # What a Moxi that knows no note counts: the rows whose value is a number above now.
    assert [key for key, value in json.loads(counted.file.read_text()).items()
            if isinstance(value, int | float) and value > now[0]] == ["a"]
    counted.add("b", wait_s=500, at_once=2)
    counted.others("", wait_s=100)  # writes the rows down to that
    counted.remove("a")
    assert counted.nothing_taken(wait_s=500) == cloud_send.TakesNothing("away", 60)
    now[0] += 60
    assert counted.nothing_taken(wait_s=500) is None
    counted.remove("b")
    assert json.loads(counted.file.read_text()) == {}


def test_a_note_made_while_the_clock_was_ahead_holds_no_longer_than_the_wait(monkeypatch):
    now = [1000.0 + 30 * 86400]
    monkeypatch.setattr(cloud_send, "_now", lambda: now[0])
    counted = cloud_send.Sessions("proj-a")
    counted.note_nothing_taken("away", after_s=60, wait_s=100)
    now[0] = 1000.0  # the clock is put right

    assert counted.nothing_taken(wait_s=100).left_s == 100
    now[0] += 60
    assert counted.nothing_taken(wait_s=100).left_s == 40
    now[0] += 40
    assert counted.nothing_taken(wait_s=100) is None


@pytest.mark.parametrize("held", ["not json", "[]", "3", '"why": "x"', "null"])
def test_a_note_that_can_t_be_read_is_none(held):
    counted = cloud_send.Sessions("proj-a")
    counted.note_nothing_taken("away", after_s=60, wait_s=100)
    counted.file.write_text(f'{{"{cloud_send.TAKES_NOTHING}": {held}}}')

    assert counted.nothing_taken(wait_s=100) is None


def test_a_note_that_can_t_be_written_is_said_and_still_given_to_its_check(
        offers, monkeypatch):
    offers.cloud.answers = [answer(status=503, refused="away")]
    real = cloud_send.files.update

    def update(path, change, *args, **options):
        if cloud_send.SESSIONS_DIR in Path(path).parts and offers.cloud.fires:
            raise OSError(errno.ENOSPC, "no space left", str(path))
        return real(path, change, *args, **options)

    monkeypatch.setattr(cloud_send.files, "update", update)

    assert offers.offer() == cloud_send.TakesNothing("away", 60)
    assert any("takes nothing now could not be written" in line for line in offers.said)


def test_an_offer_that_does_not_wait_takes_only_a_turn_that_is_free(offers):
    lock_path = cloud_send.turn_lock("proj-a")
    before = offers.kinds()
    with subprocess.Popen([sys.executable, "-c", HOLDER, str(lock_path)], text=True,
                          stdin=subprocess.PIPE, stdout=subprocess.PIPE) as holder:
        try:
            assert holder.stdout.readline().strip() == "held"
            with pytest.raises(cloud_send.TurnTaken):
                offers.offer(wait=False)
        finally:
            holder.stdin.close()
    ticket = check_line.take(lock_path, check_line.me())
    with pytest.raises(cloud_send.TurnTaken):  # an earlier check waits for it
        offers.offer(wait=False)
    check_line.leave(lock_path, ticket)

    assert offers.kinds() == before and not offers.cloud.fires
    assert offers.offer(wait=False) is None and len(offers.cloud.fires) == 1


@pytest.mark.parametrize("wait", [True, False])
def test_an_offer_gives_the_turn_back_at_once_when_the_cloud_is_full(offers, wait):
    counted = cloud_send.Sessions("proj-a")
    counted.add("one", wait_s=5000, at_once=2)
    counted.add("two", wait_s=150, at_once=2)
    before = offers.kinds()

    assert isinstance(offers.offer(wait=wait), cloud_send.NoRoom)

    assert offers.sleeps == [] and not offers.cloud.fires and the_turn_is_free()
    assert offers.kinds() == before and counted.others("", wait_s=5000) == 2


def test_what_a_poll_raises_ends_the_wait_with_all_given_back(offers):
    class Ended(Exception):
        pass

    def ends():
        raise Ended

    cloud_send.Sessions("proj-a").add("one", wait_s=5000, at_once=2)
    cloud_send.Sessions("proj-a").add("two", wait_s=5000, at_once=2)
    check = offers.check()
    check.on_look = ends
    assert isinstance(check.offer(offers.request()), cloud_send.NoRoom)
    assert the_turn_is_free() and not offers.cloud.fires

    ahead = check_line.take(cloud_send.turn_lock("proj-a"), check_line.me())
    with pytest.raises(Ended):
        check.offer(offers.request())
    check_line.leave(cloud_send.turn_lock("proj-a"), ahead)
    assert the_turn_is_free() and offers.kinds() == ["check.requested"]


def test_no_session_is_asked_for_or_started_beside_a_whole_check_on_record(offers):
    check = offers.check()
    a_run_here(offers)

    assert check.offer(offers.request()) is None
    assert offers.kinds() == ["check.requested", "check.ran"]
    found, _state = check.see()
    assert check.ask(found) is None and not offers.cloud.fires
    assert cloud_send.Sessions("proj-a").others("", wait_s=WAIT_S) == 0


def test_a_whole_check_recorded_after_the_push_keeps_the_session_from_starting(
        offers, monkeypatch):
    real = cloud_send.push

    def pushed(*args, **options):
        found = real(*args, **options)
        a_run_here(offers)
        return found

    monkeypatch.setattr(cloud_send, "push", pushed)

    check = offers.check()
    assert check.offer(offers.request()) is None and not offers.cloud.fires
    sent = events(offers.path, cloud_send.SENT)[-1]
    assert (sent["outcome"], sent["retry"]) == (cloud_send.REFUSED, True)
    assert check.see()[0].state == cloud_send.UNSENT  # nobody waits for a session
    assert the_note() is None and the_turn_is_free()
    assert cloud_send.Sessions("proj-a").others("", wait_s=WAIT_S) == 0


def test_a_run_that_was_cut_keeps_no_session_from_starting(offers):
    a_run_here(offers, exit_code=checking.TRY_AGAIN_EXIT)

    assert offers.offer() is None and len(offers.cloud.fires) == 1


def test_a_request_a_person_asked_for_again_is_sent_beside_a_whole_check_on_record(offers):
    a_run_here(offers)
    asked = offers.request()
    log.append(offers.path, cloud_check.REQUESTED, {
        **{key: asked[key] for key in ("stage", "commit", "merge_base")},
        "branch": f"{asked['branch']}-again", "again": True}, by="coder")

    assert offers.offer() is None and len(offers.cloud.fires) == 1
