"""The finished rounds read on request: notice IDs, the store of seen marks, the items one
answer gives and their switch words, the terminal and the connector's tool, and the
routes that say nothing of them."""

from __future__ import annotations

import asyncio
import json
import subprocess
import sys
import threading
import time
from types import SimpleNamespace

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

def test_two_reads_without_a_mark_give_the_same_items_and_write_nothing(tmp_path):
    path = tmp_path / "seen.json"
    lines = [line("proj/a", notice(1)), line("proj/b", notice(2))]
    first = finished_talk.page(lines, finished_talk.read(path), core=NO_CORE)
    again = finished_talk.page(lines, finished_talk.read(path), core=NO_CORE)
    assert first == again and [one.notice for one in first.given] == [notice(1), notice(2)]
    assert not path.exists()


def test_a_mark_takes_the_item_off_and_a_mark_given_twice_changes_nothing(tmp_path):
    path = tmp_path / "seen.json"
    lines = [line("proj/a", notice(1)), line("proj/b", notice(2))]
    assert finished_talk.marked({notice(1): "proj/a"}, finished_talk.TERMINAL,
                                by="lead", at=AT, path=path) == {
        notice(1): {"at": AT, "by": "lead", "route": "terminal"}}
    again = finished_talk.marked({notice(1): "proj/a"}, finished_talk.CONNECTOR,
                                 by="connector", at=LATER, path=path)
    assert again == {notice(1): {"at": AT, "by": "lead", "route": "terminal"}}
    got = finished_talk.page(lines, finished_talk.read(path), core=NO_CORE)
    assert [one.notice for one in got.given] == [notice(2)]


def test_the_marks_persist_in_the_file_after_a_restart(tmp_path):
    path = tmp_path / "seen.json"
    finished_talk.marked({notice(1): "proj/a"}, finished_talk.CONNECTOR, by="connector",
                         at=AT, path=path)
    # A new process reads only the file.
    read = subprocess.run(
        [sys.executable, "-c", "import json, sys; print(json.dumps(json.load(open("
         "sys.argv[1], encoding='utf-8'))['notices']))", str(path)],
        capture_output=True, text=True, check=True, timeout=60)
    assert json.loads(read.stdout) == {notice(1): {
        "round": "proj/a", "seen": {"at": AT, "by": "connector", "route": "connector"}}}
    assert finished_talk.seen_of(finished_talk.read(path), notice(1))["at"] == AT


def test_a_store_that_does_not_read_marks_nothing(tmp_path):
    path = tmp_path / "seen.json"
    path.write_text("not json", encoding="utf-8")
    with pytest.raises(finished_talk.StoreError):
        finished_talk.marked({notice(1): "proj/a"}, finished_talk.TERMINAL, by="lead",
                             path=path)
    assert path.read_text(encoding="utf-8") == "not json"
    with pytest.raises(finished_talk.StoreError):
        finished_talk.read(path)


def test_two_clients_marking_at_once_both_land_once(tmp_path):
    path = tmp_path / "seen.json"
    go = threading.Barrier(2)
    answers = []

    def client(n: int) -> None:
        go.wait()
        answers.append(finished_talk.marked(
            {notice(1): "proj/a", notice(2 + n): "proj/b"}, finished_talk.ROUTES[n],
            by=f"client-{n}", path=path))

    threads = [threading.Thread(target=client, args=(n,)) for n in range(2)]
    for one in threads:
        one.start()
    for one in threads:
        one.join(20)
    assert len(answers) == 2
    # Both answers give the one mark of the item they shared: the first stands.
    assert answers[0][notice(1)] == answers[1][notice(1)]
    assert set(finished_talk.read(path)) == {notice(1), notice(2), notice(3)}


HOLD = """
import sys
from moxi import files
with files.lock(sys.argv[1], timeout_s=10):
    print("held", flush=True)
    sys.stdin.readline()
"""


@pytest.fixture
def held_lock():
    """`held_lock(store)`: another process holds `store`'s lock until the test ends."""
    holders = []

    def hold(store):
        store.parent.mkdir(parents=True, exist_ok=True)
        holder = subprocess.Popen([sys.executable, "-c", HOLD,
                                   str(store.with_name(store.name + ".lock"))],
                                  stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
        holders.append(holder)
        assert holder.stdout.readline().strip() == "held"
        return holder

    yield hold
    for one in holders:
        one.stdin.close()
        one.wait(20)


def test_a_lock_another_process_holds_past_the_bound_marks_nothing(tmp_path, held_lock):
    path = tmp_path / "seen.json"
    held_lock(path)
    started = time.monotonic()
    with pytest.raises(finished_talk.Busy):
        finished_talk.marked({notice(1): "proj/a"}, finished_talk.TERMINAL, by="lead",
                             path=path, wait_s=0.3)
    assert time.monotonic() - started < 10
    assert not path.exists()


# -- one answer's items ------------------------------------------------------------------

def test_more_than_ten_items_give_ten_and_count_the_rest():
    lines = [line(f"proj/r{n:02d}", notice(n), ready=f"2026-12-{n:02d}T00:00:00Z")
             for n in range(1, 14)]
    got = finished_talk.page(list(reversed(lines)), {}, core=NO_CORE)
    assert [one.name for one in got.given] == [f"proj/r{n:02d}" for n in range(1, 11)]
    assert (got.more, got.held) == (3, 0)
    # Once the ten are marked seen, the next read gives the rest.
    seen = {notice(n): {"seen": {"at": AT, "by": "x", "route": "terminal"}}
            for n in range(1, 11)}
    rest = finished_talk.page(lines, seen, core=NO_CORE)
    assert [one.name for one in rest.given] == ["proj/r11", "proj/r12", "proj/r13"]
    assert rest.more == 0


def test_an_older_item_comes_after_the_current_ones():
    old = line("proj/h1", notice(11), also=True, ready="2026-11-01T00:00:00Z")
    current = [line(f"proj/r{n}", notice(n), ready=f"2026-12-0{n}T00:00:00Z")
               for n in range(1, 4)]
    got = finished_talk.page([old, *current], {}, core=NO_CORE)
    assert [one.name for one in got.given] == ["proj/r1", "proj/r2", "proj/r3", "proj/h1"]
    assert got.given[-1].text.startswith(f"{finished_talk.ALSO}: proj/h1: ")
    assert got.given[-1].also


def test_an_unsafe_redacted_or_oversized_item_is_held_back_and_counted():
    lines = [line("proj/a", notice(1), text="x" * finished_talk.BULLET_MOST),
             line("proj/b", notice(2), text="bad\x1bline"),
             line("proj/c", notice(3), text="a secret here"),
             line("proj/d", notice(4)),
             line("proj/e", notice(5))]
    got = finished_talk.page(lines, {}, core=NO_CORE,
                             check=lambda text: None if "secret" in text else text)
    assert [one.name for one in got.given] == ["proj/d", "proj/e"]
    assert got.held == 3


def test_a_seen_item_is_skipped_and_one_with_no_notice_is_never_given():
    lines = [line("proj/a", notice(1)), line("proj/b", notice(2)),
             finished.Line(name="proj/c", text=SAYS, ready=AT)]
    notices = {notice(1): {"round": "proj/a", "seen": {
        "at": AT, "by": "lead", "route": "terminal"}}}
    got = finished_talk.page(lines, notices, core=NO_CORE)
    assert [one.name for one in got.given] == ["proj/b"]


# -- the item's switch words -------------------------------------------------------------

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


@pytest.mark.parametrize(("how", "local"), [
    ("moxi config rounds set a.b true", False),
    ("moxi rounds rule proj/a N1=on --record PTR", False),
    ('set it in "/home/you/.config/x.toml"', True),
    ("set it in '/home/you/.config/x.toml'", True),
    ("edit --file=/etc/moxi/x", True),
    ("path=/home/you/x", True),
    ("see (~/notes/x)", True),
    ("copy $HOME/.config/x", True),
    ("copy ${HOME}/x", True),
    ("open %USERPROFILE%\\x", True),
    ("C:\\Users\\you\\x", True),
    ("D:/work/x", True),
    ("run 'x' in /srv/x", True),
    ("run ./tools/x", True),
    ("run ../x", True),
    ("/opt/x", True),
])
def test_a_how_naming_a_local_path_anywhere_points_to_the_list(how, local):
    said = finished_talk.bullet_text(
        line("proj/a", notice(1), open_=[("N1", body(answer="on", how=how))]),
        core=NO_CORE)
    assert (how not in said) is local
    assert ("moxi rounds list --waiting gives the exact command" in said) is local
    # The terminal, on the machine itself, gives the command as it is.
    [action] = finished_talk.actions(
        line("proj/a", notice(1), open_=[("N1", body(answer="on", how=how))]),
        core=NO_CORE)
    assert f"(how: {how})" in action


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


# -- the terminal ------------------------------------------------------------------------

@pytest.fixture
def landed(ready, capsys):  # noqa: F811
    """`test_finish`'s round, finished after the project's first use: one round ready.
    Its notice ID."""
    from moxi_rounds import finishing

    run(capsys)
    finishing.finish(ROUND, "B1", by="coder")
    [found] = json.loads(run(capsys, "--json"))["lines"]
    return found["notice"]


def run(capsys, *argv: str, code: int | None = 0) -> str:
    """`moxi rounds finished ARGV`'s output; `code` None for any failing exit."""
    from moxi_rounds.cli import main

    capsys.readouterr()
    exit_code = main(["finished", *argv])
    assert exit_code != 0 if code is None else exit_code == code
    return capsys.readouterr().out


def test_the_terminal_lists_the_unseen_and_only_a_mark_takes_one_off(landed, capsys):
    plain = run(capsys)
    assert f"  {ROUND}: " in plain and f"notice {landed}" in plain
    # Reading again, plain or as JSON, marks nothing.
    assert run(capsys) == plain
    [item] = json.loads(run(capsys, "proj-a", "--json"))["lines"]
    assert (item["notice"], item["seen"], item["actions"]) == (landed, None, [])
    assert finished_talk.read() == {}
    assert run(capsys, "--ack", landed).startswith(
        f"{landed}: seen (marked by ")
    assert run(capsys).startswith("finished, ready to use:\n  none\n")
    assert json.loads(run(capsys, "--json"))["lines"] == []
    seen = run(capsys, "--told")
    assert seen.startswith("finished and seen:\n") and f"notice {landed}" in seen
    assert "in the terminal" in seen
    [item] = json.loads(run(capsys, "--told", "--json"))["lines"]
    assert item["seen"]["route"] == "terminal"


def test_the_terminal_marks_several_and_refuses_an_unknown_id_with_nothing_marked(
        landed, capsys):
    run(capsys, "--ack", landed, "fin-0000000000", code=2)
    run(capsys, "--ack", "N1", code=2)
    run(capsys, "--ack", landed, "--json", code=2)
    assert finished_talk.read() == {}
    first = run(capsys, "--ack", landed)
    # A mark given twice changes nothing.
    assert run(capsys, "--ack", landed, landed) == first
    assert len(finished_talk.read()) == 1


def test_the_terminal_says_what_a_switch_needs(ready, capsys):  # noqa: F811
    from moxi_rounds import finishing

    run(capsys)
    switches.record(ROUND, what="the board", how='set it in "/home/you/x.toml"',
                    needs="lead", stage="B1", by="lead", pick="on", core=NO_CORE)
    finishing.finish(ROUND, "B1", by="coder")
    plain = run(capsys)
    assert "    switch: N1 the board is off and waits for your answer, on or off " in plain
    [item] = json.loads(run(capsys, "--json"))["lines"]
    assert item["actions"] and item["actions"][0].startswith("N1 the board is off")


def test_a_lock_held_elsewhere_is_said_and_marks_nothing(landed, capsys, held_lock,
                                                        monkeypatch):
    monkeypatch.setattr(finished_talk, "WAIT_S", 0.3)
    held_lock(finished_talk.store_path())
    run(capsys, "--ack", landed, code=None)
    assert not finished_talk.store_path().exists()


def test_a_seen_line_does_not_change(landed, capsys):
    from moxi_rounds.cli import main

    run(capsys, "--ack", landed)
    assert main(["finished", ROUND, "--line", "Another sentence."]) != 0
    [item] = json.loads(run(capsys, "--told", "--json"))["lines"]
    assert item["text"] != "Another sentence."


def test_a_line_not_seen_still_changes_and_is_read_fresh(landed, capsys):
    from moxi_rounds.cli import main

    assert main(["finished", ROUND, "--line", SAYS]) == 0
    assert f"  {ROUND}: {SAYS}\n" in run(capsys)


# -- the connector -----------------------------------------------------------------------

class Ctx:
    """A connector call's context: its log fields."""

    def __init__(self):
        self.fields = {}

    def log(self, **fields):
        self.fields.update(fields)

    def after_answer(self, fn):
        raise AssertionError("finished_rounds marks nothing after its answer")


TOKEN = "ghp_" + "A1b2C3d4" * 4 + "Z9y8"


@pytest.fixture
def host(monkeypatch):
    """The connector's interface, and `finished.listed` giving four ready lines."""
    from moxi import modules

    found = modules.load("connector", interface=8)
    if not found.ok:
        pytest.skip(f"the connector module is not installed: {found.reason}")
    quoted = body(answer="on", how='set it in "/home/you/.config/x.toml"')
    ready_now = finished.Listed(project=None, lines=(
        line("proj-a/one", notice(1), ready="2026-12-01T00:00:00Z"),
        line("proj-a/two", notice(2), ready="2026-12-02T00:00:00Z",
             text=f"The key {TOKEN} works now."),
        line("proj-a/three", notice(3), ready="2026-12-03T00:00:00Z",
             text="The board shows batches.", open_=[("N1", quoted)]),
        line("proj-a/old", notice(4), ready="2026-11-01T00:00:00Z", also=True)))
    monkeypatch.setattr(finished, "listed", lambda *_a, **_kw: ready_now)
    return found.api


def provider_of(api, **kw):
    from moxi_rounds import connector

    made = connector.Questions(api, items=lambda: {"open": [], "decisions": [],
                                                   "waits": 0, "jobs": [],
                                                   "unreadable": 0},
                               now=lambda: AT, **kw)
    return made, made.provider()


def tool_of(provider, name):
    return next(one for one in provider.tools if one.name == name)


async def _call(provider, args=None, name="finished_rounds"):
    from connector_kit import check

    tool = tool_of(provider, name)
    ctx = Ctx()
    result = await tool.call(dict(args or {}), ctx)
    check(tool, result)
    return result, ctx


def call(provider, args=None, name="finished_rounds"):
    return asyncio.run(_call(provider, args, name))


def test_the_tool_gives_the_unseen_and_marks_only_the_ids_it_is_given(host):
    _made, provider = provider_of(host)
    result, _ctx = call(provider)
    value = result.structured
    # The line the redaction would change is held back and counted; the switch whose
    # how names a quoted path points to the list, so its item is given.
    assert [one["notice"] for one in value["items"]] == [notice(1), notice(3), notice(4)]
    assert (value["marked"], value["more"], value["held"]) == ([], 0, 1)
    assert result.text.startswith("From Moxi rounds at ")
    assert f"- proj-a/one: {SAYS} [{notice(1)}]" in result.text
    assert "1 more can't be given here; moxi rounds finished in a terminal" in result.text
    assert TOKEN not in result.text and "/home/you" not in result.text
    assert "moxi rounds list --waiting gives the exact command" in value["items"][1]["text"]
    assert value["items"][2]["text"].startswith("Also available: proj-a/old: ")
    # A second read without a mark gives the same items, and nothing is recorded.
    again, _ctx = call(provider)
    assert again.structured["items"] == value["items"]
    assert finished_talk.read() == {}
    # The IDs given are marked first; the answer moves on.
    result, _ctx = call(provider, {"seen": [notice(1), notice(4)]})
    assert result.structured["marked"] == [notice(1), notice(4)]
    assert [one["notice"] for one in result.structured["items"]] == [notice(3)]
    assert finished_talk.seen_of(finished_talk.read(), notice(1))["route"] == "connector"
    result, _ctx = call(provider, {"seen": [notice(3)]})
    assert result.structured["items"] == [] and result.structured["held"] == 1
    assert "Nothing finished waits to be heard." not in result.text


def test_a_mark_in_the_terminal_takes_the_item_off_the_tool_and_back(host):
    _made, provider = provider_of(host)
    finished_talk.mark([notice(1)], by="lead")
    result, _ctx = call(provider)
    assert notice(1) not in [one["notice"] for one in result.structured["items"]]
    call(provider, {"seen": [notice(3)]})
    terminal = finished_talk.with_seen(finished.listed(), finished_talk.read(), seen=False)
    assert [one.notice for one in terminal.lines] == [notice(2), notice(4)]


def test_the_tool_refuses_an_unknown_id_and_marks_nothing(host):
    _made, provider = provider_of(host)
    result, _ctx = call(provider, {"seen": [notice(1), "fin-ffffffffff"]})
    assert result.is_error
    assert finished_talk.read() == {}


def test_without_redaction_the_tool_gives_and_marks_nothing(host):
    from moxi_rounds import connector

    def broken():
        raise connector.Off(connector.NO_SECRETS, "no secrets")

    _made, provider = provider_of(host, secrets=broken)
    result, _ctx = call(provider, {"seen": [notice(1)]})
    assert result.is_error and finished_talk.read() == {}


def test_a_held_lock_is_waited_for_off_the_loop_and_the_answer_says_so(
        host, held_lock, monkeypatch):
    from moxi_rounds import connector

    monkeypatch.setattr(finished_talk, "WAIT_S", 0.5)
    held_lock(finished_talk.store_path())
    _made, provider = provider_of(host)
    ticks = []

    async def both():
        done = asyncio.Event()

        async def tick():
            while not done.is_set():
                ticks.append(time.monotonic())
                await asyncio.sleep(0.02)

        ticking = asyncio.create_task(tick())
        try:
            return await _call(provider, {"seen": [notice(1)]})
        finally:
            done.set()
            await ticking

    result, _ctx = asyncio.run(both())
    assert result.is_error and result.refusal == "busy"
    assert result.text == connector.FINISHED_BUSY
    # The loop kept running while the call waited for the lock.
    assert len(ticks) >= 5
    assert not finished_talk.store_path().exists()


def test_the_tool_says_when_to_call_it_and_when_to_mark():
    from moxi_rounds import connector

    said = connector.FINISHED_DESCRIPTION
    assert "only when the user asks" in said and "otherwise leave it alone" in said
    assert "Read the items out" in said
    assert "only after you read it out and the user has gone on" in said
    assert connector.FINISHED_INPUT["properties"]["seen"]["maxItems"] == 10


# -- the routes that say nothing of them -------------------------------------------------

@pytest.fixture
def untouched(monkeypatch):
    """Every call into the finished list's readers, recorded: a route that names no
    finished round makes none."""
    calls = []

    def recording(name, fn):
        def wrapped(*args, **kw):
            calls.append(name)
            return fn(*args, **kw)
        return wrapped

    for module, names in ((finished, ("listed", "of_summaries", "listed_as_text")),
                          (finished_talk, ("read", "page", "mark", "bullet_text"))):
        for name in names:
            monkeypatch.setattr(module, name, recording(name, getattr(module, name)))
    return calls


def test_a_sessions_prompt_start_and_turn_say_nothing_and_read_nothing(landed,
                                                                       untouched):
    from moxi_rounds import listener, listeners

    assert not [row for row in listeners.LISTENERS
                if {"prompt", "turn"} & set(row[0])]
    event = SimpleNamespace(event="start", source="startup", harness="claude",
                            session_id="s-1", env={"MOXI_COMMS_NAME": "lead@home"},
                            cwd=None, own=True, origin="composer", delivery_by=None)
    said = listener.start(event) or ""
    assert landed not in said and "finished" not in said.casefold()
    for other in ("prompt", "turn"):
        assert listener.start(SimpleNamespace(event=other, env={})) is None
    assert untouched == []


def test_a_chats_startup_and_other_answers_say_nothing_and_read_nothing(
        host, untouched):
    _made, provider = provider_of(host)
    reading = _made.read()
    assert not any("finished" in one.casefold() for one in reading.lines)
    assert getattr(provider, "reply_line", None) is None
    assert getattr(provider, "reply_key", None) is None
    for name in ("open_questions", "list_rounds"):
        result, _ctx = call(provider, {}, name)
        assert "fin-" not in result.text and "finished rounds" not in result.text
    assert untouched == []


# -- the existing sends ------------------------------------------------------------------

def test_the_landed_still_off_and_on_sends_are_unchanged(
        ready, write_config, monkeypatch, capsys):  # noqa: F811
    from test_landed import FakeComms

    from moxi_rounds import finishing, telling

    comms = FakeComms()
    monkeypatch.setattr(telling, "comms_api", lambda: comms)
    write_config(f"[projects.proj-a]\ncheck = {{ command = {json.dumps(CHECK)} }}\n"
                 'landed_to = ["claude-app"]\n')
    for what in ("a row", "a unit"):
        switches.record(ROUND, what=what, how="do it", needs="lead", stage="B1",
                        by="lead", core=NO_CORE)
    finishing.finish(ROUND, "B1", by="coder")
    [landed_line] = comms.to("claude-app")
    assert landed_line.startswith(f"Landed, still off: {ROUND} B1 is on main (")
    switches.mark(ROUND, "N1", by="lead", record="https://example.test/on", core=NO_CORE)
    switches.mark(ROUND, "N2", by="lead", record="https://example.test/on", core=NO_CORE)
    assert [text for text in comms.to("claude-app") if text.startswith("On: ")] == [
        f"On: {ROUND} B1, N1 N2 done."]
    sent = len(comms.calls)
    # Neither the list nor a mark sends anything through comms.
    [item] = json.loads(run(capsys, "--json"))["lines"]
    run(capsys, "--ack", item["notice"])
    assert len(comms.calls) == sent
