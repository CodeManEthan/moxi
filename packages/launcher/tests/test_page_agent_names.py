"""`GET /api/agent-names`: project presets' sequences and seat presets' held states."""

from __future__ import annotations

from types import SimpleNamespace

import pytest
from test_page import get, write_presets

from moxi_launcher import agent_names, pagehandlers, presets, slots, store


@pytest.fixture(autouse=True)
def fresh_handlers(monkeypatch):
    monkeypatch.setattr(pagehandlers, "_logged", set())
    monkeypatch.setattr(slots, "links", lambda name: False)


def test_agent_names_without_comms_returns_no_names():
    write_presets('[project.kestrel]\ncwd = "/work/kestrel"\n'
                  '[seat.planner]\nidentity = "planner"\n')
    status, said, _ = get("/api/agent-names")
    assert status == 200
    assert said == {"state": "up", "detail": None, "comms": False, "checked": False,
                    "projects": [], "seats": []}


def test_agent_names_reads_comms_once_and_reports_projects_and_seats(monkeypatch):
    calls: list[float] = []

    def roster(*, timeout_s: float = 10.0):
        calls.append(timeout_s)
        return SimpleNamespace(
            bound=(
                SimpleNamespace(qualified="kestrel-lead", name="kestrel-lead", scope="global"),
                SimpleNamespace(qualified="planner", name="planner", scope="global"),
            ),
            standing=(
                SimpleNamespace(qualified="kestrel-review", name="kestrel-review",
                                scope="global", kind="send-only", module="notes", holder="module"),
                SimpleNamespace(qualified="audit", name="audit",
                                scope="global", kind="send-only", module="comms", holder="module"),
            ),
            waiting=(),
        )

    comms = SimpleNamespace(roster=roster, SEND_ONLY="send-only")
    proj = SimpleNamespace(key="kestrel", kind="project", lead="kestrel-lead",
                           associated=("kestrel-review", "kestrel-build"),
                           root="/work/kestrel")
    fake_projects = SimpleNamespace(
        list_projects=lambda: [proj],
        get=lambda key: proj,
        for_path=lambda p: None,
    )
    monkeypatch.setattr(slots, "links", lambda name: name in ("comms", "projects"))
    monkeypatch.setattr(presets, "comms_api", lambda: comms)
    monkeypatch.setattr(presets, "projects_api", lambda what="this", avail=None: fake_projects)

    write_presets(
        '[project.kestrel]\nproject = "kestrel"\n'
        '[project.fixed]\nproject = "kestrel"\nidentity = "kestrel-fixed"\n'
        '[project.sandbox]\ncwd = "/other"\n'
        '[seat.planner]\nidentity = "planner"\n'
        '[seat.auditor]\nidentity = "audit"\n'
        '[seat.idle]\nidentity = "idle-seat"\n'
        '[seat.unnamed]\nmodel = "opus"\n'
    )

    status, said, _ = get("/api/agent-names")
    assert status == 200
    assert calls == [agent_names.COMMS_TIMEOUT_S]
    assert said["state"] == "up"
    assert said["comms"] is True
    assert said["checked"] is True
    assert said["projects"] == [
        {
            "preset": "kestrel",
            "next": "kestrel-build",
            "then": "kestrel-worker-1",
            "names": [
                {"name": "kestrel-lead", "state": "running", "source": "lead"},
                {"name": "kestrel-review", "state": "taken", "source": "associated"},
                {"name": "kestrel-build", "state": "next", "source": "associated"},
                {"name": "kestrel-worker-1", "state": "then", "source": "pattern"},
            ],
        },
        {
            "preset": "sandbox",
            "next": "sandbox-lead",
            "then": "sandbox-helper",
            "names": [
                {"name": "sandbox-lead", "state": "next", "source": "pattern"},
                {"name": "sandbox-helper", "state": "then", "source": "pattern"},
            ],
        },
    ]
    assert said["seats"] == [
        {"preset": "auditor", "identity": "audit", "state": "taken"},
        {"preset": "idle", "identity": "idle-seat", "state": "free"},
        {"preset": "planner", "identity": "planner", "state": "running"},
    ]


def test_agent_names_falls_back_to_launcher_running_launches_when_comms_down(
        monkeypatch, tmp_path):
    def broken_roster(*, timeout_s: float = 10.0):
        raise RuntimeError("daemon offline")

    monkeypatch.setattr(slots, "links", lambda name: name == "comms")
    monkeypatch.setattr(presets, "comms_api", lambda: SimpleNamespace(roster=broken_roster))
    write_presets('[project.sandbox]\ncwd = "/work/sandbox"\n'
                  '[seat.planner]\nidentity = "planner"\n')

    conn = store.connect()
    try:
        store.insert(
            conn, request_id="live-1", by="you", harness="claude", target="terminal",
            cwd=str(tmp_path), values={"cwd": str(tmp_path)}, argv=("claude",), env={},
            posture="", session_id="sess-1", identity="sandbox-lead", scope=None,
        )
        store.set_state(conn, "live-1", "started", pid=1111)
        store.insert(
            conn, request_id="live-2", by="you", harness="claude", target="terminal",
            cwd=str(tmp_path), values={"cwd": str(tmp_path)}, argv=("claude",), env={},
            posture="", session_id="sess-2", identity="planner", scope=None,
        )
        store.set_state(conn, "live-2", "started", pid=2222)
    finally:
        conn.close()
    monkeypatch.setattr(agent_names.live, "alive", lambda row: row.pid in (1111, 2222))

    status, said, _ = get("/api/agent-names")
    assert status == 200
    assert said["state"] == "up"
    assert said["comms"] is True
    assert said["checked"] is False
    assert said["projects"] == [{
        "preset": "sandbox",
        "next": "sandbox-helper",
        "then": "sandbox-worker-1",
        "names": [
            {"name": "sandbox-lead", "state": "running", "source": "pattern"},
            {"name": "sandbox-helper", "state": "next", "source": "pattern"},
            {"name": "sandbox-worker-1", "state": "then", "source": "pattern"},
        ],
    }]
    assert said["seats"] == [{"preset": "planner", "identity": "planner", "state": "running"}]


def test_agent_names_handles_bad_presets_file(monkeypatch):
    monkeypatch.setattr(slots, "links", lambda name: name == "comms")
    monkeypatch.setattr(presets, "comms_api", lambda: SimpleNamespace(roster=lambda **kw: None))
    write_presets("not valid toml = [\n")
    status, said, _ = get("/api/agent-names")
    assert status == 200
    assert said == {"state": "up", "detail": None, "comms": True, "checked": False,
                    "projects": [], "seats": []}
