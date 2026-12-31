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

from moxi_rounds import build_place, cloud_build, cloud_send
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
                           worktree=commissioned["worktree"], neighbours=neighbours,
                           base=commissioned.get("base"), git=git_repo)


def remote_head(sent) -> str | None:
    found = sent.git.git("ls-remote", str(sent.bare), f"refs/heads/{BRANCH}")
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
