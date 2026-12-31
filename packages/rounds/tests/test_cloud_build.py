"""Sending a build placed in the cloud to a cloud session (`cloud_build`): the gates, the
start commit and its push to a local bare remote, the text of the fire, the records of
the send and the claim, one try and its ends. No test sends a request: cloud's `fire` is
stood in for, and the remote is a bare repo beside the test's own."""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

import pytest
from test_build_place import neighbours  # noqa: F401 -- a fixture
from test_build_placing import ROUND, brief, configure, records, rounds  # noqa: F401
from test_ci import bare_remote
from test_self_start import planned, repo  # noqa: F401 -- fixtures

from moxi_rounds import build_place, cloud_build, cloud_send, places
from moxi_rounds.cli import main

STAGE = "B1"
BRANCH = "claude/cloud-build-a-round-b1"
SESSION = "session_one"
LINK = f"https://claude.ai/code/{SESSION}"


class Fire:
    """cloud's API with a `fire` that records each text it is given and answers with
    `answers`, the last one again once they run out; a callable answer is called."""

    def __init__(self, *answers):
        self.answers = list(answers) or [started()]
        self.texts: list[tuple[str, str]] = []

    def fire(self, task, text):
        self.texts.append((task, text))
        answer = self.answers.pop(0) if len(self.answers) > 1 else self.answers[0]
        return answer() if callable(answer) else answer


def started(session: str = LINK):
    return SimpleNamespace(ok=True, session=session, refused=None, ready=True, sent=True,
                           status=200, retry_after_s=None)


def refused(*, status=None, ready=True, sent=True):
    return SimpleNamespace(ok=False, session=None, refused="the service said no",
                           ready=ready, sent=sent, status=status, retry_after_s=None)


@pytest.fixture
def sent(rounds, neighbours, write_config, git_repo, tmp_path):  # noqa: F811
    """`ROUND`'s B1 placed in the cloud and queued with its brief, a bare remote as
    `origin` and cloud's `fire` stood in for. Returns a namespace: `fire`, `bare`,
    `round_dir`, `worktree` and `run(*flags)`, the command's exit code."""
    git_repo.git("config", "user.name", "coder")
    git_repo.git("config", "user.email", "coder@example.test")
    bare = bare_remote(git_repo, tmp_path)
    configure(write_config)
    round_dir = rounds[ROUND]
    assert main(["mark", ROUND, STAGE, "--step", "build", "--queued", "--brief",
                 str(brief(round_dir, STAGE)), "--as", "lead-a"]) == 0
    fire = Fire()
    neighbours["cloud"] = SimpleNamespace(ok=True, api=fire, state="present", reason="")
    [commissioned] = records(round_dir, "build.commissioned")[:1]

    def run(*flags):
        return main(["build", ROUND, STAGE, "--cloud", *flags, "--as", "lead-a"])

    return SimpleNamespace(fire=fire, bare=bare, round_dir=round_dir, run=run,
                           worktree=Path(places.expand_home(commissioned["worktree"])),
                           neighbours=neighbours,
                           base=commissioned.get("base"), git=git_repo)


def remote_head(sent, branch=BRANCH) -> str | None:
    found = sent.git.git("ls-remote", str(sent.bare), f"refs/heads/{branch}")
    return found.split()[0] if found else None


def placings(sent) -> list[tuple[str, str]]:
    return [(one["place"], one["why"]) for one in records(sent.round_dir, build_place.PLACED)
            if one["stage"] == STAGE]


def rows(sent) -> dict:
    file = build_place.count("proj-a").file
    return json.loads(file.read_text()) if file.exists() else {}


# -- one send ----------------------------------------------------------------------------------

def test_a_build_placed_in_the_cloud_is_sent_once_from_its_start_commit(sent, capsys):
    assert sent.run() == 0

    head = remote_head(sent)
    base = sent.git.git("rev-parse", "main")
    assert sent.git.git("rev-parse", f"{head}^") == base
    assert sent.git.git("rev-parse", f"{head}^{{tree}}") == sent.git.git(
        "rev-parse", f"{base}^{{tree}}")
    assert sent.git.git("log", "-1", "--format=%s", head) == (
        f"cloud build of {ROUND} {STAGE} [skip ci]")
    [(task, text)] = sent.fire.texts
    assert task == "build"
    assert text.splitlines()[:6] == [f"round: {ROUND}", f"stage: {STAGE}", f"base: {base}",
                                     f"start: {head}", f"branch: {BRANCH}", ""]
    assert text.endswith((sent.round_dir / "brief-b1-build-1.md").read_text())
    kinds = [one["type"] for one in records(sent.round_dir, cloud_build.SENDING,
                                            cloud_build.SENT, "build.claimed")]
    assert kinds == [cloud_build.SENDING, cloud_build.SENT, "build.claimed"]
    [done] = records(sent.round_dir, cloud_build.SENT)
    assert (done["outcome"], done["session"], done["push_commit"]) == ("started", LINK, head)
    claim = records(sent.round_dir, "build.claimed")[-1]
    assert claim["cloud"] == LINK and claim["session"] is None
    assert isinstance(rows(sent)[BRANCH], float), "the row has its end now"
    assert "sent to a cloud session" in capsys.readouterr().out


def test_a_second_run_joins_the_session_and_fires_nothing_more(sent):
    assert sent.run() == 0
    assert sent.run() == 0

    assert len(sent.fire.texts) == 1
    assert len(records(sent.round_dir, cloud_build.SENDING)) == 1
    assert len(records(sent.round_dir, "build.claimed")) == 1


def test_a_stage_not_placed_in_the_cloud_says_how_to_place_it_and_records_nothing(
        rounds, neighbours, capsys):  # noqa: F811
    assert main(["build", ROUND, STAGE, "--cloud"]) == 3

    err = capsys.readouterr().err
    assert "not sent to a cloud session" in err
    assert f"moxi rounds place {ROUND} {STAGE} --cloud --record PTR" in err
    assert records(rounds[ROUND], cloud_build.SENDING, build_place.PLACED) == []


def test_build_without_cloud_is_refused(rounds, capsys):  # noqa: F811
    assert main(["build", ROUND, STAGE]) == 2


# -- the gates ---------------------------------------------------------------------------------

def test_a_worktree_with_changes_fails_a_gate_and_places_the_build_here(sent, capsys):
    (Path(sent.worktree) / "loose.txt").write_text("not committed\n")

    assert sent.run() == 3

    assert placings(sent)[-1][0] == "here"
    assert "changes not committed" in placings(sent)[-1][1]
    assert sent.fire.texts == [] and remote_head(sent) is None
    assert BRANCH not in rows(sent)
    assert sent.run() == 3, "placed here, it is not sent again"
    assert "is placed here" in capsys.readouterr().err


def test_a_brief_grown_past_the_limit_fails_a_gate_before_any_push(sent):
    (sent.round_dir / "brief-b1-build-1.md").write_text(
        "x" * (build_place.BRIEF_CHARS_MAX + 1), encoding="utf-8")

    assert sent.run() == 3

    assert "more than 60,000" in placings(sent)[-1][1]
    assert remote_head(sent) is None and sent.fire.texts == []


def test_a_text_over_the_fire_s_limit_fails_a_gate_before_any_push(sent, monkeypatch):
    monkeypatch.setattr(cloud_build, "FIRE_CHARS_MAX", 100)

    assert sent.run() == 3

    assert "the text of the fire" in placings(sent)[-1][1]
    assert remote_head(sent) is None and sent.fire.texts == []
    assert records(sent.round_dir, cloud_build.SENDING) == []


def test_a_claim_of_someone_else_fails_a_gate(sent):
    assert main(["claim", ROUND, STAGE, "--as", "coder"]) == 0

    assert sent.run() == 3

    assert "claimed" in placings(sent)[-1][1]


def test_cloud_not_installed_fails_a_gate(sent):
    sent.neighbours["cloud"] = SimpleNamespace(ok=False, api=None, state="absent",
                                               reason="moxi-cloud is not installed")

    assert sent.run() == 3

    assert "cloud, which starts a cloud session, can't be used here" in placings(sent)[-1][1]


# -- the answers -------------------------------------------------------------------------------

def test_a_refusal_that_may_pass_ends_with_75_and_the_stage_stays_in_the_cloud(sent):
    sent.fire.answers = [refused(status=503), started()]

    assert sent.run() == 75

    [done] = records(sent.round_dir, cloud_build.SENT)
    assert (done["outcome"], done["retry"]) == ("refused", True)
    assert placings(sent)[-1][0] == "cloud"
    assert records(sent.round_dir, "build.claimed") == []
    assert sent.run() == 0, "run again, it sends again from the same start commit"
    assert len(sent.fire.texts) == 2
    first, second = records(sent.round_dir, cloud_build.SENDING)
    assert first["push_commit"] == second["push_commit"]


def test_a_refusal_a_person_must_mend_places_the_build_here(sent):
    sent.fire.answers = [refused(ready=False)]

    assert sent.run() == 3

    assert placings(sent)[-1][0] == "here"
    assert BRANCH not in rows(sent)


def test_an_unclear_start_is_never_fired_again(sent):
    def broken():
        raise OSError("the connection was cut")

    sent.fire.answers = [broken]

    assert sent.run() == 0
    assert sent.run() == 0

    assert len(sent.fire.texts) == 1
    [done] = records(sent.round_dir, cloud_build.SENT)
    assert done["outcome"] == "unclear"
    assert records(sent.round_dir, "build.claimed")[-1]["cloud"] == "unknown"


# -- a process ended after each record -------------------------------------------------------

class Ended(BaseException):
    """The process ended here."""


def test_ended_after_its_sending_before_the_push_it_sends_once_when_run_again(
        sent, monkeypatch):
    real = cloud_send.push

    def cut(*args, **options):
        raise Ended

    monkeypatch.setattr(cloud_send, "push", cut)
    with pytest.raises(Ended):
        sent.run()
    monkeypatch.setattr(cloud_send, "push", real)

    assert sent.run() == 0

    assert len(sent.fire.texts) == 1
    assert [one["type"] for one in records(sent.round_dir, cloud_build.SENDING,
                                           cloud_build.SENT)] == [
        cloud_build.SENDING, cloud_build.SENDING, cloud_build.SENT]


def test_ended_after_its_push_before_the_fire_it_never_fires(sent, monkeypatch):
    real = cloud_send.push

    def pushed_then_cut(*args, **options):
        real(*args, **options)
        raise Ended

    monkeypatch.setattr(cloud_send, "push", pushed_then_cut)
    with pytest.raises(Ended):
        sent.run()
    monkeypatch.setattr(cloud_send, "push", real)

    assert sent.run() == 0

    assert sent.fire.texts == [], "a pushed branch with no outcome may have a session"
    assert records(sent.round_dir, cloud_build.SENT) == []


def test_ended_after_the_fire_before_its_record_it_never_fires_again(sent, monkeypatch):
    real = cloud_build.Sender._sent

    def cut(self, sending, answer):
        raise Ended

    monkeypatch.setattr(cloud_build.Sender, "_sent", cut)
    with pytest.raises(Ended):
        sent.run()
    monkeypatch.setattr(cloud_build.Sender, "_sent", real)

    assert sent.run() == 0

    assert len(sent.fire.texts) == 1
    assert records(sent.round_dir, "build.claimed")[-1]["cloud"] == "unknown"


def test_ended_after_its_sent_before_the_claim_it_claims_when_run_again(sent, monkeypatch):
    real = cloud_build.Sender.claim

    def cut(self, *args):
        raise Ended

    monkeypatch.setattr(cloud_build.Sender, "claim", cut)
    with pytest.raises(Ended):
        sent.run()
    monkeypatch.setattr(cloud_build.Sender, "claim", real)

    assert sent.run() == 0

    assert len(sent.fire.texts) == 1
    assert records(sent.round_dir, "build.claimed")[-1]["cloud"] == LINK


def test_the_claim_carries_the_launch_id_where_one_is_stamped(sent, monkeypatch):
    from moxi_rounds import acts

    monkeypatch.setattr(acts, "launch_id", lambda *args, **options: "req-cloud-1")

    assert sent.run() == 0

    assert records(sent.round_dir, "build.claimed")[-1]["launch"] == "req-cloud-1"


def test_the_lock_of_a_build_s_send_is_not_the_check_s():
    assert cloud_build.request_lock("proj-a", ROUND, STAGE) != cloud_send.request_lock(
        "proj-a", ROUND, STAGE)


def test_the_text_of_the_fire_is_five_lines_then_the_briefs():
    text = cloud_build.fire_text(name=ROUND, stage=STAGE, base="b" * 40, start="s" * 40,
                                 branch=BRANCH, base_brief="BASE\n", brief="BRIEF\n")
    assert text == (f"round: {ROUND}\nstage: {STAGE}\nbase: {'b' * 40}\nstart: {'s' * 40}\n"
                    f"branch: {BRANCH}\n\nBASE\nBRIEF\n")


def test_with_start_empty_nothing_is_sent(rounds, neighbours, git_repo, tmp_path,  # noqa: F811
                                          write_config, capsys):
    bare_remote(git_repo, tmp_path)
    assert main(["mark", ROUND, STAGE, "--step", "build", "--queued", "--brief",
                 str(brief(rounds[ROUND], STAGE)), "--as", "lead-a"]) == 0

    assert main(["build", ROUND, STAGE, "--cloud"]) == 3

    assert records(rounds[ROUND], cloud_build.SENDING) == []
    assert "is placed here" in capsys.readouterr().err


# -- the wait ----------------------------------------------------------------------------------

WAIT_ON = 'cloud_build = { start = "build", at_once = 2, wait_s = 300 }'


@pytest.fixture
def clock(monkeypatch):
    """A fake clock for the wait: each sleep moves it on and calls the hooks of `at`, by
    the number of the sleep, from 1."""
    import time as real_time

    from moxi_rounds import log, quiet

    began = real_time.time()
    now = SimpleNamespace(s=0.0, sleeps=0, at={})
    stamp = log.stamp

    def sleep(seconds):
        now.s += seconds
        now.sleeps += 1
        hook = now.at.get(now.sleeps)
        if hook is not None:
            hook()

    monkeypatch.setattr(cloud_build, "_sleep", sleep)
    monkeypatch.setattr(cloud_send, "_monotonic", lambda: now.s)
    monkeypatch.setattr(cloud_send, "_now", lambda: began + now.s)
    monkeypatch.setattr(log, "stamp",
                        lambda when_s=None: stamp(began + now.s if when_s is None else when_s))
    monkeypatch.setattr(quiet, "look", lambda *args, **options: None)
    return now


@pytest.fixture
def waiting(sent, write_config):
    configure(write_config, WAIT_ON)
    return sent


def push_other(sent) -> None:
    """Push to the build's branch a commit that does not sit on its start commit."""
    tree = Path(sent.worktree)
    other = sent.git.git("commit-tree", "main^{tree}", "-m", "someone else's")
    sent.git.git("push", "-q", "--force", str(sent.bare), f"{other}:refs/heads/{BRANCH}")
    assert tree.is_dir()


def test_wait_s_passed_with_no_report_ends_1_and_places_the_build_here(waiting, clock):
    assert waiting.run("--wait") == 1

    assert placings(waiting)[-1] == ("here", "its cloud session gave no report in 300 s")
    assert BRANCH not in rows(waiting), "the place is freed"
    assert remote_head(waiting) is not None, "the branch stays on the remote"
    assert clock.sleeps == 300 // cloud_build.POLL_S + 1
    assert len(waiting.fire.texts) == 1


def test_a_branch_that_holds_anything_else_ends_1_read_anew_at_the_next_poll(
        waiting, clock):
    clock.at[2] = lambda: push_other(waiting)

    assert waiting.run("--wait") == 1

    assert clock.sleeps == 2
    assert placings(waiting)[-1][0] == "here"
    assert "does not sit on the start commit" in placings(waiting)[-1][1]
    assert BRANCH not in rows(waiting)


def test_an_end_placed_here_is_never_sent_again_when_marked_again(waiting, clock):
    assert waiting.run("--wait") == 1
    assert main(["mark", ROUND, STAGE, "--step", "build", "--queued", "--brief",
                 str(waiting.round_dir / "brief-b1-build-1.md"), "--as", "lead-a"]) == 0

    assert waiting.run("--wait") == 3

    assert placings(waiting)[-1][0] == "here"
    assert len(waiting.fire.texts) == 1


def test_a_second_placing_after_timeout_sends_on_its_own_branch(waiting, clock):
    assert waiting.run("--wait") == 1
    first = remote_head(waiting)
    assert main(["mark", ROUND, STAGE, "--step", "build", "--worker", "coder",
                 "--as", "lead-a"]) == 0
    assert main(["place", ROUND, STAGE, "--cloud", "--record", "comms:1234567"]) == 0
    assert main(["mark", ROUND, STAGE, "--step", "build", "--queued", "--brief",
                 str(brief(waiting.round_dir, STAGE)), "--as", "lead-a"]) == 0

    assert waiting.run() == 0

    previous, current = records(waiting.round_dir, cloud_build.SENDING)
    assert previous["branch"] != current["branch"]
    assert remote_head(waiting) == first
    assert remote_head(waiting, current["branch"]) == current["push_commit"]
    assert len(waiting.fire.texts) == 2


def test_a_later_build_of_the_same_stage_sends_on_its_own_branch(waiting, clock):
    from moxi_rounds import commissioning

    assert waiting.run("--wait") == 1
    first = remote_head(waiting)
    assert main(["drop", ROUND, STAGE, "--by", "lead", "--record", "comms:1234567",
                 "--as", "lead-a"]) == 0
    commissioning.commission(ROUND, STAGE, builder="coder", by="planner", existing=True)
    assert main(["mark", ROUND, STAGE, "--step", "build", "--queued", "--brief",
                 str(brief(waiting.round_dir, STAGE)), "--as", "lead-a"]) == 0

    assert waiting.run() == 0

    previous, current = records(waiting.round_dir, cloud_build.SENDING)
    assert previous["branch"] != current["branch"]
    assert remote_head(waiting) == first
    assert remote_head(waiting, current["branch"]) == current["push_commit"]
    assert len(waiting.fire.texts) == 2


def test_a_command_beside_a_waiting_send_joins_the_same_session(waiting, clock):
    def join():
        assert waiting.run() == 0
        assert len(waiting.fire.texts) == 1
        assert len(records(waiting.round_dir, "build.claimed")) == 1

    clock.at[1] = join

    assert waiting.run("--wait") == 1
    assert len(records(waiting.round_dir, cloud_build.SENDING)) == 1


def test_a_branch_present_before_the_first_send_does_not_claim_a_session(sent, capsys):
    push_other(sent)
    before = remote_head(sent)

    assert sent.run() == 1

    assert remote_head(sent) == before
    assert sent.fire.texts == []
    assert records(sent.round_dir, "build.claimed") == []
    assert "sent to a cloud session" not in capsys.readouterr().out


def test_a_send_between_the_log_and_branch_reads_is_joined(sent, monkeypatch):
    read_branch = cloud_build.read_branch

    def start_another_send(*args, **kwargs):
        monkeypatch.setattr(cloud_build, "read_branch", read_branch)
        assert sent.run() == 0
        return read_branch(*args, **kwargs)

    monkeypatch.setattr(cloud_build, "read_branch", start_another_send)

    assert sent.run() == 0
    assert len(sent.fire.texts) == 1
    assert len(records(sent.round_dir, "build.claimed")) == 1
    assert placings(sent)[-1][0] == "cloud"


def test_a_run_after_75_joins_its_session_with_its_own_claim_standing(
        waiting, clock, monkeypatch):
    from moxi_rounds import cloud_check

    real = cloud_build.read_branch

    def unreadable(*args, **options):
        raise cloud_check.ReadFailed(["git", "ls-remote"], "no answer")

    def cut():
        monkeypatch.setattr(cloud_build, "read_branch", unreadable)

    clock.at[1] = cut
    assert waiting.run("--wait") == 75
    monkeypatch.setattr(cloud_build, "read_branch", real)
    assert placings(waiting)[-1][0] == "cloud", "75 is no end"

    clock.at[2] = lambda: push_other(waiting)
    assert waiting.run("--wait") == 1

    assert len(waiting.fire.texts) == 1, "the second run fired nothing"
    assert len(records(waiting.round_dir, cloud_build.SENDING)) == 1
    assert len(records(waiting.round_dir, "build.claimed")) == 1


def test_an_update_of_the_install_during_the_wait_ends_75_and_the_session_goes_on(
        waiting, clock, monkeypatch):
    from moxi_rounds import quiet

    def blocked(*args, **options):
        raise quiet.Blocked()

    clock.at[1] = lambda: monkeypatch.setattr(quiet, "look", blocked)

    assert waiting.run("--wait") == 75

    assert placings(waiting)[-1][0] == "cloud"
    assert isinstance(rows(waiting)[BRANCH], float)


def test_a_queued_run_leaves_the_command_count_at_its_first_wait(
        waiting, clock, monkeypatch):
    from moxi_rounds import queue_count

    left = []
    count = SimpleNamespace(left=False)

    def leave(waits_on):
        left.append(waits_on)
        count.left = True

    count.leave = leave
    monkeypatch.setattr(queue_count, "found", lambda *args, **options: count)

    assert waiting.run("--wait") == 1

    assert left == [cloud_send.WAITS_ON]


def test_without_wait_a_running_session_is_said_and_nothing_waits(waiting, clock):
    assert waiting.run() == 0
    assert waiting.run() == 0

    assert clock.sleeps == 0
    assert len(waiting.fire.texts) == 1


def test_the_build_s_kind_is_the_count_s_and_never_a_check_s():
    built = build_place.count_kind()
    assert (built.sending, built.sent, built.sessions_dir) == (
        cloud_build.SENDING, cloud_build.SENT, build_place.SESSIONS_DIR)
    assert built.result_of is cloud_build.result_of


# -- the take-in -------------------------------------------------------------------------------

REPORT = """# B1 build

It is built.

## Hand-in

state: {state}
left: none
owed: the Windows run, `pytest tests/test_x.py` on a Windows machine
owed: the macOS run of the same
"""


def session(sent, tmp_path, *, files=("one.txt", "two.txt"), state="done", base=None,
            merge=False, message="build {name} [skip ci]", report_with=None,
            notes=False, connectors="none", report=REPORT, last_message=None):
    """Push to the build's branch what a cloud session would: a code commit for each of
    `files` on the start commit (on `base` where given), a merge where `merge`, then the
    report alone (with `report_with` beside it)."""
    clone = tmp_path / f"session-{len(list(tmp_path.glob('session-*')))}"
    sent.git.git("clone", "-q", str(sent.bare), str(clone))
    work = type(sent.git)(clone)
    work.git("config", "user.name", "a session")
    work.git("config", "user.email", "session@example.test")
    work.git("checkout", "-q", "-B", "build", base or f"origin/{BRANCH}")
    if notes:
        work.commit(cloud_build.REPORT_FILE, "# notes so far")
    for name in files:
        (clone / name).write_text(f"{name}\n", encoding="utf-8")
        work.git("add", name)
        work.git("commit", "-q", "-m", message.format(name=name))
    if last_message is not None:
        raw_commit = tmp_path / "raw-commit"
        headers = work.git("cat-file", "commit", "HEAD").split("\n\n", 1)[0]
        raw_commit.write_bytes(headers.encode("utf-8") + b"\n\n" + last_message)
        commit = work.git("hash-object", "-t", "commit", "-w", str(raw_commit))
        work.git("reset", "--hard", "--quiet", commit)
    if merge:
        work.git("checkout", "-q", "-b", "side", "HEAD~1")
        work.commit("side.txt", "side")
        work.git("checkout", "-q", "build")
        work.git("merge", "-q", "--no-ff", "-m", "merge side", "side")
    (clone / cloud_build.REPORT_FILE).write_text(
        report.format(state=state) + f"\nConnectors: {connectors}\n", encoding="utf-8")
    work.git("add", cloud_build.REPORT_FILE)
    if report_with:
        (clone / report_with).write_text("more\n", encoding="utf-8")
        work.git("add", report_with)
    work.git("commit", "-q", "-m", "cloud report [skip ci]")
    work.git("push", "-q", "--force", "origin", f"build:refs/heads/{BRANCH}")
    return work


def at_base(sent) -> bool:
    tree = type(sent.git)(Path(sent.worktree))
    return (tree.git("rev-parse", "HEAD") == sent.git.git("rev-parse", "main")
            and tree.git("status", "--porcelain") == "")


def test_a_build_sent_reported_and_taken_in_has_an_equal_tree_and_is_handed_in(
        waiting, clock, tmp_path, monkeypatch, capsys):
    from moxi_rounds import hand_in, rebuilding

    monkeypatch.setattr(rebuilding, "commit_line", lambda place: ("Commit-Check: ok", None))
    clock.at[1] = lambda: session(waiting, tmp_path)

    assert waiting.run("--wait") == 0

    tree = type(waiting.git)(Path(waiting.worktree))
    session_head = waiting.git.git("rev-parse", f"{remote_head(waiting)}^")
    assert tree.git("rev-parse", "HEAD^{tree}") == waiting.git.git(
        "rev-parse", f"{session_head}^{{tree}}")
    assert tree.git("rev-parse", "HEAD~2") == waiting.git.git("rev-parse", "main")
    for n in (0, 1):
        assert tree.git("log", "-1", "--format=%an <%ae> %aI", f"HEAD~{n}") == (
            waiting.git.git("log", "-1", "--format=%an <%ae> %aI", f"{session_head}~{n}"))
        message = tree.git("log", "-1", "--format=%B", f"HEAD~{n}")
        assert "[skip ci]" not in message
        assert message.splitlines()[-1] == "Commit-Check: ok"
    assert not (Path(waiting.worktree) / cloud_build.REPORT_FILE).exists()
    report = waiting.round_dir / "b1-build.md"
    assert report.read_text() == REPORT.format(state="done") + "\nConnectors: none\n"
    [taken] = records(waiting.round_dir, cloud_build.TAKEN_IN)
    assert (taken["state"], len(taken["commits"]), taken["report"]) == ("done", 2,
                                                                       "b1-build.md")
    assert BRANCH not in rows(waiting), "the place is freed"
    [handed] = records(waiting.round_dir, hand_in.HANDED_IN)
    assert hand_in.owed_lines(handed) == [
        "the Windows run, `pytest tests/test_x.py` on a Windows machine",
        "the macOS run of the same"]
    freed = records(waiting.round_dir, "step.worker")[-1]
    assert (freed["worker"], freed["queued"]) == (None, False), "its own claim is cleared"
    assert placings(waiting)[-1][0] == "cloud"
    assert "handed in" in capsys.readouterr().out
    assert waiting.run("--wait") == 0, "run again, it is taken in already"
    assert len(records(waiting.round_dir, cloud_build.TAKEN_IN)) == 1


def test_run_by_the_queue_no_hand_in_is_recorded_by_the_command(
        waiting, clock, tmp_path, monkeypatch):
    from moxi_rounds import acts, hand_in

    monkeypatch.setattr(acts, "launch_id", lambda *args, **options: "req-q-1")
    clock.at[1] = lambda: session(waiting, tmp_path)

    assert waiting.run("--wait") == 0

    assert len(records(waiting.round_dir, cloud_build.TAKEN_IN)) == 1
    assert records(waiting.round_dir, hand_in.HANDED_IN) == []
    assert records(waiting.round_dir, "build.claimed")[-1]["launch"] == "req-q-1"


def test_notes_of_the_session_below_the_tip_are_not_taken_in(waiting, clock, tmp_path):
    clock.at[1] = lambda: session(waiting, tmp_path, notes=True)

    assert waiting.run("--wait") == 0

    [taken] = records(waiting.round_dir, cloud_build.TAKEN_IN)
    assert len(taken["commits"]) == 2
    assert not (Path(waiting.worktree) / cloud_build.REPORT_FILE).exists()


def test_a_partial_report_is_taken_in_and_the_build_placed_here_after(
        waiting, clock, tmp_path):
    from moxi_rounds import hand_in

    clock.at[1] = lambda: session(waiting, tmp_path, state="left")

    assert waiting.run("--wait") == 0

    assert placings(waiting)[-1][0] == "here"
    assert "stopped early" in placings(waiting)[-1][1]
    assert records(waiting.round_dir, hand_in.HANDED_IN)[-1]["state"] == "left"


@pytest.mark.parametrize("shape, why", [
    ({"merge": True}, "is a merge commit"),
    ({"report_with": "extra.txt"}, "is not the report alone"),
    ({"base": f"origin/{BRANCH}~1"}, "does not sit on the start commit"),
])
def test_a_branch_the_proof_refuses_leaves_the_worktree_at_its_base_and_the_build_here(
        waiting, clock, tmp_path, shape, why):
    clock.at[1] = lambda: session(waiting, tmp_path, **shape)

    assert waiting.run("--wait") == 1

    assert at_base(waiting)
    assert placings(waiting)[-1][0] == "here"
    assert why in placings(waiting)[-1][1]
    assert records(waiting.round_dir, cloud_build.TAKEN_IN) == []
    assert not (waiting.round_dir / "b1-build.md").exists()


def test_a_tree_that_differs_is_refused_and_the_worktree_put_back(
        waiting, clock, tmp_path, monkeypatch):
    real = cloud_build.Sender._apply

    def apply_and_more(self, worktree, commits):
        made, why = real(self, worktree, commits)
        tree = type(waiting.git)(worktree)
        tree.commit("not-theirs.txt", "added here")
        return made, why

    monkeypatch.setattr(cloud_build.Sender, "_apply", apply_and_more)
    clock.at[1] = lambda: session(waiting, tmp_path)

    assert waiting.run("--wait") == 1

    assert at_base(waiting)
    assert "the tree taken in differs" in placings(waiting)[-1][1]


def test_a_commit_a_hook_refuses_is_refused_and_the_worktree_put_back(
        waiting, clock, tmp_path):
    hooks = Path(waiting.git.git("rev-parse", "--git-common-dir"))
    hooks = (hooks if hooks.is_absolute() else waiting.git.root / hooks) / "hooks"
    hooks.mkdir(exist_ok=True)
    hook = hooks / "commit-msg"
    hook.write_text('#!/bin/sh\nif grep -q refuse-me "$1"; then echo "no, by hook" >&2; '
                    'exit 1; fi\ntouch "$(dirname "$1")/hook-ran"\nexit 0\n')
    hook.chmod(0o755)
    clock.at[1] = lambda: session(waiting, tmp_path, files=("one.txt", "two.txt"),
                                  message="{name} refuse-me")

    assert waiting.run("--wait") == 1

    assert at_base(waiting)
    assert "was refused: no, by hook" in placings(waiting)[-1][1]


def test_each_commit_taken_in_passes_the_repo_s_hooks(waiting, clock, tmp_path):
    hooks = Path(waiting.git.git("rev-parse", "--git-common-dir"))
    hooks = (hooks if hooks.is_absolute() else waiting.git.root / hooks) / "hooks"
    hooks.mkdir(exist_ok=True)
    ran = tmp_path / "hook-ran.txt"
    hook = hooks / "commit-msg"
    hook.write_text(f'#!/bin/sh\necho ran >> "{ran.as_posix()}"\nexit 0\n')
    hook.chmod(0o755)
    clock.at[1] = lambda: session(waiting, tmp_path)

    assert waiting.run("--wait") == 0

    assert ran.read_text().split() == ["ran", "ran"]


@pytest.mark.parametrize("error", ["git", "encoding", "write", "round lock", "append"])
def test_a_take_in_that_cannot_be_recorded_puts_the_worktree_back(
        waiting, tmp_path, monkeypatch, error):
    from moxi import files

    from moxi_rounds import log, write
    from moxi_rounds.gitreads import Git, GitError

    assert waiting.run() == 0
    work = session(waiting, tmp_path, last_message=b"invalid \xff" if error == "encoding"
                   else None)
    second = work.rev("HEAD^")
    report = waiting.round_dir / "b1-build.md"
    report.write_bytes(b"the earlier report\n")
    previous_mtime_ns = report.stat().st_mtime_ns
    apply = cloud_build.Sender._apply
    run = Git._run
    atomic_write = files.atomic_write
    append = log.append
    acquire = files._acquire
    round_lock = write.round_lock("proj-a", "a-round")
    applied = False
    expected = {"git": GitError, "encoding": UnicodeDecodeError, "write": OSError,
                "round lock": cloud_build.TryAgain, "append": OSError}

    def run_git(self, *args, **kwargs):
        if error == "git" and args[0] == "log" and args[-1] == second:
            raise GitError(["git", *args], "could not read the second commit")
        return run(self, *args, **kwargs)

    def write_file(path, *args, **kwargs):
        if error == "write" and path == report:
            raise OSError("could not write the report")
        return atomic_write(path, *args, **kwargs)

    def append_event(path, name, fields, **kwargs):
        if error == "append" and name == cloud_build.TAKEN_IN:
            raise OSError("could not append the take-in")
        return append(path, name, fields, **kwargs)

    def apply_commits(self, worktree, commits):
        nonlocal applied
        result = apply(self, worktree, commits)
        applied = True
        return result

    def acquire_lock(path, timeout_s):
        if error == "round lock" and applied and path == round_lock:
            raise files.LockTimeout(path, None)
        return acquire(path, timeout_s)

    monkeypatch.setattr(Git, "_run", run_git)
    monkeypatch.setattr(files, "atomic_write", write_file)
    monkeypatch.setattr(log, "append", append_event)
    monkeypatch.setattr(cloud_build.Sender, "_apply", apply_commits)
    monkeypatch.setattr(files, "_acquire", acquire_lock)
    sender = cloud_build.Sender(ROUND, STAGE, by="lead-a", wait_s=0)

    with pytest.raises(expected[error]):
        sender.run()

    assert at_base(waiting)
    assert report.read_bytes() == b"the earlier report\n"
    assert report.stat().st_mtime_ns == previous_mtime_ns
    assert records(waiting.round_dir, cloud_build.TAKEN_IN) == []


def test_an_oversized_report_is_refused_before_its_blob_is_read(
        waiting, tmp_path, monkeypatch, capsys):
    from moxi_rounds.gitreads import Git

    assert waiting.run() == 0
    session(waiting, tmp_path, report=REPORT + ("é" * (256 * 1024)) + "\n")
    text_at = Git.text_at

    def read_text(self, commit, path):
        assert path != cloud_build.REPORT_FILE, "the oversized blob was read"
        return text_at(self, commit, path)

    monkeypatch.setattr(Git, "text_at", read_text)
    assert waiting.run("--wait") == 1

    assert "report exceeds 262,144 bytes" in capsys.readouterr().err
    assert at_base(waiting)
    assert not (waiting.round_dir / "b1-build.md").exists()
    assert records(waiting.round_dir, cloud_build.TAKEN_IN) == []


@pytest.mark.parametrize("owed", ["owed: " + ("é" * 9000), "owed: one run\n" * 129],
                         ids=["bytes", "lines"])
def test_a_report_with_too_much_owed_text_is_refused_before_hand_in(
        waiting, tmp_path, capsys, owed):
    from moxi_rounds import hand_in

    assert waiting.run() == 0
    session(waiting, tmp_path, report="## Hand-in\n\nstate: done\n" + owed + "\n")

    assert waiting.run("--wait") == 1

    assert "owed runs exceed 128 lines or 16,384 bytes" in capsys.readouterr().err
    assert at_base(waiting)
    assert records(waiting.round_dir, cloud_build.TAKEN_IN, hand_in.HANDED_IN) == []


# -- connectors, a late report and the output ------------------------------------------------

def test_a_report_naming_a_connector_is_taken_in_and_the_next_placing_is_here(
        waiting, clock, tmp_path, capsys):
    clock.at[1] = lambda: session(waiting, tmp_path, connectors="`gmail`, `drive`")

    assert waiting.run("--wait") == 0

    [taken] = records(waiting.round_dir, cloud_build.TAKEN_IN)
    assert taken["connectors"] == ["gmail", "drive"]
    assert len(taken["commits"]) == 2, "the code is taken in all the same"
    out = capsys.readouterr().out
    assert "was given connectors: gmail, drive" in out
    assert "moxi rounds place proj-a --cloud-open --record PTR" in out
    assert main(["mark", ROUND, "B2", "--step", "build", "--queued", "--brief",
                 str(brief(waiting.round_dir, "B2")), "--as", "lead-a"]) == 0
    b2 = [one for one in records(waiting.round_dir, build_place.PLACED)
          if one["stage"] == "B2"][-1]
    assert b2["place"] == "here"
    assert b2["why"].startswith(f"{build_place.NO_PLACE}: the cloud takes nothing now")

    assert main(["place", "proj-a", "--cloud-open", "--record", "comms:1234567"]) == 0

    assert "its cloud takes builds again" in capsys.readouterr().out
    assert build_place.shut_of("proj-a") is None
    assert main(["place", ROUND, "B3"]) == 0


def test_cloud_open_needs_a_record_and_a_project(rounds, capsys):  # noqa: F811
    assert main(["place", "proj-a", "--cloud-open"]) == 2
    assert main(["place", ROUND, "B1", "--cloud-open", "--record", "comms:1234567"]) == 2
    assert main(["place", "proj-a", "--cloud-open", "--record", "comms:1234567"]) == 0
    assert "open to builds already" in capsys.readouterr().out


def test_connectors_shut_the_stage_repo_and_the_printed_command_opens_it(
        planned, repo, neighbours, tmp_path, write_config, capsys):  # noqa: F811
    from moxi import cli

    from moxi_rounds import commissioning

    other_dir = tmp_path / "other"
    repo.git("clone", "-q", str(repo.root), str(other_dir))
    other = type(repo)(other_dir)
    other.git("remote", "remove", "origin")
    other.git("config", "user.name", "coder")
    other.git("config", "user.email", "coder@example.test")
    bare = bare_remote(other, tmp_path)
    assert cli.main(["projects", "add", "proj-b", "--root", str(other_dir)]) == 0
    round_dir = planned(on=False, repo="PROJ-B", b2_after=(),
                        b1_branch="a-round-b1")
    write_config('[projects.proj-b]\ncloud_build = { start = "build" }\n')
    for stage in ("B1", "B2"):
        commissioning.commission(ROUND, stage, builder="coder", by="planner")
    neighbours["cloud"].api = Fire()
    assert main(["mark", ROUND, STAGE, "--step", "build", "--queued", "--brief",
                 str(brief(round_dir, STAGE)), "--as", "lead-1"]) == 0
    send = ["build", ROUND, STAGE, "--cloud", "--as", "lead-1"]
    assert main(send) == 0
    session(SimpleNamespace(git=other, bare=bare), tmp_path, connectors="gmail")

    assert main(send) == 0

    command = capsys.readouterr().out.split("moxi rounds place ")[-1].strip().splitlines()[0]
    assert command == "PROJ-B --cloud-open --record PTR"
    assert build_place.shut_of("proj-a") is None
    assert build_place.shut_of("proj-b") is not None
    assert main(["place", ROUND, "B2", "--cloud", "--record", "comms:1234567"]) == 0
    assert records(round_dir, build_place.PLACED)[-1]["place"] == "here"
    assert main(["place", *command.replace("PTR", "comms:1234567").split()]) == 0
    assert build_place.shut_of("proj-b") is None
    assert main(["place", ROUND, "B2", "--cloud", "--record", "comms:1234567"]) == 0
    assert records(round_dir, build_place.PLACED)[-1]["place"] == "cloud"


def test_connectors_are_read_from_the_report_s_line_alone():
    assert cloud_build.connectors_of("x\n- **Connectors:** none\n") == ()
    assert cloud_build.connectors_of("connectors: a, `b`.\n") == ("a", "b")
    assert cloud_build.connectors_of("no line here\n") is None


def test_a_late_report_is_taken_in_with_take_in(waiting, clock, tmp_path):
    from moxi_rounds import hand_in

    assert waiting.run("--wait") == 1
    assert main(["build", ROUND, STAGE, "--cloud", "--take-in"]) == 3, "no report yet"
    session(waiting, tmp_path)

    assert main(["build", ROUND, STAGE, "--cloud", "--take-in", "--as", "lead-a"]) == 0

    [taken] = records(waiting.round_dir, cloud_build.TAKEN_IN)
    assert len(taken["commits"]) == 2
    assert records(waiting.round_dir, hand_in.HANDED_IN)[-1]["state"] == "done"
    assert placings(waiting)[-1][0] == "here", "its placing stays spent"
    assert main(["build", ROUND, STAGE, "--cloud", "--take-in"]) == 0


def test_a_late_take_in_is_refused_unless_the_worktree_is_clean_at_its_base(
        waiting, clock, tmp_path):
    assert waiting.run("--wait") == 1
    session(waiting, tmp_path)
    (Path(waiting.worktree) / "loose.txt").write_text("here\n")

    assert main(["build", ROUND, STAGE, "--cloud", "--take-in"]) == 3

    assert records(waiting.round_dir, cloud_build.TAKEN_IN) == []
    assert (waiting.worktree / "loose.txt").read_text() == "here\n"


def test_take_in_waits_for_nothing(rounds, capsys):  # noqa: F811
    assert main(["build", ROUND, STAGE, "--cloud", "--take-in", "--wait"]) == 2
