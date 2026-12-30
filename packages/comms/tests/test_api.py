"""comms' interfaces 2 through 14 (`moxi_comms.api`): the announcement, the pins, and
the library's send against a live rig.

The pins hold every public name and the send's signature, so a change to the interface
fails here first. The rig tests run on the local backend: the library opens the box's
record by the config, as a caller outside the rig does, and the rig's record is that
file.

`moxi comms send` renders what the library returns, so the CLI's suites read
`lines()` already; the tests here read the data beside it and hold `lines()` to the
verb's output for the same send.
"""

from __future__ import annotations

import ast
import inspect
import os
import re
import subprocess
import sys

import pytest
from conftest import LAUNCHES, wait_for_queue, wait_until, write_config

import bind_kit
from moxi import modules
from moxi import exit as moxi_exit
from moxi_comms import adapter, api, chat_address, cli, module, name_holders, record, sending
from moxi_comms.api import tokens as api_tokens
from moxi_comms.claimhold import ClaimServer
from moxi_dev.testing import toml_string

R_SCOPED = "reviewer@proj-a"


@pytest.fixture
def backend():
    """The library opens the box's record by the config: the local backend's file."""
    return "local"


# --------------------------------------------------------------------------- the pins

def test_the_announcement_offers_interfaces_2_through_16():
    assert module.INTERFACES == frozenset({2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15,
                                           16})
    assert module.API == "moxi_comms.api"
    assert api.INTERFACE == 16


def test_the_codex_wrapper_takes_a_resume():
    """A caller reads the constant to know `moxi comms codex --name N` takes
    `--resume THREAD_ID`; a comms without it has none."""
    from moxi_comms.adapters.codex_wrapper import build_parser

    assert api.CODEX_RESUME is True
    parsed = build_parser().parse_args(["--name", "n", "--resume", "thread-old"])
    assert parsed.resume == "thread-old"


def test_the_codex_wrapper_takes_an_instructions_file():
    """A caller reads the constant to know `moxi comms codex --name N` takes
    `--instructions-file F`; a comms without it takes no file from its caller."""
    from moxi_comms.adapters.codex_wrapper import build_parser

    assert api.CODEX_INSTRUCTIONS_FILE is True
    parsed = build_parser().parse_args(["--name", "n", "--instructions-file", "seat.md"])
    assert parsed.instructions_file == "seat.md"


def test_the_terminal_wrapper_takes_a_name_and_the_tools_command_line():
    """A caller reads the constant to know `moxi comms terminal` is there: `--harness`,
    `--name`, scope and director flags, then the tool's own command line after `--`,
    which it passes on untouched; a comms without it has none."""
    from moxi_comms.adapters.acp_wrapper import terminal_args

    assert api.TERMINAL_WRAPPER is True
    args = terminal_args(["--harness", "grok", "--name", "n", "--scope", "proj-a",
                          "--director", "lead@proj-a", "--", "grok", "--model", "m",
                          "--", "-x"])
    assert (args.harness, args.name, args.scope, args.director) == (
        "grok", "n", "proj-a", ["lead@proj-a"])
    assert args.command == ["grok", "--model", "m", "--", "-x"]


@LAUNCHES
@pytest.mark.parametrize("harness", bind_kit.HARNESSES)
def test_the_set_of_wrappers_that_end_on_a_bind_timeout_is_what_they_do(
        harness, tmp_path):
    """A harness in `ENDS_ON_BIND_TIMEOUT` has a wrapper whose unanswered bind ends the
    launch with 75 and starts nothing; one outside it starts its harness anyway. The
    set is read by the launcher, so it may not drift from the wrappers."""
    ran = bind_kit.silent_launch(harness, tmp_path, ready_wait=0.3)
    if harness in api.ENDS_ON_BIND_TIMEOUT:
        assert (ran.code, ran.execs) == (moxi_exit.TEMPFAIL, []), ran.err
    else:
        assert len(ran.execs) == 1, "a wrapper outside the set starts its harness anyway"
    assert api.ENDS_ON_BIND_TIMEOUT == frozenset({
        "claude",
        "codex",
        "opencode",
        "pi",
    })
    assert isinstance(api.ENDS_ON_BIND_TIMEOUT, frozenset)


def test_wrappers_names_the_hosted_wrappers_that_take_a_name_and_host_flags():
    """The launcher composes a named launch only through the wrappers this API names."""
    from moxi_comms.adapters import codex_wrapper, opencode_wrapper

    assert api.WRAPPERS == frozenset({
        "codex",
        "opencode",
    })
    assert isinstance(api.WRAPPERS, frozenset)
    codex = codex_wrapper.build_parser().parse_args(
        ["--name", "w", "--model", "m", "--no-window"])
    opencode = opencode_wrapper.build_parser().parse_args(
        ["--name", "w", "--model", "p/m", "--no-window"])
    assert (codex.name, codex.model, codex.no_window) == ("w", "m", True)
    assert (opencode.name, opencode.model, opencode.no_window) == ("w", "p/m", True)


def test_headless_names_the_wrappers_that_take_a_headless_launch():
    """The launcher lifts its refusal of a headless launch with an identity for the
    harnesses `HEADLESS` names, so it names only a wrapper that takes the flags."""
    from moxi_comms.adapters import codex_wrapper, opencode_wrapper, session

    assert api.HEADLESS == frozenset({
        "claude",
        "codex",
        "opencode",
        "pi",
    })
    assert isinstance(api.HEADLESS, frozenset)
    args = codex_wrapper.build_parser().parse_args(
        ["--name", "w", "--headless", "--exit", "after=2h", "--brief", "go"])
    assert (args.headless, args.exit, args.brief) == (True, ["after=2h"], "go")
    args = session.build_parser().parse_args(
        ["--name", "w", "--headless", "--exit", "after=2h", "--brief", "go"])
    assert (args.headless, args.exit, args.brief) == (True, ["after=2h"], "go")
    args = opencode_wrapper.build_parser().parse_args(
        ["--name", "w", "--headless", "--exit", "after=2h", "--brief", "go"])
    assert (args.headless, args.exit, args.brief) == (True, ["after=2h"], "go")


def test_parse_exit_is_the_wrappers_parser():
    from moxi_comms.adapters import headless

    assert api.parse_exit is headless.parse_exit
    assert api.parse_exit([], harness="codex").values == ("done",)
    assert api.parse_exit(["idle=90m"], harness="codex").cold_gap
    with pytest.raises(ValueError, match="s, m or h"):
        api.parse_exit(["idle=90"], harness="codex")


def test_the_bind_wait_is_the_longest_wrappers_wait():
    from moxi_comms.adapters import codex_wrapper, opencode_wrapper, session

    from moxi_comms.adapters import acp_wrapper

    assert api.BIND_WAIT == max(
        acp_wrapper.READY_WAIT_S,
        session.READY_WAIT,
        codex_wrapper.READY_WAIT,
        opencode_wrapper.READY_WAIT,
    )
    assert api.BIND_WAIT == 15.0
    assert isinstance(api.BIND_WAIT, float)


def test_load_finds_comms_and_its_api():
    modules.reset()
    found = modules.load("comms", interface=2)
    assert found.ok, found
    assert found.api is api
    modules.reset()
    assert modules.load("comms", interface=3).api is api
    modules.reset()
    assert modules.load("comms", interface=4).api is api
    modules.reset()
    assert modules.load("comms", interface=5).api is api
    modules.reset()
    assert modules.load("comms", interface=6).api is api
    modules.reset()
    found = modules.load("comms", interface=7)
    assert found.api is api and callable(found.api.tell_operator)
    modules.reset()
    found = modules.load("comms", interface=8)
    assert found.api is api and callable(found.api.chat_link)
    assert callable(found.api.operator_words)
    modules.reset()
    found = modules.load("comms", interface=9)
    assert found.api is api and callable(found.api.replies_to)
    modules.reset()
    found = modules.load("comms", interface=10)
    assert found.api is api and found.api.TERMINAL_WRAPPER is True
    modules.reset()
    found = modules.load("comms", interface=11)
    assert found.api is api and callable(found.api.keeps_person_mark)
    modules.reset()
    found = modules.load("comms", interface=12)
    assert found.api is api and found.api.TERMINAL_WRAPPER is True
    assert callable(found.api.keeps_person_mark)
    assert isinstance(found.api.ACP_WRAPPER_FLAGS, frozenset)
    assert "--model" in found.api.ACP_WRAPPER_FLAGS
    modules.reset()
    found = modules.load("comms", interface=13)
    assert found.api is api and callable(found.api.end_replies)
    assert callable(found.api.keeps_marked_replies)
    assert isinstance(found.api.ACP_WRAPPER_FLAGS, frozenset)
    modules.reset()
    found = modules.load("comms", interface=14)
    assert found.api is api
    assert "steers" in api.Recipient.__dataclass_fields__
    assert "takes_steer" in api.RosterRow.__dataclass_fields__
    modules.reset()
    found = modules.load("comms", interface=15)
    assert found.api is api
    assert "steer" in inspect.signature(found.api.send).parameters
    modules.reset()
    found = modules.load("comms", interface=16)
    assert found.api is api
    assert callable(found.api.chat_activity) and callable(found.api.session_place)
    modules.reset()
    assert not modules.load("comms", interface=17).ok
    modules.reset()
    assert not modules.load("comms", interface=1).ok


def test_a_comms_whose_api_does_not_import_is_broken(monkeypatch):
    """A caller goes on without a comms that reads broken, so an API that can't be
    imported is found by the load itself, not at the first use of a name."""
    monkeypatch.setitem(sys.modules, "moxi_comms.api", None)
    modules.reset()
    try:
        found = modules.load("comms", interface=2)
    finally:
        modules.reset()
    assert found.state == modules.BROKEN and found.api is None
    assert "importing its API module moxi_comms.api failed" in found.reason


def test_interface_2_holds_its_names():
    assert set(api.__all__) == {
        "INTERFACE", "send", "check", "Sender", "SendResult", "Recipient", "Refusal",
        "check_tell_steering",
        "OUTCOMES", "DELIVERIES", "EXIT_CODES", "POSTURES", "ClaimServer", "attributed",
        "session", "roster", "owner", "Roster", "Agent", "Standing", "Waiting", "Owner",
        "record_dir", "daemon_socket", "GLOBAL", "qualify", "split_tag", "NAME_RE",
        "DaemonError", "DaemonOffline", "delete", "DeleteResult",
        "identity_state", "IdentityState", "Holder", "IDENTITY_STATES", "send_as", "send_under",
        "session_of", "caller_identity", "roster_rows", "RosterRow", "CacheFact",
        "CODEX_INSTRUCTIONS_FILE", "CODEX_RESUME", "ACP_WRAPPER_FLAGS", "TERMINAL_WRAPPER", "WRAPPERS",
        "ENDS_ON_BIND_TIMEOUT", "BIND_WAIT", "HEADLESS", "parse_exit", "BACKEND_ENV", "CLAIM_SOCKET_ENV",
        "COMMAND_ENV", "DIRECTORS_ENV", "GLOBAL_ENV", "MOCK_BACKEND_ENV", "NAME_ENV",
        "OPERATOR_ENV", "POLICY_DIRECTORS_ENV", "policy_directors", "queue_owner",
        "replies_to", "effective", "PROJECT_ENV", "SCOPE_ENV", "SECRET_PREFIX_ENV",
        "SHELL_REACH_ENV", "SHIM_SOCKET_ENV", "TOKEN_ENV", "TOKEN_STORE_ENV", "URL_ENV",
        "send_scoped", "scoped_sender", "scoped_state", "ScopedSender", "ScopedState",
        "SCOPED_REASONS", "grant_sender", "claim", "deliver", "revoke_grant", "Claim",
        "Delivery",
        "GrantError", "GrantConflict",
        "GrantRefused", "GRANT_CONFLICT", "GRANT_REFUSED",
        "delivered_messages", "DeliveredMessage", "ring_chat", "Ringing",
        "RINGING_STATES",
        "tell", "retry_told", "told_records", "Told", "Send", "Try", "TELL_BOUND_S",
        "TELL_KEEP_DAYS", "SENDING_S", "TOLD_STATES", "SEND_STATES", "RETRIED",
        "tell_operator", "OperatorTell", "OPERATOR_RING_WAIT_MAX_S",
        "chat_link", "ChatLink", "operator_words", "OperatorWords",
        "keeps_person_mark", "end_replies", "keeps_marked_replies",
        "leaves_start_text_out",
        "MAX_CONTENT_LENGTH",
        "LEAD_ENV", "MESSAGE_FILE_DIR_ENV", "message_file_dir", "STEERED_BY", "STEERED_BY_ENV", "STEERED_BY_WRAPPERS",
        "COMMS_TOOLS_WRAPPERS",
        "chat_activity", "ChatActivity", "ChatCall", "ChatReceipt", "RECEIPT_BY",
        "session_place", "SESSION_INSIDE", "SESSION_UNPLACED", "Fresh"}
    for name in api.__all__:
        assert hasattr(api, name), name
    assert api.ClaimServer is ClaimServer
    assert api.MAX_CONTENT_LENGTH == record.MAX_CONTENT_LENGTH
    assert api.GLOBAL == "global" and api.qualify("lead", "proj-a") == "lead@proj-a"
    assert api.split_tag("lead@proj-a") == ("lead", "proj-a")
    assert api.NAME_RE.match("lead") and not api.NAME_RE.match("a b")


def test_interface_8_is_the_read_of_the_operators_words():
    params = inspect.signature(api.operator_words).parameters
    assert list(params) == ["message_id", "timeout_s"]
    assert params["timeout_s"].default == api.READ_DEADLINE
    assert list(api.OperatorWords.__dataclass_fields__) == [
        "found", "senders", "author", "tier", "attribution", "timestamp", "said", "asked",
        "why"]


def test_interface_9_is_the_read_of_the_replies_to_one_message():
    params = inspect.signature(api.replies_to).parameters
    assert list(params) == ["identity", "reply_to", "author", "timeout_s"]
    assert params["timeout_s"].kind is inspect.Parameter.KEYWORD_ONLY
    assert params["timeout_s"].default == api.READ_DEADLINE


def test_interface_11_is_the_person_mark():
    params = inspect.signature(api.keeps_person_mark).parameters
    assert list(params) == ["timeout_s"]
    assert params["timeout_s"].kind is inspect.Parameter.KEYWORD_ONLY
    assert params["timeout_s"].default == api.READ_DEADLINE
    # Every public send takes no mark: only the page's server and the terminal set one.
    assert "person" not in inspect.signature(api.send).parameters
    assert "person" not in inspect.signature(api.check).parameters


def test_interface_13_is_a_send_only_names_message_that_takes_replies():
    for fn in (api.send_as, api.send_under):
        params = inspect.signature(fn).parameters
        assert params["replies_until"].kind is inspect.Parameter.KEYWORD_ONLY
        assert params["replies_until"].default is None
    params = inspect.signature(api.end_replies).parameters
    assert list(params) == ["module", "name", "message_id", "timeout_s"]
    assert params["timeout_s"].kind is inspect.Parameter.KEYWORD_ONLY
    params = inspect.signature(api.keeps_marked_replies).parameters
    assert list(params) == ["timeout_s"]
    assert params["timeout_s"].default == api.READ_DEADLINE
    assert "replies_until" not in inspect.signature(api.send).parameters


def test_interfaces_4_and_5_are_the_teller_and_owner_route():
    """The teller's calls, their keyword-only options and their defaults."""
    params = inspect.signature(api.tell).parameters
    assert list(params)[:5] == ["module", "name", "key", "to", "text"]
    assert {name: p.default for name, p in params.items()
            if p.kind is inspect.Parameter.KEYWORD_ONLY} == {
        "to_live_agents": False, "to_directors": False, "to_queue_owner": False,
        "split": False, "expires": None, "steer": False,
        "interrupt": False, "bound_s": 3600.0, "hold_s": 0.0, "retry_reserved": False,
        "keep_days": 30, "fields": None, "why_nobody": "", "heads_up": None,
        "dry_run": False, "replies_until": None, "held": False, "recheck": None}
    params = inspect.signature(api.retry_told).parameters
    assert list(params) == ["module", "prefix", "recheck", "hold_s"]
    assert list(inspect.signature(api.told_records).parameters) == ["module", "key",
                                                                     "prefix"]
    assert api.TELL_BOUND_S == 3600.0 and api.TELL_KEEP_DAYS == 30
    assert api.SENDING_S == 120.0 and api.RETRIED == ("offline", "cache-unread")
    assert api.TOLD_STATES == ("trying", "sent", "incomplete", "nobody", "would-send")
    assert api.SEND_STATES == ("sent", "trying", "sending", "unknown", "unsent",
                               "refused", "error", "would-send")
    assert api.told_records("nothing-told") == ()


def test_queue_owner_reads_the_qualified_setting():
    write_config(None, '[policy]\nqueue_owner = "queue-lead@global"\n')
    assert api.queue_owner() == "queue-lead"


def test_the_send_and_check_signatures():
    for fn in (api.send, api.check):
        params = inspect.signature(fn).parameters
        assert list(params) == ["sender", "to", "text", "posture", "reply_to", "new",
                                "audience", "held", "cap", "no_cap", "timeout_s",
                                "standing", "new_name", "steer", "interrupt", "expires",
                                "ask", "asks", "see", "on", "words", "asked"], fn
        assert all(params[n].kind is inspect.Parameter.KEYWORD_ONLY
                   for n in list(params)[3:])
        assert params["posture"].default is inspect.Parameter.empty
        assert params["timeout_s"].default == 30.0
        assert [params[n].default for n in ("reply_to", "new", "audience", "held", "cap",
                                            "no_cap", "standing", "new_name", "steer",
                                            "interrupt")] == [
            None, False, None, False, None, False, False, False, False, False]
        assert [params[n].default for n in ("ask", "asks", "see", "on", "words",
                                            "asked")] == [(), (), (), None, None, None]


def test_the_outcomes_deliveries_and_exit_codes():
    assert api.OUTCOMES == ("sent", "would-send", "refused", "cache-unread", "blocked",
                            "offline", "failed", "unknown")
    assert api.EXIT_CODES == {"sent": 0, "would-send": 0, "refused": 3, "blocked": 3,
                              "offline": 75, "failed": 1, "cache-unread": 75,
                              "unknown": 1}
    assert api.EXIT_CODES["cache-unread"] == moxi_exit.TEMPFAIL
    assert api.EXIT_CODES["unknown"] == moxi_exit.ERROR, "never try-again: it may be sent"
    assert api.DELIVERIES == ("live", "unchecked", "held-cold", "held-flag", "waiting",
                              "unbound", "operator")
    assert [f.name for f in api.SendResult.__dataclass_fields__.values()] == [
        "outcome", "message_id", "recipients", "refusal", "notes", "said", "code",
        "replies_until", "reply_notes"]
    assert list(api.Recipient.__dataclass_fields__) == ["qualified", "delivery",
                                                        "cold_at", "reason", "steers"]
    assert list(api.Refusal.__dataclass_fields__) == ["code", "text"]


def test_waiting_has_one_meaning_bound_with_no_endpoint():
    """One meaning of `waiting`: a bound session with no endpoint. A name no
    session holds is `unbound`, its own value."""
    doc = inspect.getsource(sending).split("DELIVERY_LIVE, DELIVERY_HELD_COLD")[0]
    assert "waiting    the recipient is bound and its session has no endpoint" in doc
    assert "unbound    no session holds the name" in doc


def test_the_scoped_senders_are_pinned():
    params = inspect.signature(api.send_scoped).parameters
    assert list(params) == ["module", "parent", "to", "text", "word", "expires",
                            "steer", "interrupt", "timeout_s"]
    assert all(params[n].kind is inspect.Parameter.KEYWORD_ONLY
               for n in list(params)[4:])
    assert list(inspect.signature(api.scoped_sender).parameters) == ["name"]
    params = inspect.signature(api.scoped_state).parameters
    assert list(params) == ["module", "parent", "word"]
    assert params["word"].kind is inspect.Parameter.KEYWORD_ONLY
    assert list(api.ScopedSender.__dataclass_fields__) == ["qualified", "module", "word",
                                                           "parent"]
    assert list(api.ScopedState.__dataclass_fields__) == ["module", "parent", "word",
                                                          "qualified", "can_send",
                                                          "reason", "why"]
    assert api.SCOPED_REASONS == ("undeclared", "conflict", "unreadable")


def test_the_reads_and_names_are_pinned():
    for name, params in {"attributed": ["message_id", "timeout_s"],
                         "session": ["identity", "timeout_s"],
                         "roster": ["timeout_s"], "owner": ["session_id", "timeout_s"],
                         "roster_rows": ["timeout_s", "with_roster"],
                         "identity_state": ["name", "scope", "timeout_s"],
                         "chat_link": ["identity", "timeout_s"],
                         "record_dir": [], "daemon_socket": []}.items():
        assert list(inspect.signature(getattr(api, name)).parameters) == params, name
    assert list(api.Agent.__dataclass_fields__) == ["qualified", "name", "scope", "tier",
                                                    "adapter", "directors",
                                                    "policy_directors", "seat_mark",
                                                    "steered_by", "lead", "takes_steer"]
    assert list(api.Standing.__dataclass_fields__) == ["qualified", "name", "scope",
                                                       "kind", "module", "holder"]
    assert list(api.IdentityState.__dataclass_fields__) == ["qualified", "state", "holder",
                                                            "module", "reason",
                                                            "registered"]
    assert list(api.Holder.__dataclass_fields__) == ["adapter", "session_id"]
    assert list(api.ChatLink.__dataclass_fields__) == ["identity", "held", "recorded",
                                                       "wake", "linked"]
    assert api.IDENTITY_STATES == ("free", "held", "standing", "reserved", "retired",
                                   "offline")
    assert list(api.Roster.__dataclass_fields__) == ["bound", "standing", "waiting"]
    assert list(api.Waiting.__dataclass_fields__) == ["qualified", "count", "oldest"]
    assert list(api.Owner.__dataclass_fields__) == ["session_id", "identity", "adapter",
                                                    "directors", "awaiting",
                                                    "policy_directors"]
    assert list(api.RosterRow.__dataclass_fields__) == [
        "qualified", "name", "scope", "live", "kind", "module", "tier", "adapter",
        "directors", "session_id", "bound_at", "awaiting", "cache", "holder", "via",
        "policy_directors", "seat_mark", "steered_by", "lead", "takes_steer"]
    assert list(api.CacheFact.__dataclass_fields__) == ["kind", "until"]
    params = inspect.signature(api.roster_rows).parameters
    assert params["timeout_s"].default == api.READ_DEADLINE
    assert params["with_roster"].default is False
    assert params["with_roster"].kind is inspect.Parameter.KEYWORD_ONLY


CHAT = "claude-app"
CHAT_SESSION = "session_1234567890abcdef"


def _record_chat(wake="untried"):
    chat_address.record_session(CHAT, CHAT_SESSION, names=(CHAT,))
    if wake != "untried":
        def change(doc):
            doc["wake"] = wake
            doc["worked"] = doc["accepted"] = wake in ("works", "fell-back")
            if wake == "stale":
                doc["stale"] = {"at": "2026-01-01T00:00:00Z", "reason": "archived"}
            return doc
        chat_address.update(change, name=CHAT, names=(CHAT,))


@pytest.mark.parametrize(("wake", "linked"), [
    ("works", True),
    ("untried", False),
    ("fell-back", False),
    ("failing", False),
    ("missing", False),
    ("no-command", False),
    ("stale", False),
])
def test_chat_link_reads_each_wake_state(rig, bind, wake, linked):
    bind(name=CHAT, global_=True, adapter="connector")
    if wake != "missing":
        _record_chat(wake)
    got = api.chat_link()
    assert got == api.ChatLink(CHAT, held=True, recorded=wake != "missing", wake=wake,
                               linked=linked)
    assert CHAT_SESSION not in repr(got)
    assert not chat_address.SESSION_ID.search(repr(got))


def test_chat_link_is_linked_once_a_ring_to_the_chat_was_accepted(rig, bind):
    bind(name=CHAT, global_=True, adapter="connector")
    _record_chat()
    assert not api.chat_link().linked

    def accept(doc):
        chat_address.ended(doc, CHAT_SESSION, chat_address.ACCEPTED, 1.0)
        return doc
    chat_address.update(accept, name=CHAT, names=(CHAT,))
    assert api.chat_link() == api.ChatLink(
        CHAT, held=True, recorded=True, wake="works", linked=True)


@pytest.mark.parametrize("worked", [None, False])
def test_chat_link_is_not_linked_by_a_works_word_with_no_accepted_ring(
        rig, bind, worked):
    bind(name=CHAT, global_=True, adapter="connector")
    _record_chat()

    def old_file(doc):
        doc.pop("wake", None)
        doc.pop("worked", None)
        if worked is not None:
            doc["worked"] = worked
        return doc
    chat_address.update(old_file, name=CHAT, names=(CHAT,))
    assert api.chat_link() == api.ChatLink(
        CHAT, held=True, recorded=True, wake="works", linked=False)


def test_chat_link_is_not_linked_by_an_old_file_startup_wrote_again(rig, bind):
    bind(name=CHAT, global_=True, adapter="connector")
    _record_chat()

    def old_file(doc):
        return {key: doc[key] for key in ("identity", "session", "at", "changed_at")}
    chat_address.update(old_file, name=CHAT, names=(CHAT,))
    chat_address.record_session(CHAT, CHAT_SESSION, names=(CHAT,))
    assert chat_address.read(name=CHAT, names=(CHAT,))["worked"] is True
    assert api.chat_link() == api.ChatLink(
        CHAT, held=True, recorded=True, wake="works", linked=False)


def test_chat_link_is_not_linked_after_a_ring_that_was_not_accepted(rig, bind):
    bind(name=CHAT, global_=True, adapter="connector")
    _record_chat("works")

    def fail(doc):
        chat_address.ended(doc, CHAT_SESSION, chat_address.BAD, 1.0)
        return doc
    chat_address.update(fail, name=CHAT, names=(CHAT,))
    assert api.chat_link() == api.ChatLink(
        CHAT, held=True, recorded=True, wake="works", linked=False)


def test_chat_link_requires_the_connector_to_hold_the_name(rig, bind, monkeypatch):
    # Another kind binds the chat's name as the daemon lets it without the connector module.
    monkeypatch.setattr(name_holders, "connector_installed", lambda: False)
    bind(name=CHAT, global_=True, adapter="claude-shim")
    _record_chat("works")
    assert api.chat_link() == api.ChatLink(
        CHAT, held=False, recorded=True, wake="works", linked=False)


def test_chat_link_is_not_linked_while_the_daemon_is_down(env):
    _record_chat("works")
    assert api.chat_link() == api.ChatLink(
        CHAT, held=False, recorded=True, wake="works", linked=False)


def test_chat_link_counts_an_unreadable_address_as_missing(rig, bind):
    bind(name=CHAT, global_=True, adapter="connector")
    chat_address.address_path(name=CHAT, names=(CHAT,)).mkdir(parents=True)
    assert api.chat_link() == api.ChatLink(
        CHAT, held=True, recorded=False, wake="missing", linked=False)


def test_chat_link_requires_ringing_to_be_on(rig, bind):
    bind(name=CHAT, global_=True, adapter="connector")
    _record_chat("works")
    write_config(None, "[connector]\nring_chat = false\n")
    assert api.chat_link() == api.ChatLink(
        CHAT, held=True, recorded=True, wake="works", linked=False)


def test_chat_link_takes_an_identity_and_defaults_to_the_configured_one(rig, bind):
    identity = "work-app"
    write_config(None, f'[connector]\nidentity = "{identity}"\n')
    bind(name=identity, global_=True, adapter="connector")
    chat_address.record_session(identity, CHAT_SESSION, names=(identity,))
    expected = api.ChatLink(identity, held=True, recorded=True, wake="untried",
                            linked=False)
    assert api.chat_link() == expected
    assert api.chat_link(identity) == expected


def test_chat_link_reads_each_connector_names_own_address(rig, bind):
    second, names = "work-app", (CHAT, "work-app")
    write_config(None, f'[connector]\nidentities = ["{second}"]\n')
    for name in names:
        bind(name=name, global_=True, adapter="connector")
    chat_address.record_session(second, CHAT_SESSION, names=names)
    assert api.chat_link(second) == api.ChatLink(
        second, held=True, recorded=True, wake="untried", linked=False)
    assert api.chat_link() == api.ChatLink(
        CHAT, held=True, recorded=False, wake="missing", linked=False)


def test_chat_link_reads_a_name_the_connector_doesnt_act_for_as_missing(rig, bind):
    _record_chat()
    assert api.chat_link("elsewhere") == api.ChatLink(
        "elsewhere", held=False, recorded=False, wake="missing", linked=False)


def test_ring_chat_and_ringing_are_pinned():
    params = inspect.signature(api.ring_chat).parameters
    assert list(params) == ["by", "what", "identity"]
    assert all(p.kind is inspect.Parameter.KEYWORD_ONLY for p in params.values())
    assert params["identity"].default is None
    assert list(api.Ringing.__dataclass_fields__) == ["state", "wait_s", "why"]
    assert api.Ringing("too-soon", wait_s=5.0).wait_s == 5.0
    assert api.RINGING_STATES == ("rung", "too-soon", "off", "failed")
    with pytest.raises(AttributeError):
        api.Ringing("rung").state = "off"


def test_importing_the_api_imports_nothing_of_the_connector():
    """`ring_chat` is offered without the connector: importing the api brings in neither
    comms' provider package nor anything only comms' `connector` extra installs."""
    code = ("import sys, moxi_comms.api\n"
            "print(sorted(n for n in sys.modules if n.split('.')[0] in "
            "('moxi_connector', 'moxi_secrets', 'stdnum') "
            "or n.startswith('moxi_comms.connector')))")
    done = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True,
                          env=dict(os.environ), timeout=60)
    assert done.returncode == 0, done.stderr
    assert done.stdout.strip() == "[]"


def test_loading_the_api_loads_no_launch_wrapper():
    """Every hook and command that asks comms something loads the api first, so it brings
    in no wrapper that starts a harness, and nothing of turns, which each of them loads."""
    code = ("import sys\n"
            "from moxi import modules\n"
            "assert modules.load('comms').api.BIND_WAIT\n"
            "print(sorted(n for n in sys.modules if n.split('.')[0] == 'moxi_turns' "
            "or n == 'moxi_comms.adapters.session' "
            "or n.startswith('moxi_comms.adapters.') and n.endswith('_wrapper')))")
    done = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True,
                          env=dict(os.environ), timeout=60)
    assert done.returncode == 0, done.stderr
    assert done.stdout.strip() == "[]"


def test_the_entry_memory_reads_loads_none_of_the_rest_of_the_api():
    """The caller's name, the session behind a name and their errors come through the
    entry in memory's group without `moxi_comms.api` and what it loads."""
    code = ("import sys\n"
            "from moxi import modules\n"
            "(entry,) = modules.extensions('moxi.memory.session_names', module='comms')\n"
            "names = entry.load()\n"
            "assert names.caller_identity({}) is None\n"
            "try:\n"
            "    names.session_of('nobody')\n"
            "except names.DaemonOffline:\n"
            "    pass\n"
            "print(sorted(n for n in sys.modules if n.startswith('moxi_comms.')))\n")
    done = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True,
                          env=dict(os.environ), timeout=60)
    assert done.returncode == 0, done.stderr
    loaded = set(ast.literal_eval(done.stdout))
    assert "moxi_comms.session_names" in loaded
    assert not loaded & {f"moxi_comms.{name}" for name in (
        "adapters", "api", "cache", "checks", "config", "directory", "grants", "mcp",
        "record", "ring", "sending", "store", "teller")}, loaded


def test_api_tokens_holds_the_store_calls():
    from moxi_comms import tokens

    assert set(api_tokens.__all__) == {"TokenStore", "TokenOwner", "owner_for_role",
                                       "TokenStoreError"}
    assert api_tokens.TokenStore is tokens.TokenStore
    assert api_tokens.TokenOwner is tokens.TokenOwner
    assert api_tokens.owner_for_role is tokens.owner_for_role
    assert api_tokens.TokenStoreError is tokens.TokenStoreError


def test_a_box_role_keys_under_its_own_name(env):
    write_config(None, '[credentials]\nroles = ["calendar"]\n')
    owner = api_tokens.owner_for_role("calendar")
    assert owner.key == "calendar"
    assert api_tokens.owner_for_role("not-listed").key == ""


def test_the_adapter_surface():
    from moxi_comms import attribution, client, machine_line
    from moxi_comms.adapters import claude_shim

    assert set(adapter.__all__) == {
        "DaemonClient", "DaemonError", "DaemonOffline", "DaemonNoAnswer",
        "backoff_delays", "render_digest", "frame_line", "TIER_EPHEMERAL",
        "TIER_CHOSEN", "TIER_STANDING", "TIER_OPERATOR", "TIER_SEND_ONLY", "TIER_UNKNOWN",
        "VERIFIED", "LABELED", "UNVERIFIED", "parse_machine_line", "MachineLine"}
    assert adapter.DaemonClient is client.DaemonClient
    assert adapter.DaemonNoAnswer is client.DaemonNoAnswer
    assert adapter.backoff_delays is client.backoff_delays
    assert adapter.render_digest is claude_shim.render_digest
    assert adapter.frame_line is claude_shim.frame_line
    assert adapter.parse_machine_line is machine_line.parse
    assert adapter.TIER_STANDING == attribution.TIER_STANDING
    assert adapter.UNVERIFIED == attribution.UNVERIFIED


def test_a_bad_argument_raises_as_the_parser_would():
    with pytest.raises(TypeError):
        api.send("lead", "reviewer", "x", posture="none")
    with pytest.raises(ValueError):
        api.send(api.Sender.session(), "reviewer", "x", posture="maybe")
    with pytest.raises(ValueError):
        api.send(api.Sender.session(), None, "x", posture="none")


def test_the_sender_forms_name_the_process_the_verb_would_see(tmp_path):
    base = {"HOME": "/h", "MOXI_COMMS_CLAIM_SOCKET": "/old"}
    assert api.Sender.session().sender_env(base) == base
    assert api.Sender.socket(tmp_path / "s.sock").sender_env(base)[
        "MOXI_COMMS_CLAIM_SOCKET"] == str(tmp_path / "s.sock")
    op = api.Sender.operator("900001").sender_env(base)
    assert op["MOXI_COMMS_OPERATOR"] == "900001" and "MOXI_COMMS_CLAIM_SOCKET" not in op

    class Server:
        socket_path = tmp_path / "srv.sock"

    assert api.Sender.claim(Server()) == api.Sender("claim", path=str(Server.socket_path))


def test_the_deadline_reaches_the_daemon_call_and_the_records_busy_timeout(env):
    ctx = sending.Context(deadline=2.5)
    seen = {}

    class Client:
        def __init__(self, socket_path=None, timeout=10.0):
            seen["timeout"] = timeout

        def connect(self):
            raise api.DaemonOffline("down")

    real = sending.DaemonClient
    sending.DaemonClient = Client
    try:
        with pytest.raises(api.DaemonOffline):
            ctx.daemon()
    finally:
        sending.DaemonClient = real
    assert seen["timeout"] == 2.5
    assert ctx.record.busy_timeout_ms == 2500
    assert sending.Context().record.busy_timeout_ms == 5000


# --------------------------------------------------------------------------- the rig

def _sender(rig, name, scope=None):
    env = {"MOXI_COMMS_PROJECT": "proj-a", "MOXI_COMMS_NAME": name}
    if scope:
        env["MOXI_COMMS_SCOPE"] = scope
    from conftest import _stamp_of
    return _stamp_of(env)


def _ids_out(lines):
    return [re.sub(r"\b\d{6,}\b", "<id>", line) for line in lines]


def test_a_send_returns_its_data_and_the_verbs_lines(rig):
    rig.shim(name="planner")
    reviewer = rig.shim(name="reviewer")
    code, out = rig.cli(["send", "reviewer", "first", "--posture", "once"],
                        name="planner")
    assert code == 0, out
    with rig.session_holding(_sender(rig, "planner")) as path:
        got = api.send(api.Sender.socket(path), "reviewer", "second", posture="once")
    assert got.outcome == "sent" and got.exit_code == 0 and got.posted, got
    assert got.refusal is None and got.notes == ()
    assert got.message_id and got.message_id in got.lines()[0]
    assert [(r.qualified, r.delivery) for r in got.recipients] == [("reviewer", "live")]
    assert got.recipients[0].reason is None
    assert _ids_out(got.lines()) == _ids_out(out.splitlines())
    wait_for_queue(reviewer, 2)
    assert [p["text"] for p in reviewer.queue] == ["first", "second"]


def test_a_refusal_is_data_with_a_code(rig):
    rig.shim(name="planner")
    rig.shim(name="reviewer")
    before = len(rig.record.history(rig.names_channel))
    with rig.session_holding(_sender(rig, "planner")) as path:
        got = api.send(api.Sender.socket(path), "reviewer", "x", posture=None)
    assert got.outcome == "refused" and got.exit_code == 2 and not got.posted
    assert got.refusal.code == "posture-required"
    assert got.refusal.text == cli.POSTURE_REQUIRED
    assert got.lines() == [cli.POSTURE_REQUIRED]
    assert got.recipients == ()
    assert len(rig.record.history(rig.names_channel)) == before


def test_check_posts_nothing_and_says_what_the_send_would(rig):
    rig.shim(name="planner")
    before = len(rig.record.history(rig.names_channel))
    with rig.session_holding(_sender(rig, "planner")) as path:
        got = api.check(api.Sender.socket(path), "later-agent", "x", posture="none",
                        new_name=True)
    assert got.outcome == "would-send" and got.exit_code == 0 and not got.posted
    assert [(r.qualified, r.delivery) for r in got.recipients] == [
        ("later-agent", "unbound")]
    assert got.recipients[0].reason == cli.NOT_BOUND_NOTE.format(name="later-agent")
    assert got.notes == (cli.NOT_BOUND_NOTE.format(name="later-agent"),)
    assert got.lines() == ["would send 1 message(s) to later-agent",
                           cli.NOT_BOUND_NOTE.format(name="later-agent")]
    assert len(rig.record.history(rig.names_channel)) == before


def test_a_held_send_says_held_flag_per_recipient(rig):
    rig.shim(name="planner")
    rig.shim(name="reviewer")
    with rig.session_holding(_sender(rig, "planner")) as path:
        got = api.send(api.Sender.socket(path), ["reviewer"], "later", posture="none",
                       held=True)
    assert got.outcome == "sent", got
    (r,) = got.recipients
    assert (r.delivery, r.cold_at) == ("held-flag", None)
    assert r.reason == cli.HELD_NOTE.format(name="reviewer")


def test_a_held_send_to_a_cold_recipient_says_it_is_cold_too(rig, monkeypatch):
    """A flagged send's cold recipient reads `held-flag`, and its reason has the cold
    line after the `--held` NOTE."""
    from moxi_comms import cache
    real = cache.clock_state
    monkeypatch.setattr(cache, "clock_state", lambda adapter, session_id, **kw: (
        cache.Clock(cache.COLD, age_s=2 * 3600.0, ttl_s=3600.0) if adapter == "claude-shim"
        else real(adapter, session_id, **kw)))
    rig.shim(name="planner")
    rig.shim(name="reviewer")
    with rig.session_holding(_sender(rig, "planner")) as path:
        got = api.send(api.Sender.socket(path), ["reviewer"], "later", posture="none",
                       held=True)
    assert got.outcome == "sent", got
    (r,) = got.recipients
    assert r.delivery == "held-flag"
    note, cold = r.reason.split("\n")
    assert note == cli.HELD_NOTE.format(name="reviewer")
    assert cold.startswith("held: reviewer's cache went cold 1h ago"), cold
    assert cold in got.lines()


def test_the_never_bound_refusal_and_new_name(rig):
    rig.shim(name="planner")
    with rig.session_holding(_sender(rig, "planner")) as path:
        refused = api.send(api.Sender.socket(path), "nobody-yet", "x", posture="none")
        sent = api.send(api.Sender.socket(path), "nobody-yet", "x", posture="none",
                        new_name=True)
    assert (refused.outcome, refused.refusal.code) == ("refused", "never-bound")
    assert sent.outcome == "sent" and sent.recipients[0].delivery == "unbound"


def test_a_reply_by_message_id_goes_to_the_author(rig):
    planner = rig.shim(name="planner")
    rig.shim(name="reviewer")
    with rig.session_holding(_sender(rig, "reviewer")) as path:
        ask = api.send(api.Sender.socket(path), "planner", "q?", posture="once")
    with rig.session_holding(_sender(rig, "planner")) as path:
        got = api.send(api.Sender.socket(path), None, "a", posture=None,
                       reply_to=ask.message_id)
    assert got.outcome == "sent", got.lines()
    assert got.lines()[0].startswith("replying to reviewer")
    assert [r.qualified for r in got.recipients] == ["reviewer"]
    wait_for_queue(planner, 1)
    with rig.session_holding(_sender(rig, "planner")) as path:
        missing = api.send(api.Sender.socket(path), None, "a", posture=None,
                           reply_to="4611686018427399999")
    assert (missing.outcome, missing.refusal.code) == ("refused", "no-such-message")


def test_a_claim_server_sends_as_its_binding(rig):
    reviewer = rig.shim(name="reviewer")
    server = ClaimServer("planner", "global", kind="claude-shim",
                         global_=True, arm=True).start()
    try:
        got = api.send(api.Sender.claim(server), "reviewer", "hi", posture="none")
    finally:
        server.stop()
    assert got.outcome == "sent", got.lines()
    wait_for_queue(reviewer, 1)
    assert reviewer.queue[0]["author"]["name"] == "planner"


def test_a_declared_kind_claim_server_posts_stamped(rig):
    from moxi_comms import kinds

    class Entry:
        name = "helper-kind"

        @staticmethod
        def load():
            return {"cache": "person"}

    rig.daemon.kinds = kinds.load([Entry()])
    reviewer = rig.shim(name="reviewer")
    server = ClaimServer("helper", "global", kind="helper-kind",
                         global_=True, arm=True).start()
    try:
        got = api.send(api.Sender.claim(server), "reviewer", "hi", posture="none")
    finally:
        server.stop()
    assert got.outcome == "sent", got.lines()
    wait_for_queue(reviewer, 1)
    assert reviewer.queue[0]["author"]["name"] == "helper"


def test_no_identity_and_the_offline_daemon_are_refusals(rig):
    got = api.send(api.Sender.session(), "reviewer", "x", posture="none")
    assert (got.outcome, got.refusal.code) == ("refused", "no-identity")
    rig.shim(name="planner")
    with rig.session_holding(_sender(rig, "planner")) as path:
        rig.daemon.stop()
        got = api.send(api.Sender.socket(path), "reviewer", "x", posture="none")
    assert (got.outcome, got.exit_code, got.refusal.code) == ("offline", 75, "offline")


def test_the_operator_lane(rig):
    reviewer = rig.shim(name="reviewer", scope="proj-a")
    got = api.send(api.Sender.operator(rig.prov.operator_user_id), R_SCOPED, "ship it",
                   posture=None)
    assert got.outcome == "sent", got.lines()
    assert [(r.qualified, r.delivery) for r in got.recipients] == [(R_SCOPED, "live")]
    wait_for_queue(reviewer, 1)
    assert reviewer.queue[0]["author"]["name"] == "operator"


#: The operator's words as said: embedded double quotes, an emoji, and characters
#: outside cp1252.
SAID = ('Yes, "B" first.', "ship it 🚀", "да, 好的 Ω")
ASKED = "Which lands first – “A” or “B”?"


def _posted(rig) -> int:
    return len(rig.record.history(rig.names_channel))


def test_send_carries_the_operators_words_and_check_posts_nothing(rig):
    rig.shim(name="reviewer", scope="proj-a")
    operator = api.Sender.operator(rig.prov.operator_user_id)
    before = _posted(rig)
    checked = api.check(operator, R_SCOPED, "B first.", posture=None, words=list(SAID),
                        asked=ASKED)
    assert (checked.outcome, checked.refusal) == ("would-send", None), checked.lines()
    assert _posted(rig) == before
    got = api.send(operator, R_SCOPED, "B first.", posture=None, words=list(SAID),
                   asked=ASKED)
    assert got.outcome == "sent", got.lines()
    text = api.attributed(got.message_id)["text"]
    assert text.startswith("B first.\n::words ") and "🚀" in text
    said = api.operator_words(got.message_id)
    assert (said.said, said.asked, said.why) == (SAID, ASKED, None)


@pytest.mark.parametrize("call", [api.send, api.check])
@pytest.mark.parametrize("words, asked, why", [
    (None, "Which?", "a question with no words"),
    ([], None, "there are no words"),
    ("Yes.", None, "a list of quotes"),
    ([" "], None, "a quote is empty"),
    (["one\ntwo"], None, "a quote holds a line break"),
    (["q"] * 9, None, "9 quotes"),
    (["a" * 1000, "b" * 800], "c", "1801 characters"),
])
def test_words_that_cannot_go_are_refused_and_nothing_is_sent(rig, call, words, asked,
                                                              why):
    rig.shim(name="reviewer", scope="proj-a")
    before = _posted(rig)
    got = call(api.Sender.operator(rig.prov.operator_user_id), R_SCOPED, "x",
               posture=None, words=words, asked=asked)
    assert (got.outcome, got.refusal.code, got.message_id) == (
        "refused", "words-shape", None), got.lines()
    assert why in got.refusal.text and "Nothing was sent" in got.refusal.text
    assert _posted(rig) == before


@pytest.mark.parametrize("call", [api.send, api.check])
def test_prose_ending_in_a_words_line_is_refused_beside_structured_words(rig, call):
    rig.shim(name="reviewer", scope="proj-a")
    before = _posted(rig)
    got = call(api.Sender.operator(rig.prov.operator_user_id), R_SCOPED,
               'So.\n::words {"said": ["Yes."]}', posture=None, words=["Yes."])
    assert (got.outcome, got.refusal.code) == ("refused", "words-line"), got.lines()
    assert _posted(rig) == before


def test_a_message_of_only_the_words_line_goes(rig):
    rig.shim(name="reviewer", scope="proj-a")
    got = api.send(api.Sender.operator(rig.prov.operator_user_id), R_SCOPED, "",
                   posture=None, words=["Yes."])
    assert got.outcome == "sent", got.lines()
    assert api.attributed(got.message_id)["text"] == '::words {"said": ["Yes."]}'
    assert api.operator_words(got.message_id).said == ("Yes.",)


def test_a_config_that_does_not_load_is_a_refusal(rig):
    rig.shim(name="planner")
    write_config(None, "[threads]\nreply_cap = 0\n")
    with rig.session_holding(_sender(rig, "planner")) as path:
        got = api.send(api.Sender.socket(path), "reviewer", "x", posture="open")
    assert (got.outcome, got.refusal.code) == ("refused", "config"), got.lines()


# --------------------------------------------------------------------------- the reads

def test_attributed_and_session(rig):
    rig.shim(name="planner")
    reviewer = rig.shim(name="reviewer")
    with rig.session_holding(_sender(rig, "planner")) as path:
        sent = api.send(api.Sender.socket(path), "reviewer", "hello", posture="none")
    wait_for_queue(reviewer, 1)
    got = api.attributed(sent.message_id)
    assert got["text"] == "hello" and got["author"]["name"] == "planner"
    assert api.attributed("4611686018427399999") is None
    s = api.session("reviewer")
    assert s["bound"] is True and s["adapter"] == "claude-shim"
    assert s["session_id"] == reviewer.session_id
    assert api.session("nobody")["bound"] is False


def test_roster_and_owner_carry_the_policy_directors(rig):
    reviewer = rig.shim(name="reviewer", directors=("planner@proj-a", "fleet-lead"),
                        policy_directors=("fleet-lead",))
    with rig.session_holding(_sender(rig, "reviewer")):
        got = api.roster()
        owner = api.owner(reviewer.session_id)
        rows = api.roster_rows()
    (agent,) = [a for a in got.bound if a.qualified == "reviewer"]
    assert (agent.directors, agent.policy_directors) == (("planner@proj-a", "fleet-lead"),
                                                         ("fleet-lead",))
    assert (owner.directors, owner.policy_directors) == (("planner@proj-a", "fleet-lead"),
                                                         ("fleet-lead",))
    (row,) = [r for r in rows if r.qualified == "reviewer"]
    assert row.policy_directors == ("fleet-lead",)


def test_roster_and_owner_carry_declared_directors(rig):
    reviewer = rig.shim(name="reviewer", directors=("planner@proj-a",))
    with rig.session_holding(_sender(rig, "reviewer")):
        # A live session's claim socket answers, so its claim file is live.
        got = api.roster()
        owner = api.owner(reviewer.session_id)
    (agent,) = [a for a in got.bound if a.qualified == "reviewer"]
    assert (agent.adapter, agent.directors) == ("claude-shim", ("planner@proj-a",))
    assert {s.qualified for s in got.standing} >= {"main@proj-a", "main@proj-b",
                                                   "herald"}
    assert (owner.identity, owner.adapter, owner.directors) == (
        "reviewer", "claude-shim", ("planner@proj-a",))
    assert api.owner("no-such-session").identity is None
    with pytest.raises(api.DaemonError):
        api.owner("")


def test_roster_carries_the_mail_waiting_for_each_name_from_the_daemons_answer(rig):
    """`roster().waiting` is the daemon's `agents` answer's `waiting`, one `Waiting` per
    name with mail queued: a name nobody has started yet counts here."""
    rig.shim(name="planner", scope="proj-a")
    sent_at = rig.clock()
    code, out = rig.cli(["send", "--posture", "none", "--new-name", "curator@proj-a",
                         "first"], name="planner", scope="proj-a")
    assert code == 0, out
    code, out = rig.cli(["send", "--posture", "none", "--new-name", "curator@proj-a",
                         "second"], name="planner", scope="proj-a")
    assert code == 0, out
    assert wait_until(lambda: [w.count for w in api.roster().waiting] == [2])
    got = api.roster()
    (waiting,) = got.waiting
    assert (waiting.qualified, waiting.count) == ("curator@proj-a", 2)
    assert isinstance(waiting.oldest, float) and abs(waiting.oldest - sent_at) <= 5
    assert "curator@proj-a" not in {a.qualified for a in got.bound}


def test_roster_keeps_each_waiting_entry_as_the_daemon_gives_it(monkeypatch):
    class Client:
        def call(self, method):
            assert method == "agents"
            return {"bindings": [], "standing": [], "pending": {},
                    "waiting": {"coder": {"count": 1, "oldest": 1700000000.5},
                                "main@proj-a": {"count": 3, "oldest": 1690000000.0}}}

        def close(self):
            pass

    monkeypatch.setattr(api, "_daemon", lambda deadline: Client())
    assert api.roster().waiting == (api.Waiting("coder", 1, 1700000000.5),
                                    api.Waiting("main@proj-a", 3, 1690000000.0))
    assert api.Roster().waiting == ()


def _store(sql: str, *params) -> None:
    from moxi_comms import directory
    from moxi_comms.paths import comms_db

    conn = directory.connect(comms_db())
    try:
        with conn:
            conn.execute(sql, params)
    finally:
        conn.close()


def test_identity_state_free_held_and_standing(rig):
    """The launcher's name check: a name nobody holds is free; a bound one is held,
    with its adapter and session id; a standing row not bound now is standing."""
    reviewer = rig.shim(name="reviewer")
    free = api.identity_state("nobody")
    assert (free.qualified, free.state, free.holder) == ("nobody", "free", None)
    held = api.identity_state("reviewer")
    assert held.state == "held"
    assert held.holder == api.Holder("claude-shim", reviewer.session_id)
    assert str(held.holder) == f"claude-shim session {reviewer.session_id}"
    standing = api.identity_state("main", scope="proj-a")
    assert (standing.qualified, standing.state) == ("main@proj-a", "standing")
    assert api.identity_state("main@proj-b").state == "standing"
    assert api.identity_state("main", scope="proj-c").state == "free"
    assert api.identity_state("herald").state == "standing"


def test_identity_state_retired(rig):
    _store("INSERT INTO identities(name, scope, status, created_at, kind) "
           "VALUES ('gone', 'proj-a', 'retired', '2026-01-01T00:00:00+00:00', 'agent')")
    got = api.identity_state("gone", scope="proj-a")
    assert (got.state, got.holder, got.module) == ("retired", None, None)
    assert "retired" in got.reason


def test_identity_state_reserved_names_its_module(rig):
    """A reserved row not freed is reserved, whatever its state: the daemon's bind
    refuses an active, a conflict and an unowned name alike. A freed one is ordinary."""
    _store("INSERT INTO reserved(name, module, state, reserved_at) "
           "VALUES ('console', 'launcher', 'active', '2026-01-01T00:00:00+00:00')")
    _store("INSERT INTO reserved(name, state, note) VALUES ('relay', 'unowned', 'moved')")
    _store("INSERT INTO reserved(name, module, state, freed_at) "
           "VALUES ('old', 'gone-module', 'active', '2026-01-02T00:00:00+00:00')")
    console = api.identity_state("console")
    assert (console.state, console.module) == ("reserved", "launcher")
    relay = api.identity_state("relay")
    assert (relay.state, relay.module) == ("reserved", None)
    assert api.identity_state("old").state == "free"
    assert api.identity_state("console", scope="proj-a").state == "free", \
        "a reserved name is the global identity"


def test_a_standing_row_names_the_module_it_is_reserved_for(rig):
    _store("INSERT INTO reserved(name, module, state, reserved_at) "
           "VALUES ('herald', 'launcher', 'conflict', '2026-01-01T00:00:00+00:00')")
    (herald,) = [s for s in api.roster().standing if s.qualified == "herald"]
    assert herald.module == "launcher"
    (main,) = [s for s in api.roster().standing if s.qualified == "main@proj-a"]
    assert main.module is None


def test_roster_lists_a_reserved_name_as_send_only_from_the_daemons_answer(rig):
    """`roster().standing` comes from the daemon's `agents` answer: a reserved name is
    there as kind `send-only` with its module, an unowned one with none, and a conflict
    row isn't send-only."""
    _store("INSERT INTO reserved(name, module, state, reserved_at) "
           "VALUES ('console', 'launcher', 'active', '2026-01-01T00:00:00+00:00')")
    _store("INSERT INTO reserved(name, state) VALUES ('relay', 'unowned')")
    _store("INSERT INTO reserved(name, module, state) VALUES ('held', 'pager', 'conflict')")
    got = {s.qualified: s for s in api.roster().standing}
    assert got["console"] == api.Standing("console", "console", "global", api.SEND_ONLY,
                                          "launcher")
    assert (got["relay"].kind, got["relay"].module) == ("send-only", None)
    assert "held" not in got


def test_identity_state_is_offline_when_the_daemon_cannot_be_asked(env):
    got = api.identity_state("anyone")
    assert (got.qualified, got.state) == ("anyone", "offline")
    assert got.reason


@pytest.mark.parametrize(("name", "scope"), [
    ("a b", None), ("lead@proj-a", "proj-b"), ("lead", "bad scope"), ("agent-7", None),
])
def test_identity_state_refuses_what_no_launch_can_claim(env, name, scope):
    with pytest.raises(ValueError):
        api.identity_state(name, scope=scope)


def test_the_paths(env, tmp_path):
    from moxi_comms import paths

    assert api.daemon_socket() == paths.daemon_socket()
    assert api.record_dir() == paths.comms_db().parent
    write_config(None, f'[local]\nrecord = {toml_string(tmp_path / "r" / "record.db")}\n')
    assert api.record_dir() == tmp_path / "r"
    assert not hasattr(api, "replay")



@pytest.mark.parametrize("to", [[], "", " , "])
def test_a_send_that_names_no_recipient_is_refused_before_anything_posts(to):
    with pytest.raises(ValueError, match="at least one recipient"):
        api.send(api.Sender.operator("u1"), to, "hello", posture=None)


def test_roster_and_identity_state_say_a_program_registered_a_name(rig):
    from moxi_comms import reserved, secrets

    reserved.register("ticker", chain=secrets.from_config())
    reserved.reconcile(declared={"launcher": ["console"]}, chain=secrets.from_config())
    got = {s.qualified: s for s in api.roster().standing}
    assert got["ticker"] == api.Standing("ticker", "ticker", "global", api.SEND_ONLY,
                                         None, "program")
    assert got["console"].holder == "module"
    ticker = api.identity_state("ticker")
    assert (ticker.state, ticker.module, ticker.registered) == ("reserved", None, True)
    console = api.identity_state("console")
    assert (console.module, console.registered) == ("launcher", False)
