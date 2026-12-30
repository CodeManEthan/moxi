"""ACP sessions in comms: binding through turns, interaction notices to directors,
and no answer path through comms."""

from __future__ import annotations

import functools
import json
import logging
import os
import subprocess
import sys
import textwrap
import time
from pathlib import Path

import pytest
from conftest import (LAUNCHES, StartFails, WrapperHandle, cache_api,
                      startup_failure_logged, wait_for_queue, wait_until)
from fake_turns import FakeSession, fake_find

import moxi_turns
from moxi import exit as moxi_exit
from moxi import paths as moxi_paths
from moxi_comms import cache, cli, listener, listeners, machine_line
from moxi_comms.adapters import acp, acp_wrapper
from moxi_comms.adapters.acp import AcpAdapter, AcpAgent, kind_for
from moxi_comms.adapters.session import stamp_tools
from moxi_comms.claimhold import ClaimServer
from moxi_comms.context import NO_SHELL_LINE, TOOLS, TOOLS_ONLY, layer_one_form
from moxi_comms.mcp import tools as mcp_tools
from moxi_comms.mcp.additions import SHELL_REACH_ENV, SHELL_REACH_OFF
from moxi_comms.paths import daemon_socket
from moxi_dev.testing import toml_string
from moxi_turns import SessionEvent
from test_codex_turns_host import spawn  # noqa: F401 -- the fixture

WORKER = "worker@proj-a"
LEAD = "lead@proj-a"


def _make_agent(tmp_path: Path, *, harness: str = "muse", name: str = "worker",
                scope: str = "proj-a", directors: tuple[str, ...] = ()) -> AcpAgent:
    qualified = f"{name}@{scope}" if scope != "global" else name
    return AcpAgent(
        qualified=qualified, name=name, scope=scope, cwd=str(tmp_path),
        harness=harness, directors=list(directors),
    )


def _session(harness: str = "muse", *, capabilities=None,
             session_id: str = "acp-ses-1") -> FakeSession:
    caps = ({"agents", "deliver", "environ", "exit", "interactions", "keep",
             "only-if-idle", "stop-handler"}
            if capabilities is None else set(capabilities))
    session = FakeSession(session_id, capabilities=caps)
    session.harness = harness
    return session


def _launch_adapter(rig, tmp_path: Path, *, harness: str = "muse", name: str = "worker",
                    scope: str = "proj-a", directors: tuple[str, ...] = (),
                    session: FakeSession | None = None, start: bool = True, **kwargs):
    agent = _make_agent(tmp_path, harness=harness, name=name, scope=scope,
                        directors=directors)
    session = session or _session(harness=harness)
    adapter = AcpAdapter(
        agent, find=fake_find(session), harness_pid=os.getpid(),
        autoreconnect=False, clock=rig.clock, **kwargs,
    )
    adapter.fake = session
    if start:
        adapter.start()
    return adapter


# ----------------------------------------------------------------- interaction notices

def test_interaction_notice_text_names_who_what_and_page_without_raw_input(tmp_path):
    env = {**os.environ, "MOXI_UI_CONFIG_HOME": str(tmp_path / "cfg")}
    ui_cfg = moxi_paths.Layout("ui").config_dir(env)
    ui_cfg.mkdir(parents=True)
    (ui_cfg / "config.toml").write_text("port = 9123\n", encoding="utf-8")

    record = {
        "interaction": "int-1",
        "session_id": "ses-42",
        "agent_id": None,
        "kind": "permission",
        "title": "Run shell\ncommand",
        "detail": {
            "title": "Run shell",
            "kind": "execute",
            "rawInput": {"command": "echo TOP_SECRET_TOKEN_VALUE"},
        },
        "closed_at": None,
        "how": None,
        "by": None,
    }
    text = listener.interaction_notice_text(
        WORKER, record, harness="muse", session_id="ses-42", env=env)
    assert WORKER in text
    assert "permission prompt: Run shell command" in text
    assert "http://127.0.0.1:9123/m/sessions/muse/ses-42" in text
    assert "TOP_SECRET_TOKEN_VALUE" not in text
    assert "\n" not in text


def test_question_and_subagent_interaction_notices_use_default_ui_port(tmp_path):
    env = {**os.environ, "MOXI_UI_CONFIG_HOME": str(tmp_path / "missing")}
    record = {
        "interaction": "int-q",
        "session_id": "child-9",
        "agent_id": "child-9",
        "kind": "question",
        "title": "Pick release channel",
        "detail": {},
        "schema": {"type": "object", "properties": {"secret": {"default": "HIDDEN"}}},
        "closed_at": None,
        "how": None,
        "by": None,
    }
    text = listener.interaction_notice_text(
        WORKER, record, harness="grok", session_id="main-1", env=env)
    assert f"{WORKER} (subagent child-9)" in text
    assert "question: Pick release channel" in text
    assert f"http://127.0.0.1:{listener.DEFAULT_UI_PORT}/m/sessions/grok/main-1" in text
    assert "HIDDEN" not in text


def test_a_harness_the_sessions_page_has_no_view_for_gets_the_pages_own_address(tmp_path):
    env = {**os.environ, "MOXI_UI_CONFIG_HOME": str(tmp_path / "missing")}
    page = f"http://127.0.0.1:{listener.DEFAULT_UI_PORT}/m/sessions/"
    assert listener.sessions_page_url("copilot", "ses-1", env=env) == page
    assert listener.sessions_page_url("muse", None, env=env) == page
    assert listener.sessions_page_url("muse", "a/b", env=env) == page + "muse/a%2Fb"


def test_the_session_views_are_ones_the_sessions_page_has():
    views = Path(__file__).parents[2] / "sessions" / "web" / "src" / "views.ts"
    if not views.is_file():
        pytest.skip("the sessions package's page source is not beside this one")
    line = next(one for one in views.read_text(encoding="utf-8").splitlines()
                if one.startswith("export const HARNESSES = "))
    assert set(listener.SESSION_VIEWS) <= set(json.loads(
        line.split("=", 1)[1].split(" as ")[0]))


def test_on_interaction_sends_one_no_reply_notice_to_directors(rig, tmp_path):
    lead = rig.shim(name="lead", scope="proj-a")
    worker = _launch_adapter(rig, tmp_path, harness="muse", directors=(LEAD,))
    try:
        assert wait_until(lambda: WORKER in rig.daemon.bindings)
        claim_sock = str(worker.claims.socket_path)
        env = {
            **os.environ,
            "MOXI_COMMS_NAME": "worker",
            "MOXI_COMMS_SCOPE": "proj-a",
            "MOXI_COMMS_DIRECTORS": LEAD,
            "MOXI_COMMS_CLAIM_SOCKET": claim_sock,
            "MOXI_COMMS_SOCKET": str(daemon_socket()),
        }
        record = {
            "interaction": "open-once-1",
            "session_id": "acp-ses-1",
            "agent_id": None,
            "kind": "permission",
            "title": "Edit deploy script",
            "detail": {"rawInput": {"token": "NEVER_LEAK_THIS"}},
            "closed_at": None,
            "how": None,
            "by": None,
        }
        event = SessionEvent(event="interaction", harness="muse",
                             session_id="acp-ses-1", env=env, interaction=record)
        assert listener.on_interaction(event) is None
        wait_for_queue(lead, 1)
        body = lead.queue[0]["text"]
        assert WORKER in body
        assert "permission prompt: Edit deploy script" in body
        assert "/m/sessions/muse/acp-ses-1" in body
        assert "NEVER_LEAK_THIS" not in body

        # The stored message carries [no reply], so replying through comms is refused.
        (msg,) = rig.record.history(rig.names_channel)
        parsed = machine_line.parse(msg.content)
        assert parsed is not None and parsed.posture == machine_line.POSTURE_NONE
        code, out = rig.cli(["reply", str(msg.id), "allow once"],
                            name="lead", scope="proj-a")
        assert code == moxi_exit.REFUSED, out

        # A duplicate open event and the closing event send no second notice.
        assert listener.on_interaction(event) is None
        closed = {**record, "closed_at": 1234.0, "how": "answered", "by": "socket"}
        assert listener.on_interaction(SessionEvent(
            event="interaction", harness="muse", session_id="acp-ses-1",
            env=env, interaction=closed)) is None
        assert len(rig.record.history(rig.names_channel)) == 1
    finally:
        worker.stop()
        worker.fake.gone("the test ended")


def test_on_interaction_sends_even_when_director_has_open_once_ask(rig, tmp_path):
    lead = rig.shim(name="lead", scope="proj-a")
    worker = _launch_adapter(rig, tmp_path, harness="muse", directors=(LEAD,))
    try:
        assert wait_until(lambda: WORKER in rig.daemon.bindings)
        code, out = rig.cli(["send", "--posture", "once", WORKER, "status?"],
                            name="lead", scope="proj-a")
        assert code == moxi_exit.OK, out
        assert wait_until(lambda: len(worker.fake.delivered) == 1)
        claim_sock = str(worker.claims.socket_path)
        env = {
            **os.environ,
            "MOXI_COMMS_NAME": "worker",
            "MOXI_COMMS_SCOPE": "proj-a",
            "MOXI_COMMS_DIRECTORS": LEAD,
            "MOXI_COMMS_CLAIM_SOCKET": claim_sock,
            "MOXI_COMMS_SOCKET": str(daemon_socket()),
        }
        record = {
            "interaction": "open-with-ask-1",
            "session_id": "acp-ses-1",
            "agent_id": None,
            "kind": "question",
            "title": "Confirm branch",
            "detail": {},
            "closed_at": None,
            "how": None,
            "by": None,
        }
        assert listener.on_interaction(SessionEvent(
            event="interaction", harness="muse", session_id="acp-ses-1",
            env=env, interaction=record)) is None
        wait_for_queue(lead, 1)
        assert "question: Confirm branch" in lead.queue[0]["text"]
    finally:
        worker.stop()
        worker.fake.gone("the test ended")


def test_a_director_that_was_never_bound_costs_the_others_no_notice(rig, tmp_path):
    lead = rig.shim(name="lead", scope="proj-a")
    directors = ("nobody@proj-a", LEAD)
    worker = _launch_adapter(rig, tmp_path, harness="muse", directors=directors)
    try:
        assert wait_until(lambda: WORKER in rig.daemon.bindings)
        env = {
            **os.environ,
            "MOXI_COMMS_NAME": "worker",
            "MOXI_COMMS_SCOPE": "proj-a",
            "MOXI_COMMS_DIRECTORS": ",".join(directors),
            "MOXI_COMMS_CLAIM_SOCKET": str(worker.claims.socket_path),
            "MOXI_COMMS_SOCKET": str(daemon_socket()),
        }
        record = {
            "interaction": "two-directors-1", "session_id": "acp-ses-1", "agent_id": None,
            "kind": "permission", "title": "Run the tests", "detail": {},
            "closed_at": None, "how": None, "by": None,
        }
        assert listener.on_interaction(SessionEvent(
            event="interaction", harness="muse", session_id="acp-ses-1",
            env=env, interaction=record)) is None
        wait_for_queue(lead, 1)
        assert "permission prompt: Run the tests" in lead.queue[0]["text"]
        assert len(lead.queue) == 1
    finally:
        worker.stop()
        worker.fake.gone("the test ended")


def test_on_interaction_skips_sessions_without_identity_or_directors(rig):
    record = {
        "interaction": "skip-1",
        "session_id": "acp-ses-1",
        "agent_id": None,
        "kind": "permission",
        "title": "Read file",
        "detail": {},
        "closed_at": None,
        "how": None,
        "by": None,
    }
    # No comms identity.
    assert listener.on_interaction(SessionEvent(
        event="interaction", harness="muse", session_id="acp-ses-1",
        env={"MOXI_COMMS_DIRECTORS": LEAD}, interaction=record)) is None
    # Comms identity, no directors.
    assert listener.on_interaction(SessionEvent(
        event="interaction", harness="muse", session_id="acp-ses-1",
        env={"MOXI_COMMS_NAME": "worker", "MOXI_COMMS_CLAIM_SOCKET": "/nonexistent"},
        interaction=record)) is None
    assert rig.record.history(rig.names_channel) == []


# ----------------------------------------------------------------- ACP adapter binding

@pytest.mark.parametrize("harness", ("copilot", "muse", "antigravity", "grok"))
def test_new_acp_harnesses_bind_read_no_cache_and_deliver_mail(rig, tmp_path, harness):
    rig.shim(name="lead", scope="proj-a")
    adapter = _launch_adapter(rig, tmp_path, harness=harness)
    try:
        assert wait_until(lambda: WORKER in rig.daemon.bindings)
        binding = rig.daemon.bindings[WORKER]
        assert binding.adapter == kind_for(harness) == harness

        # No cache clock for the four new harnesses: mail goes live, not held, and
        # the recipient is an agent (not a person).
        clock = cache.clock_state(harness, "acp-ses-1")
        assert clock.kind == cache.NO_CACHE
        assert clock.code in (cache.UNKNOWN_HARNESS, cache.MODULE_ABSENT)

        code, out = rig.cli(["send", "--posture", "none", WORKER, "hello over acp"],
                            name="lead", scope="proj-a")
        assert code == moxi_exit.OK, out
        assert wait_until(lambda: len(adapter.fake.delivered) == 1)
        sent = adapter.fake.delivered[0]
        assert "hello over acp" in sent.text
        assert (sent.by, sent.senders, sent.steer) == ("comms", (LEAD,), False)

        adapter.fake.end_turn("answer")
        assert wait_until(lambda: not adapter.hands)
    finally:
        adapter.stop()
        adapter.fake.gone("the test ended")


def test_acp_adapter_steers_interrupt_mail_only_when_steer_offered(rig, tmp_path):
    rig.shim(name="lead", scope="proj-a")
    steerable = _session(harness="grok", capabilities={
        "agents", "deliver", "environ", "exit", "interactions", "keep",
        "only-if-idle", "steer", "stop-handler",
    })
    adapter = _launch_adapter(rig, tmp_path, harness="grok", session=steerable)
    try:
        assert wait_until(lambda: WORKER in rig.daemon.bindings)
        steerable.start_turn()
        assert wait_until(lambda: adapter.turn_open)
        code, out = rig.cli(["send", "--posture", "none", "--interrupt", WORKER,
                             "urgent note"], name="lead", scope="proj-a")
        assert code == moxi_exit.OK, out
        assert wait_until(lambda: len(steerable.delivered) == 1)
        assert steerable.delivered[0].steer
        assert "urgent note" in steerable.delivered[0].text
        steerable.end_turn("answer")
        assert wait_until(lambda: not adapter.hands)
    finally:
        adapter.stop()
        steerable.gone("the test ended")


def test_acp_adapter_waits_for_idle_on_interrupt_when_steer_not_offered(rig, tmp_path):
    rig.shim(name="lead", scope="proj-a")
    no_steer = _session(harness="copilot", capabilities={
        "agents", "deliver", "environ", "exit", "interactions", "keep", "only-if-idle",
    })
    adapter = _launch_adapter(rig, tmp_path, harness="copilot", session=no_steer)
    try:
        assert wait_until(lambda: WORKER in rig.daemon.bindings)
        no_steer.start_turn()
        assert wait_until(lambda: adapter.turn_open)
        code, out = rig.cli(["send", "--posture", "none", "--interrupt", WORKER,
                             "wait for idle"], name="lead", scope="proj-a")
        assert code == moxi_exit.OK, out
        assert wait_until(lambda: len(adapter.queue) == 1)
        assert no_steer.delivered == []
        no_steer.end_turn("answer")
        assert wait_until(lambda: len(no_steer.delivered) == 1)
        assert not no_steer.delivered[0].steer
        assert "wait for idle" in no_steer.delivered[0].text
    finally:
        adapter.stop()
        no_steer.gone("the test ended")


def test_an_opencode_acp_session_takes_mail(rig, tmp_path):
    """turns' ACP host reports no cache evidence for OpenCode, so the adapter reads it:
    without it every send to the session is refused as unread."""
    rig.shim(name="lead", scope="proj-a")
    reads = []

    def read_opencode(env, cwd, *, agent_version=None):
        reads.append(cwd)
        return str(tmp_path / "opencode.db"), {"agent": "build",
                                               "model": "opencode/big-pickle"}, None

    adapter = _launch_adapter(rig, tmp_path, harness="opencode",
                              read_opencode=read_opencode)
    try:
        assert reads == [str(tmp_path)]
        report = adapter.session_report(register=True)
        assert report["cache_source"] == str(tmp_path / "opencode.db")
        assert report["agent_model"]["agent"] == "build"
        assert report["cache_store"] is None
        assert wait_until(lambda: WORKER in rig.daemon.bindings)
        code, out = rig.cli(["send", "--posture", "none", WORKER, "hello opencode"],
                            name="lead", scope="proj-a")
        assert code == moxi_exit.OK, out
        assert wait_until(lambda: len(adapter.fake.delivered) == 1)
    finally:
        adapter.stop()
        adapter.fake.gone("the test ended")


def test_opencodes_evidence_is_asked_of_the_command_the_acp_host_starts(tmp_path,
                                                                       monkeypatch):
    import moxi_turns

    monkeypatch.setattr(moxi_turns, "acp_command",
                        lambda profile, env: ("/opt/opencode", "acp"), raising=False)
    answers = {"--version": (0, "1.19.6\n"),
               "db": (0, "a line of noise\n/data/opencode.db\n"),
               "debug": (0, json.dumps({"model": "a/b", "agent": {}}))}
    asked = []

    def run(binary, args, *, env, cwd, timeout_s):
        asked.append((binary, args[0], cwd, timeout_s))
        return answers[args[0]]

    source, model, store = acp.opencode_evidence({"PATH": ""}, str(tmp_path), run=run)
    assert source == "/data/opencode.db" and store is None
    assert model["agent"] == "build"
    assert asked == [("/opt/opencode", "--version", str(tmp_path), acp.OPENCODE_READ_S),
                     ("/opt/opencode", "db", str(tmp_path), acp.OPENCODE_READ_S),
                     ("/opt/opencode", "debug", str(tmp_path), acp.OPENCODE_READ_S)]

    answers.update(db=(1, ""), debug=(0, "not json"))
    assert acp.opencode_evidence({"PATH": ""}, str(tmp_path), run=run) == (None, None,
                                                                            None)


#: What an OpenCode 2 prints for the commands comms' ACP adapter may run there.
OC2_AGENTS = json.dumps([
    {"id": "build", "name": "build", "mode": "primary", "hidden": False, "permissions": [],
     "model": {"id": "big-pickle", "providerID": "opencode"}},
    {"id": "general", "name": "general", "mode": "subagent", "hidden": False,
     "permissions": []}])
OC2_READS = {"debug paths": (0, "home /h\ndb   /h/data/opencode.db\n"),
             "--standalone debug agents": (0, OC2_AGENTS),
             "--standalone debug config": (0, "[]")}


@pytest.mark.parametrize("printed", ["opencode v2.7.0\n", "2.4.3\n"])
def test_opencode_2_reads_both_facts_by_commands_that_start_no_background_service(
        tmp_path, monkeypatch, printed):
    # On 2.x `db path` is gone, and `debug config` and a plain `models` start a service
    # that stays: only `--version`, `debug paths` and `--standalone` commands run.
    import moxi_turns

    monkeypatch.setattr(moxi_turns, "acp_command",
                        lambda profile, env: ("/opt/opencode", "acp"), raising=False)
    asked = []

    def run(binary, args, *, env, cwd, timeout_s):
        asked.append(" ".join(args))
        return (0, printed) if args == ["--version"] else OC2_READS[" ".join(args)]

    assert acp.opencode_evidence({"PATH": ""}, str(tmp_path), run=run) == (
        "/h/data/opencode.db", {"agent": "build", "model": "opencode/big-pickle"},
        acp.OPENCODE_2_STORE)
    assert acp.OPENCODE_2_STORE == "opencode-2"
    assert asked == ["--version", "debug paths", "--standalone debug agents",
                     "--standalone debug config"]


@pytest.mark.parametrize(("broken", "want"), [
    ({"debug paths": (1, "")}, (None, "read")),
    ({"debug paths": (0, "home /h\n")}, (None, "read")),
    ({"--standalone debug agents": (1, "")}, ("read", None)),
    ({"--standalone debug config": (0, "not json")}, ("read", None)),
    ({"--standalone debug config": (0, json.dumps([{"type": "document", "path": "/p",
                                                     "info": {"default_agent": "gone"}}]))},
     ("read", None)),
])
def test_an_opencode_2_fact_that_cant_be_read_is_none_and_stops_nothing(
        tmp_path, monkeypatch, caplog, broken, want):
    import moxi_turns

    monkeypatch.setattr(moxi_turns, "acp_command",
                        lambda profile, env: ("/opt/opencode", "acp"), raising=False)
    answers = {**OC2_READS, **broken}

    def run(binary, args, *, env, cwd, timeout_s):
        return (0, "2.7.0\n") if args == ["--version"] else answers[" ".join(args)]

    caplog.set_level(logging.INFO, logger="comms")
    source, model, store = acp.opencode_evidence({"PATH": ""}, str(tmp_path), run=run)
    assert store == acp.OPENCODE_2_STORE
    assert ("read" if source else None, "read" if model else None) == want
    assert [r.getMessage() for r in caplog.records
            if "evidence is incomplete" in r.getMessage()] == [
        "OpenCode 2's cache evidence is incomplete (database %s, default agent %s)" % (
            "read" if source else "unread", "read" if model else "unread")]


def test_a_turns_that_cant_read_opencode_2s_facts_asks_nothing_more(tmp_path, monkeypatch):
    import moxi_turns

    monkeypatch.setattr(moxi_turns, "acp_command",
                        lambda profile, env: ("/opt/opencode", "acp"), raising=False)
    monkeypatch.delattr(moxi_turns.opencode, "agent_model_2")
    asked = []

    def run(binary, args, *, env, cwd, timeout_s):
        asked.append(" ".join(args))
        return (0, "2.7.0\n")

    assert acp.opencode_evidence({"PATH": ""}, str(tmp_path), run=run) == (
        None, None, acp.OPENCODE_2_STORE)
    assert asked == ["--version"]


@pytest.mark.parametrize("answer", [(1, ""), (0, ""), (0, "no number\n"),
                                    (0, "opencode v3.0.0\n"), (0, "0.9.1\n"),
                                    (0, "update 2.8.1 available\n"),
                                    (0, "1.19.6\nopencode v2.7.0\n")])
def test_a_version_that_cant_be_read_as_1_or_2_asks_nothing_more(tmp_path, monkeypatch,
                                                                answer):
    import moxi_turns

    monkeypatch.setattr(moxi_turns, "acp_command",
                        lambda profile, env: ("/opt/opencode", "acp"), raising=False)
    asked = []

    def run(binary, args, *, env, cwd, timeout_s):
        asked.append(list(args))
        return answer if args == ["--version"] else (0, "")

    assert acp.opencode_evidence({"PATH": ""}, str(tmp_path), run=run) == (
        None, None, cache.UNKNOWN_OPENCODE)
    assert asked == [["--version"]]


def opencode_commands(monkeypatch, command, answers):
    """turns' ACP host starts `command` for OpenCode; `answers` is what each OpenCode
    command prints, by its first word (a command it doesn't name fails). The reader
    `opencode_evidence` over that, and the commands it ran."""
    import moxi_turns

    monkeypatch.setattr(moxi_turns, "acp_command", lambda profile, env: command,
                        raising=False)
    asked = []

    def run(binary, args, *, env, cwd, timeout_s):
        asked.append((binary, " ".join(args)))
        answer = answers.get(args[0], (1, ""))
        if isinstance(answer, BaseException):
            raise answer
        return answer

    return functools.partial(acp.opencode_evidence, run=run), asked


def opencode_session(version):
    """The ACP host's OpenCode session, its `session` answer naming the version the agent
    reported (none for None)."""
    session = _session(harness="opencode")
    session.info = {} if version is None else {"agent_version": version}
    return session


def send_to_worker(rig, text):
    code, out = rig.cli(["send", "--posture", "none", WORKER, text],
                        name="lead", scope="proj-a")
    return code, out


def posted(rig):
    return rig.record.history(rig.names_channel)


#: What OpenCode 1 answers `db path` and `debug config` with, and a `--version` that
#: hangs (its time ran out), fails or prints a notice above the version.
OPENCODE_1_READS = {"db": (0, "/data/opencode.db\n"),
                    "debug": (0, json.dumps({"model": "a/b", "agent": {}}))}
BAD_VERSION = {"hangs": (-2, ""), "fails": (1, ""),
               "notice": (0, "update 2.8.1 available\n")}


@pytest.mark.parametrize("printed", sorted(BAD_VERSION))
def test_an_opencode_1_agent_takes_mail_whatever_its_command_prints(rig, tmp_path,
                                                                   monkeypatch, printed):
    """The agent's own version decides: `--version` is never asked, and OpenCode 1's
    evidence is read and its mail goes, as before."""
    from test_cache_clock import OcDb

    cache_api()
    db = OcDb(tmp_path / "opencode" / "opencode.db")
    db.session("acp-ses-1", model=("anthropic", "claude-A"))
    db.request("acp-ses-1", time.time() - 60, "anthropic", "claude-A")
    rig.shim(name="lead", scope="proj-a")
    read, asked = opencode_commands(monkeypatch, ("/opt/opencode", "acp"), {
        "db": (0, f"{db.path}\n"), "debug": (0, json.dumps({"agent": {}})),
        "--version": BAD_VERSION[printed]})
    adapter = _launch_adapter(rig, tmp_path, harness="opencode", read_opencode=read,
                              session=opencode_session("1.19.6"))
    try:
        assert asked == [("/opt/opencode", "db path"), ("/opt/opencode", "debug config")]
        assert wait_until(lambda: WORKER in rig.daemon.bindings)
        assert wait_until(
            lambda: rig.daemon.bindings[WORKER].cache_source == str(db.path))
        assert rig.daemon._read(rig.daemon.bindings[WORKER]).kind == cache.WARM
        code, out = send_to_worker(rig, "hello opencode 1")
        assert code == moxi_exit.OK, out
        assert wait_until(lambda: len(adapter.fake.delivered) == 1)
    finally:
        adapter.stop()
        adapter.fake.gone("the test ended")


@pytest.mark.parametrize("printed", ["1.19.6\n", "update 2.8.1 available\n1.19.6\n"])
def test_with_no_version_from_the_agent_a_line_that_is_a_version_counts(
        tmp_path, monkeypatch, printed):
    read, asked = opencode_commands(monkeypatch, ("/opt/opencode", "acp"),
                                    {**OPENCODE_1_READS, "--version": (0, printed)})
    source, model, store = read({"PATH": ""}, str(tmp_path))
    assert (source, store) == ("/data/opencode.db", None) and model["agent"] == "build"
    assert [args for _, args in asked] == ["--version", "db path", "debug config"]


def test_an_opencode_2_agent_is_asked_nothing_though_its_command_says_1(
        rig, tmp_path, monkeypatch):
    monkeypatch.delattr(cache_api(), "STORES", raising=False)
    rig.shim(name="lead", scope="proj-a")
    read, asked = opencode_commands(monkeypatch, ("/opt/opencode", "acp"),
                                    {**OPENCODE_1_READS, "--version": (0, "1.19.6\n")})
    adapter = _launch_adapter(rig, tmp_path, harness="opencode", read_opencode=read,
                              session=opencode_session("2.7.0"))
    try:
        assert [args for _, args in asked] == ["debug paths", "--standalone debug agents"], \
            "neither db path nor debug config, nor --version"
        assert wait_until(lambda: WORKER in rig.daemon.bindings)
        assert wait_until(lambda: rig.daemon.bindings[WORKER].named_store == "opencode-2")
        code, out = send_to_worker(rig, "hello opencode 2")
        assert code == moxi_exit.OK, out
        assert wait_until(lambda: len(adapter.fake.delivered) == 1)
    finally:
        adapter.stop()
        adapter.fake.gone("the test ended")


#: The words a refused send to an OpenCode comms couldn't tell says.
CANT_TELL = ("Nothing was sent: comms could not read worker@proj-a's cache (comms "
             "couldn't tell which OpenCode this is: its version read as neither 1.x nor "
             "2.x).")


@pytest.mark.parametrize("case", ["wrapper", "two-majors", "agent-says-3"])
def test_an_opencode_comms_cant_tell_is_asked_nothing_and_its_mail_refused(
        rig, tmp_path, monkeypatch, case):
    """A wrapper's first word is another program, whose own `--version` says nothing of
    OpenCode; an output with two majors tells nothing; an agent's 3.x is neither."""
    cache_api()
    rig.shim(name="lead", scope="proj-a")
    command = (("node", "path/to/wrapper.js", "acp") if case == "wrapper"
               else ("/opt/opencode", "acp"))
    printed = (0, "1.19.6\n2.7.0\n") if case == "two-majors" else (0, "22.1.0\n")
    read, asked = opencode_commands(monkeypatch, command,
                                    {**OPENCODE_1_READS, "--version": printed})
    adapter = _launch_adapter(rig, tmp_path, harness="opencode", read_opencode=read,
                              session=opencode_session("3.0.0" if case == "agent-says-3"
                                                       else None))
    try:
        assert [args for _, args in asked] == (["--version"] if case == "two-majors"
                                               else [])
        assert wait_until(lambda: WORKER in rig.daemon.bindings)
        assert wait_until(lambda: rig.daemon.bindings[WORKER].named_store
                          == cache.UNKNOWN_OPENCODE)
        before = len(posted(rig))
        code, out = send_to_worker(rig, "is anyone there")
        assert code == moxi_exit.TEMPFAIL, out
        assert out.splitlines()[0] == CANT_TELL
        assert len(posted(rig)) == before, "the refusal writes no message"
        assert adapter.fake.delivered == []
    finally:
        adapter.stop()
        adapter.fake.gone("the test ended")


@pytest.mark.parametrize("command", ["opencode", "/usr/local/bin/opencode",
                                     "C:\\Tools\\OpenCode.cmd", "opencode.exe"])
def test_opencode_itself_is_asked_its_version(tmp_path, monkeypatch, command):
    read, asked = opencode_commands(monkeypatch, (command, "acp"),
                                    {"--version": (0, "opencode v2.7.0\n")})
    assert read({"PATH": ""}, str(tmp_path)) == (None, None, acp.OPENCODE_2_STORE)
    assert asked[0] == (command, "--version")
    assert [args for _, args in asked[1:]] == ["debug paths", "--standalone debug agents"]


def test_an_opencode_2_acp_session_takes_mail_with_cache_installed(rig, tmp_path,
                                                                   monkeypatch):
    """With cache installed and no clock for OpenCode 2's store, the session reads
    `no-cache`: mail goes in instead of being refused as unread."""
    monkeypatch.delattr(cache_api(), "STORES", raising=False)
    rig.shim(name="lead", scope="proj-a")
    adapter = _launch_adapter(rig, tmp_path, harness="opencode",
                              read_opencode=lambda env, cwd, **_: (None, None,
                                                                   "opencode-2"))
    try:
        report = adapter.session_report(register=True)
        assert report["cache_store"] == "opencode-2" and "cache_source" not in report
        assert wait_until(lambda: WORKER in rig.daemon.bindings)
        assert wait_until(lambda: rig.daemon.bindings[WORKER].named_store == "opencode-2")
        code, out = rig.cli(["send", "--posture", "none", WORKER, "hello opencode 2"],
                            name="lead", scope="proj-a")
        assert code == moxi_exit.OK, out
        assert wait_until(lambda: len(adapter.fake.delivered) == 1)
    finally:
        adapter.stop()
        adapter.fake.gone("the test ended")


def test_an_opencode_2_acp_session_whose_database_was_read_is_asked_of_a_cache_listing_it(
        rig, tmp_path, monkeypatch):
    """Once the adapter reads a database and cache lists `opencode-2`, the daemon asks
    cache for the session's clock; a cache without the name reads `no-clock`."""
    from test_cache_clock import lists_store

    cache_api()
    lists_store(monkeypatch, "opencode-2")
    rig.shim(name="lead", scope="proj-a")
    db = tmp_path / "opencode.db"
    adapter = _launch_adapter(rig, tmp_path, harness="opencode",
                              read_opencode=lambda env, cwd, **_: (
                                  str(db), {"agent": "build", "model": None},
                                  "opencode-2"))
    try:
        report = adapter.session_report(register=True)
        assert (report["cache_store"], report["cache_source"]) == ("opencode-2", str(db))
        assert wait_until(lambda: WORKER in rig.daemon.bindings)
        binding = rig.daemon.bindings[WORKER]
        assert wait_until(lambda: binding.named_store == "opencode-2")
        asked = []
        real = cache_api().read

        def read(*a, **kw):
            asked.append(kw.get("cache_source"))
            return real(*a, **kw)

        monkeypatch.setattr(cache_api(), "read", read)
        clock = rig.daemon._read(binding)
        assert clock.code != cache.NO_CLOCK and asked == [str(db)]
        monkeypatch.setattr(cache_api(), "STORES", (), raising=False)
        clock = rig.daemon._read(binding)
        assert (clock.kind, clock.code) == (cache.NO_CACHE, cache.NO_CLOCK)
    finally:
        adapter.stop()
        adapter.fake.gone("the test ended")


def test_comms_exposes_no_interaction_answer_path():
    """Answers are offered only on the Sessions page and to turns' own policy."""
    sub = [a for a in cli.build_parser()._actions
           if hasattr(a, "choices") and a.dest == "verb"][0]
    assert not [v for v in sub.choices if "answer" in v or "interact" in v]
    assert not [name for name in mcp_tools.NAMES_OF_TOOLS
                if "answer" in name or "interact" in name]
    assert not hasattr(AcpAdapter, "answer_interaction")
    assert not hasattr(ClaimServer, "answer_interaction")


# ----------------------------------------------------------------- ACP wrapper CLI

def test_acp_wrapper_dry_run_builds_host_argv_and_writes_layer_one(tmp_path, capsys):
    extra = tmp_path / "seat.md"
    extra.write_text("Seat instructions here.\n", encoding="utf-8")
    code = cli.main([
        "acp", "--harness", "muse", "--name", "worker", "--scope", "proj-a",
        "--director", LEAD, "--cwd", str(tmp_path),
        "--instructions-file", str(extra), "--agent-arg=--flag", "--dry-run",
    ], prog="moxi comms")
    assert code == moxi_exit.OK
    out = capsys.readouterr().out
    assert "identity   worker@proj-a" in out
    assert "acp        muse (a new session at this launch)" in out
    launch_line = next(line for line in out.splitlines() if line.startswith("  launch"))
    assert "--harness muse" in launch_line
    assert f"--cwd {tmp_path}" in launch_line
    assert "--agent-arg=--flag" in launch_line
    assert "--instructions-file" in launch_line
    instructions_path = Path(launch_line.split("--instructions-file ")[1].split()[0])
    content = instructions_path.read_text(encoding="utf-8")
    assert "moxi comms send" in content
    assert "Seat instructions here." in content


def test_acp_wrapper_refuses_unknown_harness_and_bad_mode(tmp_path, capsys):
    code = acp_wrapper.main(["--harness", "no-such-harness", "--name", "worker",
                             "--dry-run"])
    assert code == moxi_exit.USAGE
    assert "no ACP profile for 'no-such-harness'" in capsys.readouterr().err

    code = acp_wrapper.main(["--harness", "muse", "--name", "worker",
                             "--mode", "no-such-mode", "--dry-run"])
    assert code == moxi_exit.USAGE
    assert "has no session mode" in capsys.readouterr().err


def test_acp_wrapper_skips_layer_one_file_for_claude_harness(tmp_path):
    args = acp_wrapper.build_parser().parse_args([
        "--harness", "claude", "--name", "worker", "--cwd", str(tmp_path),
    ])
    item = acp_wrapper.plan(args, check_profile=lambda _h, _m: None)
    assert item.writes_layer_one is False
    argv = item.host_argv("moxi-turns-acp-host")
    assert "--instructions-file" not in argv


# --------------------------------------------------------------------------- the host's options

#: Options of `moxi comms acp` the wrapper reads itself: comms' own, and the three every
#: such wrapper takes.
NOT_HANDED_ON = frozenset({
    "--comms-tools",
    "--cwd",
    "--director",
    "--dry-run",
    "--global",
    "--harness",
    "--instructions-file",
    "--lead",
    "--name",
    "--no-policy-directors",
    "--project",
    "--scope",
    "--steered-by",
})

#: Every option of `ACP_WRAPPER_FLAGS`, given at once, with its value when it takes one.
EVERY_HOST_OPTION = {
    "--add-dir": ["--add-dir", "folder one"],
    "--agent-arg": ["--agent-arg=--flag"],
    "--effort": ["--effort", "high"],
    "--keep-stricter": ["--keep-stricter"],
    "--mode": ["--mode", "auto"],
    "--model": ["--model", "model m"],
    "--needs-guards": ["--needs-guards"],
    "--off-posture": ["--off-posture"],
    "--resume": ["--resume", "ses-1"],
}


def _host_argv(tmp_path, *words, harness: str = "antigravity", endpoint=None):
    args = acp_wrapper.build_parser().parse_args([
        "--harness", harness, "--name", "worker", "--cwd", str(tmp_path), *words])
    item = acp_wrapper.plan(args, check_profile=lambda _h, _m: None, endpoint=endpoint)
    return item, item.host_argv("moxi-turns-acp-host")


def test_each_host_option_reaches_the_host_once_with_its_spaces(tmp_path):
    _item, argv = _host_argv(
        tmp_path, "--model", "model with spaces", "--effort", "high",
        "--add-dir", "second folder", "--agent-arg=--first", "--resume", "ses 1",
        "--mode", "auto", "--add-dir", "a folder", "--keep-stricter", "--needs-guards",
        "--off-posture", "--agent-arg", "second word")
    flags = argv[5:argv.index("--instructions-file")]
    for flag in sorted(acp_wrapper.ACP_WRAPPER_FLAGS - {"--add-dir", "--agent-arg"}):
        assert flags.count(flag) == 1, flag
    pairs = {flag: flags[flags.index(flag) + 1]
             for flag in ("--model", "--effort", "--resume", "--mode")}
    assert pairs == {"--model": "model with spaces", "--effort": "high",
                     "--resume": "ses 1", "--mode": "auto"}
    added_dirs = [flags[at + 1] for at, word in enumerate(flags) if word == "--add-dir"]
    assert added_dirs == ["second folder", "a folder"]
    agent_words = [word for word in flags if word.startswith("--agent-arg")]
    assert agent_words == ["--agent-arg=--first", "--agent-arg=second word"]
    assert len(flags) == 2 * 6 + 3 + 2


def test_an_agent_word_with_a_dash_reaches_the_host_as_one_word(tmp_path):
    _item, argv = _host_argv(tmp_path, "--agent-arg=--flag", "--agent-arg=-x",
                             harness="muse")
    assert [w for w in argv if "--flag" in w or w.endswith("-x")] == [
        "--agent-arg=--flag", "--agent-arg=-x"]
    assert "--flag" not in argv and "-x" not in argv


def test_the_acp_wrapper_flags_are_the_parsers_host_options(tmp_path):
    parser = acp_wrapper.build_parser()
    options = {word for action in parser._actions for word in action.option_strings}
    assert options - {"-h", "--help"} - NOT_HANDED_ON == acp_wrapper.ACP_WRAPPER_FLAGS
    assert set(EVERY_HOST_OPTION) == acp_wrapper.ACP_WRAPPER_FLAGS

    _item, argv = _host_argv(tmp_path, *(w for ws in EVERY_HOST_OPTION.values()
                                         for w in ws))
    for flag in sorted(acp_wrapper.ACP_WRAPPER_FLAGS):
        assert any(word == flag or word.startswith(flag + "=") for word in argv), flag


def test_turns_acp_host_takes_every_option_the_wrapper_hands_on(tmp_path):
    """The installed host's parser takes every word the wrapper composed: given a
    harness turns doesn't know, it ends past its parser, with turns' own refusal, and
    one option it doesn't have ends it as a usage error. No harness starts."""
    host = moxi_paths.script(acp_wrapper.HOST)
    assert host is not None
    _item, argv = _host_argv(tmp_path, *(w for ws in EVERY_HOST_OPTION.values()
                                         for w in ws), "--add-dir", "folder two")
    told = tmp_path / "told.md"
    told.write_text("instructions\n", encoding="utf-8")
    argv[argv.index("--instructions-file") + 1] = str(told)
    argv[argv.index("--harness") + 1] = "no-such-harness"
    argv[0] = str(host)

    def run(words):
        return subprocess.run(words, capture_output=True, text=True, timeout=60,
                              env=dict(os.environ), stdin=subprocess.DEVNULL)

    taken = run(argv)
    assert taken.returncode == moxi_exit.ERROR, taken.stderr
    assert "unknown ACP harness" in taken.stderr
    assert "unrecognized arguments" not in taken.stderr

    refused = run([*argv, "--no-such-option"])
    assert refused.returncode == moxi_exit.USAGE, refused.stderr
    assert "unrecognized arguments" in refused.stderr


TOOLS_URL = "http://127.0.0.1:9/mcp"


def _taught(tmp_path, harness, mode, *, tools=True, inherited=None):
    words = [] if mode is None else ["--mode", mode]
    args = acp_wrapper.build_parser().parse_args([
        "--harness", harness, "--name", "worker", "--cwd", str(tmp_path), *words])
    item = acp_wrapper.plan(args, endpoint=lambda: (TOOLS_URL if tools else None, ""))
    base = {"PATH": os.environ.get("PATH", "")}
    if inherited is not None:
        base[SHELL_REACH_ENV] = inherited
    env = item.env(base)
    stamp_tools(env, item.tools_url, token="placeholder")
    lines: list[str] = []
    acp_wrapper.print_plan(item, item.host_argv("moxi-turns-acp-host"), say=lines.append)
    shell = [line for line in lines if line.startswith("  shell")]
    return env.get(SHELL_REACH_ENV), layer_one_form(env), shell


def test_an_antigravity_session_in_auto_is_taught_the_tools_only(tmp_path):
    stamp, form, shell = _taught(tmp_path, "antigravity", "auto")
    assert (stamp, form) == (SHELL_REACH_OFF, TOOLS_ONLY)
    assert shell == ["  shell      can't reach comms; the agent sends through comms' "
                     f"tools ({SHELL_REACH_ENV}={SHELL_REACH_OFF})"]
    for mode in ("default", "accept-edits", "plan", None):
        assert _taught(tmp_path, "antigravity", mode) == (None, TOOLS, []), mode
    assert _taught(tmp_path, "antigravity", "auto", tools=False) == (None, None, [])
    assert _taught(tmp_path, "grok", "auto") == (None, TOOLS, [])
    for mode in (None, *moxi_turns.acp_profile("muse").modes):
        assert "auto" != mode
        assert _taught(tmp_path, "muse", mode) == (None, TOOLS, []), mode
    assert _taught(tmp_path, "antigravity", "default",
                   inherited=SHELL_REACH_OFF) == (None, TOOLS, [])
    assert _taught(tmp_path, "antigravity", "auto", tools=False,
                   inherited=SHELL_REACH_OFF) == (None, None, [])


def test_the_dry_run_of_an_antigravity_session_in_auto_writes_the_tools_only_text(
        tmp_path, capsys, monkeypatch):
    monkeypatch.setattr(acp_wrapper, "tools_endpoint", lambda: (TOOLS_URL, ""))
    code = acp_wrapper.main(["--harness", "antigravity", "--name", "probe", "--cwd",
                             str(tmp_path), "--mode", "auto", "--model", "M",
                             "--effort", "high", "--add-dir", "D", "--dry-run"])
    assert code == moxi_exit.OK
    out = capsys.readouterr().out
    launch_line = next(line for line in out.splitlines() if line.startswith("  launch"))
    assert "--mode auto --model M --effort high --add-dir D" in launch_line
    assert "  shell      can't reach comms" in out
    told = Path(launch_line.split("--instructions-file ")[1].split()[0])
    assert NO_SHELL_LINE in told.read_text(encoding="utf-8")


@LAUNCHES
def test_acp_wrapper_exits_tempfail_when_bind_is_unanswered(tmp_path):
    child = textwrap.dedent("""
        import json, sys, time
        from moxi_comms.adapters import acp_wrapper

        cwd = sys.argv[1]
        execs = []

        def exec_(binary, argv, env):
            execs.append([str(binary), list(argv)])
            return 0

        def silent(*_args):
            time.sleep(1.0)
            return 0

        acp_wrapper._adapter_process = silent
        args = acp_wrapper.build_parser().parse_args([
            "--harness", "muse", "--name", "silent", "--cwd", cwd,
        ])
        item = acp_wrapper.plan(args, endpoint=lambda: (None, "comms daemon is offline"))
        code = acp_wrapper.start(item, "/bin/true", ready_wait_s=0.3, exec_=exec_, roster={})
        print(json.dumps({"code": code, "execs": execs}))
    """)
    proc = subprocess.run(
        [sys.executable, "-c", child, str(tmp_path)],
        env=dict(os.environ), capture_output=True, text=True, timeout=30,
    )
    assert proc.returncode == 0, proc.stderr
    out = json.loads(proc.stdout.strip().splitlines()[-1])
    assert (out["code"], out["execs"]) == (moxi_exit.TEMPFAIL, [])


@LAUNCHES
def test_acp_wrapper_binds_the_name_before_it_execs_the_host(rig, tmp_path):
    """The forked adapter holds the name by the time the host is started, layer one is
    written by then, and the name goes when the launch's process ends."""
    child = textwrap.dedent("""
        import json, os, sys
        from moxi_comms.adapters import acp_wrapper

        def exec_(binary, argv, env):
            told = argv[argv.index("--instructions-file") + 1]
            print(json.dumps({"argv": argv, "name": env["MOXI_COMMS_NAME"],
                              "claim": env["MOXI_COMMS_CLAIM_SOCKET"],
                              "layer": open(told, encoding="utf-8").read()}), flush=True)
            sys.stdin.readline()
            return 0

        args = acp_wrapper.build_parser().parse_args([
            "--harness", "muse", "--name", "worker", "--scope", "proj-a",
            "--cwd", sys.argv[1]])
        item = acp_wrapper.plan(args, endpoint=lambda: (None, ""))
        raise SystemExit(acp_wrapper.start(item, "/opt/acp-host", exec_=exec_, roster={}))
    """)
    proc = subprocess.Popen(
        [sys.executable, "-c", child, str(tmp_path)], env=dict(os.environ),
        stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    try:
        line = proc.stdout.readline()
        assert line, proc.stderr.read()
        told = json.loads(line)
        assert told["argv"][:5] == ["/opt/acp-host", "--harness", "muse", "--cwd",
                                    str(tmp_path)]
        assert told["name"] == "worker"
        assert "moxi comms send" in told["layer"]
        assert rig.daemon.bindings[WORKER].adapter == "muse"
    finally:
        _out, err = proc.communicate("\n", timeout=30)
    assert proc.returncode == 0, err
    assert wait_until(lambda: WORKER not in rig.daemon.bindings)


_WRAPPER_CHILD = textwrap.dedent("""
    import json, sys
    from moxi_comms.adapters import acp_wrapper

    execs = []

    def exec_(binary, argv, env):
        execs.append(list(argv))
        print(json.dumps({"execs": execs}), flush=True)
        sys.stdin.readline()
        return 0

    args = acp_wrapper.build_parser().parse_args([
        "--harness", "muse", "--name", "worker", "--scope", "proj-a",
        "--cwd", sys.argv[1], *sys.argv[2:]])
    item = acp_wrapper.plan(args, endpoint=lambda: (None, ""))
    code = acp_wrapper.start(item, "/opt/acp-host", exec_=exec_, roster={})
    print(json.dumps({"code": code, "execs": execs}), flush=True)
""")


def _wrapper(tmp_path, *words):
    """comms' real ACP wrapper for WORKER, its host a stand-in that says it was started
    and waits for a line on stdin."""
    return subprocess.Popen(
        [sys.executable, "-c", _WRAPPER_CHILD, str(tmp_path), *words],
        env=dict(os.environ), stdin=subprocess.PIPE, stdout=subprocess.PIPE,
        stderr=subprocess.PIPE, text=True)


@LAUNCHES
def test_acp_wrapper_refuses_a_name_another_session_holds_and_starts_no_host(
        rig, tmp_path):
    """A launch into a name another session holds ends with 3 and the daemon's words,
    and its host never starts: it doesn't wait for the name and run without it."""
    holder = _launch_adapter(rig, tmp_path)
    try:
        assert rig.daemon.bindings[WORKER].adapter == "muse"
        wrapper = _wrapper(tmp_path)
        try:
            out, err = wrapper.communicate("\n", timeout=60)
        finally:
            if wrapper.poll() is None:
                wrapper.kill()
                wrapper.wait()
        told = json.loads(out.strip().splitlines()[-1])
        assert (wrapper.returncode, told) == (0, {"code": moxi_exit.REFUSED, "execs": []})
        assert "worker@proj-a was not launched" in err
        assert rig.daemon.bindings[WORKER].adapter == "muse", "the holder keeps it"
    finally:
        holder.stop()


@LAUNCHES
def test_acp_wrapper_resumes_its_own_name_once_the_earlier_session_let_it_go(
        rig, tmp_path):
    """The launch's own name, held by its earlier session until that ended, binds again
    for its resume, and the host starts told to resume."""
    earlier = _launch_adapter(rig, tmp_path)
    earlier.stop()
    assert wait_until(lambda: WORKER not in rig.daemon.bindings)
    wrapper = _wrapper(tmp_path, "--resume", "acp-ses-1")
    try:
        line = wrapper.stdout.readline()
        assert line, wrapper.stderr.read()
        (argv,) = json.loads(line)["execs"]
        assert argv[argv.index("--resume") + 1] == "acp-ses-1"
        assert rig.daemon.bindings[WORKER].adapter == "muse"
    finally:
        _out, err = wrapper.communicate("\n", timeout=60)
    assert wrapper.returncode == 0, err
    assert wait_until(lambda: WORKER not in rig.daemon.bindings)


# ----------------------------------------------------------------- end-to-end with real ACP host

_STUB_ACP_AGENT = textwrap.dedent("""
    import json, sys

    def send(frame):
        print(json.dumps(frame, separators=(",", ":")), flush=True)

    pending_prompt = None
    session_id = "acp-e2e-1"

    for line in sys.stdin:
        frame = json.loads(line)
        method = frame.get("method")
        req_id = frame.get("id")
        if method is None and req_id == "perm-1":
            if pending_prompt is not None:
                send({"jsonrpc": "2.0", "method": "session/update", "params": {
                    "sessionId": session_id,
                    "update": {"sessionUpdate": "agent_message_chunk",
                               "content": {"type": "text", "text": "approved"}},
                }})
                send({"jsonrpc": "2.0", "id": pending_prompt,
                      "result": {"stopReason": "end_turn"}})
                pending_prompt = None
            continue
        if method == "initialize":
            send({"jsonrpc": "2.0", "id": req_id, "result": {
                "protocolVersion": 1,
                "agentInfo": {"name": "muse", "version": "1.0"},
                "agentCapabilities": {},
            }})
        elif method == "session/new":
            send({"jsonrpc": "2.0", "id": req_id,
                  "result": {"sessionId": session_id}})
        elif method == "session/prompt":
            pending_prompt = req_id
            asked = json.dumps(frame["params"]["prompt"])
            title = next((word for word in ("allowed call", "refused call")
                          if word in asked), "Run deployment check")
            send({"jsonrpc": "2.0", "id": "perm-1",
                  "method": "session/request_permission",
                  "params": {
                      "sessionId": session_id,
                      "toolCall": {
                          "toolCallId": "tc-1",
                          "title": title,
                          "kind": "execute",
                          "rawInput": {"command": title + " SECRET_E2E_VALUE"},
                      },
                      "options": [
                          {"optionId": "once", "name": "Allow once",
                           "kind": "allow_once"},
                          {"optionId": "deny", "name": "Reject once",
                           "kind": "reject_once"},
                      ],
                  }})
        elif method == "session/close":
            send({"jsonrpc": "2.0", "id": req_id, "result": {}})
""")


@pytest.fixture
def acp_worker(rig, tmp_path, spawn):  # noqa: F811
    """Starts WORKER, with LEAD as its director, as a real ACP session: its adapter, and
    turns' own host command running the stub agent as Muse. The host process finds comms'
    listener as an installed session's does. `guard` is the text of a guard file it runs.
    Returns the adapter and the session."""
    started: list = []

    def start(*, guard: str | None = None):
        script = tmp_path / "stub_agent.py"
        script.write_text(_STUB_ACP_AGENT, encoding="utf-8")
        words = ", ".join(toml_string(str(word)) for word in (sys.executable, script))
        config = f"[acp.commands]\nmuse = [{words}]\n"
        if guard is not None:
            guard_file = tmp_path / "local_guards.py"
            guard_file.write_text(guard, encoding="utf-8")
            config += f"[guards]\nrun = [{toml_string(str(guard_file))}]\n"
        config_dir = moxi_paths.Layout("turns").config_dir(os.environ)
        config_dir.mkdir(parents=True, exist_ok=True)
        (config_dir / "config.toml").write_text(config, encoding="utf-8")
        agent = _make_agent(tmp_path, harness="muse", directors=(LEAD,))
        ready: list = []

        def find_host(_pid, _timeout):
            if not ready:
                raise TimeoutError("waiting for host")
            return ready[0]

        adapter = AcpAdapter(
            agent, find=find_host, harness_pid=os.getpid(),
            autoreconnect=False, clock=rig.clock, find_step_s=0.05,
        )

        def on_bound():
            """Start the host once the name is bound and the claim socket is open, as
            acp_wrapper does; `adapter.start` returns when the session is found."""
            env = agent.env(os.environ)
            env["MOXI_COMMS_CLAIM_SOCKET"] = str(adapter.claims.socket_path)
            env["MOXI_COMMS_SOCKET"] = str(daemon_socket())
            with (tmp_path / "acp-host.log").open("wb") as log_fh:
                spawn([str(moxi_paths.script(acp_wrapper.HOST)), "--harness", "muse",
                       "--cwd", str(tmp_path)], env=env, stdout=log_fh, stderr=log_fh)
            ready.append(moxi_turns.wait_ready(session_id="acp-e2e-1", timeout_s=20.0))
            started.append(ready[0].close)

        adapter._on_bound = on_bound
        started.append(adapter.stop)
        adapter.start()
        assert wait_until(lambda: WORKER in rig.daemon.bindings and adapter.session is not None)
        return adapter, ready[0]

    yield start
    for close in started:
        close()


def test_real_acp_host_delivers_mail_and_notifies_director_on_interaction(rig, acp_worker):
    """End-to-end: comms binds a name to a real turns ACP host, delivers mail from the
    director, the agent asks for permission, comms' listener notifies the director with
    who/what/page URL (and no rawInput), and answering on the endpoint completes the turn."""
    assert listeners.LISTENERS[1] == (("interaction",), "moxi_comms.listener:on_interaction")
    lead = rig.shim(name="lead", scope="proj-a")
    adapter, session = acp_worker()
    code, out = rig.cli(["send", "--posture", "none", WORKER, "run the check"],
                        name="lead", scope="proj-a")
    assert code == moxi_exit.OK, out

    # Wait for the permission interaction to open and the director notice to arrive.
    assert wait_until(lambda: len(session.interactions()) == 1, timeout=10.0)
    wait_for_queue(lead, 1, timeout=10.0)
    notice = lead.queue[0]["text"]
    assert WORKER in notice
    assert "permission prompt: Run deployment check" in notice
    assert "/m/sessions/muse/acp-e2e-1" in notice
    assert "SECRET_E2E_VALUE" not in notice

    # Answering on the turns endpoint completes the turn and settles the digest,
    # without sending any second notice.
    record = session.interactions()[0]
    assert session.answer_interaction(record["interaction"], {"option": "once"}) is True
    assert wait_until(lambda: not adapter.hands, timeout=10.0)
    assert len(lead.queue) == 1


_GUARD = """
from moxi_turns import Allow, Deny, Guard


def judge(call):
    command = call.input["command"]
    if command.startswith("allowed call"):
        return Allow()
    if command.startswith("refused call"):
        return Deny("no")
    return None


GUARDS = (Guard("calls", {"acp": ("execute",)}, judge=":judge", step="ask"),)
"""


def test_a_request_policy_answers_sends_no_notice_and_one_that_waits_sends_one(
        rig, acp_worker):
    """turns' real host with a guard that allows one call, refuses the next and leaves the
    third to the person: the director hears of the third alone."""
    lead = rig.shim(name="lead", scope="proj-a")
    _adapter, session = acp_worker(guard=_GUARD)
    for text in ("allowed call", "refused call"):
        ended = session.deliver(text, by="test").wait_ended(timeout_s=10)
        assert ended.outcome == "answer"
    waits = session.deliver("the person's call", by="test")
    wait_for_queue(lead, 1, timeout=10.0)
    [record] = session.interactions()
    assert session.answer_interaction(record["interaction"], {"option": "once"}) is True
    assert waits.wait_ended(timeout_s=10).outcome == "answer"
    [notice] = [item["text"] for item in lead.queue]
    assert "permission prompt: Run deployment check" in notice


@pytest.mark.parametrize(("harness", "shown"), [("antigravity", "Antigravity"),
                                               ("opencode", "OpenCode")])
def test_an_acp_adapter_startup_failure_names_its_own_harness(caplog, harness, shown):
    from moxi_comms.adapters import word

    cause = RuntimeError("the daemon refused the bind")
    said = []
    adapter = StartFails(cause, harness=harness)
    code = acp.serve(adapter, WrapperHandle(),
                     say=lambda kind, why="": said.append((kind, why)))
    assert code == moxi_exit.ERROR
    assert said == [(word.FAILED, str(cause))]
    assert startup_failure_logged(caplog, adapter) == [
        f"the {shown} adapter for planner@proj-a failed during startup: {cause}"]
