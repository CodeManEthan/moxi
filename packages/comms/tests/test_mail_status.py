"""`moxi comms status`: one session's mail, from its claim socket and the daemon."""

from __future__ import annotations

import io
import itertools
import json
import os
import time

from conftest import wait_until

from moxi import exit as moxi_exit
from moxi_comms import cli, mail_status
from moxi_comms.claimhold import ClaimServer
from moxi_comms.client import DaemonClient
from moxi_comms.constants import CLAIM_SOCKET_ENV
from moxi_comms.paths import comms_db, daemon_socket

PLANNER = "planner@proj-a"


def stamp(at: float) -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(at))


def waiting(qualified: str) -> int:
    client = DaemonClient(daemon_socket()).connect()
    try:
        return ((client.call("agents").get("waiting") or {}).get(qualified)
                or {}).get("count", 0)
    finally:
        client.close()


def status(rig, *argv, socket=None, socket_path=None):
    """`moxi comms status` as the rig runs a verb, from inside the session whose claim
    socket is `socket` (None: from no session). `socket_path` points the verb at another
    daemon socket."""
    env = {CLAIM_SOCKET_ENV: str(socket)} if socket is not None else {}
    if socket_path is None:
        return rig.cli(["status", *argv], env=env, clock=rig.clock)
    out = io.StringIO()
    ctx = cli.Context(record=rig.record, db_path=comms_db(), socket_path=socket_path,
                      env=dict(os.environ, **env), out=out, clock=rig.clock)
    return cli.main(["status", *argv], ctx=ctx), out.getvalue()


def operator_debt(shim, mid: str) -> None:
    """Open an operator debt in the shim's ledger, as an injection of its mail does."""
    payload = {"message_id": mid, "author": {"name": "operator", "tier": "operator"},
               "posture": "open", "timestamp": stamp(shim.clock()), "text": "a body"}
    with shim._lock:
        assert shim.ledger.open(payload, (), "s", shim.clock())


def bound_after_a_refusal(rig):
    """A planner shim bound after its first register was refused: another session held
    the name, and released it."""
    first = rig.shim(name="planner", scope="proj-a")
    second = rig.shim(name="planner", scope="proj-a", autoreconnect=True,
                      backoff=itertools.repeat(0.05))
    assert second.claims.state == "waiting"
    first.stop(remove_claim_file=True)
    assert wait_until(lambda: second.claims.state == "bound")
    second.claims.listen()
    return second


def test_a_bound_claude_session_shows_its_queue_debt_and_last_refusal(rig):
    shim = bound_after_a_refusal(rig)
    refusal = shim.claims.last_refusal
    assert refusal and PLANNER in refusal["words"]
    for text in ("first", "second"):
        rig.post_as("agent-6", [PLANNER], text, next_turn=True)
    assert wait_until(lambda: waiting(PLANNER) == 2)
    operator_debt(shim, "1400000000001")
    code, out = status(rig, socket=shim.claims.socket_path)
    assert code == moxi_exit.OK, out
    lines = out.splitlines()
    assert lines[0] == f"{PLANNER} (bound)"
    assert lines[1].startswith("queued: 2 messages, the oldest from ")
    assert lines[2] == "owed replies: 1"
    assert lines[3].startswith("  msg 1400000000001 from operator, delivered ")
    assert lines[3].endswith(": the operator's message")
    assert lines[4].startswith(f"last refusal: {refusal['words']} (")
    assert "a body" not in out

    code, out = status(rig, "--json", socket=shim.claims.socket_path)
    data = json.loads(out)
    assert data["name"] == PLANNER and data["state"] == "bound"
    assert data["kind"] == "claude-shim"
    assert data["queued"]["count"] == 2 and data["queued"]["oldest"] is not None
    assert [row["message_id"] for row in data["owed"]] == ["1400000000001"]
    assert data["owed"][0]["why"] == "operator"
    assert data["last_refusal"]["words"] == refusal["words"]
    assert data["adapter_gone"] is False and data["daemon_running"] is True
    assert data["mail_known"] is True and data["adapter_note"] is None


def test_a_modules_binding_with_no_ledger_shows_owed_not_tracked(rig):
    server = ClaimServer("keeper", "proj-a", kind="speech", arm=True,
                         daemon_socket=daemon_socket()).start()
    try:
        code, out = status(rig, socket=server.socket_path)
        assert code == moxi_exit.OK
        assert out.splitlines() == ["keeper@proj-a (bound)", "queued: none",
                                    "owed replies: not tracked for speech",
                                    "last refusal: none"]
        code, out = status(rig, "--json", socket=server.socket_path)
        data = json.loads(out)
        assert data["owed"] is None and data["mail_known"] is True
        assert data["adapter_note"] is None
    finally:
        server.stop()


def _answering_mail(server, mail):
    """Make `server`'s claim socket answer `mail` by `mail()`, and every other method as
    it does."""
    dispatch = server.holder.dispatch

    def answer(method, pid=None):
        return mail() if method == "mail" else dispatch(method, pid)
    server.holder.dispatch = answer


def test_only_an_adapter_with_no_mail_method_reads_older(rig):
    from moxi import ipc

    from moxi_comms import wire

    server = ClaimServer("keeper", "proj-a", kind="speech", arm=True,
                         daemon_socket=daemon_socket()).start()

    def missing():
        raise ipc.RpcError(wire.METHOD_NOT_FOUND, "method not found: mail")
    try:
        _answering_mail(server, missing)
        code, out = status(rig, socket=server.socket_path)
        assert code == moxi_exit.OK
        assert out.splitlines()[2:] == [f"owed replies: {mail_status.NO_MAIL_OP}",
                                        f"last refusal: {mail_status.NO_MAIL_OP}"]
        code, out = status(rig, "--json", socket=server.socket_path)
        data = json.loads(out)
        assert data["mail_known"] is False and data["adapter_gone"] is False
        assert data["adapter_note"] == mail_status.NO_MAIL_OP and data["owed"] is None

        # A mail answer that failed is not an older adapter.
        _answering_mail(server, lambda: {"ok": False, "error": "OSError: disk"})
        code, out = status(rig, socket=server.socket_path)
        failed = mail_status.MAIL_FAILED.format("OSError: disk")
        assert out.splitlines()[2:] == [f"owed replies: {failed}",
                                        f"last refusal: {failed}"]
        data = json.loads(status(rig, "--json", socket=server.socket_path)[1])
        assert data["mail_known"] is False and data["adapter_note"] == failed
    finally:
        server.stop()


def test_an_adapter_gone_between_state_and_mail_reads_gone(rig, monkeypatch):
    shim = rig.shim(name="planner", scope="proj-a")
    shim.claims.listen()
    call = mail_status.claimhold.call

    def gone_at_mail(path, method, timeout=15.0):
        if method == "mail":
            raise mail_status.claimhold.ClaimUnreachable("nothing answers")
        return call(path, method, timeout)
    monkeypatch.setattr(mail_status.claimhold, "call", gone_at_mail)
    code, out = status(rig, "--json", socket=shim.claims.socket_path)
    assert code == moxi_exit.OK
    data = json.loads(out)
    assert data["adapter_gone"] is True and data["mail_known"] is False
    assert data["adapter_note"] == mail_status.ADAPTER_GONE


def test_a_gone_adapter_shows_its_queue_and_two_unknowns(rig):
    shim = rig.shim(name="planner", scope="proj-a")
    socket = shim.claims.socket_path
    shim.stop()                                # the claim file stays; nothing answers
    assert wait_until(lambda: PLANNER not in rig.daemon.bindings)
    rig.post_as("agent-6", [PLANNER], "while it is gone")
    assert wait_until(lambda: waiting(PLANNER) == 1)
    code, out = status(rig, socket=socket)
    assert code == moxi_exit.OK, out
    lines = out.splitlines()
    assert lines[0] == f"{PLANNER} (offline)"
    assert lines[1].startswith("queued: 1 message, the oldest from ")
    assert lines[2:] == [f"owed replies: {mail_status.ADAPTER_GONE}",
                         f"last refusal: {mail_status.ADAPTER_GONE}"]
    code, out = status(rig, "--json", socket=socket)
    data = json.loads(out)
    assert data["adapter_gone"] is True and data["owed"] is None
    assert data["last_refusal"] is None and data["queued"]["count"] == 1


def test_a_stopped_daemon_shows_the_queue_unknown(rig, tmp_path):
    shim = rig.shim(name="planner", scope="proj-a")
    shim.claims.listen()
    code, out = status(rig, socket=shim.claims.socket_path,
                       socket_path=tmp_path / "no-daemon.sock")
    assert code == moxi_exit.OK, out
    lines = out.splitlines()
    assert lines[:2] == [f"{PLANNER} (bound)", f"queued: {mail_status.DAEMON_DOWN}"]
    assert lines[2:] == ["owed replies: none", "last refusal: none"]
    code, out = status(rig, "--json", socket=shim.claims.socket_path,
                       socket_path=tmp_path / "no-daemon.sock")
    data = json.loads(out)
    assert data["queued"] is None and data["daemon_running"] is False


def test_session_finds_another_sessions_adapter_by_its_claim_file(rig):
    shim = rig.shim(name="planner", scope="proj-a")
    shim.claims.listen()
    code, out = status(rig, "--session", shim.claims.launch_session)
    assert code == moxi_exit.OK, out
    assert out.splitlines()[0] == f"{PLANNER} (bound)"
    code, out = status(rig, "--session", "no-such-session")
    assert code == moxi_exit.REFUSED and out.strip() == mail_status.NO_ADAPTER


def test_an_empty_session_is_refused_though_a_holder_runs_no_session(rig):
    shim = rig.shim(name="planner", scope="proj-a")
    shim.claims.listen()
    shim.claims.note_session("")            # the claim file's "runs no session" mark
    assert any(record.get("running_session") == ""
               for _key, record in mail_status.claimfile.all_records(None))
    code, out = status(rig, "--session", "")
    assert code == moxi_exit.REFUSED and out.strip() == mail_status.NO_ADAPTER


def test_a_caller_in_no_session_is_refused(rig):
    code, out = status(rig)
    assert code == moxi_exit.REFUSED
    assert out.strip() == "no comms adapter is known for this session"


def test_the_text_form_names_each_why_and_each_harness():
    from moxi import config

    config.add_item("moxi", "harnesses", {"name": "copilot",
                                            "display_name": "Copilot CLI"}, by="test")
    now = 1_790_000_000.0
    report = {"name": "coder@proj-a", "state": "bound", "kind": "opencode",
              "queued": {"count": 0, "oldest": None}, "owed": None, "last_refusal": None,
              "adapter_gone": False, "daemon_running": True, "adapter_note": None,
              "queued_note": None}
    for kind, name in (("claude-shim", "Claude Code"), ("codex", "Codex"),
                       ("opencode", "OpenCode"), ("grok", "Grok Build"),
                       ("copilot", "Copilot CLI"), ("unlisted", "unlisted")):
        report["kind"] = kind
        assert mail_status.render(report, now=now)[2] == f"owed replies: not tracked for {name}"
    report["owed"] = [{"message_id": "7", "author": "lead@proj-a", "delivered_at": now - 120,
                       "why": "director"},
                      {"message_id": "8", "author": "peer@proj-a", "delivered_at": now - 60,
                       "why": "peer"}]
    lines = mail_status.render(report, now=now)
    assert lines[2:5] == [
        "owed replies: 2",
        f"  msg 7 from lead@proj-a, delivered {mail_status.when(now - 120, now)}: "
        "a director's ask",
        f"  msg 8 from peer@proj-a, delivered {mail_status.when(now - 60, now)}: "
        "a peer's ask"]
    assert mail_status.when(now - 3 * 3600, now).endswith("UTC, 3h 0m ago")
