"""What the lander tells, through comms: a member's end to its builder and its round's
lead, a cleared blocker to the member it ejected, a pause to the project's director;
only recorded names, under the reserved name `rounds`; comms optional; and what is
recorded when comms is offline, refuses or raises, or when there is nobody to tell."""

from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
from types import SimpleNamespace

import pytest
from moxi import modules
from moxi_dev.testing import time_settings
from test_queue_batch import (  # noqa: F401 -- fixtures
    FULL, IN_LINUX, IN_SCOPED, OTHER, ROUND, SCOPED, FakeCi, configure, fake, queue, ready,
    repo)
from test_queue_levels import level_event

from moxi_rounds import (batching, ci, doctor, joining, lander, leads, module, queue_file,
                         queue_view, settings, switches, telling)
from moxi_rounds.cli import main

AT = "2026-11-08T19:12:30Z"


class FakeComms:
    """The shared teller API as the lander uses it, with recipient outcomes faked."""

    def __init__(self):
        self.sent: list[tuple[str, str, tuple[str, ...], str]] = []
        self.outcome: dict[str, str] = {}
        self.delivery: dict[str, str] = {}
        self.states: dict[str, str] = {}
        self.queue_owner_name = ""
        self.told: dict[tuple[str, ...], SimpleNamespace] = {}
        self.fail_before_record = False
        self.owners: dict[str, str | None] = {}

    def queue_owner(self):
        return self.queue_owner_name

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

    def tell(self, module_name, name, key, to, text, *, to_queue_owner=False,
             fields=None, why_nobody="", **_options):
        if self.fail_before_record:
            raise OSError("the teller record is unavailable")
        key = tuple(key)
        if key in self.told:
            return self.told[key]
        names = list(dict.fromkeys([*(to or []), *(
            [self.queue_owner_name] if to_queue_owner and self.queue_owner_name else [])]))
        sends = tuple(self._send(module_name, name, who, text) for who in names)
        state = "trying" if any(one.state == "trying" for one in sends) else "told"
        told = SimpleNamespace(key=key, text=text, fields=fields or {}, sends=sends,
                               state=state, why=why_nobody if not sends else "")
        self.told[key] = told
        return told

    def retry_told(self, module_name, *, prefix, recheck=None):
        touched = []
        for key, told in list(self.told.items()):
            if key[:len(prefix)] != tuple(prefix) or told.state != "trying":
                continue
            gone = None if recheck is None else recheck(told, told.fields)
            if gone is None:
                sends = tuple(self._send(module_name, "rounds", one.to[0], told.text)
                              if one.state == "trying" else one for one in told.sends)
            else:
                sends = tuple(SimpleNamespace(
                    to=one.to, state="unsent", tries=one.tries, deliveries={},
                    message_id=one.message_id, why=gone)
                    if one.state == "trying" else one for one in told.sends)
            told.sends = sends
            told.state = "trying" if any(one.state == "trying" for one in sends) else "told"
            touched.append(told)
        return tuple(touched)

    def told_records(self, module_name, *, key=None, prefix=None):
        assert module_name == telling.MODULE
        if key is not None:
            found = self.told.get(tuple(key))
            return () if found is None else (found,)
        lead = tuple(prefix or ())
        return tuple(one for found_key, one in self.told.items()
                     if found_key[:len(lead)] == lead)

    def _send(self, module_name, name, who, text):
        if self.outcome.get(who) == "unsent":
            tried = SimpleNamespace(outcome="offline", why="the retry window ended",
                                    message_id=None)
            return SimpleNamespace(to=(who,), state="unsent", tries=(tried,),
                                   deliveries={}, message_id=None,
                                   why="the retry window ended")
        try:
            result = self.send_as(module_name, name, [who], text)
        except RuntimeError as exc:
            tried = SimpleNamespace(outcome="error", why=str(exc), message_id=None)
            return SimpleNamespace(to=(who,), state="trying", tries=(tried,),
                                   deliveries={}, message_id=None, why=str(exc))
        if result.outcome == "sent":
            recipient = result.recipients[0]
            tried = SimpleNamespace(outcome="sent", why="", message_id=result.message_id)
            return SimpleNamespace(to=(who,), state="sent", tries=(tried,),
                                   deliveries={who: recipient.delivery},
                                   message_id=result.message_id, why="")
        refusal = result.refusal
        tried = SimpleNamespace(outcome=result.outcome, why=refusal.text, message_id=None)
        state = "refused" if result.outcome == "refused" else "trying"
        why = (f"{refusal.code}: {refusal.text}" if state == "refused"
               else refusal.text)
        return SimpleNamespace(to=(who,), state=state, tries=(tried,), deliveries={},
                               message_id=None, why=why)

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


def test_the_queue_owner_is_always_told_and_is_deduplicated_from_named_copies(
        repo, ready, lander_pass, comms):
    ready()
    leads.mark(ROUND, "owner-a", by="planner")
    comms.queue_owner_name = "owner-a"
    comms.states["coder"] = "free"
    lander_pass()
    lander_pass()

    assert len(comms.to("owner-a")) == 1
    record = [one for one in told("landed") if one["to"] == "owner-a"]
    assert len(record) == 1 and record[0]["owner"] is True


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


def test_a_flaky_landing_names_the_test_and_tells_the_director_once(
        repo, ready, fake, lander_pass, comms, write_config):
    from test_queue_retest import RETEST_SETTING, drive_red, install_retest
    from moxi_rounds import log, retesting

    ordinary = 'ci = { workflows = ["ci.yml"], local = "none" }'
    text = config_text(table='director = "dir-a"')
    assert ordinary in text
    write_config(text.replace(ordinary, RETEST_SETTING))
    main = repo.commit("tests/test_a.py", "def test_one(): pass")
    ready()
    key = "tests/test_a.py::test_one"
    queue_file.append("proj-a", {
        "event": queue_file.FLAKY, "at": log.stamp(0), "key": key,
        "test": IN_SCOPED["test"], "path": "tests/test_a.py", "jobs": ["scoped"],
        "batch": "older", "head": main, "candidate": "c" * 40, "count": 1})
    fake.word, fake.failed, fake.full_word = ci.RED, [IN_SCOPED], ci.ABSENT
    install_retest(fake, [
        {IN_SCOPED["test"]: retesting.FAILED},
        {IN_SCOPED["test"]: retesting.PASSED},
    ])

    drive_red(lander_pass, now=24 * 60 * 60)
    lander_pass(24 * 60 * 60 + batching.ABSENT_S)

    landed = [text for text in comms.to("coder") if "landed in proj-a's queue" in text]
    assert len(landed) == 1
    assert "excused here as flaky at main, 2 times in the last seven days" in landed[0]
    assert "It is on the flake list for the next flake-fix round" in landed[0]
    director = [text for text in comms.to("dir-a")
                if "on the flake list for the next flake-fix round" in text]
    assert len(director) == 1 and key in director[0]
    assert len(told("flake")) == 1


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
        f"landed:{ROUND} B1:{queue().member(ROUND, 'B1').line}:director:dir-a"]


def test_a_notice_the_shared_teller_is_still_retrying_does_not_fall_back(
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
    assert comms.to("dir-a") == []
    assert [one["delivery"] for one in told("landed") if one["to"] == "lead-a"][-1] == (
        telling.OFFLINE)


def test_a_member_notice_that_the_shared_teller_ends_goes_to_the_director(
        repo, ready, lander_pass, comms, write_config):
    write_config(config_text(table='director = "dir-a"'))
    ready()
    leads.mark(ROUND, "lead-a", by="planner")
    comms.states["coder"] = "free"
    comms.outcome["lead-a"] = "offline"
    lander_pass()
    lander_pass()

    comms.outcome["lead-a"] = "unsent"
    lander_pass(60.0)

    assert told("landed")[-1]["delivery"] == telling.UNSENT
    [director] = comms.to("dir-a")
    assert "It reached nobody: lead-a: unsent (the retry window ended)" in director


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
        telling.OFFLINE)
    assert comms.to("dir-a") == [] and told("director") == []


def test_without_comms_the_member_lands_and_nothing_is_sent(repo, ready, lander_pass):
    ready()
    leads.mark(ROUND, "lead-a", by="planner")
    lander_pass(comms=None)
    lander_pass(comms=None)
    assert queue().member(ROUND, "B1").state == queue_file.LANDED
    assert [(one["delivery"], one["owner"]) for one in told()] == [
        (telling.NOT_SENT, True)]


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


# -- a landing under a queue owner, and the Landed line ---------------------------------

def landed_lines(comms, name: str) -> list[str]:
    return [text for text in comms.to(name) if text.startswith("Landed: ")]


def test_with_a_queue_owner_a_landing_tells_the_owner_and_not_the_lead(
        repo, ready, lander_pass, comms):
    ready()
    leads.mark(ROUND, "lead-a", by="planner")
    comms.queue_owner_name = "owner-a"
    comms.states["coder"] = "free"
    lander_pass()
    lander_pass()

    assert queue().member(ROUND, "B1").state == queue_file.LANDED
    assert comms.to("lead-a") == []
    assert len(comms.to("owner-a")) == 1
    assert "landed in proj-a's queue" in comms.to("owner-a")[0]
    assert [one["to"] for one in told("landed")] == ["owner-a"]


def test_with_a_queue_owner_the_live_builder_is_still_told_of_its_landing(
        repo, ready, lander_pass, comms):
    ready()
    leads.mark(ROUND, "lead-a", by="planner")
    comms.queue_owner_name = "owner-a"
    lander_pass()
    lander_pass()

    assert comms.to("lead-a") == []
    assert len(comms.to("coder")) == 1 and len(comms.to("owner-a")) == 1


def test_with_a_queue_owner_an_ejection_still_tells_the_lead(
        repo, ready, lander_pass, comms):
    ready(file="same.txt", text="the first\n")
    ready(OTHER, branch="other", file="same.txt", text="the second\n")
    leads.mark(ROUND, "lead-a", by="planner")
    leads.mark(OTHER, "lead-b", by="planner")
    comms.queue_owner_name = "owner-a"
    lander_pass()

    assert queue().member(OTHER, "B1").state == queue_file.EJECTED
    assert any("ejected from proj-a's queue" in text for text in comms.to("lead-b"))
    lander_pass()
    assert comms.to("lead-a") == []


def test_with_no_queue_owner_a_landing_tells_the_lead_as_before(
        repo, ready, lander_pass, comms):
    ready()
    leads.mark(ROUND, "lead-a", by="planner")
    comms.states["coder"] = "free"
    lander_pass()
    lander_pass()

    assert len(comms.to("lead-a")) == 1
    assert "landed in proj-a's queue" in comms.to("lead-a")[0]


def test_a_landing_sends_the_landed_line_with_its_batch_to_names_not_told_of_it(
        repo, ready, lander_pass, comms, write_config):
    write_config(config_text(
        defaults='landed_to = ["owner-a", "claude-app", "lead-a", "coder"]'))
    ready()
    leads.mark(ROUND, "lead-a", by="planner")
    comms.queue_owner_name = "owner-a"
    lander_pass()
    lander_pass()

    member = queue().member(ROUND, "B1")
    batch = queue().batches[-1].id
    landing = next(one for one in queue().events
                   if one.get("event") == queue_file.LANDED)["landing"]
    line = f"Landed: {ROUND} B1 is on main ({landing[:12]}, batch {batch})."
    assert landed_lines(comms, "claude-app") == [line]
    assert landed_lines(comms, "lead-a") == [line]
    # The owner and the live builder were told of the landing by the lander already.
    assert landed_lines(comms, "owner-a") == [] and landed_lines(comms, "coder") == []
    assert ("landed", ROUND, "B1", member.tip) in comms.told
    lander_pass()
    assert landed_lines(comms, "claude-app") == [line]


def test_a_still_off_landed_line_goes_to_every_name_the_end_notice_reached_too(
        repo, ready, lander_pass, comms, write_config):
    write_config(config_text(
        defaults='landed_to = ["owner-a", "claude-app", "lead-a", "coder"]'))
    ready()
    switches.record(ROUND, what="ci.retest in the proj-a row", how="set it",
                    needs="operator", stage="B1", by="lead",
                    core=switches.Core(read=lambda module, name: switches.Reading(
                        declared=False), timers=lambda module, name: []))
    leads.mark(ROUND, "lead-a", by="planner")
    comms.queue_owner_name = "owner-a"
    lander_pass()
    lander_pass()

    batch = queue().batches[-1].id
    landing = next(one for one in queue().events
                   if one.get("event") == queue_file.LANDED)["landing"]
    line = (f"Landed, still off: {ROUND} B1 is on main ({landing[:12]}, batch {batch})."
            " Yours: N1 ci.retest in the proj-a row: set it.")
    for name in ("owner-a", "claude-app", "lead-a", "coder"):
        assert [text for text in comms.to(name) if text.startswith("Landed")] == [line]


def test_with_no_queue_owner_the_lead_told_of_a_landing_gets_no_landed_line(
        repo, ready, lander_pass, comms, write_config):
    write_config(config_text(defaults='landed_to = ["claude-app", "lead-a"]'))
    ready()
    leads.mark(ROUND, "lead-a", by="planner")
    comms.states["coder"] = "free"
    lander_pass()
    lander_pass()

    assert len(landed_lines(comms, "claude-app")) == 1
    assert landed_lines(comms, "lead-a") == []
    assert len(comms.to("lead-a")) == 1


def test_with_landed_to_empty_a_landing_sends_no_landed_line(
        repo, ready, lander_pass, comms):
    ready()
    lander_pass()
    lander_pass()

    assert queue().member(ROUND, "B1").state == queue_file.LANDED
    assert not any(text.startswith("Landed: ")
                   for _module, _name, _to, text in comms.sent)
    assert not any(key[0] == "landed" for key in comms.told)


def test_a_project_s_landed_to_wins_over_the_defaults(
        repo, ready, lander_pass, comms, write_config):
    write_config(config_text(defaults='landed_to = ["all-a"]',
                             table='landed_to = ["proj-only"]'))
    ready()
    lander_pass()
    lander_pass()

    assert len(landed_lines(comms, "proj-only")) == 1
    assert landed_lines(comms, "all-a") == []


class _Died(BaseException):
    """The lander process ending between a member's recorded end and its Landed line."""


def test_a_lander_that_died_before_the_landed_line_sends_it_when_the_landing_resumes(
        repo, ready, lander_pass, comms, write_config, monkeypatch):
    write_config(config_text(defaults='landed_to = ["owner-a", "claude-app", "lead-a"]'))
    ready()
    leads.mark(ROUND, "lead-a", by="planner")
    comms.queue_owner_name = "owner-a"
    lander_pass()
    sends = batching._Pass.tell_landed

    def dies(*_args, **_kwargs):
        raise _Died

    monkeypatch.setattr(batching._Pass, "tell_landed", dies)
    with pytest.raises(_Died):
        lander_pass()
    assert queue().member(ROUND, "B1").state == queue_file.LANDED
    assert not queue().batches[-1].ended
    assert landed_lines(comms, "claude-app") == []

    monkeypatch.setattr(batching._Pass, "tell_landed", sends)
    lander_pass()

    batch = queue().batches[-1]
    landing = next(one for one in queue().events
                   if one.get("event") == queue_file.LANDED)["landing"]
    line = f"Landed: {ROUND} B1 is on main ({landing[:12]}, batch {batch.id})."
    assert batch.ended
    assert landed_lines(comms, "claude-app") == [line]
    assert landed_lines(comms, "lead-a") == [line]
    # The owner was sent the notice of the landing before the lander died.
    assert landed_lines(comms, "owner-a") == []
    assert len(comms.to("owner-a")) == 1
    lander_pass()
    assert landed_lines(comms, "claude-app") == [line]


#: What a notice about an urgent member adds.
STAYS = ("It stays urgent: its next finish joins the queue urgent until it lands or is "
         "dropped; queue its fix job with moxi launcher queue add --urgent.")


def urgent(ready, *names: str, **made) -> None:
    """Each of `names` made ready (with `made`, for the first) and joined urgent."""
    for at, name in enumerate(names):
        ready(name, **({"joins": False} | (made if at == 0 else
                                           {"branch": "other", "file": "other.txt"})))
        joining.join(name, "B1", by="fixer", urgent=True)


def says_it_stays_urgent(about: str) -> None:
    notices = told(about)
    assert notices and all(one["text"].split("\nFull notice: ", 1)[0].endswith(STAYS)
                           for one in notices)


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


def test_urgent_members_of_a_halved_batch_are_told_they_stay_urgent(
        repo, ready, fake, lander_pass, comms):
    urgent(ready, ROUND, OTHER)
    fake.word, fake.failed = ci.RED, [{"job": "scoped", "test": None}]
    fake.words[repo.rev("main")] = ci.GREEN
    lander_pass(0.0)
    lander_pass(0.0)
    lander_pass(batching.ABSENT_S)
    assert {one["member"][0] for one in told("halved")} == {ROUND, OTHER}
    says_it_stays_urgent("halved")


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


def test_a_sender_error_is_retried_under_the_same_key_by_a_fresh_pass(
        repo, ready, lander_pass, comms):
    ready()
    leads.mark(ROUND, "lead-a", by="planner")
    comms.outcome.update({"coder": "never-bound", "lead-a": "raises"})
    lander_pass()
    lander_pass()
    failed = [one for one in told("landed") if one["to"] == "lead-a"][-1]
    assert failed["delivery"] == telling.ERROR and failed["retryable"] is True
    del comms.outcome["lead-a"]
    lander_pass(now=60)
    results = [one for one in told("landed") if one["to"] == "lead-a"]
    assert [one["delivery"] for one in results] == [telling.ERROR, "live"]
    assert len({tuple(one["teller_key"]) for one in results}) == 1


LANDED_KEY = ("landed", ROUND, "B1", "a" * 40)
BROKEN_KEY = ("broken", ROUND)


def kept_unsent(comms) -> None:
    """A Landed line and a `broken` notice comms took and could not send yet, as a
    session's own command leaves them: the reserved name refused, one try each."""
    comms.outcome["lead-a"] = "offline"
    for key in (LANDED_KEY, BROKEN_KEY):
        comms.tell(telling.MODULE, telling.SENDER, key, ["lead-a"], f"{key[0]} line")
    comms.outcome.clear()
    assert [comms.told[key].state for key in (LANDED_KEY, BROKEN_KEY)] == ["trying"] * 2


def test_with_the_timer_off_the_lander_s_pass_sends_the_landed_and_broken_lines_once(
        repo, configure, lander_pass, comms):
    kept_unsent(comms)
    lander_pass()
    assert [comms.told[key].state for key in (LANDED_KEY, BROKEN_KEY)] == ["told"] * 2
    lander_pass(now=60.0)
    assert comms.to("lead-a") == ["landed line", "broken line"] * 2


def test_with_the_timer_on_the_lander_s_pass_leaves_them_to_the_timer_which_sends_once(
        repo, write_config, lander_pass, comms):
    from moxi_rounds import notice_timer, small_fixes

    write_config(config_text() + "[notices]\ntimer = true\n")
    kept_unsent(comms)
    lander_pass()
    assert [comms.told[key].state for key in (LANDED_KEY, BROKEN_KEY)] == ["trying"] * 2
    notice_timer._retry_stalls(comms)
    small_fixes._retry_told(comms)
    lander_pass(now=60.0)
    assert comms.to("lead-a") == ["landed line", "broken line"] * 2


def test_a_fresh_pass_submits_a_local_source_written_before_the_teller_record(repo,
                                                                               comms):
    comms.queue_owner_name = "owner-a"
    comms.fail_before_record = True
    first = telling.Teller("proj-a", comms=comms, say=lambda _line: None)
    [failed] = first.tell_many(["lead-a"], "landed", "landed:one", "B1 landed.")
    assert failed["delivery"] == telling.ERROR
    assert comms.told == {}

    comms.fail_before_record = False
    written = telling.Teller("proj-a", comms=comms, say=lambda _line: None).retry()

    assert {one["to"]: one["delivery"] for one in written if one.get("to")} == {
        "lead-a": "live", "owner-a": "live"}
    assert len(comms.told) == 1


def test_a_fresh_pass_reconciles_a_completed_teller_record_after_a_local_crash(repo,
                                                                                comms):
    comms.queue_owner_name = "owner-a"
    source = "landed:one"
    teller = telling.Teller("proj-a", comms=comms, say=lambda _line: None)
    told_result = comms.tell(
        telling.MODULE, telling.SENDER, teller.key(source), ["lead-a"], "B1 landed.",
        to_queue_owner=True, split=True,
        fields={"repo": "proj-a", "source_key": source, "about": "landed"})
    assert told_result.state == "told"
    queue_file.append("proj-a", {**told_event(f"{source}:owner", None, telling.ERROR),
                                  "owner": True, "source_key": source,
                                  "recipients": ["lead-a"],
                                  "teller_key": list(teller.key(source))})

    written = telling.Teller("proj-a", comms=comms, say=lambda _line: None).retry()

    assert {one["to"]: one["delivery"] for one in written if one.get("to")} == {
        "lead-a": "live", "owner-a": "live"}
    assert telling.unresolved(queue_file.read("proj-a")) == []


def test_a_fresh_pass_recovers_named_copies_written_without_comms(repo, comms):
    comms.queue_owner_name = "owner-a"
    first = telling.Teller("proj-a", comms=None, say=lambda _line: None)
    [failed] = first.tell_many(["lead-copy"], "landed", "landed:one", "B1 landed.")
    assert failed["delivery"] == telling.NOT_SENT
    assert failed["source_key"] == "landed:one"
    assert failed["recipients"] == ["lead-copy"]
    assert comms.told == {}

    written = telling.Teller("proj-a", comms=comms, say=lambda _line: None).retry()

    assert {one["to"]: one["delivery"] for one in written if one.get("to")} == {
        "lead-copy": "live", "owner-a": "live"}
    assert len(comms.told) == 1


def test_a_timer_retry_that_ends_a_member_notice_goes_to_the_director(
        repo, ready, lander_pass, comms, write_config):
    from moxi_rounds import notice_timer

    write_config(config_text(table='director = "dir-a"'))
    ready()
    leads.mark(ROUND, "lead-a", by="planner")
    comms.states["coder"] = "free"
    comms.outcome["lead-a"] = "offline"
    lander_pass()
    lander_pass()

    comms.outcome["lead-a"] = "unsent"
    notice_timer._lander_retries(comms=comms)

    assert told("landed")[-1]["delivery"] == telling.UNSENT
    [director] = comms.to("dir-a")
    assert "It reached nobody: lead-a: unsent (the retry window ended)" in director
    lander_pass(60.0)
    assert len(comms.to("dir-a")) == 1


def test_expired_teller_records_do_not_resend_owner_copies(repo, comms):
    comms.queue_owner_name = "owner-a"
    comms.outcome["lead-a"] = "unsent"
    teller = telling.Teller("proj-a", comms=comms, say=lambda _line: None)
    teller.tell_many(["lead-a"], "landed", "landed:one", "B1 landed.")
    assert len(comms.to("owner-a")) == 1
    assert [(one["to"], one["delivery"])
            for one in telling.unresolved(queue_file.read("proj-a"))] == [
                ("lead-a", telling.UNSENT)]

    comms.told.clear()
    assert teller.retry() == []
    assert len(comms.to("owner-a")) == 1
    assert comms.told == {}

    comms.told.clear()
    assert teller.retry() == []
    assert len(comms.to("owner-a")) == 1

    comms.queue_owner_name = ""
    teller.tell_many([], "paused", "paused:one", "Queue paused.",
                     why_nobody="no director set")
    before = len(queue_file.read("proj-a").told)
    comms.told.clear()
    assert teller.retry() == []
    assert len(queue_file.read("proj-a").told) == before
    assert comms.told == {}


def test_expired_teller_records_do_not_resend_director_copies_and_scan_stays_bounded(
        repo, ready, lander_pass, comms, write_config, monkeypatch):
    from moxi_rounds import notice_timer

    write_config(config_text(table='director = "dir-a"'))
    ready()
    leads.mark(ROUND, "lead-a", by="planner")
    comms.states["coder"] = "free"
    comms.outcome["lead-a"] = "offline"
    lander_pass()
    lander_pass()

    comms.outcome["lead-a"] = "unsent"
    notice_timer._lander_retries(comms=comms)
    assert len(comms.to("dir-a")) == 1
    assert len(comms.to("lead-a")) == 1

    comms.told.clear()
    lander_pass(120.0)
    lander_pass(180.0)
    comms.told.clear()
    lander_pass(240.0)
    assert len(comms.to("dir-a")) == 1
    assert len(comms.to("lead-a")) == 1
    assert [(one.get("about"), one.get("to"), one.get("delivery"))
            for one in queue().told] == [
                ("landed", "lead-a", telling.OFFLINE),
                ("landed", "lead-a", telling.UNSENT),
                ("director", "dir-a", "live"),
            ]

    read = queue_file.read
    reads = 0

    def counted(*args, **kwargs):
        nonlocal reads
        reads += 1
        return read(*args, **kwargs)

    monkeypatch.setattr(queue_file, "read", counted)
    lander_pass(300.0)
    baseline = reads

    for index in range(5):
        source = f"landed:proj-a/old-{index} B1:{index + 10}"
        queue_file.append("proj-a", {
            **told_event(f"{source}:lead-a", "lead-a", telling.UNSENT),
            "source_key": source,
            "teller_key": list(telling.Teller("proj-a", comms=None).key(source)),
            "teller_try": 1,
        })
        queue_file.append("proj-a", {
            "event": queue_file.TOLD, "key": f"{source}:director:dir-a",
            "to": "dir-a", "about": "director", "text": "For the director.",
            "delivery": "live", "source_key": f"{source}:director",
            "teller_key": list(telling.Teller("proj-a", comms=None).key(
                f"{source}:director")),
            "teller_try": 1,
        })

    reads = 0
    lander_pass(360.0)
    assert reads == baseline
    assert len(comms.to("dir-a")) == 1


def test_a_lander_pass_escalates_a_preexisting_unsent_member_notice_once(
        repo, ready, lander_pass, comms, write_config):
    write_config(config_text(table='director = "dir-a"'))
    ready()
    leads.mark(ROUND, "lead-a", by="planner")
    comms.states["coder"] = "free"
    comms.outcome["lead-a"] = "offline"
    lander_pass()
    lander_pass()

    comms.outcome["lead-a"] = "unsent"
    telling.Teller("proj-a", comms=comms, say=lambda _line: None).retry()
    assert comms.to("dir-a") == []

    lander_pass(60.0)
    assert len(comms.to("dir-a")) == 1
    comms.told.clear()
    lander_pass(120.0)
    assert len(comms.to("dir-a")) == 1


def test_a_refusal_is_final_while_a_sender_error_remains_retryable(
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
    assert not lander.settled("proj-a", queue())
    lander_pass(now=60.0)
    assert len(comms.to("coder")) == 1 and len(comms.to("lead-a")) == 2
    said = queue_view.told_lines(queue())
    assert "unresolved notices: 1" in said
    assert any(line.startswith("  landed: lead-a: error (the socket broke); coder: "
                               "refused (never-bound: ") for line in said)
    assert not any(line.startswith("director:") for line in said)


def test_red_notice_temp_name_fits(comms, monkeypatch):
    notices_dir = queue_file.queue_dir("proj-a") / "notices"
    opened = []
    open_fd = os.open

    def open_notice(path, flags, *args, **kwargs):
        if isinstance(path, Path) and path.parent == notices_dir and flags & os.O_EXCL:
            assert len(path.name) <= 34
            opened.append(path)
        return open_fd(path, flags, *args, **kwargs)

    monkeypatch.setattr(os, "open", open_notice)
    text = "Full description of a failed batch"
    teller = telling.Teller("proj-a", comms=comms)
    row, = teller.tell_many(["lead-a"], "red", "red:batch", text, summary="Batch failed")

    assert len(opened) == 1
    digest = hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]
    path = notices_dir / f"{digest}.txt"
    message, = comms.to("lead-a")
    assert Path(message.rpartition("Full notice: ")[2]) == Path(row["notice_file"]) == path
    assert path.read_text(encoding="utf-8") == text + "\n"


def test_a_large_red_batch_notice_names_its_builds_failures_and_full_text(
        repo, ready, fake, lander_pass, comms):
    ready()
    leads.mark(ROUND, "lead-a", by="planner")
    lander_pass()
    member = queue().member(ROUND, "B1")
    current = queue().running()
    builds = tuple((f"proj-a/build-{i}", "B1", member.tip) for i in range(1000))
    batch = queue_file.Batch(current.id, current.n, current.main, current.branch,
                             ((ROUND, "B1", member.tip), *builds), current.candidate)
    failures = [{"job": f"job-{i}", "test": f"tests/test_example.py::test_{i}"}
                for i in range(1000)]
    api = modules.load("comms", interface=6).api
    comms.MAX_CONTENT_LENGTH = api.MAX_CONTENT_LENGTH
    work = batching._Pass(
        "proj-a", settings=settings.load(), candidate_ci=fake, env=None, comms=comms,
        say=lambda _line: None, clock=lambda: 1.0, lock_wait_s=0)

    work.tell_member(member, "confirmation", "red-batch", "The candidate failed twice.",
                     red_batch=batch, failures=failures)

    text, = comms.to("lead-a")
    assert len(f"[to: lead-a] [no reply]\n{text}") < api.MAX_CONTENT_LENGTH
    assert f"Red batch {batch.id} at {batch.candidate}" in text
    assert f"{ROUND} B1" in text and "996 more" in text
    assert "job-0: tests/test_example.py::test_0" in text and "995 more" in text
    path = Path(text.rpartition("Full notice: ")[2])
    assert path.is_relative_to(queue_file.queue_dir("proj-a"))
    full = path.read_text(encoding="utf-8")
    assert "job-999: tests/test_example.py::test_999" in full
    assert "proj-a/build-999 B1" in full


def test_a_long_target_red_spell_keeps_all_landings_in_the_file(repo, fake, comms, monkeypatch):
    work = batching._Pass(
        "proj-a", settings=settings.load(), candidate_ci=fake, env=None, comms=comms,
        say=lambda _line: None, clock=lambda: 1.0, lock_wait_s=0)
    monkeypatch.setattr(work, "people", lambda _name, _stage: (None, "lead-a"))
    covers = [{"round": f"proj-a/landing-{i}", "stage": "B1", "landing": f"{i:040x}"}
              for i in range(600)]
    head = repo.rev("main")
    work.tell_main({"event": queue_file.RED, "head": head, "run": ["303"], "starts": True,
                    "owner": "lead-a", "owning": [covers[0]["round"], "B1"],
                    "covers": covers, "failures": [IN_LINUX]}, None)

    text, = comms.to("lead-a")
    assert "run 303, after its one rerun" in text and "595 more" in text
    assert "proj-a/landing-0 B1" in text
    path = Path(text.rpartition("Full notice: ")[2])
    assert "proj-a/landing-599 B1" in path.read_text(encoding="utf-8")


@pytest.mark.parametrize("short_works", [False, True], ids=["refused-twice", "short-sent"])
def test_a_refused_red_notice_tries_only_the_short_form_and_records_its_result(
        repo, configure, comms, monkeypatch, short_works):
    comms.queue_owner_name = "queue-owner"
    send = comms.send_as

    def refuse_one(module_name, name, to, text):
        if to == ["lead-a"]:
            comms.outcome["lead-a"] = (
                "sent" if short_works and text.startswith("Full notice: ") else "never-bound")
        return send(module_name, name, to, text)

    monkeypatch.setattr(comms, "send_as", refuse_one)
    teller = telling.Teller("proj-a", comms=comms)
    teller.tell_many(["lead-a"], "red", "red:batch", "Full description of a failed batch",
                     summary="The batch failed")
    teller.retry()

    first, second = comms.to("lead-a")
    assert first.startswith("The batch failed\n")
    assert second == first.splitlines()[-1]
    assert len(comms.to("queue-owner")) == 1
    unresolved = telling.unresolved(queue())
    failed = [row for row in doctor._queues() if row.state == "fail"]
    if short_works:
        assert unresolved == failed == []
    else:
        row, = unresolved
        assert row["to"] == "lead-a" and row["delivery"] == telling.REFUSED
        assert row["notice_file"] in "\n".join(queue_view.told_lines(queue()))
        assert len(failed) == 1
        assert row["notice_file"] in failed[0].detail


# -- what the queue says of undelivered messages -----------------------------------------

def told_event(key: str, to: str | None, delivery: str, *, text: str = "B1 landed.",
               why: str | None = None, member=(ROUND, "B1"),
               retryable: bool = False) -> dict:
    return {"event": queue_file.TOLD, "key": key, "to": to, "about": "landed",
            "text": text, "delivery": delivery,
            **({"why": why} if why else {}),
            **({"retryable": True} if retryable else {}),
            **({"member": list(member)} if member else {})}


def test_the_same_text_for_another_member_is_another_unresolved_notice():
    events = [
        told_event("landed:a:coder", "a-builder", telling.REFUSED,
                   why="never-bound: comms has never seen a-builder bound"),
        told_event("landed:a:lead", "lead-a", "held-cold"),
        # the same text for another member is another message
        told_event("landed:b:coder", "b-builder", telling.REFUSED, why="never-bound: x",
                   member=(ROUND, "B2")),
    ]
    found = telling.unresolved(queue_file.fold("proj-a", events))
    assert [one["key"] for one in found] == [
        "landed:a:coder", "landed:a:lead", "landed:b:coder"]
    assert "unresolved notices: 2" in queue_view.told_lines(
        queue_file.fold("proj-a", events))


def test_a_refusal_after_the_lander_s_last_successful_send_stays_visible():
    events = [
        told_event("new:lead", "new-lead", "live", member=(ROUND, "B2")),
        told_event("old:lead", "old-lead", telling.REFUSED,
                   why="never-bound: comms has never seen old-lead bound"),
    ]

    found = queue_file.fold("proj-a", events)
    assert [one["key"] for one in telling.unresolved(found)] == ["old:lead"]
    assert any("fix: name a lead who can receive" in line
               for line in queue_view.told_lines(found))


def test_a_cold_held_notice_with_no_teller_key_is_unresolved():
    events = [told_event("cold:lead", "old-lead", "held-cold")]

    assert telling.unresolved(queue_file.fold("proj-a", events)) == events


def test_owner_era_queued_delivery_is_not_an_unresolved_source():
    current = told_event("new:owner", "owner-a", "unbound")
    current["owner"] = True
    current["teller_key"] = ["lander", "proj-a", "key"]
    cold = {**current, "key": "new:cold", "delivery": "held-cold"}

    assert telling.unresolved(queue_file.fold("proj-a", [current, cold])) == []


def test_unresolved_rows_collect_every_repo_with_source_lines(repo):
    queue_file.append("proj-b", told_event("b:lead", "lead-b", telling.ERROR,
                                            why="socket broke"))
    queue_file.append("proj-a", told_event("a:lead", "lead-a", telling.REFUSED))

    assert [(one["repo"], one["line"], one["key"], one["delivery"])
            for one in telling.unresolved_rows()] == [
                ("proj-a", 1, "a:lead", telling.REFUSED),
                ("proj-b", 1, "b:lead", telling.ERROR),
            ]


def test_legacy_failure_is_handed_to_the_first_owner_once_and_stays_unresolved(
        repo, comms):
    old = told_event(
        "old:lead", "old-lead", telling.REFUSED, text="the full old notice",
        why="never-bound: old-lead")
    old["at"] = AT
    queue_file.append("proj-a", old)
    # A successful copy and an unrelated later success do not hide the source.
    queue_file.append("proj-a", told_event("old:builder", "builder", "live",
                                           text="the full old notice"))
    queue_file.append("proj-a", told_event("new:lead", "new-lead", "live",
                                           member=(ROUND, "B2")))
    comms.queue_owner_name = "owner-a"
    time_settings("Asia/Kolkata", "12-hour")

    assert telling.handover("proj-a", comms=comms) == 1
    assert telling.handover("proj-a", comms=comms) == 1
    assert len(comms.to("owner-a")) == 1
    notice = comms.to("owner-a")[0]
    assert all(words in notice for words in (
        "queue line 1", "2026-11-09 12:42 AM", "old-lead", "delivery refused",
        "the full old notice",
        "moxi rounds queue --repo proj-a"))
    assert [one["key"] for one in telling.unresolved(queue_file.read("proj-a"))] == [
        "old:lead"]


def test_drop_undelivered_resolves_the_full_source_set(repo, capsys):
    queue_file.append("proj-a", told_event("cold:lead", "old-lead", "held-cold"))
    queue_file.append("proj-a", told_event("error:lead", "lead-a", telling.ERROR,
                                           why="socket broke"))

    assert main(["queue", "--repo", "proj-a", "--drop-undelivered",
                 "--as", "tester"]) == 0
    assert telling.unresolved(queue_file.read("proj-a")) == []
    assert "dropped 2 undelivered notice(s)" in capsys.readouterr().out


def test_a_shared_teller_result_does_not_reopen_an_explicit_resolution(repo, comms):
    key = "landed:one"
    teller_key = telling.Teller("proj-a", comms=None).key(key)
    queue_file.append("proj-a", {**told_event(f"{key}:lead-a", "lead-a", telling.ERROR),
                                  "teller_key": list(teller_key),
                                  "source_key": key})
    assert main(["queue", "--repo", "proj-a", "--drop-undelivered",
                 "--as", "tester"]) == 0
    comms.tell(telling.MODULE, telling.SENDER, teller_key,
               ["lead-a"], "B1 landed.", fields={"repo": "proj-a",
                                                  "source_key": key,
                                                  "about": "landed"})

    telling.Teller("proj-a", comms=comms).retry()

    assert telling.unresolved(queue_file.read("proj-a")) == []
    records = [one for one in queue_file.read("proj-a").told
               if one["key"] == f"{key}:lead-a"]
    assert [one["delivery"] for one in records] == [telling.ERROR, telling.DROPPED,
                                                     "live"]


def test_queue_can_drop_stale_undelivered_records_without_erasing_them(
        repo, capsys):
    queue_file.append("proj-a", told_event(
        "old:lead", "old-lead", telling.REFUSED,
        why="never-bound: comms has never seen old-lead bound"))
    queue_file.append("proj-a", told_event("new:lead", "new-lead", "live",
                                           member=(ROUND, "B2")))

    assert main(["queue", "--repo", "proj-a", "--drop-undelivered", "--as", "tester"]) == 0

    assert telling.unresolved(queue_file.read("proj-a")) == []
    records = queue_file.read("proj-a").told
    assert [one["delivery"] for one in records if one["key"] == "old:lead"] == [
        telling.REFUSED, telling.DROPPED]
    assert "dropped 1 undelivered notice(s) from proj-a" in capsys.readouterr().out


def test_queue_does_not_drop_an_offline_send_that_is_still_being_tried(repo):
    queue_file.append("proj-a", told_event(
        "old:lead", "old-lead", telling.OFFLINE, why="the daemon is down",
        retryable=True))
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
        "unresolved notices: 2",
        "  landed: guard-builder: refused (never-bound: comms has never seen "
        "guard-builder bound); old-lead: refused (never-bound: comms has never seen "
        "old-lead bound)",
        f"    fix: name a lead who can receive: moxi rounds mark {ROUND} --lead NAME, or "
        "moxi projects set proj-a --lead NAME",
        "  landed: stamp-builder: refused (credential: no token); old-lead: refused "
        "(credential: no token)",
        "    fix: the lander holds no comms token: moxi doctor comms",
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


# -- one read of the told rows, a second look, and a drop by hand -------------------------

def rows_of(key: str) -> list[str]:
    return [one["delivery"] for one in queue().told if one["key"] == key]


def kept_notice(comms, source: str, outcome: str = "sent") -> None:
    """One notice of `source` to lead-a and the owner: comms' record of it and the rows
    a retry writes of it."""
    comms.outcome["lead-a"] = outcome
    comms.tell(telling.MODULE, telling.SENDER,
               telling.Teller("proj-a", comms=None).key(source), ["lead-a"],
               "B1 landed.", to_queue_owner=True,
               fields={"repo": "proj-a", "source_key": source, "about": "landed"})


def test_a_pass_folds_and_parses_as_often_however_many_notices_are_kept(
        repo, lander_pass, comms, monkeypatch):
    comms.queue_owner_name = "owner-a"
    parsed, folds = [], []
    plain_loads, plain_fold = json.loads, queue_file.fold
    monkeypatch.setattr(queue_file, "json", SimpleNamespace(
        loads=lambda raw: parsed.append(1) or plain_loads(raw)))
    monkeypatch.setattr(queue_file, "fold",
                        lambda *given: folds.append(1) or plain_fold(*given))
    counts = {}
    for total in (10, 200):
        comms.told.clear()
        queue_file.queue_file("proj-a").unlink(missing_ok=True)
        for index in range(total):
            kept_notice(comms, f"landed:{index}",
                        "sent" if index % 5 else "never-bound")
        telling.Teller("proj-a", comms=comms, say=lambda _line: None).retry()
        assert main(["queue", "--repo", "proj-a", "--drop-undelivered",
                     "--as", "tester"]) == 0
        lines = len(queue().events)
        assert rows_of("landed:0:lead-a") == [telling.REFUSED, telling.DROPPED]
        parsed.clear()
        folds.clear()
        with queue_file.kept("proj-a"):
            lander_pass()
            first = len(folds)
            assert len(parsed) == lines
            lander_pass()
        assert len(parsed) == len(queue_file.read("proj-a").events) == lines
        counts[total] = (first, len(folds))
    assert counts[10] == counts[200]


class ActsBeforeTheWrite(FakeComms):
    """A comms whose next retry first runs `act`: what another process does between the
    retry's read of the queue file and its write."""

    act = None

    def retry_told(self, module_name, *, prefix, recheck=None):
        act, self.act = self.act, None
        if act is not None:
            act()
        return super().retry_told(module_name, prefix=prefix, recheck=recheck)


def drop_by_hand() -> None:
    assert main(["queue", "--repo", "proj-a", "--drop-undelivered", "--as", "tester"]) == 0


def errored_source(comms, source: str, outcome: str) -> None:
    """A source whose local row reads `error` while comms holds its `outcome`."""
    kept_notice(comms, source, outcome)
    queue_file.append("proj-a", {
        **told_event(f"{source}:lead-a", "lead-a", telling.ERROR),
        "teller_key": list(telling.Teller("proj-a", comms=None).key(source)),
        "source_key": source})


@pytest.mark.parametrize("raced", [True, False])
def test_a_refusal_is_not_written_after_a_drop_by_hand(repo, raced):
    comms = ActsBeforeTheWrite()
    errored_source(comms, "landed:one", "never-bound")
    if raced:
        comms.act = drop_by_hand
    else:
        drop_by_hand()

    for _pass in range(2):
        telling.Teller("proj-a", comms=comms, say=lambda _line: None).retry()

        assert comms.act is None
        assert rows_of("landed:one:lead-a") == [telling.ERROR, telling.DROPPED]
        assert telling.unresolved(queue()) == []


def test_a_refusal_told_again_is_not_written_after_a_drop_by_hand(repo, comms):
    comms.outcome["lead-a"] = "never-bound"
    teller = telling.Teller("proj-a", comms=comms, say=lambda _line: None)
    teller.tell_many(["lead-a"], "landed", "landed:one", "B1 landed.")
    drop_by_hand()

    assert teller.tell_many(["lead-a"], "landed", "landed:one", "B1 landed.") == []
    assert rows_of("landed:one:lead-a") == [telling.REFUSED, telling.DROPPED]


def test_a_result_that_reached_someone_is_written_after_a_raced_drop(repo):
    comms = ActsBeforeTheWrite()
    errored_source(comms, "landed:one", "sent")
    comms.act = drop_by_hand

    telling.Teller("proj-a", comms=comms, say=lambda _line: None).retry()

    assert rows_of("landed:one:lead-a") == [telling.ERROR, telling.DROPPED, "live"]


def test_a_result_another_process_wrote_first_is_not_written_twice(repo):
    comms = ActsBeforeTheWrite()
    comms.queue_owner_name = "owner-a"
    errored_source(comms, "landed:one", "sent")
    queue_file.append("proj-a", {
        **told_event("landed:one:owner", None, telling.NOT_SENT), "unsubmitted": True,
        "teller_key": list(telling.Teller("proj-a", comms=None).key("landed:one")),
        "source_key": "landed:one"})
    comms.act = telling.Teller("proj-a", comms=comms, say=lambda _line: None).retry

    assert telling.Teller("proj-a", comms=comms, say=lambda _line: None).retry() == []

    assert rows_of("landed:one:lead-a") == [telling.ERROR, "live"]
    assert rows_of("landed:one:owner-a") == ["live"]
    assert rows_of("landed:one:owner") == [telling.NOT_SENT, "reconciled"]


def test_a_notice_failed_refused_retried_and_reconciled_writes_each_row_once(repo, comms):
    comms.queue_owner_name = "owner-a"
    comms.outcome.update({"lead-a": "offline", "coder": "never-bound"})
    comms.fail_before_record = True
    telling.Teller("proj-a", comms=comms, say=lambda _line: None).tell_many(
        ["lead-a", "coder"], "landed", "landed:one", "B1 landed.", member=[ROUND, "B1"])
    comms.fail_before_record = False
    for outcome in ("offline", "sent", "sent"):
        comms.outcome["lead-a"] = outcome
        telling.Teller("proj-a", comms=comms, say=lambda _line: None).retry()

    refused = "never-bound: comms has never seen coder bound"
    found = [(one["key"], one["to"], one["delivery"], one.get("owner"), one.get("why"),
              one["source_key"], one["member"]) for one in queue().told]
    rest = ("landed:one", [ROUND, "B1"])
    assert found == [
        ("landed:one:owner", None, telling.ERROR, True,
         "the teller record is unavailable", *rest),
        ("landed:one:lead-a", "lead-a", telling.OFFLINE, False, "the daemon is down",
         *rest),
        ("landed:one:coder", "coder", telling.REFUSED, False, refused, *rest),
        ("landed:one:owner-a", "owner-a", "live", True, "", *rest),
        ("landed:one:owner", None, "reconciled", True,
         "the shared teller holds the result", *rest),
        ("landed:one:lead-a", "lead-a", "live", False, "", *rest)]


# -- the critical hold -------------------------------------------------------------------

def hold_texts(comms, name: str) -> list[str]:
    return [text for text in comms.to(name)
            if "holds its other batches" in text or "lifted its critical hold" in text]


def test_a_critical_holds_start_and_lift_are_told_once_each_to_the_owner_and_director(
        repo, ready, lander_pass, comms, fake, write_config):
    write_config(config_text(defaults='director = "dir-all"'))
    comms.queue_owner_name = "owner-a"
    fake.word = ci.PENDING
    ready()
    queue_file.append("proj-a", level_event(ROUND, "critical"))
    for now in (0.0, 1.0, 2.0):
        lander_pass(now)
    for name in ("owner-a", "dir-all"):
        (start,) = hold_texts(comms, name)
        assert f"for the critical build {ROUND} B1" in start
    fake.words[str(queue().running().candidate)] = ci.GREEN
    for now in (3.0, 4.0, 5.0):
        lander_pass(now)
    assert queue().member(ROUND, "B1").state == queue_file.LANDED
    for name in ("owner-a", "dir-all"):
        assert len(hold_texts(comms, name)) == 2
        assert "lifted its critical hold" in hold_texts(comms, name)[1]


def test_each_member_of_a_batch_the_critical_hold_ended_tells_its_lead_and_builder_once(
        repo, ready, lander_pass, comms, fake):
    fake.word = ci.PENDING
    ready()
    leads.mark(ROUND, "lead-a", by="planner")
    lander_pass(0.0)
    batch = queue().running()
    ready(OTHER, branch="other", file="other.txt")
    queue_file.append("proj-a", level_event(OTHER, "critical"))
    for now in (60.0, 61.0, 62.0):
        lander_pass(now)
    assert queue().batch(batch.id).why == batching.CRITICAL_WHY
    words = (f"batch {batch.id} was ended for the critical build {OTHER} B1; {ROUND} B1 "
             "keeps its place; nothing to do.")
    for name in ("lead-a", "coder"):
        assert [text for text in comms.to(name) if "was ended for" in text] == [words]


def test_without_comms_a_critical_hold_sends_nothing_and_raises_nothing(
        repo, ready, lander_pass, fake):
    fake.word = ci.PENDING
    ready()
    lander_pass(0.0, comms=None)
    ready(OTHER, branch="other", file="other.txt")
    queue_file.append("proj-a", level_event(OTHER, "critical"))
    for now in (60.0, 61.0):
        lander_pass(now, comms=None)
    alone = queue().running()
    assert alone.alone
    fake.words[str(alone.candidate)] = ci.GREEN
    lander_pass(62.0, comms=None)
    assert queue().member(OTHER, "B1").state == queue_file.LANDED
    held = told("critical hold")
    assert held and {one["delivery"] for one in held} == {telling.NOT_SENT}
