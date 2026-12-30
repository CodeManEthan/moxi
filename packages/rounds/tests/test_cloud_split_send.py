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
from test_check_in_cloud import ROUND, configure, events  # noqa: F401 -- configure: fixture
from test_check_in_cloud_send import WAIT_S, answer, cloud, start_set, waits  # noqa: F401
from test_cloud_split import part_data, part_push
from test_queue_join import no_lander_process, repo  # noqa: F401 -- fixtures

from moxi_rounds import (checking, cloud_check, cloud_place, cloud_send, cloud_split, log,
                         settings)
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
    asked = split_of(waits.path)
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
        cloud_check.UNFINISHED, cloud_check.DEAD, asked["branch"])
    assert [row["status"] for row in cut["parts"]] == [cloud_split.READ,
                                                        cloud_split.MISSING]
    assert seen == [{asked["parts"][0]["branch"]}, set()]
    assert len(waits.cloud.fires) == 2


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
