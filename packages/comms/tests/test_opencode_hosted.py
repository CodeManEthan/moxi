"""The real turns OpenCode host behind comms' OpenCode wrapper, over turns' fake OpenCode
server (`packages/turns/tests/fake_opencode.py`) as the `opencode` on PATH. The stand-in
also answers the reads turns' host and comms' model choice make of OpenCode itself:
`db path`, `debug config` and the model refresh and listing."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import urllib.request
from pathlib import Path

import pytest
from conftest import LIVE_S, clock_reads_warm, cursor_of, wait_until

from moxi_comms import claimfile, claimhold
from moxi_comms.adapters import opencode_record, opencode_roster
from moxi_dev.testing import toml_string
from test_codex_turns_host import said, spawn, spawn_logged, stop  # noqa: F401 -- spawn fixture

TURNS_FAKE = Path(__file__).resolve().parents[2] / "turns" / "tests" / "fake_opencode.py"

pytestmark = [
    pytest.mark.skipif(not TURNS_FAKE.exists(), reason="turns' fake OpenCode is not here"),
]

IDENTITY = "hosted@proj-a"
FREE = {"input": 0, "output": 0, "cache": {"read": 0, "write": 0}}

STAND_IN = r'''
import io, json, os, runpy, sys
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
fake = runpy.run_path(TURNS_FAKE)
control = fake["FakeOpenCode"].control
def with_comms_reply(self, op, body):
    if op != "comms-reply":
        return control(self, op, body)
    from moxi_comms import cli
    out = io.StringIO()
    ctx = cli.Context(backend="local", env=dict(os.environ), out=out)
    code = cli.main(["reply", str(body["message_id"]), str(body["text"])], ctx=ctx)
    ctx.close()
    return {"code": code, "out": out.getvalue()}
fake["FakeOpenCode"].control = with_comms_reply
sys.argv[0] = TURNS_FAKE
raise SystemExit(fake["main"](argv))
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
    proc = spawn_logged(
        spawn, tmp_path / "wrapper-output.txt",
        [sys.executable, "-m", "moxi_comms.adapters.opencode_wrapper", *argv],
        cwd=str(cwd or tmp_path), env=env,
        creationflags=(subprocess.CREATE_NEW_PROCESS_GROUP
                       if sys.platform == "win32" else 0))
    return proc, records


def test_a_host_that_prints_much_is_not_held_up_by_its_output(tmp_path, spawn):  # noqa: F811
    code = "import sys; sys.stderr.write('x' * 1_000_000)"
    proc = spawn_logged(spawn, tmp_path / "output.txt", [sys.executable, "-c", code])
    assert proc.wait(timeout=LIVE_S) == 0
    assert len(said(proc)) == 1_000_000


def control(records: Path, op: str, **body) -> dict:
    serve = next(e for e in reversed(_events(records)) if e["event"] == "serve")
    request = urllib.request.Request(
        f'{serve["url"]}/__fake/{op}', data=json.dumps(body).encode(), method="POST",
        headers={"content-type": "application/json"})
    return json.loads(urllib.request.urlopen(request, timeout=5).read() or b"{}")


def finish_turn(records: Path, session: str) -> None:
    def assistant_is_running() -> bool:
        messages = control(records, "sessions")["sessions"][session]["messages"]
        return bool(messages) and messages[-1]["role"] == "assistant"

    assert wait_until(assistant_is_running, LIVE_S), f"no assistant message for {session}"
    control(records, "finish", session=session)


def user_posts(records: Path, session: str) -> list[str]:
    try:
        sessions = json.loads((records / "sessions.json").read_text())
    except (FileNotFoundError, json.JSONDecodeError):
        return []
    return ["".join(part.get("text", "") for part in message.get("parts", ()))
            for message in sessions.get(session, {}).get("messages", ())
            if message.get("info", {}).get("role") == "user"]


def claim_mail(rig) -> dict:
    binding = rig.daemon.bindings[IDENTITY]
    record = claimfile.read(binding.claim_key)
    assert record and record.get("socket")
    return claimhold.call(record["socket"], "mail", timeout=5.0)


def test_mail_reaches_the_hosted_session_and_settles_at_its_turns_end(
        rig, tmp_path, monkeypatch, spawn):  # noqa: F811
    clock_reads_warm(monkeypatch, "opencode")
    name, scope = IDENTITY.split("@")
    proc, records = run_wrapper(spawn, tmp_path, "--name", name, "--scope", scope,
                                "--no-window")
    try:
        assert wait_until(lambda: IDENTITY in rig.daemon.bindings, LIVE_S), \
            said(proc) if proc.poll() is not None else "no binding"
        session = wait_until(lambda: rig.daemon.bindings[IDENTITY].session_id, LIVE_S)
        assert session
        record = opencode_record.read_record(opencode_roster.session_path(IDENTITY))
        assert record["session_id"] == session and record["layer_one"]
        kinds = [r["read"] for r in reads(records)]
        assert {"db path", "debug config"} <= set(kinds)
        # The host's report reads run under the launch config it sets.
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


def test_a_launch_without_comms_start_text_starts_its_session_and_takes_mail(
        rig, tmp_path, monkeypatch, spawn):  # noqa: F811
    """The launch leaves comms' start text out: turns' host starts with no instructions,
    the session's record loses an earlier launch's mark of them, and a message arrives as
    it does on any launch."""
    clock_reads_warm(monkeypatch, "opencode")
    monkeypatch.setenv("MOXI_TURNS_START_TEXT_OFF", '["comms"]')
    path = opencode_roster.session_path(IDENTITY)
    opencode_record.update_record(path, session_id="ses-old", layer_one="an-old-hash")
    name, scope = IDENTITY.split("@")
    proc, records = run_wrapper(spawn, tmp_path, "--name", name, "--scope", scope,
                                "--no-window")
    try:
        assert wait_until(lambda: IDENTITY in rig.daemon.bindings, LIVE_S), \
            said(proc) if proc.poll() is not None else "no binding"
        session = wait_until(lambda: rig.daemon.bindings[IDENTITY].session_id, LIVE_S)
        assert session
        record = opencode_record.read_record(path)
        assert record["session_id"] == session and "layer_one" not in record
        serve = [e for e in _events(records) if e["event"] == "serve"][0]
        assert not serve["config"].get("instructions")
        code, out = rig.cli(["send", "--posture", "none", IDENTITY, "still arrives"],
                            name="main", scope="proj-a")
        assert code == 0, out
        mid = out.split()[1]
        assert wait_until(lambda: cursor_of(IDENTITY) == mid, LIVE_S)
        assert any("still arrives" in post for post in user_posts(records, session))
    finally:
        output = stop(proc)
    assert proc.returncode == 0, output


@pytest.mark.parametrize("operator_name", ["operator", "chief"], indirect=True)
@pytest.mark.parametrize("backend", ["local"], indirect=True)
def test_an_owing_turn_is_reminded_once_and_a_reply_settles_it(
        rig, backend, operator_name, tmp_path, monkeypatch, spawn):  # noqa: ARG001, F811
    clock_reads_warm(monkeypatch, "opencode")
    monkeypatch.setenv("FAKE_OPENCODE_AUTO", "0")
    name, scope = IDENTITY.split("@")
    proc, records = run_wrapper(spawn, tmp_path, "--name", name, "--scope", scope,
                                "--no-window")
    try:
        assert wait_until(lambda: IDENTITY in rig.daemon.bindings, LIVE_S), \
            said(proc) if proc.poll() is not None else "no binding"
        session = wait_until(lambda: rig.daemon.bindings[IDENTITY].session_id, LIVE_S)
        assert session
        cursor = cursor_of(IDENTITY)

        code, out = rig.cli(
            ["send", "--posture", "once", IDENTITY, "Please answer this message."],
            env={"MOXI_COMMS_OPERATOR": rig.prov.operator_user_id})
        assert code == 0, out
        message_id = out.split()[1]
        assert wait_until(lambda: len(user_posts(records, session)) == 1, LIVE_S)

        finish_turn(records, session)
        posts = wait_until(lambda: (found if len(found := user_posts(records, session)) == 2
                                    else None), LIVE_S)
        assert posts and "Please answer this message." in posts[0]
        assert f"moxi comms reply {message_id}" in posts[1]
        assert cursor_of(IDENTITY) == cursor
        owed = claim_mail(rig)["owed"]
        assert [row["message_id"] for row in owed] == [message_id]
        assert [row["author"] for row in owed] == [operator_name]

        replied = control(records, "comms-reply", message_id=message_id,
                          text="Answered from the hosted identity.")
        assert replied["code"] == 0, replied["out"]
        finish_turn(records, session)
        assert wait_until(lambda: claim_mail(rig)["owed"] == [], LIVE_S)
        assert wait_until(lambda: cursor_of(IDENTITY) == message_id, LIVE_S)
        assert (IDENTITY, message_id) not in rig.daemon.unanswered
        assert user_posts(records, session) == posts, "a second reminder was posted"
    finally:
        output = stop(proc)
    assert proc.returncode == 0, output


def test_a_roster_launch_runs_on_the_model_it_chose(rig, tmp_path, spawn):  # noqa: F811
    work = tmp_path / "work"
    work.mkdir()
    config = tmp_path / "candidate.toml"
    config.write_text(f'[opencode.agents."{IDENTITY}"]\ncwd = {toml_string(work)}\n')
    proc, records = run_wrapper(spawn, tmp_path, IDENTITY, "--config", str(config),
                                "--no-window")
    try:
        assert wait_until(lambda: IDENTITY in rig.daemon.bindings, LIVE_S), \
            said(proc) if proc.poll() is not None else "no binding"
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


def test_register_takes_the_cache_facts_from_the_turns_report(rig, tmp_path):
    from opencode_host_kit import hosted_adapter

    adapter, session = hosted_adapter(
        rig, tmp_path, db_path="host.db",
        agent_model={"agent": "build", "model": "fakeprovider/fake-model"})
    adapter.session = session
    adapter.thread_id = session.session_id
    report = adapter.session_report(register=True)
    assert report["cache_source"] == "host.db"
    assert report["agent_model"] == {"agent": "build", "model": "fakeprovider/fake-model"}
    assert session.refresh_calls == 1
    session.cache_source = "newer.db"
    session.agent_model = {"agent": "plan", "model": None}
    # The staged facts are not read until a register refreshes the answer.
    report = adapter.session_report(register=False)
    assert report["cache_source"] == "host.db"
    assert report["agent_model"] == {"agent": "build", "model": "fakeprovider/fake-model"}
    assert session.refresh_calls == 1
    report = adapter.session_report(register=True)
    assert report["cache_source"] == "newer.db"
    assert report["agent_model"] == {"agent": "plan", "model": None}
    assert session.refresh_calls == 2


def test_a_report_with_no_session_or_no_host_read_carries_neither_fact(rig, tmp_path):
    from opencode_host_kit import hosted_adapter

    adapter, session = hosted_adapter(rig, tmp_path, fail_reads=True)
    report = adapter.session_report(register=True)
    assert "cache_source" not in report and report["agent_model"] is None
    adapter.session = session
    adapter.thread_id = session.session_id
    report = adapter.session_report(register=True)
    assert "cache_source" not in report and report["agent_model"] is None


def test_register_carries_the_store_the_host_names(rig, tmp_path):
    from opencode_host_kit import OpenCodeSession, hosted_adapter

    session = OpenCodeSession("ses-1", cache_source=None, cache_store="opencode-2")
    adapter, _ = hosted_adapter(rig, tmp_path, session=session)
    assert "cache_store" not in adapter.session_report(register=True), \
        "before the session is found nothing is named"
    adapter.session = session
    adapter.thread_id = session.session_id
    report = adapter.session_report(register=True)
    assert report["cache_store"] == "opencode-2" and "cache_source" not in report


def test_a_host_that_names_no_store_reports_none(rig, tmp_path):
    # OpenCode 1's host, and a host from before the store's name: no such key.
    from opencode_host_kit import hosted_adapter

    adapter, session = hosted_adapter(rig, tmp_path, db_path="host.db")
    adapter.session = session
    adapter.thread_id = session.session_id
    report = adapter.session_report(register=True)
    assert report["cache_source"] == "host.db" and report["cache_store"] is None


def test_a_failed_call_keeps_the_hosts_last_answer_and_the_next_replaces_it(rig, tmp_path):
    from opencode_host_kit import OpenCodeSession, hosted_adapter

    session = OpenCodeSession("ses-1", cache_source="a.db", cache_store="opencode-2")
    adapter, _ = hosted_adapter(rig, tmp_path, session=session)
    adapter.session = session
    adapter.thread_id = session.session_id
    report = adapter.session_report(register=True)
    assert (report["cache_source"], report["cache_store"]) == ("a.db", "opencode-2")
    session._staged.pop("cache_source")
    asked = session.refresh

    def fails():
        raise OSError("the endpoint went away")

    session.refresh = fails
    report = adapter.session_report(register=True)
    assert (report["cache_source"], report["cache_store"]) == ("a.db", "opencode-2"), \
        "the call failed: the same host's last answer stands"
    session.refresh = asked
    report = adapter.session_report(register=True)
    assert "cache_source" not in report and report["cache_store"] == "opencode-2"


def test_default_agent_model_is_turns_function():
    import moxi_turns

    assert opencode_record.default_agent_model is moxi_turns.opencode.default_agent_model


def _events(records: Path) -> list:
    path = records / "events.jsonl"
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text().splitlines() if line.strip()]
