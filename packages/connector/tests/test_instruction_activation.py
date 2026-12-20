"""Pending instruction proposals and version-bound gated activation."""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from moxi_connector import cli, instructions
from moxi_connector.calllog import MemoryLog
from moxi_connector.provider import Gate


@pytest.fixture(autouse=True)
def exact_scan(monkeypatch):
    monkeypatch.setattr(instructions, "_scan_exact", lambda _text: None)


@pytest.fixture
def instruction_dir(config_file, tmp_path):
    chosen = tmp_path / "instructions"
    config_file(f"""
        enabled = true
        [startup.instructions]
        directory = {json.dumps(str(chosen))}
    """)
    return chosen


def source(tmp_path, text: str = "Follow this instruction.\n") -> Path:
    path = tmp_path / "source.md"
    path.write_bytes(text.encode())
    return path


def test_global_and_identifier_proposals_are_independent(instruction_dir, tmp_path):
    global_pending = instructions.propose(source(tmp_path, "Global.\n"))
    identifier_pending = instructions.propose(source(tmp_path, "Alpha.\n"), "alpha")
    assert instructions.read_target(pending=True).version == global_pending.version
    assert instructions.read_target("alpha", pending=True).version == identifier_pending.version
    assert not instructions.target_path().exists()
    assert not instructions.target_path("alpha").exists()


def test_accept_binds_the_target_and_reviewed_digest(instruction_dir, tmp_path):
    alpha = instructions.propose(source(tmp_path, "Alpha.\n"), "alpha")
    beta = instructions.propose(source(tmp_path, "Beta.\n"), "beta")
    with pytest.raises(instructions.InstructionError, match="version-mismatch"):
        instructions.accept(beta.version, "alpha")
    got = instructions.accept(alpha.version, "alpha")
    assert got.text == "Alpha.\n"
    assert not instructions.target_path("beta").exists()
    assert instructions.read_target("beta", pending=True).version == beta.version
    with pytest.raises(instructions.InstructionMissing):
        instructions.accept(alpha.version)


def test_a_later_proposal_invalidates_the_earlier_review(instruction_dir, tmp_path):
    earlier = instructions.propose(source(tmp_path, "Earlier.\n"), "alpha")
    later = instructions.propose(source(tmp_path, "Later.\n"), "alpha")
    with pytest.raises(instructions.InstructionError, match="version-mismatch"):
        instructions.accept(earlier.version, "alpha")
    assert instructions.accept(later.version, "alpha").text == "Later.\n"


def test_status_has_versions_and_counts_but_no_body_or_path(instruction_dir, tmp_path):
    proposal = instructions.propose(source(tmp_path, "Words that must not appear.\n"),
                                    "alpha")
    instructions.accept(proposal.version, "alpha")
    rows = instructions.status()
    assert [row["target"] for row in rows] == ["global", "alpha"]
    assert rows[0] == {"target": "global", "active": None, "pending": None}
    assert rows[1]["active"]["version"] == proposal.version
    shown = repr(rows)
    assert "Words that must not appear" not in shown
    assert str(instruction_dir) not in shown


def registry(*gates):
    return SimpleNamespace(gates=lambda: list(gates))


def call(method, params):
    return asyncio.run(method(SimpleNamespace(pid=123), params))


def test_the_control_method_refuses_without_a_gate(instruction_dir, tmp_path):
    proposal = instructions.propose(source(tmp_path), "alpha")
    method = instructions.accept_method(registry(), MemoryLog())
    from moxi import ipc

    with pytest.raises(ipc.RpcError) as got:
        call(method, {"identifier": "alpha", "version": proposal.version})
    assert got.value.code == instructions.NO_GATE
    assert not instructions.target_path("alpha").exists()


@pytest.mark.parametrize("said", ["known session caller", "caller could not be placed"])
def test_every_peer_gate_can_refuse_activation(instruction_dir, tmp_path, said):
    proposal = instructions.propose(source(tmp_path), "alpha")
    gate = Gate(peer=lambda _peer: said, shell=lambda _env: None)
    method = instructions.accept_method(registry(("comms", gate)), MemoryLog())
    from moxi import ipc

    with pytest.raises(ipc.RpcError) as got:
        call(method, {"identifier": "alpha", "version": proposal.version})
    assert got.value.code == instructions.REFUSED and got.value.message == said
    assert not instructions.target_path("alpha").exists()


def test_a_passing_peer_gate_activates_and_logs_only_metadata(instruction_dir, tmp_path):
    proposal = instructions.propose(source(tmp_path), "alpha")
    gate = Gate(peer=lambda _peer: None, shell=lambda _env: None)
    calls = MemoryLog()
    got = call(instructions.accept_method(registry(("comms", gate)), calls),
               {"identifier": "alpha", "version": proposal.version})
    assert got["version"] == proposal.version and got["chars"] == proposal.chars
    [row] = calls.rows
    assert row["kind"] == "instructions-accepted"
    assert row["target"] == "identifier" and len(row["identifier_hash"]) == 64
    assert "alpha" not in repr(row) and str(instruction_dir) not in repr(row)


def test_propose_cli_prints_metadata_without_the_source_path(instruction_dir, tmp_path,
                                                             capsys):
    path = source(tmp_path)
    assert cli.main(["instructions", "propose", "--identifier", "alpha", str(path)]) == 0
    out = capsys.readouterr().out
    assert "Pending identifier alpha instructions" in out
    assert str(path) not in out and "Follow this instruction" not in out


def test_accept_cli_runs_every_shell_gate_before_the_socket(monkeypatch, instruction_dir,
                                                            capsys):
    seen = []
    gate = Gate(peer=lambda _peer: None, shell=lambda env: seen.append(env) or "refused")
    monkeypatch.setattr(cli, "_local_gates", lambda: [("comms", gate)])
    args = SimpleNamespace(identifier="alpha", version="a" * 64)
    assert cli._instructions_accept(args, __import__("sys").stdout,
                                    source_env={"MARK": "one"}) == cli.NOPERM
    assert seen == [{"MARK": "one"}]
    assert "refused" in capsys.readouterr().err


def test_accept_cli_refuses_when_the_connector_does_not_answer(monkeypatch, instruction_dir,
                                                               capsys):
    gate = Gate(peer=lambda _peer: None, shell=lambda _env: None)
    monkeypatch.setattr(cli, "_local_gates", lambda: [("comms", gate)])

    def down(*_args, **_kwargs):
        from moxi import ipc
        raise ipc.NotServing("down")

    monkeypatch.setattr(cli.checks, "ask", down)
    args = SimpleNamespace(identifier="alpha", version="a" * 64)
    assert cli._instructions_accept(args, __import__("sys").stdout) != 0
    assert "does not answer" in capsys.readouterr().err
