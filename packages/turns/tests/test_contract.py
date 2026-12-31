"""turns' two contracts: the module contract, as `moxi-dev contract` runs it, and the
socket protocol, `contracts/socket-protocol.md`.

The socket protocol's table is the data below: each value's fields, each notification's
params, each error code, each capability per harness, each method. The tests hold the
table, the values in `moxi_turns.results` and the document's own tables to one another,
and run the table's wire rows against an endpoint driven by the fake harness.

The module contract runs with the package's suite, so `moxi-dev check` and CI hold every
change to it.
"""

from __future__ import annotations

import json
import os
import re
import sys
from pathlib import Path

import pytest

from fake_harness import FakeHarness
from moxi import ipc
from moxi_dev.contract import check
from moxi_turns import results as results

ROOT = Path(__file__).resolve().parents[1]
DOC = (ROOT / "contracts" / "socket-protocol.md").read_text(encoding="utf-8")


# -- the module contract ------------------------------------------------------------------

def test_the_repo_keeps_the_module_contract():
    assert [str(finding) for finding in check(ROOT)] == []


def test_every_public_name_loads_on_first_use():
    """The package loads its names lazily; each one in `__all__` resolves to
    the object its submodule defines (a host's namespace, named as its submodule, is
    the submodule), and an unknown name is an AttributeError."""
    import importlib

    import moxi_turns

    for name in moxi_turns.__all__:
        where = moxi_turns._WHERE[name]
        module = importlib.import_module(f"moxi_turns.{where}")
        want = module if where == name else getattr(module, name)
        assert getattr(moxi_turns, name) is want, name
    assert set(moxi_turns._WHERE) == set(moxi_turns.__all__)
    with pytest.raises(AttributeError):
        moxi_turns.nonesuch


def test_the_start_count_is_public_and_importing_the_package_loads_none_of_it():
    import subprocess

    import moxi_turns

    count = {"PreviewRequest", "StartCost", "StartCostRow", "StartPart", "StartParts",
             "rounded_tokens", "start_cost", "start_parts"}
    assert count <= set(moxi_turns.__all__)
    assert {moxi_turns._WHERE[name] for name in count} == {"startcost"}
    own = {"OwnFile", "OwnFiles"}
    assert own <= set(moxi_turns.__all__)
    assert {moxi_turns._WHERE[name] for name in own} == {"own_files"}
    loaded = subprocess.run(
        [sys.executable, "-P", "-c", "import sys, moxi_turns\n"
         "print(sorted(m for m in sys.modules if m.startswith(('moxi_turns', 'moxi.'))))"],
        capture_output=True, text=True, check=True).stdout.strip()
    assert loaded == "['moxi_turns']"


# -- the socket protocol's table ----------------------------------------------------------

#: Each value's kind and its fields on the wire. A command's `refused` writes `reason`
#: alone; a delivery's writes all three.
VALUES = {
    "facts": ("session_id", "turn_number", "turn_open", "turn", "agents", "draft", "at",
              "stale", "ready", "ended_at", "box", "live_error", "interactions"),
    "agents": ("entries", "complete", "at", "judged"),
    "started": ("delivery", "ref", "turn_id", "agent_id"),
    "refused": ("delivery", "ref", "reason"),
    "lost": ("delivery", "ref", "reason"),
    "ended": ("delivery", "ref", "turn_id", "outcome", "answer", "error", "synthetic",
              "error_kind", "resets_at"),
    "ran": ("new_session_id", "shells", "warning"),
    "failed": ("reason",),
    "passed": ("warning",),
    "stop": ("turn_id", "session_id", "stop_hook_active", "task_types", "crons"),
    "put-in": ("state", "code", "reason", "sessions"),
    "shown": ("state", "code", "reason"),
}

#: The values of a delivery: each names its delivery and echoes its ref.
DELIVERY_VALUES = ("started", "refused", "lost", "ended")

#: The fields of the values inside other values.
NESTED = {
    results.OpenTurn: ("turn_id", "opening", "command", "started_at"),
    results.Agent: ("id", "kind", "state", "final", "description", "parent_id", "is_fork",
                    "last_write_at"),
    results.Shells: ("stopped", "left", "complete"),
    results.LeftShell: ("id", "why"),
    results.Ready: ("source", "session_id", "at"),
}

#: Each notification on a watch and its params.
NOTIFICATIONS = {
    "session.ready": ("source", "session_id"),
    "turn.started": ("turn_id", "session_id", "turn_number", "deliveries", "command"),
    "turn.steered": ("turn_id", "session_id", "delivery"),
    "turn.ended": ("turn_id", "session_id", "turn_number", "outcome", "deliveries",
                   "command", "error", "stop_reason", "synthetic", "error_kind", "resets_at"),
    "session.gone": ("reason",),
    "interaction.opened": ("interaction",),
    "interaction.closed": ("interaction",),
    "chat.items": ("items", "cursor"),
    "reply.text": ("turn_id", "session_id", "text"),
    "reply.tool": ("turn_id", "session_id", "tool"),
}

#: The error codes a caller can meet: JSON-RPC's and the hello's from `moxi.ipc`, then
#: turns' own.
ERRORS = {
    -32700: "parse error",
    -32600: "invalid request",
    -32601: "method not found",
    -32602: "invalid params",
    -32001: "hello refused",
    -32002: "hello required",
    1001: "gone",
    1002: "capability",
    1003: "stop-handler-taken",
}

#: Each capability, and whether Claude Code, Codex and OpenCode offer it.
CAPABILITIES = {
    # keep-sorted start
    "after-tool": (True, True, False),
    "agents": (True, True, True),
    "cancel": (False, False, False),
    "chat": (False, False, False),
    "clear": (True, True, True),
    "compact": (True, True, True),
    "deliver": (True, True, True),
    "environ": (True, True, True),
    "exit": (True, False, False),
    "fork": (True, False, False),
    "guards": (True, True, False),
    "interaction-guards": (False, False, False),
    "interactions": (True, False, False),
    "keep": (True, True, True),
    "mcp-token": (False, True, False),
    "only-if-idle": (True, True, True),
    "options": (False, False, False),
    "put-in": (False, False, False),
    "reply-stream": (True, False, False),
    "reply-text": (True, True, False),
    "shells": (False, True, False),
    "stale-agents": (True, False, False),
    "steer": (True, True, False),
    "stop-handler": (True, True, True),
    "stop-shells": (True, True, False),
    "turn-end": (False, False, False),
    "usage": (True, True, False),
    # keep-sorted end
}

#: Each method, the capability it needs (None: always there), and its result's keys
#: (a value's kind where the result is a value).
METHODS = {
    "session": (None, {"harness", "pid", "endpoint_pid", "session_id", "earlier", "cwd",
                       "nonce", "started", "endpoint_version", "mod_version", "code"}),
    "facts": (None, "facts"),
    "relaunch.ask": (None, {"asked_at"}),
    "agents": ("agents", "agents"),
    "shells": ("shells", {"entries", "complete", "at"}),
    "deliver": ("deliver", {"delivery", "ref"}),
    "steer": ("steer", {"delivery", "ref"}),
    "fork": ("fork", {"delivery", "ref"}),
    "fork.continue": ("fork", {"delivery", "ref"}),
    "wait": (None, {"result"}),
    "ack": ("keep", {"ref", "removed"}),
    "command": (None, {"result"}),
    "watch": (None, {"facts"}),
    "stops.handle": ("stop-handler", set()),
    "stops.answer": (None, {"taken"}),
    "environ": ("environ", {"values"}),
    "usage.codex_limits": ("usage", {"payload", "received_at"}),
    "mcp.reload": ("mcp-token", {"reloaded", "servers"}),
    "report.accepted": (None, {"state", "end"}),
    "report.ended": (None, {"taken", "state", "end"}),
    "launched": (None, {"taken", "state", "end"}),
    "invocation": (None, {"state", "end"}),
    "invocation.register": (None, {"state", "end"}),
    "invocation.renew_life": (None, {"taken", "state", "end"}),
    "report": (None, {"held", "reason", "invocation"}),
    "interactions": ("interactions", {"interactions"}),
    "interaction.answer": ("interactions", {"taken"}),
    "chat": ("chat", {"items", "cursor"}),
    "options": ("options", {"options"}),
    "options.set": ("options", {"taken"}),
    "cancel": ("cancel", {"result"}),
    "turn.end": ("turn-end", {"taken"}),
    "put_in": ("put-in", "put-in"),
    "shown": ("put-in", "shown"),
}

#: The fields of the `session` answer that may be absent.
SESSION_OPTIONAL = {
    "after_tool_dropped",
    "agent_model",
    "agent_version",
    "cache_source",
    "cache_store",
    "guards",
    "transport",
    "trouble",
    "window",
}

#: One sample of every value, nested values filled in.
SAMPLES = [
    results.Facts("s", 3, turn_open=True, turn=results.OpenTurn("t", results.DeliveryRef("d1", "r1"), None, 1.5), agents=2, draft=False,
            at=2.5, stale=True, ready=results.Ready("startup", "s", 1.0)),
    results.Facts("s", 0, turn_open=False, turn=None, agents=None, draft=True, at=2.5),
    results.Facts("s", 1, turn_open=True, turn=results.OpenTurn("t", None, "compact", 1.5), agents=0, draft=False, at=2.5),
    results.Agents((results.Agent("a", "subagent", "running", final=False, description="look", parent_id=None),
              results.Agent("b", "shell", "running", final=False),
              results.Agent("c", "teammate", "done", final=True, description=None, parent_id="a")), complete=True, at=3.0),
    results.Agents((), complete=False, at=3.0),
    results.Started("t", "d1", "r1"),
    results.Started("t", "d1"),
    results.Refused("draft", "d1", "r1"),
    results.Refused("rate"),
    results.Lost("expired: no word", "d1", "r1"),
    results.Ended("t", "error", "d1", None, error="429 Too Many Requests"),
    results.Ran("s2"),
    results.Ran(None, results.Shells(("b1",), (results.LeftShell("b2", "timeout"),
                                    results.LeftShell(None, results.SHELL_UNLISTED)), complete=False)),
    results.Ran(None, results.Shells((), (), complete=True)),
    results.Failed("expired: no word"),
    results.Passed(),
    results.Passed("background work may stop"),
    results.Ran(None, warning="background work may stop"),
    results.StopFacts("t", "s", stop_hook_active=True, task_types=("shell",), crons=2),
    results.StopFacts(),
    results.Started(None, "d1", "r1", agent_id="a1"),
    results.PutIn("taken"),
    results.PutIn("can"),
    results.PutIn("refused", "turn-runs", "a turn runs in Grok's terminal"),
    results.PutIn("can", sessions="several"),
    results.PutIn("refused", "turn-runs", "a turn runs in Grok's terminal", sessions="one"),
    results.Shown("shown"),
    results.Shown("not-yet"),
    results.Shown("never-had-it"),
    results.Shown("refused", "tool-refused", "unknown session id"),
]

NOTE_SAMPLES = [
    results.Ready("clear", "s2"),
    results.TurnStarted("t", "s", 1, (results.DeliveryRef("d1", "r1", "opened"),)),
    results.TurnStarted("t", "s", 2),
    results.TurnStarted("t", "s", 3, (), "compact"),
    results.TurnSteered("t", "s", results.DeliveryRef("d2", "r2")),
    results.TurnEnded("t", "s", 1, "answer", (results.DeliveryRef("d1", "r1", "opened"),
                                        results.DeliveryRef("d2", None, "steered"))),
    results.TurnEnded("t", "s", 2, "error", error="429 Too Many Requests",
                      stop_reason="max_tokens"),
    results.Gone("the session ended"),
    results.ChatItems(({"id": "chat-1", "kind": "message", "cursor": 4},), 4),
]


def _wire(value):
    """`value` as it leaves the socket and comes back: through JSON."""
    return json.loads(json.dumps(value))


def _doc_table(*header: str) -> list[list[str]]:
    """The rows of the document's table whose header row is `header`, cells stripped."""
    want = "| " + " | ".join(header) + " |"
    lines = DOC.splitlines()
    start = lines.index(want) + 2
    rows = []
    for line in lines[start:]:
        if not line.startswith("|"):
            break
        rows.append([cell.strip() for cell in line.strip("|").split("|")])
    return rows


def _names(text: str) -> list[str]:
    """The name at the start of each code span in `text`."""
    spans = (re.match(r"[a-z_.-]+", span) for span in re.findall(r"`([^`]+)`", text))
    return [name.group() for name in spans if name]


def _fields(cell: str) -> set[str]:
    """The field names a table cell lists: its code spans outside parentheses, none for a
    cell that says `none`."""
    if cell.startswith("none"):
        return set()
    return set(_names(re.sub(r"\([^)]*\)", "", cell)))


def test_put_in_s_sessions_reads_from_an_older_host_and_beside_a_key_nobody_knows():
    older = results.from_wire({"kind": "put-in", "state": "can"})
    assert older == results.PutIn("can") and older.sessions is None
    newer = results.from_wire({"kind": "put-in", "state": "refused", "code": "turn-runs",
                               "reason": "a turn runs", "sessions": "several",
                               "later": {"more": 1}})
    assert (newer.state, newer.code, newer.reason) == ("refused", "turn-runs",
                                                       "a turn runs")
    assert newer.sessions == "several"
    assert results.PUT_IN_SESSIONS == ("one", "several", "unknown")


def test_the_table_and_the_values_agree():
    for value in SAMPLES:
        wire = value.to_wire()
        fields = set(VALUES[wire.pop("kind")])
        if isinstance(value, results.Refused) and value.delivery is None:
            fields = {"reason"}
        if isinstance(value, (results.PutIn, results.Shown)):
            fields = {"state"} | ({"code", "reason"} if value.code is not None else set())
            if getattr(value, "sessions", None) is not None:
                fields.add("sessions")
        assert set(wire) == fields, value
    assert {v.to_wire()["kind"] for v in SAMPLES} == set(VALUES)
    for cls, fields in NESTED.items():
        assert tuple(f for f in cls.__dataclass_fields__) == fields, cls
    for note in NOTE_SAMPLES:
        assert set(note.to_params()) == set(NOTIFICATIONS[note.METHOD]), note
    assert set(results.NOTIFICATIONS) == set(NOTIFICATIONS)
    assert {code: name for code, name in ERRORS.items() if code > 0} == results.ERRORS
    assert (results.ERROR_GONE, results.ERROR_CAPABILITY, results.ERROR_STOP_HANDLER_TAKEN) == (1001, 1002, 1003)
    assert tuple(CAPABILITIES) == results.CAPABILITIES
    assert {need for need, _ in METHODS.values() if need} <= set(results.CAPABILITIES)


def test_each_adapter_offers_its_column_of_the_capability_table():
    from moxi_turns.claude_endpoint import ClaudeHarness
    from moxi_turns.codex import CodexHarness
    from moxi_turns.opencode import OpenCodeHarness

    for column, adapter in enumerate((ClaudeHarness, CodexHarness, OpenCodeHarness)):
        offered = {name for name, cells in CAPABILITIES.items() if cells[column]}
        # What a runner adds when it names it: a newer one offers its column whole.
        runner_can = getattr(adapter, "runner_can", frozenset())
        assert set(adapter.can) | runner_can == offered, adapter.__name__
        assert not set(adapter.can) & runner_can, adapter.__name__


#: Each capability's ACP columns, in document order: ACP Claude, ACP Codex,
#: ACP OpenCode, Copilot, Muse, Antigravity and Grok. `profile` is the document's word.
ACP_CAPABILITIES = {
    # keep-sorted start
    "after-tool": ("profile",) * 7,
    "agents": ("yes",) * 7,
    "cancel": ("yes",) * 7,
    "chat": ("yes",) * 7,
    "clear": ("yes",) * 7,
    "compact": ("profile",) * 7,
    "deliver": ("yes",) * 7,
    "environ": ("yes",) * 7,
    "exit": ("yes",) * 7,
    "fork": ("no",) * 7,
    "guards": ("profile",) * 7,
    "interaction-guards": ("profile",) * 7,
    "interactions": ("profile",) * 7,
    "keep": ("yes",) * 7,
    "mcp-token": ("no",) * 7,
    "only-if-idle": ("yes",) * 7,
    "options": ("yes",) * 7,
    "put-in": ("no",) * 7,
    "reply-stream": ("no",) * 7,
    "reply-text": ("no",) * 7,
    "shells": ("no",) * 7,
    "stale-agents": ("no",) * 7,
    "steer": ("yes", "yes", "no", "no", "no", "yes", "yes"),
    "stop-handler": ("yes",) * 7,
    "stop-shells": ("profile",) * 7,
    "turn-end": ("profile",) * 7,
    "usage": ("profile",) * 7,
    # keep-sorted end
}


def test_adapter_capabilities_reads_the_adapters_declaration():
    from moxi_turns import adapter_capabilities
    from moxi_turns.pi_endpoint import PiHarness

    assert adapter_capabilities("pi") == PiHarness.can
    assert adapter_capabilities("unknown") == frozenset()


def test_the_table_and_the_document_agree():
    values = {row[0].strip("`"): _fields(row[1]) for row in _doc_table("kind", "fields")}
    assert values == {kind: set(fields) for kind, fields in VALUES.items()}
    notes = {row[0].strip("`"): _names(row[1])
             for row in _doc_table("notification", "params")}
    assert notes == {method: list(params) for method, params in NOTIFICATIONS.items()}
    errors = {int(code): name.strip("`") for row in _doc_table("code", "name", "when")
              for code, name in [row[:2]]}
    assert errors == ERRORS
    rows = _doc_table("capability", "Claude Code", "Codex", "OpenCode",
                      "ACP Claude", "ACP Codex", "ACP OpenCode", "Copilot",
                      "Muse", "Antigravity", "Grok", "what it offers")
    caps = {row[0].strip("`"): tuple(cell == "yes" for cell in row[1:4]) for row in rows}
    assert caps == CAPABILITIES
    acp_caps = {row[0].strip("`"): tuple(row[4:11]) for row in rows}
    assert acp_caps == ACP_CAPABILITIES
    methods = [row[0].strip("`") for row in _doc_table("method", "params", "result")]
    assert methods == list(METHODS)
    headings = [line for line in DOC.splitlines() if line.startswith("### ")]
    for method in METHODS:
        assert any(f"`{method}`" in heading for heading in headings), method


def test_the_complete_session_result_and_the_document_agree():
    fields = DOC.split("### `session`\n\nResult: `{", 1)[1].split("}`.", 1)[0]
    documented = {
        field.removesuffix("?") for field in fields.replace("\n", " ").split(", ")
    }
    assert documented == METHODS["session"][1] | SESSION_OPTIONAL


def test_the_refusals_and_names_the_document_spells():
    delivery = DOC.split("A delivery's refusal `reason` is one of:\n", 1)[1].split("\n\n")[0]
    assert [_names(line)[0] for line in delivery.splitlines() if line.startswith("- ")] \
        == list(results.DELIVERY_REFUSALS)
    command = DOC.split("A command's refusal `reason` is one of", 1)[1].split("\n\n")[0]
    assert set(_names(command)) - {"clear", "compact", "stop_shells"} == set(results.COMMAND_REFUSALS)
    assert "`gone` is not a refusal on the wire" in DOC
    assert results.REFUSED_GONE not in results.DELIVERY_REFUSALS + results.COMMAND_REFUSALS
    outcomes = DOC.split("- `outcome` is one of", 1)[1].split("\n- ")[0]
    assert tuple(_names(outcomes)) == results.OUTCOMES
    sources = DOC.split("- `source` is one of", 1)[1].split("\n\n")[0]
    assert tuple(_names(sources)) == results.READY_SOURCES
    command_names = DOC.split("Params: `name`,", 1)[1].split(";")[0]
    assert tuple(_names(command_names)) == results.COMMANDS
    for name in results.AGENT_KINDS + results.AGENT_STATES + results.DELIVERY_HOW:
        assert f"`{name}`" in DOC, name
    for prefix in (results.LOST_UNTIED, results.LOST_EXPIRED, results.LOST_UNKNOWN, results.LOST_UNANSWERED,
                   results.FAILED_TIMEOUT, results.FAILED_UNANSWERED):
        assert f"`{prefix}`" in DOC, prefix


def test_every_value_round_trips_through_json():
    for value in SAMPLES:
        assert results.from_wire(_wire(value.to_wire())) == value, value
    for note in NOTE_SAMPLES:
        assert results.from_notification(note.METHOD, _wire(note.to_params())) == note, note


def test_every_delivery_value_names_its_delivery_and_echoes_its_ref():
    for value in SAMPLES:
        wire = value.to_wire()
        if wire["kind"] in DELIVERY_VALUES and getattr(value, "delivery", None):
            assert wire["delivery"] == "d1" and "ref" in wire, value
    assert results.Started("t", "d1").to_wire()["ref"] is None
    for note in NOTE_SAMPLES:
        params = note.to_params()
        for entry in params.get("deliveries", ()):
            assert set(entry) == {"id", "ref", "how"} and entry["how"] in results.DELIVERY_HOW
        if "delivery" in params:
            assert set(params["delivery"]) == {"id", "ref"}


def test_the_nested_shapes_on_the_wire():
    facts = SAMPLES[0].to_wire()
    assert facts["turn"] == {"turn_id": "t", "opening": {"id": "d1", "ref": "r1"},
                             "command": None, "started_at": 1.5}
    assert facts["ready"] == {"source": "startup", "session_id": "s", "at": 1.0}
    assert results.Ready("startup", "s", 1.0).to_params() == {"source": "startup",
                                                        "session_id": "s"}
    assert SAMPLES[12].to_wire()["shells"] == {
        "stopped": ["b1"], "left": [{"id": "b2", "why": "timeout"},
                                    {"id": None, "why": "unlisted"}], "complete": False}
    assert results.Ran("s2").to_wire() == {"kind": "ran", "new_session_id": "s2",
                                           "shells": None, "warning": None}
    assert results.Refused("rate").to_wire() == {"kind": "refused", "reason": "rate"}


def test_an_agents_value_with_no_judged_field_reads_judged():
    old = {"kind": "agents", "entries": [], "complete": True, "at": 1.0}
    assert results.from_wire(old).judged is True
    assert results.from_wire({**old, "judged": False}).judged is False


def test_malformed_values_and_notifications_are_refused():
    for raw in ({"kind": "nope"}, {"kind": "turn-started"}, {"kind": "gone", "reason": "x"},
                [], None, {"kind": "facts", "session_id": "s"},
                {"kind": "ran", "shells": "all"},
                {"kind": "agents", "entries": [{"id": "a"}], "complete": True, "at": 1}):
        with pytest.raises(ValueError):
            results.from_wire(raw)
    for method, params in (("turn.begun", {}), ("turn.started", {"turn_id": "t"}),
                           ("turn.steered", {"turn_id": "t", "session_id": "s",
                                             "delivery": "d1"}),
                           ("session.gone", None)):
        with pytest.raises(ValueError):
            results.from_notification(method, params)


def test_a_ref_is_at_most_256_bytes_of_utf8():
    assert results.check_ref(None) is None
    assert results.check_ref("x" * 256) == "x" * 256
    assert results.check_ref("é" * 128) == "é" * 128
    for bad in ("x" * 257, "é" * 129, 5, b"x", ["x"], "\ud800"):
        with pytest.raises(ValueError):
            results.check_ref(bad)


def test_the_busy_count_reads_the_agents_list():
    agents = results.Agents((results.Agent("a", "subagent", "running", final=False),
                       results.Agent("b", "subagent", "waiting", None),
                       results.Agent("c", "subagent", "running", final=True),
                       results.Agent("d", "subagent", "idle", final=False),
                       results.Agent("e", "shell", "running", final=False),
                       results.Agent("f", "teammate", "pending", final=False)), complete=True, at=1.0)
    assert agents.busy() == 4
    assert agents.busy(include_shells=False) == 3
    assert results.Agents(agents.entries, complete=False, at=1.0).busy() is None
    assert results.Agents((), complete=True, at=1.0).busy() == 0


def test_lost_tells_the_endpoints_own_reasons_apart():
    assert results.Lost("untied: no turn").untied and results.Lost("expired: no word").untied
    for reason in ("unknown delivery: not made here", "unanswered", "the endpoint ended"):
        assert not results.Lost(reason).untied


# -- the table's wire rows, against an endpoint ---------------------------------------
_POSIX = pytest.mark.skipif(sys.platform == "win32",
                            reason="moxi.ipc's named pipe client comes later")


@pytest.fixture
def connect(make_endpoint):
    """`connect(can=…, hello=True)`: an endpoint on the fake harness offering `can`, and
    a client connected to it, past `rpc.hello` when `hello` is true."""
    clients = []

    def make(can=results.CAPABILITIES, *, hello=True, ep=None):
        if ep is None:
            ep, _ = make_endpoint(FakeHarness(can=can))
        client = ipc.connect(ipc.address("turns", ep.dir.name), timeout_s=5)
        clients.append(client)
        if hello:
            client.hello((2, 2))
        return client, ep

    yield make
    for client in clients:
        client.close()


def _code(client, method, params=None) -> ipc.RpcError:
    with pytest.raises(ipc.RpcError) as caught:
        client.call(method, params, timeout_s=5)
    return caught.value


#: Requests whose params break the contract: each is answered invalid params.
INVALID_PARAMS = [
    ("watch", {"stream": 5}),
    ("deliver", {}),
    ("deliver", {"text": ""}),
    ("deliver", {"text": 5}),
    ("deliver", {"text": "x", "ref": 5}),
    ("deliver", {"text": "x", "ref": "x" * 257}),
    ("deliver", {"text": "x", "ref": "é" * 129}),
    ("deliver", {"text": "x", "if_turn_number": 0}),
    ("deliver", {"text": "x", "refuse_draft": True}),
    ("deliver", {"text": "x", "refuse_agents": True}),
    ("deliver", {"text": "x", "only_if_idle": False, "refuse_draft": True}),
    ("deliver", {"text": "x", "only_if_idle": "yes"}),
    ("deliver", {"text": "x", "only_if_idle": True, "if_turn_number": "0"}),
    ("deliver", {"text": "x", "only_if_idle": True, "refuse_draft": "yes"}),
    ("steer", {}),
    ("steer", {"text": ""}),
    ("steer", {"text": "x", "ref": "x" * 257}),
    ("fork", {"by": "m"}),
    ("fork", {"text": "", "by": "m"}),
    ("fork", {"text": "x"}),
    ("fork", {"text": "x", "by": ""}),
    ("fork", {"text": "x", "by": "m", "ref": "x" * 257}),
    ("fork.continue", {"text": "x"}),
    ("fork.continue", {"delivery": "", "text": "x"}),
    ("fork.continue", {"delivery": 5, "text": "x"}),
    ("fork.continue", {"delivery": "d"}),
    ("fork.continue", {"delivery": "d", "text": ""}),
    ("fork.continue", {"delivery": "d", "text": "x", "ref": "x" * 257}),
    ("wait", {"until": "started", "timeout_ms": 0}),
    ("wait", {"delivery": "d", "ref": "r", "until": "started", "timeout_ms": 0}),
    ("wait", {"delivery": "d", "until": "begun", "timeout_ms": 0}),
    ("wait", {"delivery": "d", "until": "started", "timeout_ms": -1}),
    ("wait", {"delivery": "d", "until": "started", "timeout_ms": "0"}),
    ("wait", {"ref": "x" * 257, "until": "started", "timeout_ms": 0}),
    ("deliver", {"text": "x", "keep": True}),
    ("deliver", {"text": "x", "ref": "r", "keep": "yes"}),
    ("fork", {"text": "x", "by": "m", "keep": True}),
    ("fork.continue", {"delivery": "d", "text": "x", "keep": True}),
    ("fork", {"text": "x", "by": "m", "round_timeout_ms": 0}),
    ("fork", {"text": "x", "by": "m", "round_timeout_ms": -1}),
    ("fork", {"text": "x", "by": "m", "round_timeout_ms": "600000"}),
    ("fork", {"text": "x", "by": "m", "round_timeout_ms": True}),
    ("fork", {"text": "x", "by": "m", "round_timeout_ms": 2**31}),
    ("fork.continue", {"delivery": "d", "text": "x", "round_timeout_ms": 0}),
    ("fork.continue", {"delivery": "d", "text": "x", "round_timeout_ms": 2**31}),
    ("ack", {}),
    ("ack", {"ref": 5}),
    ("ack", {"ref": "x" * 257}),
    ("command", {"name": "dance"}),
    ("command", {"name": "clear", "stop_shells": "yes"}),
    ("command", {"name": "exit", "stop_shells": True}),
    ("command", {"name": "exit", "stop_shells": False}),
    ("command", {"name": "clear", "if_turn_number": "0"}),
    ("command", {"name": "clear", "timeout_ms": -1}),
    ("environ", {}),
    ("environ", {"names": "HOME"}),
    ("environ", {"names": ["HOME", 5]}),
    ("environ", {"names": ["1HOME"]}),
    ("environ", {"names": ["A-B"]}),
    ("environ", {"names": [""]}),
    ("environ", {"names": [f"V{n}" for n in range(65)]}),
    ("usage.codex_limits", {"cached": "yes"}),
    ("put_in", {"text": "x"}),
    ("put_in", {"ref": "r"}),
    ("put_in", {"text": "", "ref": "r"}),
    ("put_in", {"text": 5, "ref": "r"}),
    ("put_in", {"text": "x", "ref": "x" * 257}),
    ("put_in", {"text": "x", "ref": "r", "sender": ""}),
    ("put_in", {"text": "x", "ref": "r", "sender": 5}),
    ("shown", {}),
    ("shown", {"ref": 5}),
    ("shown", {"ref": "x" * 257}),
]

#: Methods turns does not have, among them version 1's old ops.
UNKNOWN_METHODS = ["start", "hold", "hello", "stop-answer", "dance"]

#: A request on a session that lacks what it needs, and the capability the error names.
CAPABILITY_ROWS = [
    ("steer", {"text": "x"}, "steer"),
    ("deliver", {"text": "x", "only_if_idle": True}, "only-if-idle"),
    ("stops.handle", {}, "stop-handler"),
    ("agents", {}, "agents"),
    ("shells", {}, "shells"),
    ("command", {"name": "clear"}, "clear"),
    ("command", {"name": "exit"}, "exit"),
    ("command", {"name": "compact"}, "compact"),
    ("command", {"name": "clear", "stop_shells": True}, "stop-shells"),
    ("command", {"name": "compact", "stop_shells": True}, "stop-shells"),
    ("environ", {"names": ["HOME"]}, "environ"),
    ("fork", {"text": "x", "by": "m"}, "fork"),
    ("fork.continue", {"delivery": "d", "text": "x"}, "fork"),
    ("deliver", {"text": "x", "ref": "r", "keep": True}, "keep"),
    ("fork", {"text": "x", "by": "m", "ref": "r", "keep": True}, "keep"),
    ("fork.continue", {"delivery": "d", "text": "x", "ref": "r", "keep": True}, "keep"),
    ("ack", {"ref": "r"}, "keep"),
    ("usage.codex_limits", {}, "usage"),
    ("mcp.reload", {}, "mcp-token"),
    ("put_in", {"text": "x", "ref": "r", "sender": "m"}, "put-in"),
    ("put_in", {}, "put-in"),
    ("shown", {"ref": "r"}, "put-in"),
]


@_POSIX
def test_the_hello_rows(connect):
    client, ep = connect(hello=False)
    refused = _code(client, "rpc.hello", {"versions": [3, 3], "capabilities": []})
    assert refused.code == -32001
    assert refused.data == {"client": [3, 3], "server": [2, 2]}
    client, _ = connect(hello=False, ep=ep)
    assert _code(client, "session", {}).code == -32002
    client, _ = connect(hello=False, ep=ep)
    agreed = client.hello((1, 2))
    assert agreed.version == 2 and set(agreed.capabilities) == set(results.CAPABILITIES)


@_POSIX
def test_the_capabilities_a_session_offers(connect):
    client, _ = connect(can=("deliver", "only-if-idle", "compact", "agents"), hello=False)
    agreed = client.hello((2, 2))
    assert set(agreed.capabilities) == {"deliver", "only-if-idle", "compact", "agents"}


@_POSIX
@pytest.mark.parametrize("method", UNKNOWN_METHODS)
def test_an_unknown_method(connect, method):
    client, _ = connect()
    assert _code(client, method, {}).code == -32601


@_POSIX
@pytest.mark.parametrize("method, params", INVALID_PARAMS,
                         ids=[f"{m}-{i}" for i, (m, _) in enumerate(INVALID_PARAMS)])
def test_invalid_params(connect, method, params):
    client, _ = connect()
    assert _code(client, method, params).code == -32602


@_POSIX
@pytest.mark.parametrize("method, params, capability", CAPABILITY_ROWS,
                         ids=[f"{c}-{i}" for i, (_, _, c) in enumerate(CAPABILITY_ROWS)])
def test_a_capability_the_session_lacks(connect, method, params, capability):
    can = [name for name in results.CAPABILITIES if name != capability]
    client, _ = connect(can=can)
    error = _code(client, method, params)
    assert (error.code, error.data) == (results.ERROR_CAPABILITY, {"capability": capability})


@_POSIX
def test_the_result_shapes_of_the_reads(connect):
    client, ep = connect()
    session = client.call("session", {}, timeout_s=5)
    want = METHODS["session"][1]
    assert want <= set(session) <= want | SESSION_OPTIONAL
    assert session["harness"] == ep.harness.name and session["nonce"] == ep.nonce
    facts = results.from_wire(client.call("facts", {}, timeout_s=5))
    assert isinstance(facts, results.Facts) and facts.turn_number == 0 and facts.turn is None
    assert set(client.call("facts", {}, timeout_s=5)) == {"kind", *VALUES["facts"]}
    assert client.call("relaunch.ask", {"session_id": "other"}, timeout_s=5) == {
        "asked_at": None,
    }
    watch, _ = connect(ep=ep)
    first = watch.call("watch", {}, timeout_s=5)
    assert set(first) == METHODS["watch"][1]
    assert isinstance(results.from_wire(first["facts"]), results.Facts)


@_POSIX
@pytest.mark.parametrize("offered", [True, False])
def test_a_watch_that_asks_for_the_stream_says_whether_it_streams(connect, offered):
    can = [name for name in results.CAPABILITIES if offered or name != "reply-stream"]
    client, ep = connect(can=can)
    first = client.call("watch", {"stream": True}, timeout_s=5)
    assert set(first) == {"facts", "stream"}
    assert first["stream"] is offered
    ep.turn_started("T1")
    ep.reply_text("T1", "so far")
    late, _ = connect(ep=ep)
    second = late.call("watch", {"stream": True}, timeout_s=5)
    if offered:
        assert second["reply"] == {"turn_id": "T1", "session_id": ep.ledger.session_id,
                                   "text": "so far"}
    else:
        assert "reply" not in second


@_POSIX
def test_env_answers_the_names_asked_from_the_endpoints_env(
        connect, make_endpoint):
    # A session's environment is a whole one: it places the endpoint's own folders too.
    ep, _ = make_endpoint(FakeHarness(can=results.CAPABILITIES),
                          env={**os.environ, "MOXI_T_SET": "one", "MOXI_T_EMPTY": "",
                               "PATH": "/bin"})
    client, _ = connect(ep=ep)
    answer = client.call("environ", {"names": ["MOXI_T_SET", "MOXI_T_EMPTY", "MOXI_T_NO"]},
                         timeout_s=5)
    assert set(answer) == METHODS["environ"][1]
    assert answer["values"] == {"MOXI_T_SET": "one", "MOXI_T_EMPTY": "", "MOXI_T_NO": None}
    assert client.call("environ", {"names": []}, timeout_s=5) == {"values": {}}
    names = [f"MOXI_T_{n}" for n in range(results.ENV_MAX_NAMES)]
    assert client.call("environ", {"names": names}, timeout_s=5)["values"] == \
        dict.fromkeys(names)
    assert results.ENV_MAX_NAMES == 64


@_POSIX
def test_a_deliver_answers_its_id_and_echoes_its_ref(connect):
    client, _ = connect()
    answer = client.call("deliver", {"text": "x", "ref": "r1"}, timeout_s=5)
    assert {"delivery", "ref"} <= set(answer) <= {"delivery", "ref", "result"}
    assert answer["ref"] == "r1" and isinstance(answer["delivery"], str)
    plain = client.call("deliver", {"text": "y"}, timeout_s=5)
    assert plain["ref"] is None


@_POSIX
def test_a_wait_for_an_unknown_delivery(connect):
    client, _ = connect()
    by_id = client.call("wait", {"delivery": "nonesuch", "until": "started",
                                 "timeout_ms": 0}, timeout_s=5)
    lost = results.from_wire(by_id["result"])
    assert isinstance(lost, results.Lost) and lost.reason.startswith(results.LOST_UNKNOWN)
    by_ref = client.call("wait", {"ref": "nonesuch", "until": "started", "timeout_ms": 0},
                         timeout_s=5)
    assert by_ref["delivery"] is None
    lost = results.from_wire(by_ref["result"])
    assert isinstance(lost, results.Lost) and lost.reason.startswith(results.LOST_UNKNOWN)


@_POSIX
def test_one_stop_handler_at_a_time(connect):
    first, ep = connect()
    assert first.call("stops.handle", {}, timeout_s=5) == {}
    second, _ = connect(ep=ep)
    assert _code(second, "stops.handle", {}).code == results.ERROR_STOP_HANDLER_TAKEN
