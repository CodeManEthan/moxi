"""How long building usually takes: each build's span from its round's log, the index
items that keep it, and each repo's usual range from the spans."""

from __future__ import annotations

import sqlite3

import pytest

from moxi_rounds import folders, index, log, paths, state, usual_time, write
from moxi_rounds.usual_time import Span

FLOW = [{"step": "build", "by": "builder"}, {"step": "verify-build", "by": "checker"},
        {"step": "finish", "by": "builder"}]
#: A flow that verifies no build.
UNVERIFIED = [{"step": "build", "by": "builder"}, {"step": "finish", "by": "builder"}]
B1 = "0123456789abcdef"
B1_AGAIN = "fedcba9876543210"
B2 = "00112233aabbccdd"


def at(hour: int, minute: int, second: int = 0) -> str:
    return f"2026-11-27T{hour:02d}:{minute:02d}:{second:02d}Z"


class History:
    """A round's history, each event's time written out."""

    def __init__(self, steps=FLOW) -> None:
        self.steps = steps
        self.events: list[dict] = []

    def add(self, event_type: str, when: str, **fields) -> dict:
        one = {"v": 1, "n": len(self.events) + 1, "at": when, "actor": "planner",
               "type": event_type, **fields}
        self.events.append(one)
        return one

    def commission(self, when: str, stage: str = "B1", build: str = B1,
                   repo: str | None = "kestrel") -> dict:
        fields = {"stage": stage, "build": build, "branch": f"branch-{stage.lower()}"}
        if repo is not None:
            fields["repo"] = repo
        return self.add("build.commissioned", when, **fields)

    def claim(self, when: str, stage: str = "B1", build: str = B1,
              role: str = "builder") -> dict:
        return self.add("build.claimed", when, stage=stage, build=build, role=role,
                        harness=None, session=None, act="a" * 16, sole=False)

    def verdict(self, when: str, stage: str = "B1", kind: str = "build") -> dict:
        return self.add("verdict.recorded", when, kind=kind, stage=stage,
                        verdict="publishable")

    def state(self) -> state.State:
        return state.State(flow="own", steps=self.steps, status=state.OPEN,
                           history=self.events)


def span_of(history: History, stage: str = "B1") -> Span:
    [one] = [one for one in usual_time.spans(history.state()) if one.stage == stage]
    return one


def times(one: Span) -> tuple[str | None, str | None]:
    return one.started_at, one.handed_over_at


# -- the rule ----------------------------------------------------------------------------

def test_a_build_runs_from_its_builder_s_first_claim_to_its_verdict():
    log_ = History()
    log_.commission(at(10, 0))
    log_.claim(at(10, 5))
    log_.verdict(at(11, 0))
    one = span_of(log_)
    assert (one.repo, one.stage, one.n) == ("kestrel", "B1", 1)
    assert times(one) == (at(10, 5), at(11, 0))
    assert one.took() == (usual_time.seconds(at(11, 0)), 55 * 60)


def test_a_builder_restarted_or_a_fresh_builder_keeps_the_first_claim_as_the_start():
    log_ = History()
    log_.commission(at(10, 0))
    log_.claim(at(10, 5))
    log_.claim(at(10, 30))
    log_.claim(at(10, 40))
    log_.verdict(at(11, 0))
    assert times(span_of(log_)) == (at(10, 5), at(11, 0))


def test_fix_passes_re_checks_and_merges_after_the_hand_over_change_neither_time():
    log_ = History()
    log_.commission(at(10, 0))
    log_.claim(at(10, 5))
    log_.verdict(at(11, 0))
    log_.claim(at(11, 10))
    log_.claim(at(11, 12), role="checker")
    log_.verdict(at(11, 30))
    log_.add("queue.join", at(11, 40), stage="B1", tip="1" * 40)
    log_.add("finish.done", at(12, 0), stage="B1", tip="1" * 40)
    assert times(span_of(log_)) == (at(10, 5), at(11, 0))


def test_a_build_dropped_and_commissioned_again_is_a_new_build_with_its_own_start():
    log_ = History()
    log_.commission(at(10, 0))
    log_.claim(at(10, 5))
    log_.add("build.dropped", at(10, 20), stage="B1", by="lead")
    log_.commission(at(10, 30), build=B1_AGAIN)
    log_.claim(at(10, 40), build=B1_AGAIN)
    log_.verdict(at(11, 0))
    first, again = usual_time.spans(log_.state())
    # The dropped one was not handed over before its drop: it has no build time.
    assert times(first) == (at(10, 5), None) and first.took() is None
    assert times(again) == (at(10, 40), at(11, 0))
    assert (first.n, again.n) == (1, 4)


def test_a_build_dropped_after_its_hand_over_keeps_its_time():
    log_ = History()
    log_.commission(at(10, 0))
    log_.claim(at(10, 5))
    log_.verdict(at(10, 50))
    log_.add("build.dropped", at(11, 0), stage="B1", by="lead")
    log_.verdict(at(11, 5))
    one = span_of(log_)
    assert times(one) == (at(10, 5), at(10, 50))
    assert one.took() == (usual_time.seconds(at(10, 50)), 45 * 60)


def test_a_round_dropped_ends_its_builds_and_is_no_hand_over():
    log_ = History()
    log_.commission(at(10, 0))
    log_.claim(at(10, 5))
    log_.add("round.dropped", at(10, 20), by="operator")
    log_.verdict(at(10, 30))
    assert times(span_of(log_)) == (at(10, 5), None)


def test_the_wait_before_the_builder_claims_is_not_building():
    log_ = History()
    log_.commission(at(9, 0))
    log_.claim(at(10, 30))
    log_.verdict(at(11, 0))
    assert span_of(log_).took()[1] == 30 * 60


def test_a_build_with_no_builder_s_claim_has_no_start():
    # Built in a cloud session, its starter claiming nothing for it.
    log_ = History()
    log_.commission(at(10, 0))
    log_.verdict(at(11, 0))
    one = span_of(log_)
    assert times(one) == (None, at(11, 0)) and one.took() is None


def test_a_claim_its_starter_makes_with_no_session_is_the_start():
    log_ = History()
    log_.commission(at(10, 0))
    log_.claim(at(10, 1))  # the starter's, for a builder in a cloud session
    log_.verdict(at(11, 0))
    assert times(span_of(log_)) == (at(10, 1), at(11, 0))


def test_a_builder_s_first_claim_after_the_hand_over_is_no_start():
    # A fixer's claim on a build made elsewhere.
    log_ = History()
    log_.commission(at(10, 0))
    log_.verdict(at(11, 0))
    log_.claim(at(11, 10))
    assert times(span_of(log_)) == (None, at(11, 0))


def test_a_build_with_a_start_and_no_hand_over_is_still_being_built():
    log_ = History()
    log_.commission(at(10, 0))
    log_.claim(at(10, 5))
    one = span_of(log_)
    assert times(one) == (at(10, 5), None) and one.took() is None


def test_a_claim_that_names_another_build_s_id_counts_for_nothing():
    log_ = History()
    log_.commission(at(10, 0))
    log_.claim(at(10, 5), build=B2)
    log_.claim(at(10, 10), build=B2, role="checker")
    log_.claim(at(10, 20))
    log_.verdict(at(11, 0))
    assert times(span_of(log_)) == (at(10, 20), at(11, 0))


def test_an_event_counts_only_for_the_build_of_its_own_stage():
    log_ = History()
    log_.commission(at(10, 0))
    log_.commission(at(10, 1), stage="B2", build=B2)
    log_.claim(at(10, 5))
    log_.claim(at(10, 6), stage="B2", build=B2)
    log_.verdict(at(10, 30), stage="B2")
    assert times(span_of(log_)) == (at(10, 5), None)
    assert times(span_of(log_, "B2")) == (at(10, 6), at(10, 30))


# -- the four hand-overs -----------------------------------------------------------------

def test_a_claim_in_another_role_hands_the_build_over():
    log_ = History()
    log_.commission(at(10, 0))
    log_.claim(at(10, 5))
    log_.claim(at(10, 50), role="checker")
    assert times(span_of(log_)) == (at(10, 5), at(10, 50))


def test_a_verdict_of_kind_build_hands_the_build_over():
    log_ = History()
    log_.commission(at(10, 0))
    log_.claim(at(10, 5))
    log_.verdict(at(10, 45))
    assert times(span_of(log_)) == (at(10, 5), at(10, 45))


@pytest.mark.parametrize("kind", ["queue.join", "finish.done"])
def test_in_a_flow_with_no_verification_a_join_or_a_finish_hands_it_over(kind):
    log_ = History(UNVERIFIED)
    log_.commission(at(10, 0))
    log_.claim(at(10, 5))
    log_.add(kind, at(10, 40), stage="B1", tip="1" * 40)
    log_.add("finish.done", at(10, 55), stage="B1", tip="1" * 40)
    assert times(span_of(log_)) == (at(10, 5), at(10, 40))


@pytest.mark.parametrize("kind", ["design", "step"])
def test_a_verdict_of_another_kind_is_no_hand_over(kind):
    log_ = History()
    log_.commission(at(10, 0))
    log_.claim(at(10, 5))
    log_.verdict(at(10, 30), kind=kind)
    log_.verdict(at(11, 0))
    assert times(span_of(log_)) == (at(10, 5), at(11, 0))


# -- the builder's role ------------------------------------------------------------------

def test_a_build_step_with_another_role_s_name_has_that_role_build():
    steps = [{"step": "build", "by": "maker"}, {"step": "finish", "by": "maker"}]
    assert usual_time.builder_role(steps) == "maker"
    log_ = History(steps)
    log_.commission(at(10, 0))
    log_.claim(at(10, 5), role="maker")
    log_.claim(at(10, 20), role="maker")
    log_.add("finish.done", at(10, 50), stage="B1", tip="1" * 40)
    assert times(span_of(log_)) == (at(10, 5), at(10, 50))


def test_a_build_step_that_names_no_role_is_the_builder_s():
    steps = [{"step": "build"}, {"step": "finish", "by": "builder"}]
    assert usual_time.builder_role(steps) == "builder"
    log_ = History(steps)
    log_.commission(at(10, 0))
    log_.claim(at(10, 5))
    log_.add("finish.done", at(10, 50), stage="B1", tip="1" * 40)
    assert times(span_of(log_)) == (at(10, 5), at(10, 50))


def test_a_claim_as_builder_where_the_build_step_is_another_role_s_hands_it_over():
    steps = [{"step": "build", "by": "maker"}, {"step": "finish", "by": "maker"}]
    log_ = History(steps)
    log_.commission(at(10, 0))
    log_.claim(at(10, 5), role="maker")
    log_.claim(at(10, 40), role="builder")
    assert times(span_of(log_)) == (at(10, 5), at(10, 40))


def test_the_role_is_the_flow_s_the_round_follows_now():
    log_ = History([{"step": "build", "by": "maker"}, {"step": "finish", "by": "maker"}])
    log_.commission(at(10, 0))
    log_.claim(at(10, 5), role="builder")
    log_.claim(at(10, 10), role="maker")
    log_.add("finish.done", at(10, 50), stage="B1", tip="1" * 40)
    # The claim as `builder` is the hand-over under the flow the round follows now.
    assert times(span_of(log_)) == (None, at(10, 5))


# -- times that give no start ------------------------------------------------------------

def test_a_hand_over_at_the_same_second_as_the_start_gives_no_start():
    log_ = History()
    log_.commission(at(10, 0))
    log_.claim(at(10, 5))
    log_.verdict(at(10, 5))
    assert times(span_of(log_)) == (None, at(10, 5))


def test_a_hand_over_earlier_by_the_clock_though_later_in_the_log_gives_no_start():
    log_ = History()
    log_.commission(at(10, 0))
    log_.claim(at(10, 5))
    log_.verdict(at(10, 4))
    assert times(span_of(log_)) == (None, at(10, 4))


@pytest.mark.parametrize("which", ["start", "hand-over"])
def test_a_time_that_can_t_be_read_gives_no_start(which):
    log_ = History()
    log_.commission(at(10, 0))
    log_.claim("yesterday" if which == "start" else at(10, 5))
    log_.verdict("yesterday" if which == "hand-over" else at(11, 0))
    one = span_of(log_)
    assert one.started_at is None and one.took() is None
    assert usual_time.seconds("2026-11-27T10:05:00") is None
    assert usual_time.seconds(None) is None


# -- the usual range ---------------------------------------------------------------------

def made(repo: str, minutes: list[int], *, first_hour: int = 0) -> list[Span]:
    """A span of `repo` for each build time in minutes, handed over an hour apart."""
    spans = []
    for k, took in enumerate(minutes):
        handed_s = usual_time.seconds(at(first_hour, 0)) + k * 3600 + 3600
        spans.append(Span(repo, f"B{k + 1}", k + 1, _stamp(handed_s - took * 60),
                          _stamp(handed_s)))
    return spans


def _stamp(at_s: int) -> str:
    return log.stamp(at_s)


def test_nineteen_builds_give_no_range_and_twenty_do():
    nineteen = made("kestrel", list(range(1, 20)))
    assert usual_time.usual(nineteen) == {
        "kestrel": {"low_s": None, "high_s": None, "builds": 19, "needed": 20, "guess": False}}
    # Minutes 1 to 20: the cuts are 126 s and 1134 s, rounded out to 2 and 20 minutes.
    twenty = made("kestrel", list(range(1, 21)))
    assert usual_time.usual(twenty) == {
        "kestrel": {"low_s": 120, "high_s": 1200, "builds": 20, "needed": 20, "guess": False}}


def test_only_the_newest_forty_by_hand_over_count_not_by_commission():
    # The five commissioned first are handed over last, each after ten hours.
    spans = []
    for k in range(45):
        late = k < 5
        handed_s = usual_time.seconds(at(0, 0)) + (100 + k if late else k) * 3600
        took_s = 10 * 3600 if late else 60
        spans.append(Span("kestrel", f"B{k + 1}", k + 1, _stamp(handed_s - took_s),
                          _stamp(handed_s)))
    found = usual_time.usual(spans)["kestrel"]
    assert found["builds"] == 40
    assert found["high_s"] == 10 * 3600
    # By commission the newest forty would all be a minute long.
    assert usual_time.usual(spans[5:])["kestrel"]["high_s"] == 60


def test_two_hand_overs_of_one_second_at_the_edge_keep_the_order_given():
    edge_s = usual_time.seconds(at(0, 0))
    tied = [Span("kestrel", f"T{k}", k, _stamp(edge_s - (10 * 3600 if k < 5 else 60)),
                 _stamp(edge_s)) for k in range(10)]
    later = [Span("kestrel", f"B{k}", 100 + k, _stamp(edge_s + (k + 1) * 3600 - 60),
                  _stamp(edge_s + (k + 1) * 3600)) for k in range(35)]
    # The five given last of the tie are the newer: a minute each, so no long time counts.
    found = usual_time.usual([*tied, *later])["kestrel"]
    assert (found["builds"], found["high_s"]) == (40, 60)
    # Given the other way round, the long ones are the newer.
    found = usual_time.usual([*tied[::-1], *later])["kestrel"]
    assert found["high_s"] == 10 * 3600


def test_a_repo_with_no_build_time_yet_has_its_entry_and_one_with_no_repo_none():
    spans = [Span("osprey", "B1", 1, None, None),
             Span("osprey", "B2", 2, at(10, 0), None),
             Span("", "B3", 3, at(10, 0), at(11, 0))]
    assert usual_time.usual(spans) == {
        "osprey": {"low_s": None, "high_s": None, "builds": 0, "needed": 20, "guess": False}}


def test_two_projects_never_mix_a_build_counting_where_its_repo_is():
    kestrel_round = History()
    osprey_round = History()
    for k in range(20):
        stage, build = f"B{k + 1}", f"{k:016x}"
        kestrel_round.commission(at(k, 0), stage=stage, build=build)
        kestrel_round.claim(at(k, 1), stage=stage, build=build)
        kestrel_round.verdict(at(k, 11), stage=stage)
        osprey_round.commission(at(k, 0), stage=stage, build=build, repo="osprey")
        osprey_round.claim(at(k, 1), stage=stage, build=build)
        osprey_round.verdict(at(k, 41), stage=stage)
    # A build of the kestrel repo, commissioned in a round of osprey's.
    osprey_round.commission(at(21, 0), stage="B30", build=B2, repo="kestrel")
    osprey_round.claim(at(21, 1), stage="B30", build=B2)
    osprey_round.verdict(at(23, 1), stage="B30")
    spans = [*usual_time.spans(kestrel_round.state()),
             *usual_time.spans(osprey_round.state())]
    found = usual_time.usual(spans)
    assert found["osprey"] == {"low_s": 2400, "high_s": 2400, "builds": 20, "needed": 20, "guess": False}
    # Twenty ten-minute builds and one of two hours.
    assert found["kestrel"]["builds"] == 21
    assert (found["kestrel"]["low_s"], found["kestrel"]["high_s"]) == (600, 600)


# -- the guess ---------------------------------------------------------------------------

def entry(builds: int) -> dict:
    """A repo's entry as `usual` gives it for `builds` build times of a minute each."""
    return usual_time.usual(made("kestrel", [1] * builds))["kestrel"] if builds else {
        "low_s": None, "high_s": None, "builds": 0, "needed": 20, "guess": False}


GUESS = {"low_s": 300, "high_s": 2700, "guess": True}


@pytest.mark.parametrize("builds", [0, 19])
def test_a_small_project_with_too_few_builds_gets_the_guess(builds):
    assert usual_time.guessed(entry(builds), 999) == {
        **entry(builds), **GUESS}


@pytest.mark.parametrize("files", [1000, None], ids=["large", "not-counted"])
def test_a_large_project_or_one_not_counted_gets_no_guess(files):
    assert usual_time.guessed(entry(19), files) == entry(19)
    assert usual_time.guessed(entry(0), files) == entry(0)


def test_the_twentieth_build_replaces_the_guess():
    twenty = entry(20)
    assert (twenty["low_s"], twenty["high_s"], twenty["guess"]) == (60, 60, False)
    assert usual_time.guessed(twenty, 15) == twenty


def test_the_guess_leaves_the_entry_it_was_given_as_it_was():
    given = entry(3)
    usual_time.guessed(given, 10)
    assert given == entry(3)


# -- the rounding ------------------------------------------------------------------------

@pytest.mark.parametrize(("value_s", "low_s", "high_s"), [
    (299, 240, 300), (300, 300, 300), (301, 300, 600),
    (3599, 3300, 3600), (3600, 3600, 3600), (3601, 3600, 4500),
    (35999, 35100, 36000), (36000, 36000, 36000), (36001, 36000, 39600),
    (270, 240, 300), (3550, 3300, 3600), (35400, 35100, 36000),
])
def test_each_end_rounds_outward_by_the_step_of_its_own_value(value_s, low_s, high_s):
    assert usual_time.round_down(value_s) == low_s
    assert usual_time.round_up(value_s) == high_s


def test_a_low_end_under_a_minute_is_a_minute():
    assert usual_time.round_down(30) == 60
    assert usual_time.round_down(59.9) == 60
    spans = [Span("kestrel", f"B{k}", k, _stamp(1000 * k), _stamp(1000 * k + 30))
             for k in range(1, 21)]
    assert usual_time.usual(spans)["kestrel"] == {
        "low_s": 60, "high_s": 60, "builds": 20, "needed": 20, "guess": False}


def test_twenty_equal_times_give_a_range_round_that_time():
    spans = made("kestrel", [17] * 20)
    # 17 minutes, below an hour: to five minutes each way.
    assert usual_time.usual(spans)["kestrel"] == {
        "low_s": 900, "high_s": 1200, "builds": 20, "needed": 20, "guess": False}


# -- reading the spans once --------------------------------------------------------------

class Once:
    """An iterable that can be gone over once, counting the spans taken from it."""

    def __init__(self, spans) -> None:
        self.spans = list(spans)
        self.taken = 0
        self.gone_over = False

    def __iter__(self):
        assert not self.gone_over, "the spans were gone over twice"
        self.gone_over = True
        for one in self.spans:
            self.taken += 1
            yield one


def test_every_project_s_range_is_worked_out_in_one_pass_over_the_spans():
    given = Once([*made("kestrel", list(range(1, 25))), *made("osprey", [5] * 30),
                  Span("heron", "B1", 1, None, None)])
    found = usual_time.usual(given)
    assert set(found) == {"kestrel", "osprey", "heron"}
    assert given.taken == len(given.spans)


# -- the index ---------------------------------------------------------------------------

@pytest.fixture
def home(tmp_path) -> folders.Home:
    """The project `kestrel` with a rounds folder of the test's own."""
    rounds_dir = tmp_path / "rounds"
    rounds_dir.mkdir()
    return folders.Home("kestrel", rounds_dir)


def opened(home, slug: str):
    """Open the round `slug` through the write path, and return its log."""
    home.round_dir(slug).mkdir()
    write.record(write.Where(home.project, home.rounds_dir, slug), by="planner",
                 opens=True, at=at(9, 0),
                 event=lambda view, result: write.Entry("round.opened", {
                     "description": "a placeholder round", "flow": "fix",
                     "steps": FLOW}))
    return log.round_log(home.round_dir(slug))


def put(path, event_type: str, when: str, **fields) -> None:
    log.append(path, event_type, fields, by="planner", at=when)


def built(path, stage: str, build: str, start: str, handed: str | None) -> None:
    put(path, "build.commissioned", at(9, 30), stage=stage, repo="kestrel",
        branch=f"branch-{stage.lower()}", build=build)
    put(path, "build.claimed", start, stage=stage, build=build, role="builder",
        harness=None, session=None, act="a" * 16, sole=False)
    if handed is not None:
        put(path, "verdict.recorded", handed, kind="build", stage=stage,
            verdict="publishable")


def from_index(home, slug: str) -> list[Span]:
    summary = index.refresh(home.project, home.rounds_dir, slug)
    return [usual_time.from_item(one.id, one.body) for one in summary.of(index.SPAN)]


def from_log(path) -> list[Span]:
    return list(usual_time.spans(state.fold(log.read(path))))


def test_a_stage_commissioned_twice_keeps_both_spans_in_the_index(home):
    path = opened(home, "twice")
    built(path, "B1", B1, at(10, 0), None)
    put(path, "build.dropped", at(10, 30), stage="B1", by="lead")
    built(path, "B1", B1_AGAIN, at(11, 0), at(12, 0))
    spans = from_index(home, "twice")
    assert [(one.stage, one.n, one.started_at, one.handed_over_at) for one in spans] == [
        ("B1", 2, at(10, 0), None), ("B1", 5, at(11, 0), at(12, 0))]
    item = index.read(home.project, home.rounds_dir, "twice").of(index.SPAN)[-1]
    assert (item.id, item.body) == ("5", {
        "repo": "kestrel", "stage": "B1", "started_at": at(11, 0),
        "handed_over_at": at(12, 0)})


@pytest.mark.parametrize("ending", [None, "round.closed", "round.dropped"])
def test_spans_from_the_index_are_the_spans_from_the_log(home, ending):
    path = opened(home, "a-round")
    built(path, "B1", B1, at(10, 0), at(10, 40))
    built(path, "B2", B2, at(10, 5), None)
    if ending == "round.closed":
        put(path, "finish.done", at(11, 0), stage="B1", tip="1" * 40)
        put(path, ending, at(11, 30))
    elif ending == "round.dropped":
        put(path, ending, at(11, 30), by="operator", record="comms:30")
    assert from_index(home, "a-round") == from_log(path)
    assert [one.took() for one in from_log(path)] == [
        (usual_time.seconds(at(10, 40)), 40 * 60), None]


def test_a_row_made_under_an_older_count_is_read_from_its_log(home):
    path = opened(home, "a-round")
    built(path, "B1", B1, at(10, 0), at(10, 40))
    index.refresh(home.project, home.rounds_dir, "a-round")
    # As older code leaves the row: no spans, made under its own count.
    conn = sqlite3.connect(paths.index_file())
    with conn:
        conn.execute("DELETE FROM items WHERE kind = ?", (index.SPAN,))
        conn.execute("UPDATE logs SET derived = ?", (index.DERIVED - 2,))
    conn.close()
    summary = index.read(home.project, home.rounds_dir, "a-round")
    assert [usual_time.from_item(one.id, one.body)
            for one in summary.of(index.SPAN)] == from_log(path)
