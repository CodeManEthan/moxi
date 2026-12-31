"""A check in the cloud sent in two parts (`cloud_check.split`): two free places booked in
one change of the count or the ordinary whole check with one, both parts fired, joined
after a restart and never fired twice, and each ended part's place given back by itself."""

from __future__ import annotations

import json
import shlex
import sys
import threading

import pytest
from test_check_by_ci import made  # noqa: F401 -- fixture
from test_check_cloud_choice import place  # noqa: F401 -- fixture
from test_check_in_cloud import ROUND, configure, events  # noqa: F401 -- configure: fixture
from test_check_in_cloud_send import (  # noqa: F401
    WAIT_S,
    answer,
    cloud,
    start_set,
    started,
    waits,
)
from test_cloud_split import part_data, part_push
from test_queue_join import no_lander_process, repo  # noqa: F401 -- fixtures

from moxi_rounds import (check_line, checking, cloud_check, cloud_place, cloud_send,
                         cloud_split, log, settings)
from moxi_rounds import state as states
from moxi_rounds.errors import Refused, Unmet

PY = sys.executable
ORDINARY = ["check.requested", "check.sending", "check.sent"]
PAIR = ["check.requested", "check.split-requested", "check.sending", "check.sent",
        "check.sending", "check.sent"]


@pytest.fixture
def split_set(write_config, configure):  # noqa: F811 -- configure is a fixture
    """`split_set(pick, *, split=True, **cloud)`: the project of `configure` whose
    `cloud_check` starts the task `check`, in two parts the task `check-part` with
    `split`, and whose pick prints `pick`."""

    def write(pick=("launcher", "ui"), *, split=True, **table):
        cloud = {"start": "check", "wait_s": WAIT_S, **table}
        said = ", ".join(f"{key} = {json.dumps(value)}" for key, value in cloud.items())
        if split:
            said += ', split = { parts = 2, with = ["launcher", "ui"], start = "check-part" }'
        command = shlex.join([PY, "-c", f"print({json.dumps(json.dumps({'packages': list(pick)}))})"])
        passes = shlex.join([PY, "-c", "raise SystemExit(0)"])
        write_config(f'[projects.proj-a]\nland = "queue"\ncheck_by = "cloud"\n'
                     f"cloud_check = {{ {said} }}\n"
                     f"check = {{ command = {json.dumps(passes)}, "
                     f"scoped = {json.dumps(passes)}, "
                     f"pick = {{ command = {json.dumps(command)} }} }}\n")

    return write


def split_of(path) -> dict:
    [asked] = events(path, cloud_check.SPLIT_REQUESTED)
    return asked


def rows() -> dict:
    file = cloud_send.sessions_file("proj-a")
    found = json.loads(file.read_text()) if file.exists() else {}
    return {key: value for key, value in found.items() if isinstance(value, int | float)}


def answer_parts(waits, tmp_path, repo, *parts: str) -> list[str]:  # noqa: F811
    """Push the result of each of `parts` of the split request, as its session does."""
    asked = events(waits.path, cloud_check.SPLIT_REQUESTED)[-1]
    return [part_push(waits.tree, repo, tmp_path, waits.bare, None, one["branch"],
                      part_data(asked, one["part"]), seeded=True)
            for one in asked["parts"] if one["part"] in parts]


# -- what is booked ------------------------------------------------------------------------

def test_two_free_places_send_both_parts_and_the_pair_is_recorded_once(
        waits, split_set, tmp_path, repo):  # noqa: F811 -- fixtures
    split_set()
    waits.on_sleep = lambda n: answer_parts(waits, tmp_path, repo, "1/2", "2/2") if n == 2 \
        else None

    done = waits.run()

    asked = split_of(waits.path)
    assert (done.state, done.passed) == (cloud_check.GREEN, True)
    assert waits.kinds() == [*PAIR, "check.ran"]
    assert [task for task, _text in waits.cloud.fires] == ["check-part", "check-part"]
    assert waits.cloud.branches == [one["branch"] for one in asked["parts"]]
    assert ["part: 1/2" in text and f"request: {asked['n']}" in text
            for _task, text in waits.cloud.fires[:1]] == [True]
    assert (asked["pick"], asked["format"], asked["branch"]) == (
        ["launcher", "ui"], 1, cloud_check.branch_of(
            settings.CLOUD_CHECK_KEYS["branch"], name=ROUND, stage="B1",
            tip=waits.tree.rev(), n=2))
    [ran] = events(waits.path, checking.RAN)
    assert (ran["branch"], [row["part"] for row in ran["parts"]]) == (
        asked["branch"], ["1/2", "2/2"])
    assert rows() == {}

    again = waits.run()
    assert (again.state, again.already, len(waits.cloud.fires)) == (
        cloud_check.GREEN, True, 2)


@pytest.mark.parametrize("why, setting", [
    ("at once 1", {"at_once": 1}),
    ("no split", {"split": False}),
    ("pick without ui", {"pick": ["launcher"]}),
])
def test_where_no_pair_can_be_had_the_whole_check_goes_as_it_does_today(
        waits, split_set, why, setting):  # noqa: F811 -- fixtures
    split_set(**setting)
    waits.on_sleep = lambda n: waits.answer() if n == 2 else None

    done = waits.run()

    assert done.state == cloud_check.GREEN, why
    assert waits.kinds() == [*ORDINARY, "check.ran"]
    assert [task for task, _text in waits.cloud.fires] == ["check"]
    assert events(waits.path, cloud_check.SPLIT_REQUESTED) == []


def test_one_free_place_takes_the_whole_check_with_no_wait_for_a_second(
        waits, split_set):  # noqa: F811 -- fixtures
    split_set(at_once=2)
    cloud_send.Sessions("proj-a").add("someone-else", wait_s=WAIT_S, at_once=2)
    waits.on_sleep = lambda n: waits.answer() if n == 2 else None

    done = waits.run()

    assert done.state == cloud_check.GREEN
    assert waits.kinds() == [*ORDINARY, "check.ran"]
    assert waits.sleeps == [cloud_send.POLL_S] * 2


def test_single_and_pair_bookings_that_compete_never_pass_at_once(tmp_path):
    for _n in range(20):
        counted = cloud_send.Sessions("proj-race")
        counted.file.unlink(missing_ok=True)
        go = threading.Barrier(2)
        got = {}

        def single():
            go.wait()
            got["single"] = counted.add("whole", wait_s=WAIT_S, at_once=2, request={
                "round": ROUND, "stage": "B2", "n": 3})

        def pair():
            go.wait()
            got["pair"] = counted.add_pair(["pair-p1", "pair-p2"], wait_s=WAIT_S, at_once=2,
                                           request={"round": ROUND, "stage": "B1", "n": 4})

        both = [threading.Thread(target=one) for one in (single, pair)]
        for one in both:
            one.start()
        for one in both:
            one.join()

        going = set(counted.going())
        assert got["single"] != got["pair"]
        assert going == ({"whole"} if got["single"] else {"pair-p1", "pair-p2"})


def test_a_pair_is_booked_whole_or_not_at_all_and_each_row_names_its_part():
    counted = cloud_send.Sessions("proj-a")
    request = {"round": ROUND, "stage": "B1", "n": 9}
    counted.add("other", wait_s=WAIT_S, at_once=6)

    assert not counted.add_pair(["b-p1", "b-p2"], wait_s=WAIT_S, at_once=2, request=request)
    assert counted.going() == ("other",)
    assert counted.add_pair(["b-p1", "b-p2"], wait_s=WAIT_S, at_once=3, request=request)
    found = json.loads(counted.file.read_text())
    assert [found[f"{cloud_send.REQUEST_FOR}b-p{k}"]["part"] for k in (1, 2)] == ["1/2",
                                                                                 "2/2"]
    assert counted.holds("b-p1", request) and not counted.holds("b-p1", {**request, "n": 8})


def test_an_untimed_row_leaves_too_little_room_to_book_a_pair():
    counted = cloud_send.Sessions("proj-a")
    assert counted.add("placed", wait_s=WAIT_S, at_once=2,
                       placed={"round": ROUND, "stage": "B2"})
    before = counted.file.read_bytes()

    assert not counted.add_pair(["b-p1", "b-p2"], wait_s=WAIT_S, at_once=2,
                                request={"round": ROUND, "stage": "B1", "n": 9})

    assert counted.file.read_bytes() == before
    assert counted.going() == ("placed",)


def test_a_pair_sent_at_the_limit_keeps_the_untimed_row(
        waits, split_set, tmp_path, repo):  # noqa: F811 -- fixtures
    split_set(at_once=3)
    counted = cloud_send.Sessions("proj-a")
    assert counted.add("placed", wait_s=WAIT_S, at_once=3,
                       placed={"round": ROUND, "stage": "B2"})
    before = json.loads(counted.file.read_bytes())["placed"]

    def answer_pair(n):
        if n == 2:
            asked = split_of(waits.path)
            assert set(counted.going()) == {"placed", *(one["branch"] for one in asked["parts"])}
            answer_parts(waits, tmp_path, repo, "1/2", "2/2")

    waits.on_sleep = answer_pair
    done = waits.run()

    assert done.state == cloud_check.GREEN
    assert [task for task, _text in waits.cloud.fires] == ["check-part", "check-part"]
    assert json.loads(counted.file.read_bytes()) == {"placed": before}


# -- after a restart ---------------------------------------------------------------------------

class Killed(BaseException):
    """The process ends here."""


def test_a_restart_with_one_part_sent_sends_its_peer_once_and_records_one_outcome(
        waits, split_set, tmp_path, repo, monkeypatch):  # noqa: F811 -- fixtures
    split_set()
    real, tries = cloud_send.Checked._send_part, []

    def send_part(self, *args, **kwargs):
        tries.append(args[1]["part"])
        if len(tries) == 2:
            raise Killed
        return real(self, *args, **kwargs)

    monkeypatch.setattr(cloud_send.Checked, "_send_part", send_part)
    with pytest.raises(Killed):
        waits.run()
    asked = split_of(waits.path)
    assert waits.cloud.branches == [asked["parts"][0]["branch"]]
    assert set(rows()) == {one["branch"] for one in asked["parts"]}
    state = states.fold(log.read_round(waits.path))
    assert [sending["branch"] for sending, _sent in cloud_send.sends(state, "B1", asked)] == [
        asked["parts"][0]["branch"]]
    assert cloud_send.sent_unended(state, "B1", asked)

    monkeypatch.setattr(cloud_send.Checked, "_send_part", real)
    waits.on_sleep = lambda n: answer_parts(waits, tmp_path, repo, "1/2", "2/2") if n == 2 \
        else None
    done = waits.run()

    assert done.state == cloud_check.GREEN
    assert waits.cloud.branches == [one["branch"] for one in asked["parts"]]
    assert len(events(waits.path, checking.RAN)) == 1
    assert len(events(waits.path, cloud_check.SPLIT_REQUESTED)) == 1


def test_an_uncertain_fire_is_read_back_and_never_fired_again(
        waits, split_set, tmp_path, repo):  # noqa: F811 -- fixtures
    split_set()

    def broken():
        raise RuntimeError("broke halfway")

    waits.cloud.answers = [answer(ok=True, session="https://claude.example/s/1",
                                  status=200), broken]
    waits.on_sleep = lambda n: answer_parts(waits, tmp_path, repo, "1/2", "2/2") if n == 3 \
        else None

    done = waits.run()

    sent = [one["outcome"] for one in events(waits.path, cloud_send.SENT)]
    assert (done.state, sent, len(waits.cloud.fires)) == (
        cloud_check.GREEN, [cloud_send.STARTED, cloud_send.UNCLEAR], 2)


def test_a_refused_part_gives_back_its_own_place_only_and_the_pair_ends_unfinished(
        waits, split_set, tmp_path, repo, monkeypatch):  # noqa: F811 -- fixtures
    split_set()
    monkeypatch.setattr(cloud_check, "_now", lambda: cloud_send._now())
    waits.cloud.answers = [answer(ok=True, session="https://claude.example/s/1",
                                  status=200), answer(status=429)]
    seen = []

    def on_sleep(n):
        if n == 1:
            seen.append(set(rows()))
            answer_parts(waits, tmp_path, repo, "1/2")
        if n == 3:
            seen.append(set(rows()))

    waits.on_sleep = on_sleep
    done = waits.run()

    asked = split_of(waits.path)
    [cut] = events(waits.path, cloud_check.UNFINISHED_EVENT)
    assert (done.state, cut["cause"], cut["branch"]) == (
        cloud_check.UNFINISHED, cloud_check.UNFINISHED, asked["branch"])
    assert [row["status"] for row in cut["parts"]] == [cloud_split.READ,
                                                        cloud_split.GONE]
    assert cut["parts"][1]["reason"].startswith("its start was refused")
    assert seen == [{asked["parts"][0]["branch"]}]
    assert len(waits.cloud.fires) == 2
    assert cloud_send._now() < check_line.seconds(asked["deadline"]), \
        "ended by its deadline, not at once"


# -- giving a place back -------------------------------------------------------------------

def test_a_part_with_a_result_frees_its_own_place_and_its_running_peer_keeps_its_own(
        waits, split_set, tmp_path, repo, monkeypatch):  # noqa: F811 -- fixtures
    split_set()
    seen = []

    def on_sleep(n):
        if n == 1:
            answer_parts(waits, tmp_path, repo, "2/2")
        if n == 2:
            seen.append(set(rows()))
            answer_parts(waits, tmp_path, repo, "1/2")

    waits.on_sleep = on_sleep
    done = waits.run()

    asked = split_of(waits.path)
    assert done.state == cloud_check.GREEN
    assert seen == [{asked["parts"][0]["branch"]}]
    assert rows() == {}


def test_a_booking_of_a_part_is_idle_by_its_own_branch(
        waits, split_set, tmp_path, repo, monkeypatch):  # noqa: F811 -- fixtures
    split_set()
    found = []

    def on_sleep(n):
        if n == 1:
            answer_parts(waits, tmp_path, repo, "2/2")
            checked = cloud_send.Checked(ROUND, "B1", repo="proj-a", by="coder",
                                         settings=cloud_send.own.load(),
                                         home=cloud_send.folders.home(
                                             "proj-a", cloud_send.own.load()),
                                         slug="a-round", stamp=None)
            checked.see()
            asked = split_of(waits.path)
            for part in (*asked["parts"], {"part": None}):
                named = {"round": ROUND, "stage": "B1", "n": asked["n"],
                         **({"part": part["part"]} if part["part"] else {})}
                found.append(checked._idle_under_lock(named))
            answer_parts(waits, tmp_path, repo, "1/2")

    waits.on_sleep = on_sleep
    assert waits.run().state == cloud_check.GREEN
    assert found == [False, True, False]


def test_a_split_request_is_the_request_a_booking_names():
    request = {"n": 4, "type": cloud_check.SPLIT_REQUESTED, "stage": "B1"}
    state = states.State(history=[request])

    assert cloud_place.request_numbered(state, "B1", 4, kind=cloud_place.CHECK) == request


# -- what a part is ----------------------------------------------------------------------------

def test_a_part_is_its_request_by_its_own_branch():
    request = {"n": 3, "branch": "cc", "parts": cloud_split.part_branches("cc")}

    assert request["parts"] == [{"part": "1/2", "branch": "cc-p1"},
                                {"part": "2/2", "branch": "cc-p2"}]
    assert cloud_split.as_part(request, request["parts"][1]) == {
        **request, "branch": "cc-p2", "part": "2/2"}
    assert cloud_split.takes({"with": ["launcher", "ui"]}, ["moxi", "ui", "launcher"])
    assert not cloud_split.takes({"with": ["launcher", "ui"]}, ["launcher"])
    assert not cloud_split.takes({"with": ["launcher", "ui"]}, None)
    assert not cloud_split.takes(None, ["launcher", "ui"])


def test_after_a_pair_that_ended_unfinished_the_next_request_goes_whole(
        waits, split_set, monkeypatch):  # noqa: F811 -- fixtures
    split_set()
    monkeypatch.setattr(cloud_check, "_now", lambda: 4_102_444_800.0 + 1)

    first = waits.run()

    assert first.state == cloud_check.UNFINISHED
    assert waits.kinds()[-1] == cloud_check.UNFINISHED_EVENT
    state = states.fold(log.read_round(waits.path))
    [newest] = [one for one in cloud_check.requests(state, "B1")
                if cloud_check.is_split(one)]
    assert cloud_split.after_a_cut_pair(state, "B1", {"n": newest["n"] + 1,
                                                      "commit": newest["commit"]})


def test_a_split_request_that_can_t_be_recorded_gives_back_both_places(
        waits, split_set, monkeypatch):  # noqa: F811 -- fixtures
    split_set()
    real, calls = cloud_send.write.record, []

    def record(where, **options):
        calls.append(1)
        if len(calls) == 2:
            raise Refused([Unmet("the build moved", "check it again")])
        return real(where, **options)

    monkeypatch.setattr(cloud_send.write, "record", record)
    with pytest.raises(Refused, match="the build moved"):
        waits.run()

    assert events(waits.path, cloud_check.SPLIT_REQUESTED) == []
    assert rows() == {} and waits.cloud.fires == []


# -- a pair whose parts can bring nothing ----------------------------------------------------

def refused_twice(waits) -> None:
    waits.cloud.answers = [answer(status=429), answer(status=429)]


def test_a_pair_with_both_parts_refused_ends_unfinished_at_once(
        waits, split_set):  # noqa: F811 -- fixtures
    split_set()
    refused_twice(waits)

    done = waits.run()

    asked = split_of(waits.path)
    [cut] = events(waits.path, cloud_check.UNFINISHED_EVENT)
    assert (done.state, cut["cause"]) == (cloud_check.UNFINISHED, cloud_check.UNFINISHED)
    assert [row["status"] for row in cut["parts"]] == [cloud_split.GONE, cloud_split.GONE]
    assert cloud_send._now() < check_line.seconds(asked["deadline"])
    assert rows() == {}


def test_a_refused_part_beside_a_red_peer_makes_the_pair_red(
        waits, split_set, tmp_path, repo):  # noqa: F811 -- fixtures
    split_set()
    waits.cloud.answers = [started(), answer(status=429)]
    asked = []

    def on_sleep(n):
        if n == 1:
            asked.append(split_of(waits.path))
            part_push(waits.tree, repo, tmp_path, waits.bare, None,
                      asked[0]["parts"][0]["branch"],
                      part_data(asked[0], "1/2", exit=1, failed_ids=["t::broken"],
                                packages={"launcher": "failed", "ui": "passed"}),
                      seeded=True)

    waits.on_sleep = on_sleep
    done = waits.run()

    [ran] = events(waits.path, checking.RAN)
    assert (done.state, ran["failed_ids"]) == (cloud_check.RED, ["t::broken"])
    assert [row["status"] for row in ran["parts"]] == [cloud_check.RED, cloud_split.GONE]


def test_an_uncertain_part_is_waited_for_until_the_deadline(
        waits, split_set, tmp_path, repo, monkeypatch):  # noqa: F811 -- fixtures
    split_set()
    monkeypatch.setattr(cloud_check, "_now", lambda: cloud_send._now())

    def broken():
        raise RuntimeError("broke halfway")

    waits.cloud.answers = [started(), broken]
    waits.on_sleep = lambda n: answer_parts(waits, tmp_path, repo, "1/2") if n == 1 else None

    done = waits.run()

    asked = split_of(waits.path)
    [cut] = events(waits.path, cloud_check.UNFINISHED_EVENT)
    assert (done.state, cut["cause"]) == (cloud_check.UNFINISHED, cloud_check.DEAD)
    assert [row["status"] for row in cut["parts"]] == [cloud_split.READ,
                                                        cloud_split.MISSING]
    assert cloud_send._now() >= check_line.seconds(asked["deadline"])
    assert len(waits.cloud.fires) == 2


# -- each part gives back its own place ------------------------------------------------------

def checked_now() -> cloud_send.Checked:
    return cloud_send.Checked(ROUND, "B1", repo="proj-a", by="coder",
                              settings=cloud_send.own.load(),
                              home=cloud_send.folders.home("proj-a", cloud_send.own.load()),
                              slug="a-round", stamp=None)


def test_a_red_pair_keeps_the_place_of_its_running_peer_and_the_sweep_does_too(
        waits, split_set, tmp_path, repo):  # noqa: F811 -- fixtures
    split_set()
    red = {"exit": 1, "failed_ids": ["t::broken"],
           "packages": {"launcher": "failed", "ui": "passed"}}

    def on_sleep(n):
        if n == 1:
            asked = split_of(waits.path)
            part_push(waits.tree, repo, tmp_path, waits.bare, None,
                      asked["parts"][0]["branch"], part_data(asked, "1/2", **red),
                      seeded=True)

    waits.on_sleep = on_sleep
    done = waits.run()

    asked = split_of(waits.path)
    [one, two] = asked["parts"]
    assert done.state == cloud_check.RED
    assert set(rows()) == {two["branch"]}
    checked = checked_now()
    checked.see()
    named = {"round": ROUND, "stage": "B1", "n": asked["n"]}
    assert not checked._idle_under_lock({**named, "part": "2/2"})
    assert checked._idle_under_lock({**named, "part": "1/2"})
    answer_parts(waits, tmp_path, repo, "2/2")
    assert checked._idle_under_lock({**named, "part": "2/2"})


def test_a_place_is_given_back_only_while_its_row_names_that_part():
    counted = cloud_send.Sessions("proj-a")
    request = {"round": ROUND, "stage": "B1", "n": 4}
    assert counted.add_pair(["b-p1", "b-p2"], wait_s=WAIT_S, at_once=2, request=request)

    counted.release("b-p1", {**request, "n": 3, "part": "1/2"})
    counted.release("b-p1", {**request, "part": "2/2"})
    assert set(counted.going()) == {"b-p1", "b-p2"}
    counted.release("b-p1", {**request, "part": "1/2"})
    assert set(counted.going()) == {"b-p2"}


# -- a reserved part after a restart -----------------------------------------------------------

def killed_at_second_part(monkeypatch) -> list:
    real, tries = cloud_send.Checked._send_part, []

    def send_part(self, *args, **kwargs):
        tries.append(args[1]["part"])
        if len(tries) == 2:
            raise Killed
        return real(self, *args, **kwargs)

    monkeypatch.setattr(cloud_send.Checked, "_send_part", send_part)
    return [real]


def test_a_sweep_keeps_the_place_of_a_reserved_peer_for_the_resume(
        waits, split_set, tmp_path, repo, monkeypatch):  # noqa: F811 -- fixtures
    split_set()
    [real] = killed_at_second_part(monkeypatch)
    with pytest.raises(Killed):
        waits.run()
    asked = split_of(waits.path)
    checked = checked_now()
    checked.see()
    named = {"round": ROUND, "stage": "B1", "n": asked["n"]}

    assert not checked._idle_under_lock({**named, "part": "1/2"})
    assert not checked._idle_under_lock({**named, "part": "2/2"})
    checked._give_idle_bookings("someone-else")
    assert set(rows()) == {one["branch"] for one in asked["parts"]}

    monkeypatch.setattr(cloud_send.Checked, "_send_part", real)
    waits.on_sleep = lambda n: answer_parts(waits, tmp_path, repo, "1/2", "2/2") if n == 2 \
        else None
    assert waits.run().state == cloud_check.GREEN
    assert waits.cloud.branches == [one["branch"] for one in asked["parts"]]


def test_a_split_recorded_before_its_places_were_named_its_own_is_sent_after_a_restart(
        waits, split_set, tmp_path, repo, monkeypatch):  # noqa: F811 -- fixtures
    split_set()
    real = cloud_send.Sessions.rebook

    def rebook(self, branches, request):
        raise Killed

    monkeypatch.setattr(cloud_send.Sessions, "rebook", rebook)
    with pytest.raises(Killed):
        waits.run()
    asked = split_of(waits.path)
    found = json.loads(cloud_send.sessions_file("proj-a").read_text())
    assert {found[f"{cloud_send.REQUEST_FOR}{one['branch']}"]["n"]
            for one in asked["parts"]} == {asked["n"] - 1}
    monkeypatch.setattr(cloud_send.Sessions, "rebook", real)
    checked = checked_now()
    checked.see()
    for part in cloud_split.PARTS:
        assert not checked._idle_under_lock({"round": ROUND, "stage": "B1",
                                             "n": asked["n"] - 1, "part": part})
    waits.on_sleep = lambda n: answer_parts(waits, tmp_path, repo, "1/2", "2/2") if n == 2 \
        else None
    assert waits.run().state == cloud_check.GREEN
    assert waits.cloud.branches == [one["branch"] for one in asked["parts"]]
    assert len(events(waits.path, cloud_check.SPLIT_REQUESTED)) == 1


def test_a_split_whose_record_raised_after_it_was_written_keeps_its_places(
        waits, split_set, tmp_path, repo, monkeypatch):  # noqa: F811 -- fixtures
    split_set()
    real, calls = cloud_send.write.record, []

    def record(where, **options):
        calls.append(1)
        done = real(where, **options)
        if len(calls) == 2:
            raise Refused([Unmet("the answer was lost", "check it again")])
        return done

    monkeypatch.setattr(cloud_send.write, "record", record)
    with pytest.raises(Refused, match="the answer was lost"):
        waits.run()
    asked = split_of(waits.path)
    assert set(rows()) == {one["branch"] for one in asked["parts"]}
    assert waits.cloud.fires == []

    monkeypatch.setattr(cloud_send.write, "record", real)
    waits.on_sleep = lambda n: answer_parts(waits, tmp_path, repo, "1/2", "2/2") if n == 2 \
        else None
    assert waits.run().state == cloud_check.GREEN
    assert waits.cloud.branches == [one["branch"] for one in asked["parts"]]


# -- the tip that takes no parts, and the road after an unfinished pair ----------------------

def marks_or_answers(waits, tmp_path, repo):  # noqa: F811 -- repo is a fixture
    """At each sleep: each part sent since the last answers it takes no parts; a whole
    check sent answers green."""
    from test_cloud_split import unsupported_part

    answered = set()

    def on_sleep(_n):
        for (task, _text), branch in zip(waits.cloud.fires, waits.cloud.branches,
                                         strict=True):
            if branch in answered:
                continue
            answered.add(branch)
            if task == "check":
                waits.answer(branch=branch)
                continue
            asked = events(waits.path, cloud_check.SPLIT_REQUESTED)[-1]
            part = next(one["part"] for one in asked["parts"] if one["branch"] == branch)
            part_push(waits.tree, repo, tmp_path, waits.bare, None, branch,
                      unsupported_part(asked, part), seeded=True)

    return on_sleep


def test_after_a_part_takes_no_parts_every_request_at_the_tip_goes_whole(
        waits, split_set, tmp_path, repo):  # noqa: F811 -- fixtures
    split_set()
    waits.on_sleep = marks_or_answers(waits, tmp_path, repo)

    first = waits.run()

    [cut] = events(waits.path, cloud_check.UNFINISHED_EVENT)
    assert first.state == cloud_check.UNFINISHED
    assert cloud_split.UNSUPPORTED in [row["status"] for row in cut["parts"]]
    assert cloud_send._now() < check_line.seconds(split_of(waits.path)["deadline"])
    for _again in range(2):
        checking.check(ROUND, "B1", by="coder", ask_again=True)
        assert waits.run().state == cloud_check.GREEN
    assert [task for task, _text in waits.cloud.fires] == [
        "check-part", "check-part", "check", "check"]
    assert len(events(waits.path, cloud_check.SPLIT_REQUESTED)) == 1


def test_after_a_pair_ended_unfinished_otherwise_again_may_split_and_the_next_goes_whole(
        waits, split_set, tmp_path, repo):  # noqa: F811 -- fixtures
    split_set()
    refused_twice(waits)
    assert waits.run().state == cloud_check.UNFINISHED

    checking.check(ROUND, "B1", by="coder", ask_again=True)
    waits.on_sleep = lambda n: answer_parts(waits, tmp_path, repo, "1/2", "2/2") \
        if len(waits.cloud.fires) == 4 and len(events(waits.path, cloud_send.SENT)) == 4 \
        and not events(waits.path, checking.RAN) and n % 2 == 0 else None
    assert waits.run().state == cloud_check.GREEN

    assert [task for task, _text in waits.cloud.fires] == ["check-part"] * 4
    assert len(events(waits.path, cloud_check.SPLIT_REQUESTED)) == 2


# -- through the project's listed places -----------------------------------------------------

SPLIT_TABLE = {"parts": 2, "with": ["launcher", "ui"], "start": "check-part"}


def listed(place) -> None:  # noqa: F811 -- the fixture's value
    from test_check_choice import packages

    place.set('["cloud", "here"]', pick=packages("launcher", "ui"), split=SPLIT_TABLE,
              at_once=2)


def test_among_places_a_tip_that_takes_no_parts_goes_whole_to_the_cloud_at_once(
        place, tmp_path, repo):  # noqa: F811 -- fixtures
    listed(place)
    place.on_sleep = marks_or_answers(place, tmp_path, repo)

    done = place.run()

    assert done.passed
    [cut] = events(place.path, cloud_check.UNFINISHED_EVENT)
    assert cloud_split.UNSUPPORTED in [row["status"] for row in cut["parts"]]
    [ran] = events(place.path, checking.RAN)
    assert ran["place"] == checking.BY_CLOUD
    assert [task for task, _text in place.cloud.fires] == ["check-part", "check-part",
                                                           "check"]


def test_among_places_a_restart_at_capacity_sends_the_reserved_peer(
        place, tmp_path, repo, monkeypatch):  # noqa: F811 -- fixtures
    listed(place)
    [real] = killed_at_second_part(monkeypatch)
    with pytest.raises(Killed):
        place.run()
    asked = split_of(place.path)
    assert set(rows()) == {one["branch"] for one in asked["parts"]}

    monkeypatch.setattr(cloud_send.Checked, "_send_part", real)
    place.on_sleep = lambda n: answer_parts(place, tmp_path, repo, "1/2", "2/2") if n == 1 \
        else None
    done = place.run()

    assert done.passed
    assert place.cloud.branches == [one["branch"] for one in asked["parts"]]
    assert len(events(place.path, checking.RAN)) == 1
