"""When each step became due and when it was settled, read from a round's log written
by hand, a minute between lines, with what git said of an open build given as
`steps.Seen`."""

from __future__ import annotations

from moxi_rounds import flows, steps, timing
from moxi_rounds import state as states

ROUND = "kestrel/billing-export"
BASE, OLD, TIP = "0" * 40, "2" * 40, "1" * 40


def at(minute: int) -> str:
    return f"2026-11-27T10:{minute:02d}:00Z"


class Log:
    """A round's history, each line at the minute given."""

    def __init__(self, flow: str = "full") -> None:
        self.events: list[dict] = []
        self.add(0, "round.opened", description="billing export", flow=flow,
                 steps=flows.BUILT_IN[flow])

    def add(self, minute: int, type_: str, **fields) -> dict:
        one = {"v": 1, "n": len(self.events) + 1, "at": at(minute), "actor": "lead",
               "type": type_, **fields}
        self.events.append(one)
        return one

    def stage(self, minute: int, stage: str = "B1", *, after=()) -> None:
        self.add(minute, "stage.declared", id=stage, repo="kestrel",
                 branch=f"branch-{stage.lower()}", after=list(after))

    def frozen(self, minute: int, version: int = 1) -> None:
        self.add(minute, "design.frozen", version=version, digest=f"{version:064x}",
                 trace={"asked": False})

    def design_verdict(self, minute: int, word: str = "publishable",
                       version: int = 1) -> None:
        self.add(minute, "verdict.recorded", kind="design", verdict=word, design=version,
                 by="checker", model="m")

    def commission(self, minute: int, stage: str = "B1") -> None:
        self.add(minute, "build.commissioned", stage=stage, repo="kestrel",
                 branch=f"branch-{stage.lower()}", base=BASE, target="main",
                 builder="builder-1", build="0123456789abcdef")

    def ran(self, minute: int, stage: str = "B1", *, commit: str = TIP, code: int = 0,
            **more) -> None:
        self.add(minute, "check.ran", stage=stage, step="check", commit=commit,
                 argv=["true"], exit_code=code, duration_s=1.0, output="check-1.log",
                 **more)

    def build_verdict(self, minute: int, stage: str = "B1", findings=()) -> None:
        self.add(minute, "verdict.recorded", kind="build", verdict="publishable",
                 stage=stage, head=TIP, by="checker", model="m", report="report.md",
                 findings=list(findings), decisions=[])

    def asked(self, minute: int, question: str, blocks="all") -> None:
        self.add(minute, "question.asked", id=question, text="Which columns?",
                 blocks=blocks, state="open", asked_by="lead", asked_at=at(minute),
                 **{"from": "comms:1"})

    def ruled(self, minute: int, question: str, ruling: str) -> None:
        self.add(minute, "ruling.recorded", id=ruling, text="Keep them.",
                 record="comms:2", kind="substance", question=question, state="ruled")

    def state(self) -> states.State:
        return states.fold(self.events)


def seen(**more) -> dict:
    fields = {"state": "building", "tip": TIP, "clean": True, "check": ("true",),
              "head": TIP, "since": (), "values": {}, **more}
    return {"B1": steps.Seen(**fields)}


def times_of(made: Log, seen_: dict | None = None) -> dict:
    state = made.state()
    every = steps.of(state, name=ROUND, seen=seen_ or {})
    return {key: (one.from_at, one.done_at)
            for key, one in timing.of(state, every, seen_ or {}).items()}


def verified_and_built(made: Log) -> None:
    made.stage(1)
    made.frozen(2)
    made.design_verdict(3)
    made.commission(4)


def test_each_step_of_an_open_build_is_due_from_the_one_before_and_done_at_its_own_act():
    made = Log()
    verified_and_built(made)
    made.ran(6)

    found = times_of(made, seen(first_commit_at=at(5), head_at=at(5)))

    assert found[("design", None)] == (at(0), at(2))
    assert found[("verify-design", None)] == (at(2), at(3))
    assert found[("commission", "B1")] == (at(3), at(4))
    assert found[("build", "B1")] == (at(4), at(5))
    assert found[("check", "B1")] == (at(5), at(6))
    assert found[("verify-build", "B1")] == (at(6), None)
    assert found[("finish", "B1")] == (None, None)
    assert found[("ratify", None)] == (None, None)
    assert found[("retro", None)] == (None, None)


def test_a_build_not_read_from_git_takes_its_first_commit_from_its_records():
    made = Log()
    verified_and_built(made)
    made.ran(6, first_commit_at=at(5))
    made.build_verdict(7)
    made.add(9, "finish.done", stage="B1", tip=TIP, first_commit_at=at(5))

    found = times_of(made)

    assert found[("build", "B1")] == (at(4), at(5))
    assert found[("check", "B1")] == (at(5), at(6))
    assert found[("verify-build", "B1")] == (at(6), at(7))
    assert found[("finish", "B1")] == (at(7), at(9))
    assert found[("ratify", None)] == (None, at(9))
    assert found[("retro", None)] == (at(9), None)


def test_a_build_with_no_record_of_its_first_commit_has_no_build_time():
    made = Log()
    verified_and_built(made)

    found = times_of(made, seen())

    assert found[("build", "B1")] == (at(4), None)


def test_the_check_is_due_from_the_first_commit_after_an_older_tip_passed():
    made = Log()
    verified_and_built(made)
    made.ran(6, commit=OLD)

    found = times_of(made, seen(first_commit_at=at(5), head_at=at(8),
                                check_from_at=at(7)))

    assert found[("check", "B1")] == (at(7), None)


def test_a_failed_run_is_due_again_from_the_fix_commit():
    made = Log()
    verified_and_built(made)
    made.ran(6, commit=OLD, code=1)

    found = times_of(made, seen(first_commit_at=at(5), head_at=at(8),
                                check_from_at=at(7)))

    assert found[("check", "B1")] == (at(7), None)


def test_verification_is_done_at_the_last_mark_of_a_finding_its_verdict_left_open():
    made = Log()
    verified_and_built(made)
    made.ran(6)
    made.build_verdict(7, findings=[
        {"id": "one", "severity": "minor", "state": "open", "text": "a"},
        {"id": "two", "severity": "minor", "state": "fixed", "text": "b"}])
    made.add(10, "finding.marked", id="B1.one", state="fixed")
    made.add(11, "finding.marked", id="B1.two", state="open")

    found = times_of(made, seen(first_commit_at=at(5), head_at=at(5)))

    assert found[("verify-build", "B1")] == (at(6), at(10))
    assert found[("finish", "B1")][0] == at(10)


def test_the_docket_is_due_from_its_oldest_open_question_and_done_at_the_last_close():
    made = Log()
    made.stage(1)
    made.frozen(2)
    made.design_verdict(3)
    made.asked(4, "Q1")
    made.asked(5, "Q2")
    assert times_of(made)[("docket", None)] == (at(4), None)

    made.ruled(6, "Q1", "C1")
    made.ruled(7, "Q2", "C2")
    made.asked(9, "Q3")
    made.ruled(12, "Q3", "C3")
    found = times_of(made)

    assert found[("docket", None)] == (at(9), at(12))
    assert found[("commission", "B1")] == (at(12), None)


def test_a_commission_is_due_from_the_close_of_the_question_that_held_its_stage():
    made = Log()
    made.stage(1)
    made.stage(1, "B2")
    made.frozen(2)
    made.design_verdict(3)
    made.asked(4, "Q1", blocks=["B2"])
    made.ruled(6, "Q1", "C1")

    found = times_of(made)

    assert found[("commission", "B1")] == (at(3), None)
    assert found[("commission", "B2")] == (at(6), None)


def test_a_stage_after_another_is_due_from_that_one_s_finish():
    made = Log()
    made.stage(1)
    made.stage(1, "B2", after=["B1"])
    made.frozen(2)
    made.design_verdict(3)
    made.commission(4)
    made.add(9, "finish.done", stage="B1", tip=TIP)

    assert times_of(made)[("commission", "B2")] == (at(9), None)


def test_a_commission_after_a_drop_is_due_from_the_drop():
    made = Log()
    verified_and_built(made)
    made.add(7, "build.dropped", stage="B1", by="lead", record="comms:3", tips=[])

    found = times_of(made)

    assert found[("commission", "B1")] == (at(7), None)
    assert found[("build", "B1")] == (None, None)


def test_a_skipped_step_is_done_at_its_skip_ruling_and_due_from_nothing():
    made = Log()
    made.stage(1)
    made.frozen(2)
    made.add(5, "ruling.recorded", id="C1", text="No pass.", record="comms:4",
             kind="process", rules="skip:verify-design")

    found = times_of(made)

    assert found[("verify-design", None)] == (None, at(5))
    assert found[("commission", "B1")] == (at(5), None)


def test_a_records_only_freeze_keeps_the_verdict_that_verified_the_version_before():
    made = Log()
    made.stage(1)
    made.frozen(2)
    made.design_verdict(3)
    made.add(6, "design.frozen", version=2, digest="f" * 64, records_only=True,
             record="comms:5", trace={"asked": False})

    assert times_of(made)[("verify-design", None)] == (at(2), at(3))


def test_a_design_sent_back_is_due_from_its_newest_version_and_not_done():
    made = Log()
    made.stage(1)
    made.frozen(2)
    made.design_verdict(3, "fold-first")
    made.frozen(5, 2)

    found = times_of(made)

    assert found[("verify-design", None)] == (at(5), None)
    assert found[("commission", "B1")] == (None, None)
