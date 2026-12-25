"""A loop's record of failed passes: the count, the streak's end, a pass that never
ended, the tell at the third and at the end, who hears it, and a record that is lost."""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from moxi_rounds import pass_record

LOOP = "lander-proj-a"


class Comms:
    """comms' teller as the record uses it: `queue_owner`, `tell` (recorded, raising
    `raises` once when set) and `retry_told`, which answers `trying` for the keys in
    `still`."""

    def __init__(self, owner: str = ""):
        self.owner = owner
        self.told: list[SimpleNamespace] = []
        self.retried: list[tuple] = []
        self.raises: Exception | None = None
        self.state = "told"
        self.still: set[tuple] = set()

    def queue_owner(self) -> str:
        return self.owner

    def tell(self, module, name, key, to, text, **options):
        if self.raises is not None:
            raised, self.raises = self.raises, None
            raise raised
        sent = SimpleNamespace(module=module, name=name, key=tuple(key), to=list(to),
                               text=text, options=options, state=self.state)
        self.told.append(sent)
        return sent

    def retry_told(self, module, *, prefix):
        self.retried.append(tuple(prefix))
        return tuple(SimpleNamespace(key=prefix, state="trying")
                     for one in [prefix] if tuple(prefix) in self.still)


def telling(comms, *, named=("director-a",), leads=("lead-a",)):
    lines: list[str] = []
    return pass_record.Telling("the lander of proj-a", comms, named=lambda: list(named),
                               leads=lambda: list(leads), fix="See moxi doctor.",
                               say=lines.append)


def fail(teller, step="merge", words="gpg failed to sign the data"):
    pass_record.begin(LOOP, telling=teller)
    return pass_record.end(LOOP, failed=(step, words), through={"config"}, telling=teller)


def passed(teller, through=("config", "merge", "pass", "read")):
    pass_record.begin(LOOP, telling=teller)
    return pass_record.end(LOOP, through=set(through), telling=teller)


def test_a_record_that_is_missing_or_unreadable_starts_at_0(fenced):
    assert pass_record.read(LOOP).failed == 0
    path = pass_record.path(LOOP)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("{not json", encoding="utf-8")
    assert pass_record.read(LOOP) == pass_record.Record(LOOP)
    path.write_text('{"failed": "many"}', encoding="utf-8")
    assert pass_record.read(LOOP).failed == 0


def test_failed_passes_are_counted_and_the_third_is_told_once(fenced):
    comms = Comms(owner="queue-owner")
    teller = telling(comms)
    fail(teller)
    record = fail(teller, words="the second words")
    assert (record.failed, record.step, record.words) == (2, "merge", "the second words")
    assert record.since is not None and not comms.told
    record = fail(teller)
    assert record.failed == 3 and record.told == ["queue-owner", "director-a"]
    [sent] = comms.told
    assert sent.key == (pass_record.FAILS_KEY, LOOP, record.since)
    assert sent.to == ["director-a"] and sent.options["to_queue_owner"] is True
    assert "3 passes in a row failed" in sent.text and "merge" in sent.text
    assert "gpg failed to sign the data" in sent.text and "See moxi doctor." in sent.text
    fail(teller)
    fail(teller)
    assert len(comms.told) == 1
    assert "5 pass(es) in a row failed, the newest at the step merge" in (
        pass_record.read(LOOP).line())


def test_the_end_goes_to_the_names_the_stop_was_told_to(fenced):
    comms = Comms(owner="queue-owner")
    teller = telling(comms)
    for _ in range(3):
        record = fail(teller)
    since = record.since
    comms.owner = "someone-else"
    record = passed(teller)
    assert record.failed == 0 and record.told is None and record.ended is None
    sent = comms.told[-1]
    assert sent.key == (pass_record.RUNS_KEY, LOOP, since)
    assert sent.to == ["queue-owner", "director-a"]
    assert sent.options.get("to_queue_owner") is not True
    assert "went through again" in sent.text


def test_a_pass_that_never_tried_the_failed_step_does_not_end_the_streak(fenced):
    comms = Comms(owner="queue-owner")
    teller = telling(comms)
    fail(teller)
    fail(teller)
    record = passed(teller, through=("config", "read"))
    assert record.failed == 2 and record.step == "merge"
    record = fail(teller)
    assert record.failed == 3 and len(comms.told) == 1


def test_a_pass_that_never_ended_counts_one_when_the_next_begins(fenced):
    teller = telling(Comms())
    pass_record.begin(LOOP, telling=teller)
    record = pass_record.begin(LOOP, telling=teller)
    assert (record.failed, record.step) == (1, pass_record.ENDED_STEP)
    assert record.going is True


def test_a_good_pass_after_a_killed_one_clears_the_count(fenced):
    comms = Comms(owner="queue-owner")
    teller = telling(comms)
    pass_record.begin(LOOP, telling=teller)
    record = pass_record.begin(LOOP, telling=teller)
    assert (record.failed, record.step) == (1, pass_record.ENDED_STEP)
    record = pass_record.end(LOOP, through={"config", "merge", "pass", "read"},
                             telling=teller)
    assert record.failed == 0 and record.step is None
    fail(teller)
    record = fail(teller)
    assert record.failed == 2 and record.step == "merge" and not comms.told


def test_a_pass_that_only_met_a_busy_lock_changes_nothing(fenced):
    teller = telling(Comms())
    fail(teller)
    pass_record.begin(LOOP, telling=teller)
    record = pass_record.end(LOOP, failed=("merge", "other"), through={"merge"},
                             counts=False, telling=teller)
    assert (record.failed, record.words, record.going) == (
        1, "gpg failed to sign the data", False)


def test_a_tell_that_raises_is_told_by_the_next_pass(fenced):
    comms = Comms(owner="queue-owner")
    teller = telling(comms)
    fail(teller)
    fail(teller)
    comms.raises = OSError("comms is gone")
    record = fail(teller)
    assert record.told is None and not comms.told
    record = fail(teller)
    assert record.told == ["queue-owner", "director-a"] and len(comms.told) == 1


def test_with_no_owner_and_no_director_the_leads_hear_it(fenced):
    comms = Comms()
    teller = telling(comms, named=(), leads=("lead-a", "lead-b", "lead-a"))
    for _ in range(3):
        record = fail(teller)
    [sent] = comms.told
    assert sent.to == ["lead-a", "lead-b"] and sent.options["to_queue_owner"] is False
    assert record.told == ["lead-a", "lead-b"]


def test_with_nobody_to_tell_nothing_is_sent_and_the_record_says_so(fenced):
    comms = Comms()
    teller = telling(comms, named=(), leads=())
    for _ in range(3):
        record = fail(teller)
    assert not comms.told and record.nobody is True and record.told is None


def test_without_comms_nothing_is_sent_and_the_count_stays(fenced):
    teller = telling(None)
    for _ in range(4):
        record = fail(teller)
    assert record.failed == 4 and record.told is None


def test_a_cleared_told_stop_says_the_fault_was_not_seen_to_go_away(fenced):
    comms = Comms(owner="queue-owner")
    teller = telling(comms)
    for _ in range(3):
        fail(teller)
    record = pass_record.clear(LOOP, telling=teller)
    assert record.failed == 0
    sent = comms.told[-1]
    assert sent.key[0] == pass_record.RUNS_KEY
    assert "nothing waits any more" in sent.text and "wasn't seen to go away" in sent.text


def test_a_cleared_untold_count_sends_nothing(fenced):
    comms = Comms(owner="queue-owner")
    teller = telling(comms)
    fail(teller)
    assert pass_record.clear(LOOP, telling=teller).failed == 0
    assert not comms.told


def test_an_end_that_raises_is_sent_by_the_next_pass(fenced):
    comms = Comms(owner="queue-owner")
    teller = telling(comms)
    for _ in range(3):
        fail(teller)
    comms.raises = OSError("comms is gone")
    record = passed(teller)
    assert record.failed == 0 and record.ended is not None
    record = passed(teller)
    assert record.ended is None and comms.told[-1].key[0] == pass_record.RUNS_KEY


def test_a_send_comms_still_tries_is_tried_again_each_pass_until_it_settles(fenced):
    comms = Comms(owner="queue-owner")
    comms.state = "trying"
    teller = telling(comms)
    for _ in range(3):
        record = fail(teller)
    key = (pass_record.FAILS_KEY, LOOP, record.since)
    comms.still.add(key)
    fail(teller)
    assert comms.retried[-1] == key
    assert pass_record.read(LOOP).owed == [list(key)]
    comms.still.clear()
    fail(teller)
    assert pass_record.read(LOOP).owed == []


@pytest.mark.parametrize("loop", ["lander-proj/a", "lander-proj a"])
def test_a_loop_name_is_kept_inside_the_records_dir(fenced, loop):
    path = pass_record.path(loop)
    assert path.parent.name == pass_record.RECORDS_DIR and path.suffix == ".json"
    assert "/" not in path.name and " " not in path.name


def test_a_stop_told_at_once_goes_at_the_first_failed_pass_with_the_names_beside():
    comms = Comms(owner="owner-a")
    teller = telling(comms)
    pass_record.begin(LOOP, telling=teller)
    pass_record.end(LOOP, failed=("merge", "no answer"), also=("lead-b", "owner-a"),
                    at_once=True, telling=teller)
    assert len(comms.told) == 1
    assert comms.told[0].to == ["director-a", "lead-b"]
    assert pass_record.read(LOOP).told == ["owner-a", "director-a", "lead-b"]


def test_the_names_beside_go_with_the_leads_when_nobody_else_is_named():
    comms = Comms()
    teller = telling(comms, named=())
    for _ in range(3):
        pass_record.begin(LOOP, telling=teller)
        pass_record.end(LOOP, failed=("merge", "x"), also=("lead-b",), telling=teller)
    assert comms.told[0].to == ["lead-a", "lead-b"]


def test_what_a_streak_tried_is_kept_and_emptied_when_it_ends():
    teller = telling(None)
    pass_record.begin(LOOP, telling=teller)
    pass_record.end(LOOP, failed=("merge", "x"), tried=("r B1 t",), telling=teller)
    pass_record.begin(LOOP, telling=teller)
    pass_record.end(LOOP, failed=("merge", "x"), tried=("r B1 t", "s B1 u"),
                    telling=teller)
    assert pass_record.read(LOOP).tried == ["r B1 t", "s B1 u"]
    passed(teller)
    assert pass_record.read(LOOP).tried == []


def test_a_loop_s_own_words_and_count_tell_its_stop_and_end(fenced):
    comms = Comms(owner="owner-a")
    teller = pass_record.Telling(
        "the look", comms, tell_at=2, say=lambda _line: None,
        fails_text=lambda record: f"own stop at {record.failed}: {record.words}",
        runs_text=lambda _record: "own end", cleared_text=lambda _record: "own clear")
    fail(teller)
    assert comms.told == []
    fail(teller)
    assert [one.text for one in comms.told] == ["own stop at 2: gpg failed to sign the data"]
    passed(teller)
    assert comms.told[-1].text == "own end"
    for _ in range(2):
        fail(teller)
    pass_record.clear(LOOP, telling=teller)
    assert comms.told[-1].text == "own clear"


def test_the_landers_words_keys_and_file_are_as_they_were(fenced):
    """The lander's telling as `batching.pass_telling` builds it: no words of its own,
    told at the third pass, its record at passes/lander-proj-a.json."""
    from moxi_rounds import batching

    comms = Comms(owner="queue-owner")
    teller = batching.pass_telling("proj-a", comms=comms, say=lambda _line: None)
    assert getattr(teller, "fails_text", None) is None
    assert pass_record.lander_loop("proj-a") == LOOP
    assert pass_record.path(LOOP).relative_to(pass_record.path(LOOP).parents[1]).as_posix(
    ) == "passes/lander-proj-a.json"
    teller = telling(comms)
    for _ in range(3):
        record = fail(teller)
    since = record.since
    passed(teller)
    stop, end = comms.told
    assert stop.text == (
        "the lander of proj-a: 3 passes in a row failed, since "
        f"{pass_record.times.near(since)}; the newest at the step merge: gpg failed to "
        "sign the data. It keeps trying each minute, and says here once when that step "
        "goes through again. See moxi doctor.")
    assert end.text == ("the lander of proj-a: the step merge went through again, after 3 "
                        "failed passes in a row.")
    assert (stop.key, end.key) == ((pass_record.FAILS_KEY, LOOP, since),
                                   (pass_record.RUNS_KEY, LOOP, since))


@pytest.mark.parametrize("repo", ["proj-a", "look.x", "notices", "a/b", "proj a"])
def test_the_looks_record_never_meets_a_landers_or_the_timers(fenced, repo):
    names = {pass_record.path(loop).name
             for loop in (pass_record.lander_loop(repo), pass_record.NOTICES_LOOP,
                          pass_record.lander_loop("look.x"), pass_record.lander_loop("notices"))}
    look = pass_record.path(pass_record.look_loop(repo))
    assert look.name not in names and look.parent.name == pass_record.RECORDS_DIR
    assert pass_record.look_loop("look.x") != pass_record.look_loop("look_x")


def test_a_record_an_older_rounds_wrote_reads(fenced):
    path = pass_record.path(LOOP)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text('{"failed": 2, "step": "merge", "since": "2026-12-01T10:00:00Z", '
                    '"words": "no answer", "told": null}', encoding="utf-8")
    record = pass_record.read(LOOP)
    assert (record.failed, record.step, record.words, record.told) == (
        2, "merge", "no answer", None)
