"""The endpoint core and its turn ledger, driven by the fake harness, through the public
API over the socket."""

from __future__ import annotations

import json
import os
import stat
import subprocess
import sys
import textwrap
import threading
import time
from types import SimpleNamespace

import pytest

from moxi_dev.testing import PROC_WAIT_S
import moxi_turns as turns
from conftest import bare, write_config
from fake_harness import FakeHarness
from moxi_turns import listeners, procs, protocol
from moxi_turns import endpoint as endpoint_mod
from moxi_turns.endpoint import Endpoint
from moxi_turns.one_home import OtherHome

pytestmark = pytest.mark.skipif(sys.platform == "win32",
                                reason="moxi.ipc's named pipe server comes later")


def idle_start(s, **checks):
    """How a delivery given only if the session is idle starts."""
    return bare(s.deliver("x", only_if_idle=True, **checks).wait_started(1))


def test_a_session_whose_env_moves_turns_config_is_refused_in_this_process(
        turns_env, tmp_path, monkeypatch):
    # The caller's config names one start list, the session's env points at another: the
    # installed listeners, turns' own among them, would read the caller's, so the start
    # is refused.
    row = SimpleNamespace(module="turns", name="turns",
                          load=lambda: SimpleNamespace(LISTENERS=()))
    monkeypatch.setattr(endpoint_mod.modules, "extensions",
                        lambda group: [row] if group == listeners.GROUP else [])
    write_config(turns_env, '[start]\norder = ["callers-entry"]\n')
    session = tmp_path / "session"
    write_config(session, '[start]\norder = ["sessions-entry"]\n')
    env = dict(os.environ, MOXI_TURNS_CONFIG_HOME=str(session / "cfg"))
    with pytest.raises(OtherHome) as caught:
        Endpoint(FakeHarness(), env=env)
    assert caught.value.place == "the config root of turns"
    assert caught.value.session_path == str(session / "cfg")
    assert "start the whole process with the session's environment" in str(caught.value)
    assert Endpoint(FakeHarness()).registry.order == ("callers-entry",)


@pytest.fixture
def installed_row(monkeypatch):
    """One installed listener row, of a module named `demo`; `imported` counts its
    loads."""
    row = SimpleNamespace(module="demo", name="demo", imported=0)

    def load():
        row.imported += 1
        return SimpleNamespace(LISTENERS=())

    row.load = load
    monkeypatch.setattr(endpoint_mod.modules, "extensions",
                        lambda group: [row] if group == listeners.GROUP else [])
    return row


@pytest.mark.parametrize("variable, place", [
    ("MOXI_HOME", "the cache root of the core"),
    ("MOXI_DEMO_CACHE_HOME", "the cache root of demo"),
    ("MOXI_DEMO_CONFIG_HOME", "the config root of demo"),
    ("MOXI_DEMO_DATA_HOME", "the data root of demo"),
    ("MOXI_DEMO_RUNTIME_DIR", "the runtime root of demo"),
    ("MOXI_DEMO_STATE_HOME", "the state root of demo"),
])
def test_another_moxi_place_refuses_before_a_listener_is_imported(
        turns_env, tmp_path, installed_row, variable, place):
    other = str(tmp_path / "elsewhere")
    with pytest.raises(OtherHome) as caught:
        Endpoint(FakeHarness(), env={**os.environ, variable: other})
    assert installed_row.imported == 0
    assert caught.value.place == place and caught.value.process_path != other
    assert caught.value.session_path.startswith(other)
    assert caught.value.exit_code == 2


def test_the_same_places_or_a_registry_of_its_own_start(turns_env, tmp_path,
                                                        installed_row):
    Endpoint(FakeHarness(), env=dict(os.environ))
    assert installed_row.imported == 1
    other = {**os.environ, "MOXI_DEMO_STATE_HOME": str(tmp_path / "elsewhere")}
    Endpoint(FakeHarness(), env=other, registry=listeners.Registry())
    assert installed_row.imported == 1


def test_a_difference_outside_moxis_places_starts(turns_env, tmp_path, installed_row):
    env = {**os.environ, "CLAUDE_CONFIG_DIR": str(tmp_path / "account"),
           "CODEX_HOME": str(tmp_path / "codex")}
    Endpoint(FakeHarness(), env=env)
    assert installed_row.imported == 1


#: Turns' hosts: each takes the core's upgrade answer out before its own code runs.
HOSTS = ("moxi-turns-acp-host", "moxi-turns-claude-host", "moxi-turns-codex-host",
         "moxi-turns-endpoint", "moxi-turns-opencode-host")


@pytest.mark.parametrize("name", HOSTS)
def test_a_hosts_child_does_not_get_the_upgrade_answer(tmp_path, name):
    # The host stops on a flag it doesn't know, before it starts anything; the child it
    # would start after that point inherits the process's environment.
    child = "import os; print(os.environ.get('MOXI_CHECKOUT_STORE_UPGRADE', 'absent'))"
    file = tmp_path / "entry.py"
    file.write_text(textwrap.dedent(f"""
        import subprocess, sys
        from importlib.metadata import entry_points
        found = [e for e in entry_points(group='console_scripts') if e.name == {name!r}]
        if not found:
            print('not installed')
            raise SystemExit(0)
        run = found[0].load()
        sys.argv = [{name!r}, '--no-such-flag']
        try:
            run()
        except SystemExit:
            pass
        sys.stdout.flush()
        subprocess.run([sys.executable, '-c', {child!r}], check=True)
    """))
    env = {**os.environ, "MOXI_CHECKOUT_STORE_UPGRADE": "1"}
    done = subprocess.run([sys.executable, str(file)], env=env, text=True,
                          capture_output=True, timeout=PROC_WAIT_S)
    assert done.returncode == 0, done.stderr
    if done.stdout.strip() == "not installed":
        pytest.skip(f"{name} is not installed")
    assert done.stdout.splitlines()[-1] == "absent"


def test_find_by_session_id_and_by_pid(make_endpoint):
    ep, fake = make_endpoint()
    s = turns.find(session_id="s-1")
    assert s is not None and s.harness == "fake" and s.pid == os.getpid()
    assert s.capabilities == frozenset({"deliver", "only-if-idle", "steer", "stop-handler",
                                        "clear", "exit", "compact", "agents",
                                        "stop-shells", "keep"})
    assert s.endpoint_pid == os.getpid() and s.address == ep.address
    assert turns.find(pid=os.getpid()).dir == ep.dir
    assert turns.find(session_id="nobody") is None
    assert [x.dir for x in turns.sessions()] == [ep.dir]


def test_the_session_answer_carries_the_cache_report_keys_that_are_set(make_endpoint):
    ep, fake = make_endpoint()
    assert "cache_source" not in ep.session() and "agent_model" not in ep.session()
    fake.cache_source = "/data/opencode.db"
    fake.agent_model = None
    s = turns.find(session_id="s-1")
    answer = ep.session()
    assert answer["cache_source"] == "/data/opencode.db" and "agent_model" not in answer
    fake.agent_model = {"agent": "build", "model": "prov/m"}
    s.refresh()
    assert (s.cache_source, s.agent_model) == ("/data/opencode.db",
                                               {"agent": "build", "model": "prov/m"})


def test_the_session_answer_names_the_store_only_when_the_harness_has_one(make_endpoint):
    ep, fake = make_endpoint()
    assert "cache_store" not in ep.session()
    fake.cache_store = None
    assert "cache_store" not in ep.session()
    fake.cache_store = "opencode-2"
    s = turns.find(session_id="s-1")
    assert ep.session()["cache_store"] == "opencode-2"
    assert s.info["cache_store"] == "opencode-2"


def test_the_session_answer_names_the_agents_version_only_when_it_has_one(make_endpoint):
    ep, fake = make_endpoint()
    assert "agent_version" not in ep.session()
    fake.agent_version = None
    assert "agent_version" not in ep.session()
    fake.agent_version = "2.7.0"
    s = turns.find(session_id="s-1")
    assert s.info["agent_version"] == "2.7.0"


def test_find_by_pid_walks_up_from_a_process_under_the_harness(make_endpoint):
    class Tree:
        def ancestry(self, pid):
            yield from (pid, 4242, os.getpid(), 1)

    ep, _ = make_endpoint()
    assert turns.find(pid=999999, proc=Tree()).dir == ep.dir


def test_find_by_harness_pid_matches_only_that_process(make_endpoint):
    class Tree:
        def ancestry(self, pid):
            yield from (pid, 4242, 1)

    ancestor, _ = make_endpoint(FakeHarness(pid=4242), session_id="ancestor")
    assert turns.find(pid=999999, proc=Tree()).dir == ancestor.dir
    assert turns.find(harness_pid=999999) is None
    with pytest.raises(TimeoutError):
        turns.wait_ready(harness_pid=999999, timeout_s=0.05)

    own, _ = make_endpoint(FakeHarness(pid=999999), session_id="own")
    assert turns.find(harness_pid=999999).dir == own.dir
    own.ready("startup", "own")
    assert turns.wait_ready(harness_pid=999999, timeout_s=1).dir == own.dir


def test_find_by_descendant_pid_walks_down_to_the_nearest_harness(make_endpoint):
    class Tree:
        parents = {7000: 5000, 5000: 4000, 4000: 3000, 6000: 2000, 2000: 1000}

        def ancestry(self, pid):
            while pid:
                yield pid
                pid = self.parents.get(pid, 0)

    ancestor, _ = make_endpoint(FakeHarness(pid=1000), session_id="ancestor")
    sibling, _ = make_endpoint(FakeHarness(pid=6000), session_id="sibling")
    host, _ = make_endpoint(FakeHarness(pid=5000), session_id="host")
    later_child, _ = make_endpoint(FakeHarness(pid=7000), session_id="later-child")
    host.ready("startup", "host")
    later_child.ready("startup", "later-child")

    found = turns.find(descendant_of_pid=3000, proc=Tree())
    assert found.dir == host.dir
    assert found.dir not in {ancestor.dir, sibling.dir, later_child.dir}
    found.close()
    assert turns.wait_ready(descendant_of_pid=3000, timeout_s=1,
                            proc=Tree()).dir == host.dir


def test_find_by_pid_walks_up_from_a_real_child_through_the_cores_parent(make_endpoint):
    import subprocess

    ep, _ = make_endpoint()
    child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)"])
    try:
        assert list(procs.DEFAULT.ancestry(child.pid))[:2] == [child.pid, os.getpid()]
        assert turns.find(pid=child.pid).dir == ep.dir
    finally:
        child.kill()
        child.wait()


def test_dir_and_hello(make_endpoint):
    ep, _ = make_endpoint()
    assert stat.S_IMODE(ep.dir.stat().st_mode) == 0o700
    assert ep.dir.name == f"fake-{ep.nonce}" and ep.dir.parent.name == "v2"
    hello = json.loads(ep.hello_path.read_text())
    assert hello["session_id"] == "s-1" and hello["protocol"] == 2
    assert hello["address"] == ep.address
    assert {"harness", "pid", "endpoint_pid", "earlier", "cwd", "endpoint_version",
            "mod_version"} <= set(hello)


def test_a_clear_keeps_the_endpoint_and_hello_follows_the_id(make_endpoint):
    ep, _ = make_endpoint()
    ep.ready("clear", "s-2")
    assert json.loads(ep.hello_path.read_text())["session_id"] == "s-2"
    assert turns.find(session_id="s-1").session_id == "s-2"     # an earlier id still finds it
    assert turns.find(session_id="s-2").dir == ep.dir


def test_a_dead_dir_is_swept_and_a_starting_one_is_not(make_endpoint, turns_env):
    ep, _ = make_endpoint()
    dead = ep.dir.parent / "fake-dead"
    dead.mkdir()
    (dead / "hello.json").write_text(json.dumps({
        "address": protocol.address("fake-dead"), "protocol": 2, "harness": "fake",
        "pid": os.getpid(), "session_id": "s-1", "started": 9e12}))
    starting = ep.dir.parent / "fake-starting"
    starting.mkdir()
    assert turns.find(session_id="s-1").dir == ep.dir
    assert not dead.exists() and starting.exists()


def test_start_runs_and_ends_with_the_outcome(make_endpoint):
    ep, fake = make_endpoint()
    s = turns.find(session_id="s-1")
    d = s.deliver("hello", only_if_idle=True)
    assert bare(d.wait_started(2)) == turns.Started("t1")
    assert fake.submitted[0].text == "hello"
    with pytest.raises(TimeoutError):
        d.wait_ended(0.05)
    fake.end_turn("answer")
    assert bare(d.wait_ended(2)) == turns.Ended("t1", "answer")
    f = s.facts()
    assert (f.session_id, f.turn_number, f.turn_open, f.stale) == ("s-1", 1, False, False)


@pytest.mark.parametrize("outcome", ["aborted", "error", "refusal"])
def test_esc_and_errors_are_outcomes(make_endpoint, outcome):
    ep, fake = make_endpoint()
    d = turns.find(session_id="s-1").deliver("x", only_if_idle=True)
    d.wait_started(1)                       # the worker hands it over after the answer
    fake.end_turn(outcome)
    assert bare(d.wait_ended(2)) == turns.Ended("t1", outcome)


def test_start_refusals(make_endpoint):
    ep, fake = make_endpoint()
    s = turns.find(session_id="s-1")
    fake.start_turn()
    assert idle_start(s) == turns.Refused("busy-turn")
    fake.end_turn()
    assert idle_start(s, if_turn_number=0) == turns.Refused("stale-turn")
    fake.draft = True
    assert idle_start(s, refuse_draft=True) == turns.Refused("draft")
    fake.draft, fake.live_agents = False, 1
    assert idle_start(s, refuse_agents=True) == turns.Refused("busy-agents")
    fake.live_fails = True
    assert idle_start(s, refuse_draft=True) == turns.Refused("draft")
    fake.live_fails, fake.live_agents = False, 0
    d = s.deliver("x", only_if_idle=True, if_turn_number=1, refuse_draft=True, refuse_agents=True)
    assert bare(d.wait_started(1)) == turns.Started("t2")


def test_an_unreadable_subagent_list_is_unknown_and_counts_as_busy(make_endpoint):
    # An unknown subagent count never reads as 0.
    env = dict(os.environ, MOXI_TURNS_COMMANDS="clear")
    ep, fake = make_endpoint(env=env)
    s = turns.find(session_id="s-1")
    fake.live_agents = None
    assert s.facts().agents is None
    assert idle_start(s, refuse_agents=True) == turns.Refused("busy-agents")
    assert s.command("clear") == turns.Refused("busy-agents")
    fake.live_fails = True
    f = s.facts()
    assert f.agents is None and f.draft is True
    assert f.box is None and f.live_error == "failed"


def test_the_facts_tell_a_draft_from_a_box_not_read_and_say_why_a_live_read_did_not(
        make_endpoint):
    ep, fake = make_endpoint()
    s = turns.find(session_id="s-1")
    f = s.facts()
    assert (f.draft, f.box, f.live_error) == (False, "empty", None)
    fake.draft = True
    f = s.facts()
    assert (f.draft, f.box, f.live_error) == (True, "draft", None)
    fake.draft, fake.box_fails = False, True
    f = s.facts()
    assert (f.draft, f.box, f.live_error) == (True, None, None)
    fake.box_fails, fake.live_wait_s, fake.live_delay_s = False, 0.2, 1.0
    f = s.facts()
    assert (f.draft, f.box, f.agents, f.live_error) == (True, None, None, "timeout")
    # The watch's first facts say it too.
    with s.watch() as watch:
        assert watch.facts.live_error == "timeout"


def test_the_facts_keep_when_the_last_turn_ended(make_endpoint):
    ep, fake = make_endpoint()
    s = turns.find(session_id="s-1")
    assert s.facts().ended_at is None
    fake.start_turn()
    assert s.facts().ended_at is None
    before = time.time()
    fake.end_turn()
    ended = s.facts().ended_at
    assert before <= ended <= time.time()
    fake.start_turn()
    f = s.facts()
    assert f.turn_open and f.ended_at == ended
    fake.end_turn()
    assert s.facts().ended_at >= ended
    ep.ready("clear", "s-2")
    f = s.facts()
    assert f.session_id == "s-2" and f.ended_at is None


def test_a_turn_typed_between_the_submit_and_the_entry_refuses_the_start(make_endpoint):
    ep, fake = make_endpoint(FakeHarness(auto=False))
    s = turns.find(session_id="s-1")
    d = s.deliver("x", only_if_idle=True, if_turn_number=0)
    fake.start_turn()                       # the person types first
    fake.end_turn()
    assert fake.enter(fake.handed(1)[0]) == "stale-turn"
    assert bare(d.wait_started(1)) == turns.Refused("stale-turn")
    assert bare(d.wait_ended(1)) == turns.Refused("stale-turn")


def test_a_start_whose_checks_fail_where_it_takes_effect_is_refused(make_endpoint):
    ep, fake = make_endpoint(FakeHarness(auto=False))
    d = turns.find(session_id="s-1").deliver("x", only_if_idle=True, refuse_draft=True)
    fake.draft = True
    assert fake.enter(fake.handed(1)[0]) == "draft"
    assert bare(d.wait_started(1)) == turns.Refused("draft")


def test_deliver_waits_for_the_running_turn_and_two_are_two_turns(make_endpoint):
    ep, fake = make_endpoint()
    s = turns.find(session_id="s-1")
    fake.start_turn()                        # the person's turn
    a, b = s.deliver("a"), s.deliver("b")
    with pytest.raises(TimeoutError):
        a.wait_started(0.05)
    assert fake.submitted == []
    fake.end_turn()
    assert bare(a.wait_started(1)) == turns.Started("t2")
    assert [x.text for x in fake.submitted] == ["a"]
    fake.end_turn()
    assert bare(a.wait_ended(1)) == turns.Ended("t2", "answer")
    assert bare(b.wait_started(1)) == turns.Started("t3")
    fake.end_turn("aborted")
    assert bare(b.wait_ended(1)) == turns.Ended("t3", "aborted")
    # A start is refused while a delivery is held.
    fake.start_turn()
    s.deliver("c")
    assert idle_start(s) == turns.Refused("busy-turn")


def test_a_deliverys_end_carries_the_turns_final_text(make_endpoint):
    ep, fake = make_endpoint()
    s = turns.find(session_id="s-1")
    d = s.deliver("a")
    assert bare(d.wait_started(1)) == turns.Started("t1")
    st = s.steer("b")
    st.wait_started(1)
    fake.end_turn(answer="NOTHING")
    assert bare(d.wait_ended(1)) == turns.Ended("t1", "answer", answer="NOTHING")
    assert bare(st.wait_ended(1)).answer == "NOTHING"
    e = s.deliver("c")
    e.wait_started(1)
    fake.end_turn()                           # a harness that gives no final text
    assert bare(e.wait_ended(1)).answer is None


def test_steer(make_endpoint):
    ep, fake = make_endpoint()
    s = turns.find(session_id="s-1")
    assert bare(s.steer("x").wait_started(1)) == turns.Refused("idle")
    turn = fake.start_turn()
    d = s.steer("now")
    assert bare(d.wait_started(1)) == turns.Started(turn)
    assert [x.text for x in fake.appended] == ["now"]
    fake.end_turn()
    assert bare(d.wait_ended(1)) == turns.Ended(turn, "answer")


def test_a_deliverys_by_and_senders_reach_the_adapter_and_its_prompt_event(make_endpoint):
    events = []

    def answer(event):
        events.append(event)

    row = listeners.Listener("sample", frozenset({"prompt"}), "sample.module:answer",
                             _fn=answer)
    ep, fake = make_endpoint(registry=listeners.Registry((row,)))
    s = turns.find(session_id="s-1")
    d = s.deliver("digest", by="comms", senders=["ann", "subconscious"])
    d.wait_started(1)
    assert (fake.submitted[-1].by, fake.submitted[-1].senders) == (
        "comms", ("ann", "subconscious"))
    ep.prompt("digest", None, delivery_id=d.id, opens=True)
    ep.prompt("typed", "composer")                 # the turn is open: it joins it
    st = s.steer("more", by="memory")
    st.wait_started(1)
    assert (fake.appended[-1].by, fake.appended[-1].senders) == ("memory", ())
    ep.prompt("more", None, delivery_id=st.id)
    fake.end_turn()
    ep.prompt("next", "composer")                  # no turn open: it opens one
    assert [(e.text, e.origin, e.own, e.delivery_by, e.delivery_senders, e.opens)
            for e in events] == [
        ("digest", None, False, "comms", ("ann", "subconscious"), True),
        ("typed", "composer", True, None, None, False),
        ("more", None, False, "memory", (), False),
        ("next", "composer", True, None, None, True)]
    with pytest.raises(ValueError):
        s.deliver("x", senders="ann")
    with pytest.raises(ValueError):
        s.steer("x", by="")


def test_a_prompt_listener_hears_a_delivery_as_sent(make_endpoint):
    events = []

    def answer(event):
        events.append(event)

    row = listeners.Listener("sample", frozenset({"prompt"}), "sample.module:answer",
                             _fn=answer)
    ep, fake = make_endpoint(registry=listeners.Registry((row,)))
    s = turns.find(session_id="s-1")
    d = s.deliver("/words go", by="page")
    d.wait_started(1)
    ep.prompt("Message from page:\n\n/words go", None, delivery_id=d.id, opens=True)
    assert [e.text for e in events] == ["/words go"]


def test_what_the_session_lacks_is_an_error_and_gone_is_refused(make_endpoint):
    ep, fake = make_endpoint(FakeHarness(can=("deliver", "only-if-idle")))
    s = turns.find(session_id="s-1")
    fake.start_turn()
    for call in (lambda: s.steer("x"), lambda: s.command("clear")):
        with pytest.raises(turns.TurnsError) as caught:
            call()
        assert caught.value.code == 1002
    assert caught.value.data == {"capability": "clear"}
    with pytest.raises(ValueError):
        s.command("reboot")
    d = s.deliver("held")                        # held to the turn's end
    ep.stop("the session ended")
    assert isinstance(d.wait_ended(1), turns.Lost)      # the endpoint is gone with it
    assert idle_start(s) == turns.Refused("gone")
    assert s.steer("x").wait_started(1) == turns.Refused("gone")
    assert s.command("clear") == turns.Refused("gone")
    for read in (s.facts, s.agents, s.refresh):
        with pytest.raises(turns.TurnsError):
            read()
    assert turns.find(session_id="s-1") is None


def test_an_open_delivery_answers_lost_when_the_endpoint_goes(make_endpoint):
    ep, fake = make_endpoint()
    d = turns.find(session_id="s-1").deliver("x", only_if_idle=True)
    assert bare(d.wait_started(1)) == turns.Started("t1")
    waiter = []
    t = threading.Thread(target=lambda: waiter.append(d.wait_ended(None)))
    t.start()
    time.sleep(0.1)
    ep.on_gone("a reload")
    t.join(3)
    # The endpoint's reason when its answer is out before the server closes; else the
    # wait's reconnect finds nothing serving, which reads the same `lost`.
    assert len(waiter) == 1 and isinstance(waiter[0], turns.Lost)
    assert waiter[0].reason in ("a reload", "unanswered")


def test_watch_yields_every_turn_event_then_gone(make_endpoint):
    ep, fake = make_endpoint()
    s = turns.find(session_id="s-1")
    events = []
    started = threading.Event()

    w = s.watch()
    assert w.facts.session_id == "s-1" and w.facts.turn is None

    def read():
        for ev in w:
            events.append(ev)
            started.set()

    t = threading.Thread(target=read)
    t.start()
    ep.ready("startup", "s-1")
    fake.start_turn()
    fake.end_turn()
    d = s.deliver("x", only_if_idle=True)
    d.wait_started(1)
    fake.end_turn("error")
    ep.on_gone("bye")
    t.join(3)
    opened = (turns.DeliveryRef(d.id, None, "opened"),)
    assert events == [
        turns.Ready("startup", "s-1"),
        turns.TurnStarted("t1", "s-1", 1),
        turns.TurnEnded("t1", "s-1", 1, "answer"),
        turns.TurnStarted("t2", "s-1", 2, opened),
        turns.TurnEnded("t2", "s-1", 2, "error", opened),
        turns.Gone("bye"),
    ]


def test_an_end_with_no_turn_open_still_reaches_the_watch_with_no_deliveries(
        make_endpoint, caplog):
    # Its start went to another load of the plugin, or a carried turn was ended first.
    ep, fake = make_endpoint()
    s = turns.find(session_id="s-1")
    events = []
    w = s.watch()
    t = threading.Thread(target=lambda: events.extend(w))
    t.start()
    fake.start_turn()
    fake.end_turn()
    with caplog.at_level("WARNING", logger="moxi.turns"):
        ep.turn_ended("t-other", "aborted")
    assert not s.facts().turn_open
    ep.on_gone("bye")
    t.join(3)
    assert events == [
        turns.TurnStarted("t1", "s-1", 1),
        turns.TurnEnded("t1", "s-1", 1, "answer"),
        turns.TurnEnded("t-other", "s-1", 1, "aborted"),
        turns.Gone("bye"),
    ]
    assert "turn t-other ended while no turn was open" in caplog.text


def test_the_turn_number_counts_this_session_and_a_missed_end_closes_as_error(
        make_endpoint):
    ep, fake = make_endpoint()
    s = turns.find(session_id="s-1")
    d = s.deliver("x", only_if_idle=True)
    d.wait_started(1)
    fake.start_turn()                    # a turn start with the last one still open
    assert bare(d.wait_ended(1)) == turns.Ended("t1", "error")
    fake.end_turn()
    assert s.facts().turn_number == 2
    ep.ready("clear", "s-2")
    assert (s.facts().session_id, s.facts().turn_number) == ("s-2", 0)


# -- the stop handler ------------------------------------------------------------------


def test_the_stop_handler_holds_a_stop_open_or_lets_it_end(make_endpoint):
    ep, fake = make_endpoint()
    s = turns.find(session_id="s-1")
    assert ep.on_stop(turns.StopFacts(turn_id="t1")) is None     # no handler
    seen = []
    h = s.handle_stops(
        lambda facts: seen.append(facts) or ("reply first" if len(seen) == 1 else None))
    facts = turns.StopFacts(turn_id="t1", session_id="s-1", stop_hook_active=False,
                            task_types=("shell",), crons=0)
    assert ep.on_stop(facts) == "reply first"
    assert ep.on_stop(facts) is None
    assert seen == [facts, facts]
    with pytest.raises(turns.TurnsError) as caught:
        s.handle_stops(lambda f: None)
    assert caught.value.code == 1003
    h.close()
    assert h.closed
    time.sleep(0.1)
    assert ep.on_stop(facts) is None
    s.handle_stops(lambda f: "again").close()


def test_a_late_or_broken_stop_handler_lets_the_turn_end(make_endpoint, turns_env):
    write_config(turns_env, "[stop_handler]\nwait_ms = 100\n")
    ep, fake = make_endpoint()
    s = turns.find(session_id="s-1")
    h = s.handle_stops(lambda f: time.sleep(0.5) or "too late")
    t0 = time.monotonic()
    assert ep.on_stop(turns.StopFacts()) is None
    assert time.monotonic() - t0 < 0.4
    h.close()
    time.sleep(0.6)

    def broken(facts):
        raise RuntimeError("bug")

    h = s.handle_stops(broken)
    assert ep.on_stop(turns.StopFacts()) is None
    h.close()


# -- session commands ----------------------------------------------------------------


def test_a_command_needs_consent(make_endpoint, turns_env):
    ep, fake = make_endpoint()
    s = turns.find(session_id="s-1")
    assert s.command("clear") == turns.Refused("not-allowed")
    write_config(turns_env, '[commands]\nallow = ["exit"]\n')
    assert s.command("clear") == turns.Refused("not-allowed")
    assert s.command("exit") == turns.Ran(None)


def test_a_launch_stamp_grants_commands(make_endpoint):
    env = dict(os.environ, MOXI_TURNS_COMMANDS="clear,exit")
    ep, fake = make_endpoint(env=env)
    s = turns.find(session_id="s-1")
    r = s.command("clear", if_turn_number=0)
    assert r == turns.Ran("s-2")
    assert s.refresh()["session_id"] == "s-2"
    assert s.command("exit") == turns.Refused("rate")        # one accepted per 60 s


def test_a_command_runs_only_from_an_idle_snapshot(make_endpoint):
    env = dict(os.environ, MOXI_TURNS_COMMANDS="clear")
    ep, fake = make_endpoint(env=env)
    s = turns.find(session_id="s-1")
    fake.start_turn()
    assert s.command("clear") == turns.Refused("busy-turn")
    fake.end_turn()
    assert s.command("clear", if_turn_number=0) == turns.Refused("stale-turn")
    fake.live_agents = 1
    assert s.command("clear") == turns.Refused("busy-agents")
    fake.live_agents, fake.draft = 0, True
    assert s.command("clear") == turns.Refused("draft")
    fake.draft = False
    fake.auto_commands = False
    results = []
    t = threading.Thread(target=lambda: results.append(s.command("clear", timeout_s=3)))
    t.start()
    time.sleep(0.2)
    assert s.command("clear") == turns.Refused("in-flight")
    fake.start_turn()                          # a turn opens before the command takes effect
    fake.run_command(fake.commands[0])
    t.join(3)
    assert results == [turns.Refused("busy-turn")]


def test_a_delivery_the_harness_never_settles_expires_and_frees_the_slot(
        make_endpoint, monkeypatch):
    """A delivery handed to the adapter that is never tied nor refused answers
    `Lost` past the bound, and the endpoint takes the next one."""
    from moxi_turns import endpoint

    monkeypatch.setattr(endpoint, "PENDING_TTL_S", 0.2)
    ep, fake = make_endpoint(FakeHarness(auto=False))
    s = turns.find(session_id="s-1")
    a = s.deliver("a")                               # in flight, never entered
    b = s.deliver("b")                               # held behind it
    assert idle_start(s) == turns.Refused("busy-turn")
    assert [x.text for x in fake.handed(1)] == ["a"]
    lost = a.wait_started(2)
    assert isinstance(lost, turns.Lost) and lost.reason.startswith("expired")
    assert a.wait_ended(1) == lost
    assert [x.text for x in fake.handed(2)] == ["a", "b"]   # the held one went in
    # The adapter's late word about the expired one is refused and changes nothing.
    assert fake.enter(fake.submitted[0]) == "expired"
    assert a.wait_started(1) == lost
    assert fake.enter(fake.submitted[1]) is None
    assert bare(b.wait_started(1)) == turns.Started("t1")
    fake.end_turn()
    assert bare(b.wait_ended(1)) == turns.Ended("t1", "answer")
    # An untied start expires the same way, and a start after it goes in.
    c = s.deliver("c", only_if_idle=True)
    assert isinstance(c.wait_started(2), turns.Lost)
    d = s.deliver("d", only_if_idle=True)
    assert fake.enter(fake.handed(4)[3]) is None
    assert bare(d.wait_started(1)) == turns.Started("t2")


def test_a_command_the_harness_never_settles_expires_and_frees_the_slot(
        make_endpoint, monkeypatch):
    """A command the adapter never settles fails past the bound and frees the
    one command slot; the caller who stopped waiting first got `Failed` already."""
    from moxi_turns import endpoint

    monkeypatch.setattr(endpoint, "COMMAND_RATE_S", 0.0)
    monkeypatch.setattr(endpoint, "PENDING_TTL_S", 0.4)
    env = dict(os.environ, MOXI_TURNS_COMMANDS="clear,exit")
    fake = FakeHarness()
    fake.auto_commands = False
    ep, fake = make_endpoint(fake, env=env)
    s = turns.find(session_id="s-1")
    first = s.command("clear", timeout_s=0.1)          # the caller stops waiting
    assert isinstance(first, turns.Failed)
    assert not first.reason.startswith("expired")
    assert s.command("exit", timeout_s=0.1) == turns.Refused("in-flight")
    pending = ep._commands[fake.commands[0].id]
    deadline = time.monotonic() + PROC_WAIT_S
    while pending.result is None and time.monotonic() < deadline:
        time.sleep(0.02)                             # past the bound: the slot frees
    assert pending.result.reason.startswith("expired")
    # An adapter that comes back late is told the command expired, so it does not run.
    fake.run_command(fake.commands[0])
    assert ep.ledger.session_id == "s-1"
    fake.auto_commands = True
    assert s.command("clear", timeout_s=1) == turns.Ran("s-2")
    # A caller who waits without a bound gets the expiry, not a hang.
    fake.auto_commands = False
    t0 = time.monotonic()
    late = ep.command("exit", timeout=None)
    assert isinstance(late, turns.Failed) and late.reason.startswith("expired")
    assert time.monotonic() - t0 < 2


def _turns_settings(text: str = ""):
    from moxi import config as moxi_config
    from moxi_turns import config as turns_config

    return moxi_config.check_text(turns_config.MODULE, turns_config.schema(), text)


@pytest.mark.parametrize("platform, text, want", [
    ("win32", "", 6.0),
    ("win32", "[listen]\nwait_ms = 2000\n", 2.0),
    ("win32", "[listen]\nwait_ms = 1500\n", 1.5),
    ("win32", "[listen]\nwait_ms = 9000\n", 9.0),
    ("linux", "", 2.0),
    ("darwin", "", 2.0),
    ("linux", "[listen]\nwait_ms = 9000\n", 9.0),
])
def test_the_first_start_text_waits_6_s_on_windows_unless_listen_wait_ms_is_set(
        monkeypatch, platform, text, want):
    monkeypatch.setattr(endpoint_mod, "sys", SimpleNamespace(platform=platform))
    assert endpoint_mod.first_ready_wait_s(_turns_settings(text)) == want


def test_an_endpoint_reads_its_first_start_text_bound_from_its_settings(make_endpoint,
                                                                        turns_env):
    write_config(turns_env, "[listen]\nwait_ms = 1500\n")
    ep, _ = make_endpoint()
    assert ep.listen_wait_s == 1.5 and ep.first_ready_wait_s == 1.5
