"""What the lander tells, through comms: a member's end to its builder and its round's
lead, a cleared blocker to the member it ejected, a pause to the project's director;
only recorded names, under the reserved name `rounds`; comms optional; and what is
recorded when comms is offline, refuses or raises, or when there is nobody to tell."""

from __future__ import annotations

import json
from types import SimpleNamespace

import pytest
from test_queue_batch import (  # noqa: F401 -- fixtures
    FULL, IN_LINUX, IN_SCOPED, OTHER, ROUND, SCOPED, FakeCi, configure, fake, queue, ready,
    repo)

from moxi_rounds import (batching, ci, joining, lander, leads, module, queue_file, queue_view,
                         telling)
from moxi_rounds.cli import main


class FakeComms:
    """comms' API as the lander uses it: each `send_as` is kept, and answers by the
    recipient's `outcome` ("sent", "offline", "never-bound" or "raises") and
    `delivery`."""

    def __init__(self):
        self.sent: list[tuple[str, str, tuple[str, ...], str]] = []
        self.outcome: dict[str, str] = {}
        self.delivery: dict[str, str] = {}
        self.states: dict[str, str] = {}
        self.owners: dict[str, str | None] = {}

    def owner(self, session_id):
        found = self.owners.get(session_id)
        if found == "raises":
            raise RuntimeError("daemon unreachable")
        return SimpleNamespace(session_id=session_id, identity=found)

    def identity_state(self, name):
        state = self.states.get(name, "held")
        if state == "raises":
            raise ValueError(f"{name!r} is not a name")
        return SimpleNamespace(state=state)

    def send_as(self, module_name, name, to, text):
        self.sent.append((module_name, name, tuple(to), text))
        who = to[0]
        outcome = self.outcome.get(who, "sent")
        if outcome == "raises":
            raise RuntimeError("the socket broke")
        if outcome == "sent":
            return SimpleNamespace(outcome="sent", message_id="m-1", refusal=None,
                                   recipients=(SimpleNamespace(
                                       qualified=who,
                                       delivery=self.delivery.get(who, "live")),))
        if outcome == "never-bound":
            return SimpleNamespace(outcome="refused", message_id=None, recipients=(),
                                   refusal=SimpleNamespace(
                                       code="never-bound",
                                       text=f"comms has never seen {who} bound"))
        return SimpleNamespace(outcome="offline", message_id=None, recipients=(),
                               refusal=SimpleNamespace(code="offline",
                                                       text="the daemon is down"))

    def to(self, name: str) -> list[str]:
        return [text for _module, _name, to, text in self.sent if to == (name,)]


@pytest.fixture(autouse=True)
def no_lander_process(monkeypatch):
    """`next` and `queue` start no lander process here."""
    monkeypatch.setattr(lander, "start", lambda repo, *, env=None, spawn=None: lander.Started(
        "session", lander.log_file(repo)))


@pytest.fixture
def comms():
    return FakeComms()


@pytest.fixture
def lander_pass(fake, comms):
    """`lander_pass(now, comms=)`: one pass of the lander with `comms` (the fixture's
    stand-in when left out), the clock reading `now`."""

    def run(now: float = 0.0, **given) -> None:
        batching.step("proj-a", candidate_ci=fake, comms=given.get("comms", comms),
                      say=lambda _line: None, clock=lambda: now)

    return run


def told(about: str | None = None) -> list[dict]:
    return [one for one in queue().told if about is None or one.get("about") == about]


def config_text(*, defaults: str = "", table: str = "", ref: bool = False) -> str:
    ref_text = ', ref = "ci/{branch}", remote = "origin"' if ref else ""
    return (f"[defaults]\n{defaults}\n[projects.proj-a]\nland = \"queue\"\n"
            f"check = {{ command = {json.dumps(FULL)}, scoped = {json.dumps(SCOPED)} }}\n"
            f"ci = {{ workflows = [\"ci.yml\"], local = \"none\"{ref_text} }}\n{table}\n")


# -- a member's news ---------------------------------------------------------------------

def test_rounds_reserves_its_send_only_name_and_takes_comms_as_optional():
    assert module.RESERVED_NAMES == [telling.SENDER] == ["rounds"]
    assert "comms" in module.OPTIONAL


def test_a_held_builder_is_told_beside_the_lead(repo, ready, lander_pass, comms):
    ready()
    leads.mark(ROUND, "lead-a", by="planner")
    lander_pass()
    lander_pass()
    assert queue().member(ROUND, "B1").state == queue_file.LANDED
    assert {to for _module, _name, to, _text in comms.sent} == {("coder",), ("lead-a",)}
    assert all(sent[:2] == ("rounds", "rounds") for sent in comms.sent)
    assert "landed in proj-a's queue" in comms.to("coder")[0]
    assert {one["to"]: one["delivery"] for one in told("landed")} == {
        "coder": "live", "lead-a": "live"}
    lander_pass()
    assert len(comms.sent) == 2


def test_the_projects_lead_is_told_when_the_round_names_none(repo, ready, lander_pass,
                                                             comms):
    from moxi import cli

    assert cli.main(["projects", "set", "proj-a", "--lead", "proj-lead"]) == 0
    ready()
    lander_pass()
    lander_pass()
    assert comms.to("proj-lead") and comms.to("coder")


def test_a_confirmation_notice_is_written_once(
        repo, ready, fake, lander_pass, comms):
    main_head = repo.rev("main")
    ready()
    leads.mark(ROUND, "lead-a", by="planner")
    fake.word = ci.RED
    fake.failed = [{"job": "scoped", "test": "tests/test_a.py::test_one"}]
    fake.words[main_head] = ci.GREEN

    lander_pass(0.0)
    lander_pass(0.0)
    lander_pass(batching.ABSENT_S)
    notices = [text for text in comms.to("lead-a") if "being confirmed alone" in text]
    assert len(notices) == 1
    assert sorted(one["to"] for one in told("confirmation")) == ["coder", "lead-a"]

    lander_pass(2 * batching.ABSENT_S)
    assert len([text for text in comms.to("lead-a")
                if "being confirmed alone" in text]) == 1
    assert len(told("confirmation")) == 2


def notices(comms, name: str, words: str) -> int:
    return len([text for text in comms.to(name) if words in text])


def test_a_hold_and_its_release_notice_are_each_written_once(
        repo, ready, fake, lander_pass, comms):
    main_head = repo.rev("main")
    ready()
    leads.mark(ROUND, "lead-a", by="planner")
    fake.word, fake.failed = ci.RED, [IN_SCOPED]
    fake.words[main_head] = ci.RED
    fake.failed_at[main_head] = [{"job": "setup", "test": None}]

    lander_pass(0.0)
    lander_pass(0.0)
    lander_pass(batching.ABSENT_S)
    assert queue().member(ROUND, "B1").state == queue_file.HELD
    lander_pass(batching.ABSENT_S + 1)
    assert notices(comms, "lead-a", "is held aside") == 1
    assert sorted(one["to"] for one in told("held")) == ["coder", "lead-a"]

    fake.failed_at[main_head] = [IN_LINUX]
    fake.full_run_ids[main_head] = "999"
    lander_pass(2 * batching.ABSENT_S)
    lander_pass(2 * batching.ABSENT_S + 1)
    assert queue().running().role == "released"
    assert notices(comms, "lead-a", "was released from its hold") == 1
    assert sorted(one["to"] for one in told("released")) == ["coder", "lead-a"]
    assert notices(comms, "lead-a", "is held aside") == 1


def test_a_unique_rank_tells_the_suspect_and_the_rest_once_each(
        repo, ready, fake, lander_pass, comms):
    ready()
    ready(OTHER, branch="other", file="other.txt")
    leads.mark(ROUND, "lead-a", by="planner")
    leads.mark(OTHER, "lead-b", by="planner")
    fake.word = ci.RED
    fake.failed = [{"job": "scoped", "test": "work.txt::test_one"}]

    lander_pass(0.0)
    lander_pass(0.0)
    lander_pass(batching.ABSENT_S)
    fake.word = ci.PENDING
    lander_pass(batching.ABSENT_S + 1)

    assert notices(comms, "lead-a", "being tested alone as the likely cause") == 1
    assert notices(comms, "lead-b", "being tested in the rest group") == 1
    assert notices(comms, "lead-a", "rest group") == 0
    assert len(told("diagnosis")) == 4


def test_each_member_of_a_halved_batch_is_told_once(repo, ready, fake, lander_pass, comms):
    ready()
    ready(OTHER, branch="other", file="other.txt")
    leads.mark(ROUND, "lead-a", by="planner")
    leads.mark(OTHER, "lead-b", by="planner")
    fake.word, fake.failed = ci.RED, [{"job": "scoped", "test": None}]
    fake.words[repo.rev("main")] = ci.GREEN

    lander_pass(0.0)
    parent = queue().running()
    lander_pass(0.0)
    lander_pass(batching.ABSENT_S)
    fake.word = ci.PENDING
    lander_pass(batching.ABSENT_S + 1)

    for lead, half in (("lead-a", 1), ("lead-b", 2)):
        assert notices(comms, lead, f"is being tested in half {half} of red batch "
                       f"{parent.id} (1 of 2 builds) because no recorded failure names "
                       "one build; a half that passes lands, and a half that fails is "
                       "narrowed again.") == 1
    assert len(told("halved")) == 4
    assert told("each-alone") == []


def test_a_halving_of_a_half_tells_nobody(repo, ready, fake, lander_pass, comms):
    names = [f"proj-a/r{index}-round" for index in range(1, 5)]
    for index, name in enumerate(names, start=1):
        ready(name, branch=f"b{index}", file=f"m{index}.txt")
        leads.mark(name, f"lead-{index}", by="planner")
    fake.word, fake.failed = ci.RED, [{"job": "scoped", "test": None}]
    fake.words[repo.rev("main")] = ci.GREEN

    lander_pass(0.0)
    lander_pass(0.0)
    lander_pass(batching.ABSENT_S)
    first, second = queue().running_batches()
    assert first.role == batching.HALF
    assert len(told("halved")) == 8
    sent = len(comms.sent)
    fake.word = ci.PENDING
    fake.words[str(first.candidate)] = ci.RED
    lander_pass(2 * batching.ABSENT_S)
    lander_pass(3 * batching.ABSENT_S)
    lander_pass(4 * batching.ABSENT_S)

    assert queue().batch(first.id).why == batching.HALVED_WHY
    assert len(told("halved")) == 8 and len(comms.sent) == sent
    assert notices(comms, "lead-1", "is being tested in half") == 1


def test_a_builder_not_held_is_not_told_and_nothing_is_recorded_for_it(
        repo, ready, lander_pass, comms):
    ready()
    leads.mark(ROUND, "lead-a", by="planner")
    comms.states["coder"] = "free"
    lander_pass()
    lander_pass()
    assert queue().member(ROUND, "B1").state == queue_file.LANDED
    assert {to for _module, _name, to, _text in comms.sent} == {("lead-a",)}
    assert [one["to"] for one in told()] == ["lead-a"]
    assert queue_view.told_lines(queue()) == []


@pytest.mark.parametrize("state", ["free", "raises"])
def test_with_no_lead_and_no_held_builder_the_director_is_told(
        repo, ready, lander_pass, comms, capsys, write_config, state):
    write_config(config_text(table='director = "dir-a"'))
    ready()
    comms.states["coder"] = state
    assert main(["next", ROUND]) == 0
    assert ("the round has no lead: the lander tells the builder when it can receive, "
            "else the director") in capsys.readouterr().out
    lander_pass()
    lander_pass()
    assert comms.to("coder") == []
    nobody = [one for one in told("landed") if one["delivery"] == telling.NOBODY]
    assert nobody and nobody[0]["why"] == f"{ROUND} has no lead recorded"
    notice = comms.to("dir-a")
    assert len(notice) == 1 and notice[0].startswith(
        f"For the director of proj-a: {ROUND} B1 landed in proj-a's queue")
    words = "error" if state == "raises" else state
    assert (f"It reached nobody: no lead: nobody ({ROUND} has no lead recorded); coder: "
            f"not sent (comms reads no running session for it: {words}).") in notice[0]
    lander_pass()
    assert len(comms.to("dir-a")) == 1


def test_with_no_lead_a_held_builder_alone_is_told(repo, ready, lander_pass, comms,
                                                   write_config):
    write_config(config_text(table='director = "dir-a"'))
    ready()
    lander_pass()
    lander_pass()
    assert {to for _module, _name, to, _text in comms.sent} == {("coder",)}
    assert not any("director" in line for line in queue_view.told_lines(queue()))


def test_a_notice_no_name_received_goes_to_the_director_once(
        repo, ready, lander_pass, comms, write_config):
    write_config(config_text(table='director = "dir-a"'))
    ready()
    leads.mark(ROUND, "lead-a", by="planner")
    comms.states["coder"] = "free"
    comms.outcome["lead-a"] = "never-bound"
    lander_pass()
    lander_pass()
    lander_pass(60.0)
    notice = comms.to("dir-a")
    assert len(notice) == 1
    assert "It reached nobody: lead-a: refused (never-bound: " in notice[0]
    assert "coder: not sent (comms reads no running session for it: free)" in notice[0]
    assert [one["key"] for one in told("director")] == [
        f"landed:{ROUND} B1:{queue().member(ROUND, 'B1').line}:director"]


def test_a_notice_whose_send_ends_unsent_goes_to_the_director_once(
        repo, ready, lander_pass, comms, write_config):
    write_config(config_text(table='director = "dir-a"'))
    ready()
    leads.mark(ROUND, "lead-a", by="planner")
    comms.states["coder"] = "free"
    comms.outcome["lead-a"] = "offline"
    lander_pass()
    lander_pass()
    lander_pass(60.0)
    assert comms.to("dir-a") == []
    lander_pass(telling.UNSENT_S + 1)
    notice = comms.to("dir-a")
    assert len(notice) == 1
    assert ("It reached nobody: lead-a: unsent (comms could not take it for "
            f"{int(telling.UNSENT_S)} s: the daemon is down); coder: not sent (comms "
            "reads no running session for it: free).") in notice[0]
    lander_pass(telling.UNSENT_S + 60)
    assert len(comms.to("dir-a")) == 1
    assert [one["key"] for one in told("director")] == [
        f"landed:{ROUND} B1:{queue().member(ROUND, 'B1').line}:director"]


def test_a_notice_one_send_of_which_reached_its_name_is_not_sent_to_the_director(
        repo, ready, lander_pass, comms, write_config):
    write_config(config_text(table='director = "dir-a"'))
    ready()
    leads.mark(ROUND, "lead-a", by="planner")
    comms.outcome.update({"lead-a": "offline", "coder": "offline"})
    lander_pass()
    lander_pass()
    del comms.outcome["coder"]
    lander_pass(60.0)
    lander_pass(telling.UNSENT_S + 1)
    assert [one["delivery"] for one in told("landed") if one["to"] == "lead-a"][-1] == (
        telling.UNSENT)
    assert comms.to("dir-a") == [] and told("director") == []


def test_without_comms_the_member_lands_and_nothing_is_sent(repo, ready, lander_pass):
    ready()
    leads.mark(ROUND, "lead-a", by="planner")
    lander_pass(comms=None)
    lander_pass(comms=None)
    assert queue().member(ROUND, "B1").state == queue_file.LANDED
    assert told() == []


def test_a_member_ejected_for_a_conflict_is_told_when_its_blocker_lands(
        repo, ready, lander_pass, comms):
    ready(file="same.txt", text="the first\n")
    ready(OTHER, branch="other", file="same.txt", text="the second\n")
    lander_pass()
    assert queue().member(OTHER, "B1").blocker == f"{ROUND} B1"
    assert any("ejected from proj-a's queue: conflict with" in text
               for text in comms.to("coder"))
    lander_pass()
    blocked = told("blocker")
    assert [one["to"] for one in blocked if one["delivery"] != telling.NOBODY] == ["coder"]
    assert f"a conflict with {ROUND} B1, which landed" in blocked[0]["text"]
    assert "merge its target into the branch" in blocked[0]["text"]
    lander_pass()
    assert len(told("blocker")) == len(blocked)



#: What a notice about an urgent member adds.
STAYS = ("It stays urgent: its next finish joins the queue urgent, with or without "
         "--urgent, until it lands or is dropped; queue its fix job with moxi launcher "
         "queue add --urgent.")


def urgent(ready, *names: str, **made) -> None:
    """Each of `names` made ready (with `made`, for the first) and joined urgent."""
    for at, name in enumerate(names):
        ready(name, **({"joins": False} | (made if at == 0 else
                                           {"branch": "other", "file": "other.txt"})))
        joining.join(name, "B1", by="fixer", urgent=True)


def says_it_stays_urgent(about: str) -> None:
    notices = told(about)
    assert notices and all(one["text"].endswith(STAYS) for one in notices)


def test_an_urgent_members_held_notice_says_it_stays_urgent(
        repo, ready, fake, lander_pass, comms):
    main_head = repo.rev("main")
    urgent(ready, ROUND)
    fake.word, fake.failed = ci.RED, [IN_SCOPED]
    fake.words[main_head] = ci.RED
    fake.failed_at[main_head] = [{"job": "setup", "test": None}]
    lander_pass(0.0)
    lander_pass(0.0)
    lander_pass(batching.ABSENT_S)
    assert queue().member(ROUND, "B1").state == queue_file.HELD
    says_it_stays_urgent("held")


def test_an_urgent_members_confirmation_notice_says_it_stays_urgent(
        repo, ready, fake, lander_pass, comms):
    main_head = repo.rev("main")
    urgent(ready, ROUND)
    fake.word = ci.RED
    fake.failed = [{"job": "scoped", "test": "tests/test_a.py::test_one"}]
    fake.words[main_head] = ci.GREEN
    lander_pass(0.0)
    lander_pass(0.0)
    lander_pass(batching.ABSENT_S)
    says_it_stays_urgent("confirmation")


def test_urgent_members_diagnosis_notices_say_they_stay_urgent(
        repo, ready, fake, lander_pass, comms):
    urgent(ready, ROUND, OTHER)
    fake.word = ci.RED
    fake.failed = [{"job": "scoped", "test": "work.txt::test_one"}]
    lander_pass(0.0)
    lander_pass(0.0)
    lander_pass(batching.ABSENT_S)
    assert {(one["member"][0], one["key"].split(":")[2]) for one in told("diagnosis")} == {
        (ROUND, "suspect"), (OTHER, "rest")}
    says_it_stays_urgent("diagnosis")


def test_urgent_members_tested_each_alone_are_told_they_stay_urgent(
        repo, ready, fake, lander_pass, comms):
    urgent(ready, ROUND, OTHER)
    fake.word, fake.failed = ci.RED, [{"job": "scoped", "test": None}]
    fake.words[repo.rev("main")] = ci.GREEN
    lander_pass(0.0)
    lander_pass(0.0)
    lander_pass(batching.ABSENT_S)
    assert {one["member"][0] for one in told("each-alone")} == {ROUND, OTHER}
    says_it_stays_urgent("each-alone")


def test_an_urgent_member_told_its_blocker_landed_is_told_it_stays_urgent(
        repo, ready, lander_pass, comms):
    for name, text in ((ROUND, "the first\n"), (OTHER, "the second\n")):
        ready(name, branch="work" if name == ROUND else "other", file="same.txt",
              text=text, joins=False)
        joining.join(name, "B1", by="fixer", urgent=True)
    lander_pass()
    assert queue().member(OTHER, "B1").blocker == f"{ROUND} B1"
    lander_pass()
    says_it_stays_urgent("blocker")

# -- the queue's news --------------------------------------------------------------------

def test_a_pause_goes_to_the_director_the_projects_table_names_else_the_defaults(
        repo, ready, lander_pass, comms, fake, write_config):
    write_config(config_text(defaults='director = "dir-all"'))
    ready()
    fake.refusal = "the network is down"
    lander_pass()
    lander_pass()
    assert queue().paused is not None
    assert len(comms.to("dir-all")) == 1 and "is paused" in comms.to("dir-all")[0]
    assert "--resume" in comms.to("dir-all")[0]

    write_config(config_text(defaults='director = "dir-all"', table='director = "dir-a"'))
    assert main(["queue", "--repo", "proj-a", "--resume"]) == 0
    lander_pass()
    lander_pass()
    assert len(comms.to("dir-a")) == 1 and len(comms.to("dir-all")) == 1


def test_no_director_set_is_recorded_and_the_queue_says_so(repo, ready, lander_pass,
                                                           comms, fake):
    ready()
    fake.refusal = "the network is down"
    lander_pass()
    lander_pass()
    paused = told("paused")
    assert [(one["to"], one["delivery"], one["why"]) for one in paused] == [
        (None, telling.NOBODY, "no director set")]
    assert ("director: no director set; 1 notice(s) about the queue went to nobody"
            in queue_view.told_lines(queue()))


# -- what comms answers ------------------------------------------------------------------

def test_a_message_comms_cannot_take_is_tried_each_pass_and_keeps_the_lander(
        repo, ready, lander_pass, comms):
    ready()
    leads.mark(ROUND, "lead-a", by="planner")
    comms.outcome.update({"coder": "offline", "lead-a": "offline"})
    lander_pass()
    lander_pass()
    assert [one["delivery"] for one in told("landed") if one["to"] == "coder"] == [
        telling.OFFLINE]
    assert not lander.settled("proj-a", queue())
    assert lander.ensure("proj-a", spawn=lambda argv, env: None) is not None
    lander_pass(now=60.0)
    assert len(comms.to("coder")) == 2
    assert "tried again each pass" in "\n".join(queue_view.told_lines(queue()))
    comms.outcome.clear()
    lander_pass(now=120.0)
    assert [one["delivery"] for one in told("landed") if one["to"] == "coder"][-1] == "live"
    assert lander.settled("proj-a", queue())


def test_a_message_tried_past_the_bound_is_recorded_unsent_and_frees_the_lander(
        repo, ready, lander_pass, comms):
    ready()
    leads.mark(ROUND, "lead-a", by="planner")
    comms.outcome.update({"coder": "offline", "lead-a": "offline"})
    lander_pass()
    lander_pass()
    lander_pass(now=telling.UNSENT_S + 1)
    newest = [one for one in told("landed") if one["to"] == "coder"][-1]
    assert newest["delivery"] == telling.UNSENT
    assert lander.settled("proj-a", queue())
    assert "unsent" in "\n".join(queue_view.told_lines(queue()))


def test_a_refusal_or_an_error_is_recorded_as_no_delivery_and_not_tried_again(
        repo, ready, lander_pass, comms):
    ready()
    leads.mark(ROUND, "lead-a", by="planner")
    comms.outcome.update({"coder": "never-bound", "lead-a": "raises"})
    lander_pass()
    lander_pass()
    found = {one["to"]: one for one in told("landed")}
    assert found["coder"]["delivery"] == telling.REFUSED
    assert found["coder"]["why"].startswith("never-bound: ")
    assert (found["lead-a"]["delivery"], found["lead-a"]["why"]) == (
        telling.ERROR, "the socket broke")
    assert lander.settled("proj-a", queue())
    lander_pass(now=60.0)
    assert len(comms.sent) == 2
    said = queue_view.told_lines(queue())
    assert "messages not delivered: 1" in said
    assert any(line.startswith("  landed: lead-a: error (the socket broke); coder: "
                               "refused (never-bound: ") for line in said)
    assert said[0] == ("director: no director set; 1 notice(s) about the queue went to "
                       "nobody")


# -- what the queue says of undelivered messages -----------------------------------------

def told_event(key: str, to: str | None, delivery: str, *, text: str = "B1 landed.",
               why: str | None = None, member=(ROUND, "B1")) -> dict:
    return {"event": queue_file.TOLD, "key": key, "to": to, "about": "landed",
            "text": text, "delivery": delivery,
            **({"why": why} if why else {}),
            **({"member": list(member)} if member else {})}


def test_a_refusal_beside_a_delivery_of_the_same_text_is_not_undelivered():
    events = [
        told_event("landed:a:coder", "a-builder", telling.REFUSED,
                   why="never-bound: comms has never seen a-builder bound"),
        told_event("landed:a:lead", "lead-a", "held-cold"),
        # the same text for another member is another message
        told_event("landed:b:coder", "b-builder", telling.REFUSED, why="never-bound: x",
                   member=(ROUND, "B2")),
    ]
    found = telling.undelivered(queue_file.fold("proj-a", events))
    assert [one["key"] for one in found] == ["landed:b:coder"]
    assert "messages not delivered: 1" in queue_view.told_lines(
        queue_file.fold("proj-a", events))


def test_a_refusal_before_the_lander_s_last_successful_send_is_stale():
    events = [
        told_event("old:lead", "old-lead", telling.REFUSED,
                   why="never-bound: comms has never seen old-lead bound"),
        told_event("new:lead", "new-lead", "live", member=(ROUND, "B2")),
    ]

    assert telling.undelivered(queue_file.fold("proj-a", events)) == []


def test_a_refusal_after_the_lander_s_last_successful_send_stays_visible():
    events = [
        told_event("new:lead", "new-lead", "live", member=(ROUND, "B2")),
        told_event("old:lead", "old-lead", telling.REFUSED,
                   why="never-bound: comms has never seen old-lead bound"),
    ]

    found = queue_file.fold("proj-a", events)
    assert [one["key"] for one in telling.undelivered(found)] == ["old:lead"]
    assert any("fix: name a lead who can receive" in line
               for line in queue_view.told_lines(found))


def test_a_cold_held_notice_is_not_undelivered():
    events = [told_event("cold:lead", "old-lead", "held-cold")]

    assert telling.undelivered(queue_file.fold("proj-a", events)) == []


def test_queue_can_drop_stale_undelivered_records_without_erasing_them(
        repo, capsys):
    queue_file.append("proj-a", told_event(
        "old:lead", "old-lead", telling.REFUSED,
        why="never-bound: comms has never seen old-lead bound"))
    queue_file.append("proj-a", told_event("new:lead", "new-lead", "live",
                                           member=(ROUND, "B2")))

    assert main(["queue", "--repo", "proj-a", "--drop-undelivered", "--as", "tester"]) == 0

    assert telling.undelivered(queue_file.read("proj-a")) == []
    records = queue_file.read("proj-a").told
    assert [one["delivery"] for one in records if one["key"] == "old:lead"] == [
        telling.REFUSED, telling.DROPPED]
    assert "dropped 1 undelivered notice(s) from proj-a" in capsys.readouterr().out


def test_queue_does_not_drop_an_offline_send_that_is_still_being_tried(repo):
    queue_file.append("proj-a", told_event(
        "old:lead", "old-lead", telling.OFFLINE, why="the daemon is down"))
    queue_file.append("proj-a", told_event("new:lead", "new-lead", "live",
                                           member=(ROUND, "B2")))

    assert main(["queue", "--repo", "proj-a", "--drop-undelivered", "--as", "tester"]) == 0

    found = queue_file.read("proj-a")
    assert [one["delivery"] for one in found.told if one["key"] == "old:lead"] == [
        telling.OFFLINE]
    assert [one["key"] for one in telling.trying(found)] == ["old:lead"]


def test_the_queue_names_a_fix_for_a_never_bound_lead_and_a_credential_refusal():
    events = [
        told_event("g:builder", "guard-builder", telling.REFUSED, text="guard landed.",
                   why="never-bound: comms has never seen guard-builder bound"),
        told_event("g:lead", "old-lead", telling.REFUSED, text="guard landed.",
                   why="never-bound: comms has never seen old-lead bound"),
        told_event("s:builder", "stamp-builder", telling.REFUSED, text="stamp landed.",
                   why="credential: no token"),
        told_event("s:lead", "old-lead", telling.REFUSED, text="stamp landed.",
                   why="credential: no token"),
        told_event("o:lead", "lead-a", telling.OFFLINE, text="other landed.",
                   why="the daemon is down"),
    ]
    said = queue_view.told_lines(queue_file.fold("proj-a", events))
    assert said == [
        "messages not delivered: 3",
        "  landed: guard-builder: refused (never-bound: comms has never seen "
        "guard-builder bound); old-lead: refused (never-bound: comms has never seen "
        "old-lead bound)",
        f"    fix: name a lead who can receive: moxi rounds mark {ROUND} --lead NAME, or "
        "moxi projects set proj-a --lead NAME",
        "  landed: stamp-builder: refused (credential: no token); old-lead: refused "
        "(credential: no token)",
        "    fix: the lander holds no comms token: moxi doctor comms",
        "  landed: lead-a: tried again each pass (the daemon is down)",
    ]


# -- queued build and updated builder telling --------------------------------------------

def test_a_queued_build_is_told_through_the_comms_name_bound_to_its_claim_session(
        repo, ready, lander_pass, comms, tmp_path, monkeypatch):
    from moxi_rounds import acts, claiming, step_workers

    monkeypatch.setattr(acts, "start_settler", lambda **_given: False)
    ready()
    leads.mark(ROUND, "lead-a", by="planner")
    brief = tmp_path / "b1.md"
    brief.write_text('# Brief\n\n```toml rounds\nstage = "B1"\n```\n', encoding="utf-8")
    step_workers.mark(ROUND, "build", stage="B1", queued=True, brief=brief, by="planner")
    claiming.claim(ROUND, "B1", by="worker", role="builder",
                   caller_=acts.Caller("claude", "sess-q1", sole=True))
    comms.owners["sess-q1"] = "worker-q1"

    lander_pass()
    lander_pass()

    assert queue().member(ROUND, "B1").state == queue_file.LANDED
    assert {to for _module, _name, to, _text in comms.sent} == {
        ("worker-q1",), ("lead-a",)}
    assert "coder" not in {to[0] for _m, _n, to, _t in comms.sent}


def test_a_queued_build_with_no_claim_tells_no_builder_and_says_so(
        repo, ready, lander_pass, comms, tmp_path, write_config):
    from moxi_rounds import step_workers

    write_config(config_text(table='director = "dir-a"\n'))
    ready()
    brief = tmp_path / "b1.md"
    brief.write_text('# Brief\n\n```toml rounds\nstage = "B1"\n```\n', encoding="utf-8")
    step_workers.mark(ROUND, "build", stage="B1", queued=True, brief=brief, by="planner")

    lander_pass()
    lander_pass()

    assert queue().member(ROUND, "B1").state == queue_file.LANDED
    assert [to for _m, _n, to, _t in comms.sent] == [("dir-a",)]
    assert "queued build: no builder claim yet" in comms.to("dir-a")[0]


def test_a_queued_build_with_unbound_claim_session_tells_no_builder_and_says_so(
        repo, ready, lander_pass, comms, tmp_path, write_config, monkeypatch):
    from moxi_rounds import acts, claiming, step_workers

    monkeypatch.setattr(acts, "start_settler", lambda **_given: False)
    write_config(config_text(table='director = "dir-a"\n'))
    ready()
    brief = tmp_path / "b1.md"
    brief.write_text('# Brief\n\n```toml rounds\nstage = "B1"\n```\n', encoding="utf-8")
    step_workers.mark(ROUND, "build", stage="B1", queued=True, brief=brief, by="planner")
    claiming.claim(ROUND, "B1", by="worker", role="builder",
                   caller_=acts.Caller("claude", "sess-headless", sole=True))
    comms.owners["sess-headless"] = None

    lander_pass()
    lander_pass()

    assert queue().member(ROUND, "B1").state == queue_file.LANDED
    assert [to for _m, _n, to, _t in comms.sent] == [("dir-a",)]
    assert "queued build: no comms name bound to session sess-headless" in comms.to(
        "dir-a")[0]


def test_a_build_marked_with_a_new_worker_is_told_at_the_new_name(
        repo, ready, lander_pass, comms):
    from moxi_rounds import step_workers

    ready()
    leads.mark(ROUND, "lead-a", by="planner")
    step_workers.mark(ROUND, "build", stage="B1", worker="alice", by="planner")

    lander_pass()
    lander_pass()

    assert {to for _module, _name, to, _text in comms.sent} == {("alice",), ("lead-a",)}
    assert "coder" not in {to[0] for _m, _n, to, _t in comms.sent}
