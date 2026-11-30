"""`codex.program`: which Codex program turns' host, its window, the rate-limit pull and
the doctor's "Codex binary" row run."""

from __future__ import annotations

import shutil
import sys
import tempfile
from pathlib import Path

import pytest

import fake_codex
import moxi_turns
from conftest import write_config
from moxi_dev.testing import toml_string
from moxi_turns import codex_appserver
from moxi_turns.codex import CodexHarness, rows
from moxi_turns.endpoint import Endpoint
from test_codex_host import FakeAppServer, FakeClient


@pytest.fixture
def bare_path(monkeypatch, tmp_path):
    """A PATH with no `codex` on it, and a short temporary root for a pull's socket."""
    empty = tmp_path / "empty-bin"
    empty.mkdir()
    monkeypatch.setenv("PATH", str(empty))
    short = Path(tempfile.mkdtemp(prefix="mtp"))
    monkeypatch.setattr(tempfile, "tempdir", str(short))
    yield empty
    shutil.rmtree(short, ignore_errors=True)


@pytest.fixture
def stub(bare_path, monkeypatch, tmp_path):
    """A stub Codex named `other-codex`, off PATH, recording into a folder of its own."""
    path = fake_codex.install(tmp_path / "elsewhere", "other-codex")
    records = tmp_path / "records"
    records.mkdir()
    monkeypatch.setenv("FAKE_CODEX_DIR", str(records))
    return path, records


def _program(turns_env, value: str) -> None:
    write_config(turns_env, f"[codex]\nprogram = {toml_string(value)}\n")


class Recording(FakeAppServer):
    argvs: list[list[str]] = []

    def __init__(self, socket_path, **kwargs):
        super().__init__(socket_path, **kwargs)
        Recording.argvs.append(list(kwargs.get("argv") or ()))


def _host(turns_env):
    harness = None
    Recording.argvs = []

    def clients(**kwargs):
        return FakeClient(harness, **kwargs)

    harness = CodexHarness(turns_env, window=False, ping=["/env/bin/moxi-turns-ping"],
                           client_factory=clients, app_server_factory=Recording)
    endpoint = Endpoint(harness, session_id=None, env=harness.env).open()
    return endpoint, harness


def _binary_row():
    return next(r for r in rows() if r.name == "Codex binary")


def test_with_a_full_path_set_the_host_and_the_pull_run_it(turns_env, stub):
    path, records = stub
    _program(turns_env, str(path))
    endpoint, harness = _host(turns_env)
    try:
        assert harness.binary == str(path)
        assert Recording.argvs[0][0] == str(path)
    finally:
        endpoint.stop("the test ended")
    assert (_binary_row().state, _binary_row().detail) == ("ok", str(path))
    if sys.platform == "win32":
        pytest.skip("Windows: Python has no AF_UNIX there, and the Codex host's sockets are Unix sockets")
    reading = moxi_turns.codex_rate_limits(timeout_s=10)
    assert reading is not None and reading.via == "app-server"
    assert len(fake_codex.events(records, "app-server")) == 1


def test_a_bare_name_is_looked_up_on_path(turns_env, stub, monkeypatch):
    path, _records = stub
    monkeypatch.setenv("PATH", str(path.parent))
    _program(turns_env, "other-codex")
    assert Path(codex_appserver.program()).resolve() == path.resolve()


def test_with_it_empty_the_host_runs_codex_from_path(turns_env, bare_path, monkeypatch,
                                                     tmp_path):
    path = fake_codex.install(tmp_path / "bin")
    monkeypatch.setenv("PATH", str(path.parent))
    endpoint, harness = _host(turns_env)
    try:
        assert Path(harness.binary).resolve() == path.resolve()
    finally:
        endpoint.stop("the test ended")
    assert (_binary_row().state, Path(_binary_row().detail).resolve()) == (
        "ok", path.resolve())


def test_empty_with_no_codex_on_path_is_off(turns_env, bare_path):
    assert codex_appserver.program() is None
    row = _binary_row()
    assert (row.state, row.detail) == ("off", "codex is not on PATH")


def test_a_program_that_is_not_there_refuses_the_host_and_fails_the_row(
        turns_env, bare_path, tmp_path, caplog):
    missing = tmp_path / "no-such-codex"
    _program(turns_env, str(missing))
    words = f"codex.program names {missing}, which is not a program here"
    with pytest.raises(codex_appserver.ProgramMissing) as caught:
        _host(turns_env)
    assert str(caught.value) == words
    row = _binary_row()
    assert (row.state, row.detail) == ("fail", words)
    caplog.set_level("INFO", logger="moxi.turns.codex.appserver")
    assert moxi_turns.codex_rate_limits() is None
    assert words in caplog.text


def test_a_relative_path_or_a_bare_name_not_on_path_is_not_a_program(turns_env, bare_path):
    for value in ("bin/codex", "no-such-codex"):
        _program(turns_env, value)
        with pytest.raises(codex_appserver.ProgramMissing, match="codex.program names"):
            codex_appserver.program()
