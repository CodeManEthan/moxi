"""The prompt-approval guard: a prompt typed to the asking Claude session that says
`approve` and the code records the approval, and nothing else does; and the one read that
decides whether a refusal names this way. Calls are turns' own `ToolCall`, against fake
units and a stand-in for turns' session lookup."""

from __future__ import annotations

import importlib
import sqlite3
import sys
import time
from types import SimpleNamespace

import pytest

import moxi.config
import moxi.modules
import moxi.store
from moxi import modules
from moxi_services import approvals, cli, prompt_approval, rows, state, store

from fake_units import Unit
from services_kit import add, written
from test_approvals import jotter  # noqa: F401 -- a fixture

PY = sys.executable
turns = modules.load("turns").api


@pytest.fixture
def no_modules(monkeypatch):
    """No installed module declares a daemon or timer."""
    monkeypatch.setattr(rows, "module_rows", lambda modules=None: ([], []))


@pytest.fixture
def asked(fake, no_modules, capsys, person, agent, monkeypatch):
    """A timer `nightly`, off, whose turn-on an agent in a Claude session asked for: its
    waiting request. The launch prompt is none."""
    add(**written("nightly", kind="timer", every="30m", enabled=False))
    fake.written["nightly"] = Unit("timer", enabled=False)
    person["answer"] = False
    agent["harness"] = "claude"
    monkeypatch.setattr(prompt_approval, "launch_args", list)
    assert run(capsys, "enable", "nightly")[0] == 3
    request = store.read_ledger().waiting("services/nightly")
    assert request is not None
    return request


def run(capsys, *argv):
    code = cli.main(list(argv))
    out, err = capsys.readouterr()
    return code, out, err


def call(command="moxi services enable nightly", *, prompts=(), agent_id=None,
         harness="claude", tool="Bash", env=None, started=1_700_000_000.0):
    return turns.ToolCall(harness=harness, session_id="s1", agent_id=agent_id, tool=tool,
                          tool_use_id="t1", input={"command": command}, cwd="/work",
                          env=env or {}, prompts=tuple(prompts), turn_started_at=started)


def prompt(text, origin="composer"):
    return turns.Prompt(origin=origin, text=text)


def standing():
    return store.read_ledger().standing("services/nightly")


# --- the declaration and the switch -----------------------------------------------------

def test_the_guard_is_declared_for_claude_s_main_loop_with_the_prompts():
    from moxi_services.guards import GUARDS

    g = next(x for x in GUARDS if x.name == "prompt-approval")
    assert (g.who, g.judge, g.wants, g.on_error, g.switch, g.match_flags) == (
        "main", "moxi_services.prompt_approval:judge", ("prompts",), "deny",
        "prompt_approval.enabled", "i")
    assert g.calls == {"claude": ("Bash", "Monitor", "PowerShell")}
    assert g.problems() == []


def test_the_switch_ships_off_and_the_loader_leaves_the_guard_off():
    assert moxi.config.load("services", state.schema())[prompt_approval.SWITCH] is False
    got = importlib.import_module("moxi_turns.guards").load(on=[])
    assert prompt_approval.GUARD_ID in {f.id for f in got.off}
    assert got.get(prompt_approval.GUARD_ID) is None


def test_the_switch_turns_it_on_in_turns_loader():
    moxi.config.set_value("services", prompt_approval.SWITCH, value=True, by="test")
    loader = importlib.import_module("moxi_turns.guards")
    found = loader.load(on=[]).get(prompt_approval.GUARD_ID)
    assert found is not None and loader.judge_of(found.found) is prompt_approval.judge


@pytest.mark.parametrize("command", [
    "moxi services enable nightly", "MOXI services ENABLE x",
    "moxi services add n --enable -- x",
])
def test_the_pre_filter_passes_every_command_it_may_grant_on(command):
    import re

    assert re.search(prompt_approval.MATCH, command, re.IGNORECASE)


# --- the command ------------------------------------------------------------------------

@pytest.mark.parametrize("command,ids", [
    ("moxi services enable nightly", ["nightly"]),
    ("cd /x && moxi services enable a services/b", ["a", "services/b"]),
    ("/usr/local/bin/moxi services enable a", ["a"]),
    ("moxi services enable a --approved comms:12", []),
    ("moxi services enable a --approved=comms:12", []),
    ("moxi services add n --timer --every 1h --enable -- prog --enable", ["n"]),
    ("moxi services add n --timer --every 1h -- prog --enable", []),
    ("moxi services disable a", []),
    ("echo moxi services enable a", []),
    ("moxi services enable $NAME", []),
])
def test_it_reads_the_rows_a_command_turns_on(command, ids):
    assert list(prompt_approval.turned_on(command)) == ids


# --- what records an approval -----------------------------------------------------------

@pytest.mark.parametrize("origin", ["composer", "bridge"])
@pytest.mark.parametrize("started_by_moxi", [False, True], ids=["by hand", "by Moxi"])
def test_a_typed_yes_with_the_code_records_the_approval_and_the_enable_goes_through(
        asked, capsys, fake, origin, started_by_moxi):
    env = {"MOXI_LAUNCH_ID": "l1"} if started_by_moxi else {}
    said = prompt(f"Yes, approve {asked.code}.", origin)
    assert prompt_approval.judge(call(prompts=[prompt("hello"), said], env=env)) is None
    found = standing()
    assert found is not None and found.digest == asked.digest
    assert (found.way, found.given_by) == ("prompt", prompt_approval.BY_PROMPT)
    assert found.pointer == "s1@2023-11-14T22:13:20Z"
    assert found.block == asked.block
    assert store.read_ledger().waiting("services/nightly") is None
    code, out, err = run(capsys, "enable", "nightly")
    assert code == 0, (out, err)
    assert store.get("nightly").enabled is True
    show = run(capsys, "show", "nightly")[1]
    assert "approved by a prompt in session s1 at" in show


def test_the_add_that_asked_is_approved_the_same_way(asked):
    prompt_approval.judge(call("moxi services add nightly --timer --every 30m --enable -- x",
                               prompts=[prompt(f"approve {asked.code}")]))
    assert standing() is not None


@pytest.mark.parametrize("text", [
    "approve it", "yes", "approve amber", "approve {second} {first}",
])
def test_a_prompt_without_the_code_records_nothing(asked, text):
    first, second = asked.code.split()
    prompt_approval.judge(call(prompts=[prompt(text.format(first=first, second=second))]))
    assert standing() is None and store.read_ledger().waiting("services/nightly")


@pytest.mark.parametrize("text", [
    "don't approve {code}", "disapprove {code}", "approve {code}? no", "never approve {code}",
])
def test_a_negated_prompt_records_nothing(asked, text):
    prompt_approval.judge(call(prompts=[prompt(text.format(code=asked.code))]))
    assert standing() is None


def test_a_page_prompt_records_nothing_though_turns_counts_page_as_own(asked):
    moxi.config.set_value("turns", "prompt.own_origins",
                          value=["bridge", "composer", "page"], by="test")
    prompt_approval.judge(call(prompts=[prompt(f"approve {asked.code}", "page")]))
    assert standing() is None


@pytest.mark.parametrize("origin", ["sdk", "plugin", "tool", None])
def test_a_prompt_of_any_other_origin_records_nothing(asked, origin):
    prompt_approval.judge(call(prompts=[prompt(f"approve {asked.code}", origin)]))
    assert standing() is None


def test_the_launch_prompt_records_nothing(asked, monkeypatch):
    text = f"approve {asked.code}"
    monkeypatch.setattr(prompt_approval, "launch_args", lambda: ["-p", f"  {text} "])
    prompt_approval.judge(call(prompts=[prompt(text)]))
    assert standing() is None


def test_the_launch_args_are_read_only_when_a_grant_is_in_sight(asked, monkeypatch):
    def broken():
        raise AssertionError("read")

    monkeypatch.setattr(prompt_approval, "launch_args", broken)
    assert prompt_approval.judge(call(prompts=[prompt("approve it")])) is None


def test_a_subagents_call_records_nothing(asked):
    prompt_approval.judge(call(prompts=[prompt(f"approve {asked.code}")], agent_id="a1"))
    assert standing() is None


@pytest.mark.parametrize("harness,tool", [("codex", "Bash"), ("claude", "Read")])
def test_another_harness_or_tool_records_nothing(asked, harness, tool):
    prompt_approval.judge(call(prompts=[prompt(f"approve {asked.code}")], harness=harness,
                               tool=tool))
    assert standing() is None


def test_a_row_that_moved_since_the_request_records_nothing(asked):
    store.write(lambda c: store._set(c, "nightly", "test", "every", "1h"))
    prompt_approval.judge(call(prompts=[prompt(f"approve {asked.code}")]))
    assert standing() is None


def test_a_switch_changed_outside_since_the_request_records_nothing_and_asks_again(
        fake, jotter, capsys, person, agent, monkeypatch):
    person["answer"], agent["harness"] = False, "claude"
    monkeypatch.setattr(prompt_approval, "launch_args", list)
    assert run(capsys, "enable", "jotter/sweep")[0] == 3
    request = store.read_ledger().waiting("jotter/sweep")
    later = time.time() + 5
    monkeypatch.setattr(store, "clock", lambda: later)
    for on in (True, False):
        # On and off in Settings, a few seconds after the request.
        moxi.config.set_value("jotter", "sweep.enabled", on, by="someone")
    prompt_approval.judge(call("moxi services enable jotter/sweep",
                               prompts=[prompt(f"approve {request.code}")]))
    ledger = store.read_ledger()
    assert ledger.standing("jotter/sweep") is None
    assert ledger.request(request.id).end_reason == approvals.ENDED_SWITCHED
    assert run(capsys, "enable", "jotter/sweep")[0] == 3
    assert jotter["sweep.enabled"] is False
    assert store.read_ledger().waiting("jotter/sweep").id != request.id


def test_a_switch_nothing_else_changed_since_the_request_records_the_typed_yes(
        fake, jotter, capsys, person, agent, monkeypatch):
    person["answer"], agent["harness"] = False, "claude"
    monkeypatch.setattr(prompt_approval, "launch_args", list)
    assert run(capsys, "enable", "jotter/sweep")[0] == 3
    request = store.read_ledger().waiting("jotter/sweep")
    prompt_approval.judge(call("moxi services enable jotter/sweep",
                               prompts=[prompt(f"approve {request.code}")]))
    assert store.read_ledger().standing("jotter/sweep") is not None
    code, out, err = run(capsys, "enable", "jotter/sweep")
    assert code == 0, (out, err)
    assert jotter["sweep.enabled"] is True


def test_a_lock_held_past_the_wait_refuses_through_on_error(asked, monkeypatch):
    from moxi_services import acts
    from moxi_services.errors import Busy

    def busy(timeout_s):
        raise Busy("held", None)

    monkeypatch.setattr(acts, "between_acts", busy)
    with pytest.raises(Busy):
        prompt_approval.judge(call(prompts=[prompt(f"approve {asked.code}")]))
    assert standing() is None


# --- the refusal's read -----------------------------------------------------------------

class FakeTurns:
    """turns' API at interface 13 as the read uses it: `find(session_id=...)`, from
    `sessions` by id. `raises` is raised; `delay_s` makes it overrun."""

    def __init__(self, **sessions):
        self.sessions = sessions
        self.raises: BaseException | None = None
        self.delay_s = 0.0

    def find(self, *, session_id=None):
        if self.delay_s:
            time.sleep(self.delay_s)
        if self.raises is not None:
            raise self.raises
        return self.sessions.get(session_id)


def session(*, harness="claude", window=True, guards=frozenset({prompt_approval.GUARD_ID})):
    return SimpleNamespace(harness=harness, window=window, guards=guards)


@pytest.fixture
def lookup(monkeypatch, agent):
    """A Claude session `s1` with a window that runs the guard, found by its id."""
    fake = FakeTurns(s1=session())
    held = {"api": fake, "ok": True}
    real = moxi.modules.load

    def load(name, *args, **kwargs):
        if name == "turns" and kwargs.get("interface") == prompt_approval.TURNS_INTERFACE:
            return SimpleNamespace(ok=held["ok"], api=held["api"] if held["ok"] else None,
                                   state="ok" if held["ok"] else "absent")
        return real(name, *args, **kwargs)

    monkeypatch.setattr(moxi.modules, "load", load)
    monkeypatch.setenv(prompt_approval.SESSION_ID_ENV, "s1")
    agent["harness"] = "claude"
    held["fake"] = fake
    return held


def test_the_read_says_yes_in_a_claude_session_with_a_window_that_runs_the_guard(lookup):
    assert prompt_approval.typed_yes_works() is True


@pytest.mark.parametrize("found", [
    session(window=False), session(window=None), session(guards=frozenset()),
    session(guards=None), session(harness="codex"),
], ids=["no window", "window unknown", "guard not run", "guards unknown", "not claude"])
def test_the_read_says_no_for_a_session_without_a_window_or_the_guard(lookup, found):
    lookup["fake"].sessions["s1"] = found
    assert prompt_approval.typed_yes_works() is False


def test_the_read_says_no_with_the_switch_off(lookup):
    # A session started with the switch off holds no such guard.
    assert moxi.config.load("services", state.schema())[prompt_approval.SWITCH] is False
    lookup["fake"].sessions["s1"] = session(guards=frozenset({"services.schedule"}))
    assert prompt_approval.typed_yes_works() is False


@pytest.mark.parametrize("harness", ["codex", "pi", "opencode", None])
def test_the_read_says_no_outside_a_claude_session(lookup, agent, harness):
    agent["harness"] = harness
    assert prompt_approval.typed_yes_works() is False


def test_the_read_says_no_in_a_claude_p_with_no_endpoint_inside_a_session_with_one(
        lookup, monkeypatch):
    # The outer session has a window and the guard; the run's own id has no endpoint.
    monkeypatch.setenv(prompt_approval.SESSION_ID_ENV, "inner")
    assert prompt_approval.typed_yes_works() is False


def test_the_read_says_no_without_a_session_id(lookup, monkeypatch):
    monkeypatch.delenv(prompt_approval.SESSION_ID_ENV)
    assert prompt_approval.typed_yes_works() is False


def test_the_read_says_no_with_turns_absent_or_older(lookup):
    lookup["ok"] = False
    assert prompt_approval.typed_yes_works() is False


def test_the_read_says_no_when_it_raises(lookup):
    lookup["fake"].raises = OSError("no socket")
    assert prompt_approval.typed_yes_works() is False


def test_the_read_says_no_when_it_overruns(lookup, monkeypatch):
    monkeypatch.setattr(prompt_approval, "FIND_TIMEOUT_S", 0.05)
    lookup["fake"].delay_s = 0.5
    assert prompt_approval.typed_yes_works() is False


def test_the_refusal_names_the_typed_yes_only_where_it_works(lookup, asked, capsys):
    line = f'by saying "approve {asked.code}" to you in this session'
    err = run(capsys, "enable", "nightly")[2]
    assert line in err
    lookup["fake"].sessions["s1"] = session(window=False)
    err = run(capsys, "enable", "nightly")[2]
    assert "to you in this session" not in err
    assert "at their own terminal: moxi services approve nightly" in err


def test_the_ways_without_a_code_name_no_typed_yes(lookup, fake, no_modules):
    row = add(**written("nightly", kind="timer", every="30m"))
    assert approvals.ways(row, "") == ["at their own terminal: moxi services approve nightly"]


# --- the store --------------------------------------------------------------------------

def test_a_prompt_approval_needs_its_pointer_and_a_comms_one_still_does(store_path):
    store.write(lambda c: None)
    with pytest.raises(sqlite3.IntegrityError):
        store.write(lambda c: store.insert_approval(c, row="services/a", digest="d",
                                                    way="prompt", pointer=None, by="x"))
    with pytest.raises(sqlite3.IntegrityError):
        store.write(lambda c: store.insert_approval(c, row="services/a", digest="d",
                                                    way="comms", pointer=None, by="x"))
    store.write(lambda c: store.insert_approval(c, row="services/a", digest="d",
                                                way="prompt", pointer="s1@t", by="x"))
    assert store.read_ledger().standing("services/a").way == "prompt"


def test_a_step_six_store_migrates_keeping_its_approvals(store_path):
    store_path.parent.mkdir(parents=True, exist_ok=True)
    conn = moxi.store.connect(str(store_path))
    moxi.store.migrate(conn, store.STEPS[:6])
    conn.execute("INSERT INTO approvals (row, digest, way, pointer, given, given_by, block, "
                 "units) VALUES ('services/a', 'd', 'comms', 'comms:1', 'g', 'x', 'b', "
                 "'{\"u\": \"v\"}')")
    conn.commit()
    conn.close()
    before = store.read_ledger().approvals
    assert store.migrate_existing() is True
    conn = sqlite3.connect(store_path)
    assert conn.execute("PRAGMA user_version").fetchone()[0] == store.VERSION == 10
    conn.close()
    after = store.read_ledger().approvals
    assert after == before and after[0].block == "b" and after[0].units == '{"u": "v"}'
