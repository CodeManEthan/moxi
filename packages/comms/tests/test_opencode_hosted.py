"""The real turns OpenCode host behind comms' OpenCode wrapper, over turns' fake OpenCode
server (`packages/turns/tests/fake_opencode.py`) as the `opencode` on PATH. The stand-in
also answers the reads comms makes of OpenCode itself: `db path`, `debug config` and the
model refresh and listing."""

from __future__ import annotations

import json
import os
import signal
import subprocess
import sys
from pathlib import Path

import pytest
from conftest import LIVE_S, clock_reads_warm, cursor_of, wait_until

from moxi_comms.adapters import opencode_record, opencode_roster
from moxi_dev.testing import toml_string
from test_codex_turns_host import STOP_GRACE, spawn  # noqa: F401 -- the fixture

TURNS_FAKE = Path(__file__).resolve().parents[2] / "turns" / "tests" / "fake_opencode.py"

pytestmark = [
    pytest.mark.skipif(not TURNS_FAKE.exists(), reason="turns' fake OpenCode is not here"),
]

IDENTITY = "hosted@proj-a"
FREE = {"input": 0, "output": 0, "cache": {"read": 0, "write": 0}}

STAND_IN = r'''
import json, os, runpy, sys
argv = sys.argv[1:]
records = os.environ["FAKE_OPENCODE_DIR"]
def note(kind):
    os.makedirs(records, exist_ok=True)
    with open(os.path.join(records, "comms-reads.jsonl"), "a") as fh:
        fh.write(json.dumps({"read": kind, "cwd": os.getcwd(),
                             "config": os.environ.get("OPENCODE_CONFIG_CONTENT")}) + "\n")
if argv[:2] == ["db", "path"]:
    note("db path"); print(os.path.join(records, "opencode.db")); sys.exit(0)
if argv[:2] == ["debug", "config"]:
    note("debug config")
    print(json.dumps({"agent": {"build": {"model": "fakeprovider/fake-model"}}}))
    sys.exit(0)
if argv[:2] == ["models", "--refresh"]:
    note("refresh"); sys.exit(0)
if argv[:2] == ["models", "--verbose"]:
    note("listing")
    print("opencode/glm-5.3-flash-free")
    print(json.dumps({"id": "glm-5.3-flash-free", "cost": FREE}))
    sys.exit(0)
sys.argv[0] = TURNS_FAKE
runpy.run_path(TURNS_FAKE, run_name="__main__")
'''


def stand_in(bin_dir: Path) -> Path:
    from moxi_dev.testing import console_script

    bin_dir.mkdir(parents=True, exist_ok=True)
    return console_script(bin_dir, "opencode", (
        f"FREE = {FREE!r}\nTURNS_FAKE = {str(TURNS_FAKE)!r}\n" + STAND_IN))


def reads(records: Path) -> list:
    path = records / "comms-reads.jsonl"
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text().splitlines()]


def run_wrapper(spawn, tmp_path, *argv, cwd=None):  # noqa: F811
    records = tmp_path / "records"
    binary = stand_in(tmp_path / "bin")
    env = dict(os.environ)
    env.update({"PATH": f"{binary.parent}{os.pathsep}{env.get('PATH', '')}",
                "FAKE_OPENCODE_DIR": str(records),
                "MOXI_TURNS_RUNTIME_DIR": env["MOXI_COMMS_RUNTIME_DIR"]})
    proc = spawn([sys.executable, "-m", "moxi_comms.adapters.opencode_wrapper", *argv],
                 cwd=str(cwd or tmp_path), env=env, stdout=subprocess.PIPE,
                 stderr=subprocess.STDOUT, text=True,
                 creationflags=(subprocess.CREATE_NEW_PROCESS_GROUP
                                if sys.platform == "win32" else 0))
    return proc, records


def stop(proc) -> str:
    """Stop the wrapper as its platform stops a hosted terminal process."""
    if proc.poll() is None:
        proc.send_signal(signal.CTRL_BREAK_EVENT if sys.platform == "win32"
                         else signal.SIGTERM)
    try:
        output = proc.communicate(timeout=STOP_GRACE)[0]
    except subprocess.TimeoutExpired:
        proc.kill()
        output = proc.communicate()[0]
    return output or ""


def test_mail_reaches_the_hosted_session_and_settles_at_its_turns_end(
        rig, tmp_path, monkeypatch, spawn):  # noqa: F811
    clock_reads_warm(monkeypatch, "opencode")
    name, scope = IDENTITY.split("@")
    proc, records = run_wrapper(spawn, tmp_path, "--name", name, "--scope", scope,
                                "--no-window")
    try:
        assert wait_until(lambda: IDENTITY in rig.daemon.bindings, LIVE_S), \
            proc.stdout.read() if proc.poll() is not None else "no binding"
        session = wait_until(lambda: rig.daemon.bindings[IDENTITY].session_id, LIVE_S)
        assert session
        record = opencode_record.read_record(opencode_roster.session_path(IDENTITY))
        assert record["session_id"] == session and record["layer_one"]
        kinds = [r["read"] for r in reads(records)]
        assert {"db path", "debug config"} <= set(kinds)
        # turns' shell lookup runs `debug config` with no launch config; comms' own
        # reads run under it.
        probe = [r for r in reads(records) if r["read"] == "db path"][0]
        config = json.loads(probe["config"])
        assert config["instructions"] and "model" not in config
        code, out = rig.cli(["send", "--posture", "none", IDENTITY, "through the host"],
                            name="main", scope="proj-a")
        assert code == 0, out
        mid = out.split()[1]
        assert wait_until(lambda: cursor_of(IDENTITY) == mid, LIVE_S)
    finally:
        output = stop(proc)
    assert proc.returncode == 0, output
    assert wait_until(lambda: IDENTITY not in rig.daemon.bindings, LIVE_S)


def test_a_roster_launch_runs_on_the_model_it_chose(rig, tmp_path, spawn):  # noqa: F811
    work = tmp_path / "work"
    work.mkdir()
    config = tmp_path / "candidate.toml"
    config.write_text(f'[opencode.agents."{IDENTITY}"]\ncwd = {toml_string(work)}\n')
    proc, records = run_wrapper(spawn, tmp_path, IDENTITY, "--config", str(config),
                                "--no-window")
    try:
        assert wait_until(lambda: IDENTITY in rig.daemon.bindings, LIVE_S), \
            proc.stdout.read() if proc.poll() is not None else "no binding"
        assert wait_until(lambda: rig.daemon.bindings[IDENTITY].session_id, LIVE_S)
        serve = [e for e in _events(records) if e["event"] == "serve"][0]
        model = "opencode/glm-5.3-flash-free"
        assert serve["config"]["model"] == model == serve["config"]["small_model"]
        assert serve["cwd"] == str(work)
        ours = [r["read"] for r in reads(records) if r["cwd"] == str(work)]
        assert ours[:2] == ["refresh", "listing"], reads(records)
        record = opencode_record.read_record(opencode_roster.session_path(IDENTITY))
        assert record["default_model"] == model
        assert any("shipped zero-retention" in row["text"]
                   for row in opencode_record.status_lines(
                       opencode_roster.session_path(IDENTITY)))
    finally:
        output = stop(proc)
    assert proc.returncode == 0, output


def _events(records: Path) -> list:
    path = records / "events.jsonl"
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text().splitlines() if line.strip()]
