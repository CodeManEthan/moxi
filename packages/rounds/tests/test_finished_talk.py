"""Telling a finished round's line in a conversation: notice IDs, the store of offers and
told receipts, the pick of the bullets and their switch words."""

from __future__ import annotations

import json
import subprocess
import sys
import threading

import pytest
from test_finish import CHECK, ROUND, configure, ready, repo  # noqa: F401

from moxi_rounds import finished, finished_talk, switches
from moxi_rounds import state as states

AT = "2026-12-09T03:09:12Z"
LATER = "2026-12-10T03:09:12Z"
SAYS = "Search finds archived notes on the notes page."


def opened(slug_at: str = AT, description: str = "a round") -> states.State:
    return states.fold([{"v": 1, "n": 1, "at": slug_at, "actor": "lead",
                         "type": "round.opened", "description": description,
                         "flow": "full", "steps": [{"step": "build"}]}])


def line(name: str, notice: str, *, ready: str = AT, also: bool = False,
         text: str = SAYS, open_=(), off=()) -> finished.Line:
    return finished.Line(name=name, text=text, ready=ready, notice=notice, also=also,
                         open=tuple(open_), off=tuple(off))


def notice(n: int) -> str:
    return f"fin-{n:010x}"


NO_CORE = switches.Core(read=lambda module, name: switches.Reading(declared=False),
                        timers=lambda module, name: [])


# -- the notice ID -----------------------------------------------------------------------

def test_a_notice_id_comes_from_the_log_and_survives_a_move_but_not_a_new_round():
    first = finished.notice_id(opened())
    assert finished_talk.ID.fullmatch(first)
    # The same log, read again or under another name, gives the same ID: a line
    # recorded before IDs were given has one, and writes nothing for it.
    assert finished.notice_id(opened()) == first
    # A new round that reuses the slug opens at another time and gets another.
    assert finished.notice_id(opened(LATER)) != first
    assert finished.notice_id(states.fold([])) is None


def test_the_index_item_carries_the_notice_and_the_switches_chosen_off():
    from test_finished_list import commissioned, finished_by_merge, fold

    state = fold(commissioned("B1", 4), *finished_by_merge("B1"), commissioned("B2", 7),
                 *finished_by_merge("B2"))
    (kind, body), = finished.item(state)
    assert kind == "line" and body["notice"] == finished.notice_id(state)
    assert body["off"] == []


# -- the store ---------------------------------------------------------------------------

def test_two_handoffs_without_a_receipt_tell_the_line_and_it_is_not_offered_again(tmp_path):
    path = tmp_path / "told.json"
    lines = [line("proj/a", notice(1))]
    picked = finished_talk.choose(lines, finished_talk.read(path), core=NO_CORE)
    assert [one.notice for one in picked] == [notice(1)]
    assert finished_talk.offered(picked, finished_talk.CLI, at=AT, path=path) == {
        notice(1): None}
    again = finished_talk.choose(lines, finished_talk.read(path), core=NO_CORE)
    assert finished_talk.offered(again, finished_talk.CONNECTOR, at=LATER,
                                 path=path) == {notice(1): finished_talk.SECOND}
    record = finished_talk.read(path)[notice(1)]
    assert record["offers"] == [{"at": AT, "route": "cli"},
                                {"at": LATER, "route": "connector"}]
    assert record["told"] == {"at": LATER, "by": finished_talk.SECOND,
                              "route": "connector"}
    assert finished_talk.choose(lines, finished_talk.read(path), core=NO_CORE) == []


def test_a_restart_in_between_keeps_the_offer(tmp_path):
    path = tmp_path / "told.json"
    lines = [line("proj/a", notice(1))]
    finished_talk.offered(finished_talk.choose(lines, {}, core=NO_CORE),
                          finished_talk.CLI, at=AT, path=path)
    # A new process reads only the file: the first offer is there, and the second
    # handoff tells the line.
    stored = json.loads(path.read_text(encoding="utf-8"))
    assert stored["notices"][notice(1)]["offers"] == [{"at": AT, "route": "cli"}]
    told = finished_talk.offered(
        finished_talk.choose(lines, finished_talk.read(path), core=NO_CORE),
        finished_talk.TURNS, at=LATER, path=path)
    assert told == {notice(1): finished_talk.SECOND}


def test_a_failed_write_counts_nothing(tmp_path):
    path = tmp_path / "told.json"
    path.write_text("not json", encoding="utf-8")
    with pytest.raises(finished_talk.StoreError):
        finished_talk.offered([finished_talk.Bullet(notice(1), "proj/a", "x", "x")],
                              finished_talk.CLI, path=path)
    assert path.read_text(encoding="utf-8") == "not json"
    with pytest.raises(finished_talk.StoreError):
        finished_talk.read(path)


def test_an_acknowledgement_tells_by_id_and_is_idempotent(tmp_path):
    path = tmp_path / "told.json"
    finished_talk.offered([finished_talk.Bullet(notice(1), "proj/a", "x", SAYS)],
                          finished_talk.CONNECTOR, at=AT, path=path)
    assert finished_talk.acknowledged({notice(1): "proj/a"}, finished_talk.CONNECTOR,
                                      at=LATER, path=path) == {notice(1): "acknowledged"}
    assert finished_talk.acknowledged({notice(1): "proj/a"}, finished_talk.CLI,
                                      at="2026-12-11T00:00:00Z",
                                      path=path) == {notice(1): "acknowledged"}
    told = finished_talk.read(path)[notice(1)]["told"]
    assert told == {"at": LATER, "by": "acknowledged", "route": "connector"}
    # A handoff after it changes nothing.
    assert finished_talk.offered([finished_talk.Bullet(notice(1), "proj/a", "x", SAYS)],
                                 finished_talk.CLI, path=path) == {
        notice(1): "acknowledged"}
    assert len(finished_talk.read(path)[notice(1)]["offers"]) == 1


def test_a_partial_visible_reply_settles_only_its_lines(tmp_path):
    path = tmp_path / "told.json"
    other = "The board shows the queue's batches."
    finished_talk.offered([finished_talk.Bullet(notice(1), "proj/a", "a", SAYS),
                           finished_talk.Bullet(notice(2), "proj/b", "b", other)],
                          finished_talk.TURNS, at=AT, path=path)
    reply = f"Ready now:\n- proj/a: {SAYS.upper()}\nAnything else?"
    assert finished_talk.seen(reply, at=LATER, path=path) == (notice(1),)
    notices = finished_talk.read(path)
    assert notices[notice(1)]["told"]["by"] == finished_talk.VISIBLE
    assert notices[notice(2)]["told"] is None
    # The other keeps its bound: its second handoff tells it.
    assert finished_talk.offered([finished_talk.Bullet(notice(2), "proj/b", "b", other)],
                                 finished_talk.CLI, path=path) == {
        notice(2): finished_talk.SECOND}
    # A reply that shows nothing writes nothing; an ID alone counts.
    before = path.read_bytes()
    assert finished_talk.seen("nothing here", path=path) == ()
    assert finished_talk.seen(None, path=path) == ()
    assert path.read_bytes() == before


def test_a_line_never_offered_is_not_told_by_a_reply(tmp_path):
    path = tmp_path / "told.json"
    assert finished_talk.seen(f"{SAYS} [{notice(1)}]", path=path) == ()
    assert not path.exists()


def test_two_clients_at_once_say_it_once_each_and_the_second_tells_it(tmp_path):
    path = tmp_path / "told.json"
    lines = [line("proj/a", notice(1))]
    picked = [finished_talk.choose(lines, {}, core=NO_CORE) for _ in range(2)]
    go = threading.Barrier(2)
    answers = []

    def client(n: int) -> None:
        go.wait()
        answers.append(finished_talk.offered(picked[n], finished_talk.CONNECTOR,
                                             path=path))

    threads = [threading.Thread(target=client, args=(n,)) for n in range(2)]
    for one in threads:
        one.start()
    for one in threads:
        one.join(10)
    assert sorted(str(one[notice(1)]) for one in answers) == sorted(
        ["None", finished_talk.SECOND])
    record = finished_talk.read(path)[notice(1)]
    assert len(record["offers"]) == 2 and record["told"]["by"] == finished_talk.SECOND


HOLD = """
import sys
from moxi import files
with files.lock(sys.argv[1], timeout_s=10):
    print("held", flush=True)
    sys.stdin.readline()
"""


def test_a_lock_another_process_holds_keeps_a_handoff_waiting(tmp_path):
    path = tmp_path / "told.json"
    done = threading.Event()
    holder = subprocess.Popen([sys.executable, "-c", HOLD, str(tmp_path / "told.json.lock")],
                              stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
    try:
        assert holder.stdout.readline().strip() == "held"

        def client() -> None:
            finished_talk.offered([finished_talk.Bullet(notice(1), "proj/a", "a", SAYS)],
                                  finished_talk.CLI, path=path)
            done.set()

        thread = threading.Thread(target=client)
        thread.start()
        assert not done.wait(0.3)
        assert not path.exists()
        holder.stdin.write("\n")
        holder.stdin.flush()
        thread.join(20)
    finally:
        holder.stdin.close()
        holder.wait(20)
    assert done.is_set() and len(finished_talk.read(path)[notice(1)]["offers"]) == 1


# -- the pick ----------------------------------------------------------------------------

def test_at_most_three_oldest_current_first():
    lines = [line(f"proj/r{n}", notice(n), ready=f"2026-12-0{n}T00:00:00Z")
             for n in range(1, 6)]
    picked = finished_talk.choose(lines, {}, core=NO_CORE)
    assert [one.name for one in picked] == ["proj/r1", "proj/r2", "proj/r3"]


def test_a_historical_line_beside_current_work_takes_one_place():
    current = [line(f"proj/r{n}", notice(n)) for n in range(1, 5)]
    old = [line("proj/h1", notice(11), also=True), line("proj/h2", notice(12), also=True)]
    picked = finished_talk.choose([*current, *old], {}, core=NO_CORE)
    assert [one.name for one in picked] == ["proj/r1", "proj/r2", "proj/h1"]
    assert picked[-1].text.startswith(f"{finished_talk.ALSO}: proj/h1: ")
    # Alone, the historical lines still take one place only; current work alone takes
    # all three.
    assert [one.name for one in finished_talk.choose(old, {}, core=NO_CORE)] == ["proj/h1"]
    assert len(finished_talk.choose(current, {}, core=NO_CORE)) == 3


def test_an_unsafe_redacted_or_oversized_bullet_stays_pending_and_stops_nothing():
    lines = [line("proj/a", notice(1), text="x" * finished_talk.BULLET_MOST),
             line("proj/b", notice(2), text="bad\x1bline"),
             line("proj/c", notice(3), text="a secret here"),
             line("proj/d", notice(4)),
             line("proj/e", notice(5))]
    picked = finished_talk.choose(
        lines, {}, core=NO_CORE,
        check=lambda text: None if "secret" in text else text)
    assert [one.name for one in picked] == ["proj/d", "proj/e"]


def test_a_told_line_is_skipped_and_one_with_no_notice_is_never_offered():
    lines = [line("proj/a", notice(1)), line("proj/b", notice(2)),
             finished.Line(name="proj/c", text=SAYS, ready=AT)]
    notices = {notice(1): {"round": "proj/a", "offers": [], "told": {
        "at": AT, "by": "acknowledged", "route": "cli"}}}
    assert [one.name for one in finished_talk.choose(lines, notices, core=NO_CORE)] == [
        "proj/b"]


# -- the bullet's switch words -----------------------------------------------------------

def body(**more):
    made = {"key": None, "what": "the notices timer", "how": "moxi config rounds set "
            "notices.timer on", "needs": "lead", "answer": None, "turned": None,
            "install": None, "due": True, "pick": None}
    made.update(more)
    return made


def test_an_unanswered_switch_asks_with_the_pick_and_how_to_answer():
    said = finished_talk.bullet_text(
        line("proj/a", notice(1), open_=[("N1", body(pick="on"))]), core=NO_CORE)
    assert said == (f"proj/a: {SAYS} (N1 the notices timer is off and waits for your "
                    "answer, on or off (the lead's pick: on): answer it with the answer "
                    "tool or moxi rounds rule proj/a N1=on|off)")
    pending = finished_talk.bullet_text(
        line("proj/a", notice(1), open_=[("N1", body())]), core=NO_CORE)
    assert "(the lead's pick: still pending)" in pending


def test_an_approved_switch_still_off_names_who_turns_it_on_and_how():
    said = finished_talk.bullet_text(
        line("proj/a", notice(1), open_=[("N1", body(answer="on"))]), core=NO_CORE)
    assert said.endswith("(N1 the notices timer is approved and still off; the lead "
                         "turns it on (how: moxi config rounds set notices.timer on))")
    local = finished_talk.bullet_text(
        line("proj/a", notice(1), open_=[("N1", body(answer="on", how="run ~/bin/x"))]),
        core=NO_CORE)
    assert "~/bin/x" not in local and "moxi rounds list --waiting gives the exact" in local


def test_a_person_only_step_gives_the_step_and_a_choice_off_stays_off():
    own = finished_talk.bullet_text(
        line("proj/a", notice(1), open_=[("N1", body(needs="operator",
                                                     how="restart the app"))]),
        core=NO_CORE)
    assert own.endswith("(N1 the notices timer is still off; your step (how: restart "
                        "the app))")
    off = finished_talk.bullet_text(
        line("proj/a", notice(1), off=[{"id": "N2", "what": "the board", "key": None}]),
        core=NO_CORE)
    assert off.endswith("(N2 the board stays off, as you chose)")


def test_a_failed_read_never_says_on():
    def broken(module, name):
        raise OSError("no core")

    core = switches.Core(read=broken, timers=broken)
    said = finished_talk.bullet_text(
        line("proj/a", notice(1), open_=[("N1", body(key="rounds:notices.timer",
                                                     answer="on"))]), core=core)
    assert said.endswith("(N1 rounds:notices.timer is still off; moxi rounds list "
                         "--waiting gives its step)")


def test_several_switches_get_short_names_and_point_to_the_list():
    said = finished_talk.bullet_text(
        line("proj/a", notice(1), open_=[("N1", body()), ("N2", body(answer="on"))],
             off=[{"id": "N3", "what": "the board", "key": None}]), core=NO_CORE)
    assert said == (f"proj/a: {SAYS} (switches: N1 the notices timer: your answer, on "
                    "or off; N2 the notices timer: the lead's step; N3 the board: off; "
                    "moxi rounds list --waiting gives each step)")


def test_the_list_text_carries_the_ids_and_says_to_record_an_answer_first():
    bullets = finished_talk.choose([line("proj/a", notice(1))], {}, core=NO_CORE)
    text = finished_talk.as_text(bullets)
    assert f"- proj/a: {SAYS} [{notice(1)}]" in text
    assert finished_talk.ANSWER_FIRST in text
    assert finished_talk.as_text([]) == ""


# -- the terminal ------------------------------------------------------------------------

@pytest.fixture
def landed(ready, capsys):  # noqa: F811
    """`test_finish`'s round, finished after the project's first use: one line ready."""
    from moxi_rounds import finishing

    run(capsys)
    finishing.finish(ROUND, "B1", by="coder")
    [found] = json.loads(run(capsys, "--json"))["lines"]
    return found["notice"]


def run(capsys, *argv: str, code: int = 0) -> str:
    from moxi_rounds.cli import main

    capsys.readouterr()
    assert main(["finished", *argv]) == code
    return capsys.readouterr().out


def stored() -> dict:
    return finished_talk.read()


def test_the_terminal_offer_records_and_the_second_handoff_tells(landed, capsys):
    plain = run(capsys)
    assert f"notice {landed}" in plain
    assert run(capsys, "--json") and stored() == {}
    first = run(capsys, "--offer")
    assert f"- {ROUND}: " in first and f"[{landed}]" in first
    assert finished_talk.ANSWER_FIRST in first
    assert [one["route"] for one in stored()[landed]["offers"]] == ["cli"]
    # Reading the list again uses up nothing.
    run(capsys)
    run(capsys, "proj-a", "--json")
    assert len(stored()[landed]["offers"]) == 1
    assert f"[{landed}]" in run(capsys, "--offer")
    assert stored()[landed]["told"]["by"] == finished_talk.SECOND
    assert run(capsys, "--offer") == ""
    assert run(capsys).startswith("finished, ready to use:\n  none\n")
    told = run(capsys, "--told")
    assert told.startswith("finished and told:\n") and f"notice {landed}" in told
    assert "by cli: second-handoff" in told
    [line] = json.loads(run(capsys, "--json"))["lines"]
    assert line["told"]["by"] == finished_talk.SECOND


def test_the_acknowledgement_by_id_in_the_terminal(landed, capsys):
    assert run(capsys, "--ack", landed) == f"{landed}: told (acknowledged)\n"
    assert run(capsys, "--ack", landed) == f"{landed}: told (acknowledged)\n"
    assert stored()[landed]["told"]["route"] == "cli"
    assert run(capsys, "--offer") == ""
    run(capsys, "--ack", "fin-0000000000", code=2)
    run(capsys, "--ack", "N1", code=2)
    run(capsys, "--ack", landed, "--offer", code=2)


def test_a_told_line_does_not_change(landed, capsys):
    from moxi_rounds.cli import main

    run(capsys, "--ack", landed)
    assert main(["finished", ROUND, "--line", "Another sentence."]) != 0
    [line] = json.loads(run(capsys, "--json"))["lines"]
    assert line["text"] != "Another sentence."


def test_a_line_not_told_still_changes_and_is_read_fresh_for_the_offer(landed, capsys):
    from moxi_rounds.cli import main

    assert main(["finished", ROUND, "--line", SAYS]) == 0
    assert f"- {ROUND}: {SAYS} [{landed}]" in run(capsys, "--offer")


def test_a_failed_handoff_records_nothing(landed, capsys):
    def broken(_text: str) -> None:
        raise OSError("the pipe closed")

    with pytest.raises(OSError):
        finished_talk.offer(write=broken, by="lead")
    assert stored() == {}


def test_the_waiting_list_counts_only_what_is_not_told(landed, capsys):
    from moxi_rounds.cli import main

    capsys.readouterr()
    assert main(["list", "--waiting"]) == 0
    assert "finished, ready to use: 1;" in capsys.readouterr().out
    run(capsys, "--ack", landed)
    assert main(["list", "--waiting"]) == 0
    assert "finished, ready to use:" not in capsys.readouterr().out


def test_with_offers_off_nothing_is_offered_and_the_list_stays(landed, capsys,
                                                               write_config):
    write_config(f"[finished]\noffers = false\n\n[projects.proj-a]\n"
                 f"check = {{ command = {json.dumps(CHECK)} }}\n")
    said = run(capsys, "--offer")
    assert said.startswith("offers are off (finished.offers is false)")
    assert stored() == {}
    assert f"notice {landed}" in run(capsys)
