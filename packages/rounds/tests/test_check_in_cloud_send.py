"""A check in a cloud session that rounds sends itself (`cloud_check.start`): a request's
state by the log and its branch, one send and what each answer makes of it, the turn, the
count of sessions and the wait, an install meanwhile, and asking afresh."""

from __future__ import annotations

import json
import subprocess
from types import SimpleNamespace

import pytest
from test_check_by_ci import made  # noqa: F401 -- fixture
from test_check_in_cloud import ROUND, ask, configure, events, lane_push, result, session_push  # noqa: F401 -- configure is a fixture
from test_queue_join import no_lander_process, repo  # noqa: F401 -- fixtures

from moxi import proc
from moxi_rounds import checking, cloud_check, cloud_send, folders, log, settings
from moxi_rounds import state as states
from moxi_rounds.errors import Refused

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


def on_record(path, request, *outcomes) -> None:
    """Append a send of `request` for each of `outcomes`, `CUT` for one with none."""
    fields = {key: request[key] for key in ("stage", "commit", "merge_base", "branch")}
    fields["push_commit"] = CODE
    for outcome in outcomes:
        log.append(path, cloud_send.SENDING, fields, by="coder")
        if outcome is not CUT:
            log.append(path, cloud_send.SENT, {**fields, "outcome": outcome}, by="coder")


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
    on_record(path, request, CUT, REFUSED, REFUSED)
    first, _second = events(path, cloud_send.SENT)

    def since():
        return cloud_send.refused_since(states.fold(log.read_round(path)), "B1", request)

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
                     'check = { command = "true", scoped = "false" }\n')

    return write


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
        check = cloud_send.Checked(ROUND, "B1", by="coder", settings=read,
                                   home=folders.home("proj-a", read), slug="a-round")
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
    counted = json.loads(cloud_send.sessions_file("proj-a").read_text())
    assert list(counted) == ([] if outcome == "refused" else [one_try.branch])
    assert len(one_try.cloud.fires) == 1


def test_a_start_that_breaks_may_have_started_a_session(one_try):
    def broken():
        raise RuntimeError("broke halfway \ud800")

    one_try.cloud.answers = [broken]

    assert one_try.send().outcome == "unclear"
    [sent] = events(one_try.path, cloud_send.SENT)
    assert "broke halfway ?" in sent["why"]
    with pytest.raises(cloud_send._Moved):
        one_try.send()


def pushes(monkeypatch, instead) -> list[dict]:
    """Have `instead(n, run)` stand for the `n`th `git push`, `run()` making it; returns the
    environment each git call was given, by its verb."""
    real, seen, count = proc.run, [], [0]

    def run(argv, **options):
        if argv[0] == "git":
            seen.append({"verb": argv[1], "env": options.get("env") or {}})
        if argv[:2] != ["git", "push"]:
            return real(argv, **options)
        count[0] += 1
        return instead(count[0], lambda: real(argv, **options))

    monkeypatch.setattr(cloud_send.proc, "run", run)
    return seen


def failed(said: str = "a hook said no"):
    return subprocess.CompletedProcess([], 1, "", said)


def test_a_push_refused_twice_with_a_remote_that_answers_is_a_person_s_to_fix(
        one_try, monkeypatch):
    made_ = []
    pushes(monkeypatch, lambda n, run: made_.append(n) or failed())

    done = one_try.send()

    [sent] = events(one_try.path, cloud_send.SENT)
    assert (made_, done.outcome, done.later) == ([1, 2], "refused", False)
    assert "a hook said no" in sent["why"] and "push_env" in done.fix
    assert (one_try.cloud.fires, head(one_try)) == ([], None)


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


def test_a_branch_someone_else_pushed_meanwhile_starts_nothing(one_try, monkeypatch):
    theirs = []

    def first(n, run):
        theirs.append(lane_push(one_try.tree, one_try.branch))
        return run()

    pushes(monkeypatch, first)

    done = one_try.send()

    assert (done.outcome, done.theirs, one_try.cloud.fires) == ("refused", True, [])
    assert head(one_try) == theirs[0]
    with pytest.raises(cloud_send._Moved):
        one_try.send()
    assert len(events(one_try.path, cloud_send.SENDING)) == 1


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
    "a session started, its outcome not on record": (
        cloud_send.Checked, "_record_sent", True, False),
    "the outcome on record": (cloud_send.Checked, "_record_sent", False, False),
}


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
    checking.check(ROUND, "B1", by="coder", ask_again=True)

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
    from moxi_rounds import write
    from moxi_rounds.errors import Locked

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

def test_a_session_counts_until_it_is_removed_or_its_wait_ends(monkeypatch):
    now = [1000.0]
    monkeypatch.setattr(cloud_send, "_now", lambda: now[0])
    counted = cloud_send.Sessions("proj-a")

    assert counted.add("a", wait_s=100, at_once=2) and counted.add("b", wait_s=500, at_once=2)
    assert not counted.add("c", wait_s=100, at_once=2)
    assert counted.add("a", wait_s=100, at_once=2)  # its own row never counts against it
    assert (counted.others("a"), counted.others("c")) == (1, 2)
    counted.remove("b")
    assert counted.others("c") == 1
    now[0] += 100
    assert counted.others("c") == 0
    counted.file.write_text("not json")
    assert counted.others("c") == 0 and counted.add("c", wait_s=1, at_once=1)
    assert cloud_send.Sessions("proj-b").others("c") == 0
