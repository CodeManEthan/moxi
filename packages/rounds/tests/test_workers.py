"""Who works on a build: each claim as a worker, its agent once settled, and when its
record ends (superseded, yielded, moved, the build ended), read from the logs alone."""

from __future__ import annotations

from moxi_rounds import workers

A, B = "proj-a/a-round", "proj-a/b-round"
LEAD_S = "5f0c7b2e-0000-4000-8000-00000000c1a1"
OTHER_S = "5f0c7b2e-0000-4000-8000-00000000c1a2"
BUILD1, BUILD2 = "1111111111111111", "2222222222222222"


class Log:
    """A round's history, written line by line with a second between lines."""

    def __init__(self, start: int = 0) -> None:
        self.events: list[dict] = []
        self.second = start

    def add(self, kind: str, **fields) -> dict:
        self.second += 1
        one = {"v": 1, "n": len(self.events) + 1,
               "at": f"2026-11-27T10:{self.second // 60:02d}:{self.second % 60:02d}Z",
               "actor": "planner", "type": kind, **fields}
        self.events.append(one)
        return one

    def commission(self, stage: str, build: str, *, session: str | None = LEAD_S,
                   act: str | None = "c" * 16) -> dict:
        fields = {"stage": stage, "build": build}
        if session is not None:
            fields["started_in"] = {"harness": "claude", "session": session, "act": act,
                                    "sole": False}
        return self.add("build.commissioned", **fields)

    def claim(self, stage: str, build: str, act: str, *, role: str = "builder",
              session: str | None = LEAD_S) -> dict:
        return self.add("build.claimed", stage=stage, build=build, role=role,
                        harness=None if session is None else "claude", session=session,
                        act=act, sole=False)

    def settle(self, act: str, agent: str | None) -> dict:
        return self.add("act.agent", act=act, agent=agent)


def act(k: int) -> str:
    return f"{k:016x}"


def test_a_claim_is_a_worker_whose_agent_is_not_known_until_it_is_settled():
    one = Log()
    one.commission("B1", BUILD1)
    one.claim("B1", BUILD1, act(1))
    listed = workers.read({A: one.events}).of(A, BUILD1)
    assert listed == [{"role": "builder", "harness": "claude", "session": LEAD_S,
                       "agent": None, "known": False, "at": one.events[1]["at"],
                       "ended": None}]
    one.settle(act(1), "a7a181e6307d81f55")
    one.settle(act(1), "later-one")
    (worker,) = workers.read({A: one.events}).of(A, BUILD1)
    assert (worker["agent"], worker["known"]) == ("a7a181e6307d81f55", True)


def test_a_main_loop_s_settled_act_is_known_with_no_agent():
    one = Log()
    one.commission("B1", BUILD1)
    one.claim("B1", BUILD1, act(1))
    one.settle(act(1), None)
    (worker,) = workers.read({A: one.events}).of(A, BUILD1)
    assert (worker["agent"], worker["known"]) == (None, True)


def test_no_value_holds_an_act_id():
    one = Log()
    one.commission("B1", BUILD1)
    one.claim("B1", BUILD1, act(1))
    one.settle("c" * 16, "lead-agent")
    known = workers.read({A: one.events})
    text = repr((known.of(A, BUILD1), known.started_in(A, BUILD1)))
    assert act(1) not in text and "c" * 16 not in text


def test_started_in_names_the_commission_s_session_and_its_agent_once_settled():
    one = Log()
    commissioned = one.commission("B1", BUILD1)
    assert workers.read({A: one.events}).started_in(A, BUILD1) == {
        "harness": "claude", "session": LEAD_S, "agent": None, "known": False,
        "at": commissioned["at"]}
    one.settle("c" * 16, "lead-agent")
    started = workers.read({A: one.events}).started_in(A, BUILD1)
    assert (started["agent"], started["known"]) == ("lead-agent", True)


def test_a_commission_with_no_session_has_no_start():
    one = Log()
    one.commission("B1", BUILD1, session=None)
    assert workers.read({A: one.events}).started_in(A, BUILD1) is None
    assert workers.round_started_in(one.events) is None


def test_the_round_s_start_is_its_newest_commission_s():
    one = Log()
    one.commission("B1", BUILD1)
    newest = one.commission("B2", BUILD2, session=OTHER_S)
    assert workers.round_started_in(one.events)["session"] == OTHER_S
    assert workers.round_started_in(one.events)["at"] == newest["at"]


def test_a_later_claim_of_the_role_supersedes_the_earlier_and_another_role_stays():
    one = Log()
    one.commission("B1", BUILD1)
    one.claim("B1", BUILD1, act(1), session=OTHER_S)
    one.claim("B1", BUILD1, act(2), role="checker", session=OTHER_S)
    later = one.claim("B1", BUILD1, act(3), session="third")
    newest, checker, first = workers.read({A: one.events}).of(A, BUILD1)
    assert newest["session"] == "third" and newest["ended"] is None
    assert checker["role"] == "checker" and checker["ended"] is None
    assert first["ended"] == {"why": workers.SUPERSEDED, "at": later["at"]}


def test_the_commissioner_s_claim_over_another_agent_yields_and_replaces_nothing():
    one = Log()
    one.commission("B1", BUILD1)
    one.settle("c" * 16, None)
    one.claim("B1", BUILD1, act(1), session=OTHER_S)
    mistaken = one.claim("B1", BUILD1, act(2))
    one.settle(act(2), None)
    lead, builder = workers.read({A: one.events}).of(A, BUILD1)
    assert lead["ended"] == {"why": workers.YIELDED, "at": mistaken["at"]}
    assert builder["session"] == OTHER_S and builder["ended"] is None


def test_the_commissioner_s_claim_is_its_main_loop_while_the_start_s_agent_is_unknown():
    one = Log()
    one.commission("B1", BUILD1)
    one.claim("B1", BUILD1, act(1), session=OTHER_S)
    one.claim("B1", BUILD1, act(2))
    one.settle(act(2), None)
    lead, _builder = workers.read({A: one.events}).of(A, BUILD1)
    assert lead["ended"]["why"] == workers.YIELDED
    # A subagent of the lead's session is not the commissioner: its claim counts.
    one.settle("c" * 16, "lead-agent")
    lead, builder = workers.read({A: one.events}).of(A, BUILD1)
    assert lead["ended"] is None and builder["ended"]["why"] == workers.SUPERSEDED


def test_the_commissioner_s_claim_before_its_builder_s_is_superseded_by_it():
    one = Log()
    one.commission("B1", BUILD1)
    one.settle("c" * 16, None)
    one.claim("B1", BUILD1, act(1))
    one.settle(act(1), None)
    builder_claim = one.claim("B1", BUILD1, act(2), session=OTHER_S)
    builder, lead = workers.read({A: one.events}).of(A, BUILD1)
    assert builder["ended"] is None
    assert lead["ended"] == {"why": workers.SUPERSEDED, "at": builder_claim["at"]}


def test_a_commissioner_whose_agent_is_not_known_on_the_claim_does_not_yield():
    one = Log()
    one.commission("B1", BUILD1)
    one.settle("c" * 16, None)
    one.claim("B1", BUILD1, act(1), session=OTHER_S)
    one.claim("B1", BUILD1, act(2))
    lead, builder = workers.read({A: one.events}).of(A, BUILD1)
    assert lead["ended"] is None and builder["ended"]["why"] == workers.SUPERSEDED


def test_a_known_agent_s_claim_on_another_build_moves_it_off_the_first():
    one = Log()
    one.commission("B1", BUILD1)
    one.commission("B2", BUILD2)
    one.claim("B1", BUILD1, act(1), session=OTHER_S)
    one.settle(act(1), "sub-1")
    moved = one.claim("B2", BUILD2, act(2), session=OTHER_S)
    one.settle(act(2), "sub-1")
    known = workers.read({A: one.events})
    assert known.of(A, BUILD1)[0]["ended"] == {"why": workers.MOVED, "at": moved["at"]}
    assert known.of(A, BUILD2)[0]["ended"] is None


def test_an_unknown_agent_moves_nothing_and_another_agent_moves_nothing():
    one = Log()
    one.commission("B1", BUILD1)
    one.commission("B2", BUILD2)
    one.claim("B1", BUILD1, act(1), session=OTHER_S)
    one.settle(act(1), "sub-1")
    one.claim("B2", BUILD2, act(2), session=OTHER_S)
    one.claim("B2", BUILD2, act(3), role="checker", session=OTHER_S)
    one.settle(act(3), "sub-2")
    assert workers.read({A: one.events}).of(A, BUILD1)[0]["ended"] is None


def test_a_claim_in_another_round_moves_the_agent_by_time():
    first, second = Log(), Log(start=100)
    first.commission("B1", BUILD1)
    first.claim("B1", BUILD1, act(1), session=OTHER_S)
    first.settle(act(1), "sub-1")
    second.commission("B1", BUILD2)
    moved = second.claim("B1", BUILD2, act(2), session=OTHER_S)
    second.settle(act(2), "sub-1")
    known = workers.read({A: first.events, B: second.events})
    assert known.of(A, BUILD1)[0]["ended"] == {"why": workers.MOVED, "at": moved["at"]}
    # Read alone, the round knows of no move.
    assert workers.read({A: first.events}).of(A, BUILD1)[0]["ended"] is None


def test_an_earlier_claim_in_another_round_moves_nothing():
    first, second = Log(start=100), Log()
    second.commission("B1", BUILD2)
    second.claim("B1", BUILD2, act(2), session=OTHER_S)
    second.settle(act(2), "sub-1")
    first.commission("B1", BUILD1)
    first.claim("B1", BUILD1, act(1), session=OTHER_S)
    first.settle(act(1), "sub-1")
    known = workers.read({A: first.events, B: second.events})
    assert known.of(A, BUILD1)[0]["ended"] is None
    assert known.of(B, BUILD2)[0]["ended"]["why"] == workers.MOVED


def test_equal_second_claims_use_their_own_sequence_in_every_read_order():
    first, second = Log(), Log()
    first.commission("B1", BUILD1)
    earlier = first.claim("B1", BUILD1, act(1), session=OTHER_S)
    first.settle(act(1), "sub-1")
    second.commission("B1", BUILD2)
    second.add("unrelated")
    later = second.claim("B1", BUILD2, act(2), session=OTHER_S)
    second.settle(act(2), "sub-1")
    later["at"] = earlier["at"]

    for logs in ({A: first.events, B: second.events},
                 {B: second.events, A: first.events}):
        known = workers.read(logs)
        assert known.of(A, BUILD1)[0]["ended"] == {
            "why": workers.MOVED, "at": later["at"]}
        assert known.of(B, BUILD2)[0]["ended"] is None


def test_the_build_s_end_ends_every_record_and_its_workers_stay():
    for kind in ("finish.done", "build.dropped"):
        one = Log()
        one.commission("B1", BUILD1)
        one.claim("B1", BUILD1, act(1), session=OTHER_S)
        one.claim("B1", BUILD1, act(2), role="checker", session=OTHER_S)
        ended = one.add(kind, stage="B1")
        listed = workers.read({A: one.events}).of(A, BUILD1)
        assert [w["ended"] for w in listed] == [{"why": workers.BUILD, "at": ended["at"]}] * 2


def test_a_round_s_drop_ends_its_open_builds_records_and_a_re_commission_has_none():
    one = Log()
    one.commission("B1", BUILD1)
    one.claim("B1", BUILD1, act(1), session=OTHER_S)
    dropped = one.add("round.dropped")
    assert workers.read({A: one.events}).of(A, BUILD1)[0]["ended"] == {
        "why": workers.BUILD, "at": dropped["at"]}
    again = Log()
    again.commission("B1", BUILD1)
    again.claim("B1", BUILD1, act(1), session=OTHER_S)
    again.add("build.dropped", stage="B1")
    again.commission("B1", BUILD2)
    assert workers.read({A: again.events}).of(A, BUILD2) == []


def test_the_first_end_wins():
    one = Log()
    one.commission("B1", BUILD1)
    one.claim("B1", BUILD1, act(1), session=OTHER_S)
    later = one.claim("B1", BUILD1, act(2), session="third")
    one.add("finish.done", stage="B1")
    first = workers.read({A: one.events}).of(A, BUILD1)[1]
    assert first["ended"] == {"why": workers.SUPERSEDED, "at": later["at"]}


def test_a_claim_with_no_session_is_never_the_same_agent():
    one = Log()
    one.commission("B1", BUILD1)
    one.commission("B2", BUILD2)
    one.claim("B1", BUILD1, act(1), session=None)
    one.settle(act(1), None)
    one.claim("B2", BUILD2, act(2), session=None)
    one.settle(act(2), None)
    assert workers.read({A: one.events}).of(A, BUILD1)[0]["ended"] is None
