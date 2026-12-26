"""The comms name sequence of a project preset and its free check (`agent_names`)."""

from __future__ import annotations

import os
from itertools import islice
from types import MappingProxyType, SimpleNamespace

import psutil
import pytest
from moxi import proc

from moxi_launcher import agent_names, presets, store


def _project_preset(name: str, **values: object) -> presets.Preset:
    return presets.Preset("project", name, MappingProxyType(values))


def _seat_preset(name: str, **values: object) -> presets.Preset:
    return presets.Preset("seat", name, MappingProxyType(values))


def _project(key: str, *, kind: str = "project", lead: str | None = None,
             associated: tuple[str, ...] = (), root: str = "/work/proj") -> SimpleNamespace:
    return SimpleNamespace(key=key, kind=kind, lead=lead, associated=associated, root=root)


class FakeDaemonError(Exception):
    pass


def _comms_of(states: dict[str, str], *, reject: set[str] = frozenset(),
              error: set[str] = frozenset(), calls: list[tuple] | None = None) -> SimpleNamespace:
    def identity_state(name: str, scope: str | None = None, *, timeout_s: float = 2.0):
        if calls is not None:
            calls.append((name, scope, timeout_s))
        if name in reject:
            raise ValueError(f"{name} is not a valid name")
        if name in error:
            raise FakeDaemonError("unreadable answer")
        state = states.get(name, "free")
        holder = SimpleNamespace(adapter="claude", session_id="s-1") if state == "held" else None
        return SimpleNamespace(qualified=name, state=state, holder=holder,
                               module="notes" if state == "reserved" else None,
                               reason="offline" if state == "offline" else None,
                               registered=False)

    return SimpleNamespace(identity_state=identity_state, DaemonError=FakeDaemonError)


# -- sequence generation --------------------------------------------------------------------

def test_stem_cuts_trailing_lead_and_keeps_bare_name():
    assert agent_names.stem_of("kestrel-lead") == "kestrel"
    assert agent_names.stem_of("atlas") == "atlas"
    assert agent_names.stem_of("lead") == "lead"
    assert agent_names.stem_of("-lead") == "-lead"


def test_project_with_lead_and_no_associated_uses_pattern_on_lead_stem():
    preset = _project_preset("kestrel", project="kestrel")
    proj = _project("kestrel", lead="kestrel-lead")
    got = list(islice(agent_names.candidates(preset, proj), 5))
    assert [(c.name, c.source) for c in got] == [
        ("kestrel-lead", "lead"),
        ("kestrel-helper", "pattern"),
        ("kestrel-worker-1", "pattern"),
        ("kestrel-worker-2", "pattern"),
        ("kestrel-worker-3", "pattern"),
    ]


def test_project_with_non_lead_suffix_uses_lead_as_stem():
    preset = _project_preset("billing", project="billing")
    proj = _project("billing", lead="atlas")
    got = list(islice(agent_names.candidates(preset, proj), 4))
    assert [(c.name, c.source) for c in got] == [
        ("atlas", "lead"),
        ("atlas-helper", "pattern"),
        ("atlas-worker-1", "pattern"),
        ("atlas-worker-2", "pattern"),
    ]


def test_agent_project_starts_with_its_own_key():
    preset = _project_preset("planner", project="planner")
    proj = _project("planner", kind="agent", lead="ignored-lead")
    got = list(islice(agent_names.candidates(preset, proj), 4))
    assert [(c.name, c.source) for c in got] == [
        ("planner", "lead"),
        ("planner-helper", "pattern"),
        ("planner-worker-1", "pattern"),
        ("planner-worker-2", "pattern"),
    ]


def test_project_without_lead_uses_key_dash_lead_from_pattern():
    preset = _project_preset("kestrel", project="kestrel")
    proj = _project("kestrel", lead=None)
    got = list(islice(agent_names.candidates(preset, proj), 4))
    assert [(c.name, c.source) for c in got] == [
        ("kestrel-lead", "pattern"),
        ("kestrel-helper", "pattern"),
        ("kestrel-worker-1", "pattern"),
        ("kestrel-worker-2", "pattern"),
    ]


def test_project_with_associated_agents_runs_through_them_then_into_workers():
    preset = _project_preset("kestrel", project="kestrel")
    proj = _project("kestrel", lead="kestrel-lead",
                    associated=("kestrel-reviewer", "kestrel-builder"))
    got = list(islice(agent_names.candidates(preset, proj), 6))
    assert [(c.name, c.source) for c in got] == [
        ("kestrel-lead", "lead"),
        ("kestrel-reviewer", "associated"),
        ("kestrel-builder", "associated"),
        ("kestrel-worker-1", "pattern"),
        ("kestrel-worker-2", "pattern"),
        ("kestrel-worker-3", "pattern"),
    ]


def test_associated_list_skips_duplicates_and_worker_already_listed():
    preset = _project_preset("kestrel", project="kestrel")
    proj = _project("kestrel", lead="kestrel-lead",
                    associated=("kestrel-lead", "kestrel-worker-1", "kestrel-builder"))
    got = list(islice(agent_names.candidates(preset, proj), 5))
    assert [c.name for c in got] == [
        "kestrel-lead", "kestrel-worker-1", "kestrel-builder",
        "kestrel-worker-2", "kestrel-worker-3",
    ]


def test_preset_with_no_project_uses_own_name_as_stem():
    preset = _project_preset("sandbox", cwd="/work/sandbox")
    got = list(islice(agent_names.candidates(preset, None), 4))
    assert [(c.name, c.source) for c in got] == [
        ("sandbox-lead", "pattern"),
        ("sandbox-helper", "pattern"),
        ("sandbox-worker-1", "pattern"),
        ("sandbox-worker-2", "pattern"),
    ]


def test_preset_named_with_lead_suffix_does_not_double_lead():
    preset = _project_preset("sandbox-lead", scratch=True)
    got = list(islice(agent_names.candidates(preset, None), 3))
    assert [c.name for c in got] == ["sandbox-lead", "sandbox-helper", "sandbox-worker-1"]


def test_preset_with_identity_and_seat_preset_have_no_sequence():
    fixed = _project_preset("kestrel", project="kestrel", identity="kestrel-fixed")
    seat = _seat_preset("planner", identity="planner")
    bare_seat = _seat_preset("planner")
    for item in (fixed, seat, bare_seat):
        assert not agent_names.has_sequence(item)
        assert list(agent_names.candidates(item, _project("kestrel"))) == []


def test_a_project_preset_on_a_plain_harness_has_a_sequence_only_where_acp_may_name_it():
    grok = _project_preset("kestrel-grok", project="kestrel", harness="grok")
    slot = _project_preset("kestrel-grok", project="kestrel", harness="grok", target="slot")
    acp = _project_preset("kestrel-grok", project="kestrel", harness="grok", target="acp")
    claude = _project_preset("kestrel-claude", project="kestrel", harness="claude")
    pi = _project_preset("kestrel-pi", project="kestrel", harness="pi")
    assert not agent_names.has_sequence(slot)
    assert list(agent_names.candidates(slot, _project("kestrel"))) == []
    assert agent_names.has_sequence(acp) and agent_names.has_sequence(grok)
    assert agent_names.has_sequence(claude)
    assert not agent_names.has_sequence(pi)


@pytest.mark.parametrize("harness", ["antigravity", "copilot", "grok", "muse"])
def test_a_preset_setting_no_target_has_a_sequence_when_its_acp_target_takes_a_name(harness):
    assert agent_names.has_sequence(_project_preset("k", project="kestrel", harness=harness))
    assert agent_names.has_sequence(_project_preset("k", project="kestrel", harness=harness,
                                                    target="acp"))
    assert not agent_names.has_sequence(_project_preset("k", project="kestrel",
                                                        harness=harness, target="terminal"))


def test_two_project_presets_of_one_project_share_one_sequence():
    proj = _project("kestrel", lead="kestrel-lead", associated=("kestrel-review",))
    one = _project_preset("kestrel", project="kestrel")
    two = _project_preset("kestrel-fast", project="kestrel", model="sonnet")
    assert (list(islice(agent_names.candidates(one, proj), 4))
            == list(islice(agent_names.candidates(two, proj), 4)))


# -- free check: comms answering, offline, absent -------------------------------------------

def test_next_name_and_sequence_skip_held_reserved_retired_and_refused():
    preset = _project_preset("kestrel", project="kestrel")
    proj = _project("kestrel", lead="kestrel-lead",
                    associated=("kestrel-a", "kestrel-b", "kestrel-c"))
    calls: list[tuple] = []
    comms = _comms_of(
        {"kestrel-lead": "held", "kestrel-a": "reserved", "kestrel-b": "retired",
         "kestrel-worker-1": "standing"},
        reject={"kestrel-c"},
        calls=calls,
    )
    name, checked = agent_names.next_name(preset, project=proj, comms=comms)
    assert (name, checked) == ("kestrel-worker-1", True)
    assert all(scope is None for _, scope, _ in calls)
    assert all(t == agent_names.COMMS_TIMEOUT_S for _, _, t in calls)

    seq = agent_names.for_preset(preset, project=proj, comms=comms)
    assert seq is not None
    assert seq.checked is True
    assert seq.next_name == "kestrel-worker-1"
    assert seq.then_name == "kestrel-worker-2"
    assert [(e.name, e.state, e.source) for e in seq.entries] == [
        ("kestrel-lead", "running", "lead"),
        ("kestrel-a", "taken", "associated"),
        ("kestrel-b", "taken", "associated"),
        ("kestrel-c", "taken", "associated"),
        ("kestrel-worker-1", "next", "pattern"),
        ("kestrel-worker-2", "then", "pattern"),
    ]


def test_sequence_records_running_entry_between_next_and_then():
    preset = _project_preset("kestrel", project="kestrel")
    proj = _project("kestrel", lead="kestrel-lead")
    comms = _comms_of({"kestrel-helper": "held"})
    seq = agent_names.for_preset(preset, project=proj, comms=comms)
    assert seq is not None
    assert [(e.name, e.state) for e in seq.entries] == [
        ("kestrel-lead", "next"),
        ("kestrel-helper", "running"),
        ("kestrel-worker-1", "then"),
    ]
    assert seq.next_name == "kestrel-lead"
    assert seq.then_name == "kestrel-worker-1"


def test_next_name_skips_a_name_a_live_launch_holds_before_comms_binds_it():
    # A launch made a moment ago holds its name in the launch log while comms still calls
    # it free: its wrapper has not bound it yet.
    preset = _project_preset("kestrel", project="kestrel")
    proj = _project("kestrel", lead="kestrel-lead")
    comms = _comms_of({})
    assert agent_names.next_name(preset, project=proj, comms=comms,
                                 running=("kestrel-lead",)) == ("kestrel-helper", True)
    assert agent_names.next_name(preset, project=proj, comms=comms,
                                 running=("kestrel-lead@kestrel",),
                                 scope="kestrel") == ("kestrel-helper", True)
    # A launch holding the bare name holds it in the global scope, not in `kestrel`.
    assert agent_names.next_name(preset, project=proj, comms=comms,
                                 running=("kestrel-lead",),
                                 scope="kestrel") == ("kestrel-lead", True)

    seq = agent_names.for_preset(preset, project=proj, comms=comms,
                                 running=("kestrel-lead",))
    assert seq is not None and seq.checked is True
    assert [(e.name, e.state) for e in seq.entries] == [
        ("kestrel-lead", "running"),
        ("kestrel-helper", "next"),
        ("kestrel-worker-1", "then"),
    ]


def test_next_name_skips_names_comms_holds_and_names_a_live_launch_holds():
    preset = _project_preset("kestrel", project="kestrel")
    proj = _project("kestrel", lead="kestrel-lead")
    comms = _comms_of({"kestrel-lead": "held"})
    assert agent_names.next_name(preset, project=proj, comms=comms,
                                 running=("kestrel-helper",)) == ("kestrel-worker-1", True)
    seq = agent_names.for_preset(preset, project=proj, comms=comms,
                                 running=("kestrel-helper",))
    assert seq is not None and seq.checked is True
    assert (seq.next_name, seq.then_name) == ("kestrel-worker-1", "kestrel-worker-2")


def test_a_live_launch_never_frees_a_name_comms_refuses():
    preset = _project_preset("kestrel", project="kestrel")
    proj = _project("kestrel", lead="kestrel-lead")
    comms = _comms_of({"kestrel-lead": "reserved"})
    seq = agent_names.for_preset(preset, project=proj, comms=comms,
                                 running=("kestrel-lead",))
    assert seq is not None
    assert seq.entries[0].state == "taken"


@pytest.mark.parametrize("comms_case", ["offline", "daemon-error", "raises"])
def test_comms_unanswered_falls_back_to_running_launches_with_checked_false(comms_case):
    preset = _project_preset("kestrel", project="kestrel")
    proj = _project("kestrel", lead="kestrel-lead")
    if comms_case == "offline":
        comms = _comms_of({"kestrel-lead": "offline"})
    elif comms_case == "daemon-error":
        comms = _comms_of({}, error={"kestrel-lead"})
    else:
        def boom(name, scope=None):
            raise RuntimeError("socket hung")
        comms = SimpleNamespace(identity_state=boom)

    name, checked = agent_names.next_name(preset, project=proj, comms=comms,
                                          running=("kestrel-lead",))
    assert (name, checked) == ("kestrel-helper", False)

    seq = agent_names.for_preset(preset, project=proj, comms=comms,
                                 running=("kestrel-lead",))
    assert seq is not None
    assert seq.checked is False
    assert [(e.name, e.state) for e in seq.entries] == [
        ("kestrel-lead", "running"),
        ("kestrel-helper", "next"),
        ("kestrel-worker-1", "then"),
    ]


def test_fallback_reads_live_launches_from_store(monkeypatch, tmp_path):
    env = {"MOXI_HOME": str(tmp_path)}
    conn = store.connect(env=env)
    try:
        store.insert(
            conn, request_id="req-live", by="you", harness="claude", target="terminal",
            cwd=str(tmp_path), values={"cwd": str(tmp_path)}, argv=("claude",), env={},
            posture="", session_id="sess-live", identity="kestrel-lead", scope=None,
        )
        store.set_state(conn, "req-live", "started", pid=4242)
        store.insert(
            conn, request_id="req-dead", by="you", harness="claude", target="terminal",
            cwd=str(tmp_path), values={"cwd": str(tmp_path)}, argv=("claude",), env={},
            posture="", session_id="sess-dead", identity="kestrel-helper", scope=None,
        )
        store.set_state(conn, "req-dead", "started", pid=9999)
    finally:
        conn.close()

    monkeypatch.setattr(agent_names.live, "alive", lambda row: row.pid == 4242)
    # The system's pids list both made-up processes, so each is asked about.
    monkeypatch.setattr(psutil, "pids", lambda: [4242, 9999])
    comms = _comms_of({"kestrel-lead": "offline"})
    preset = _project_preset("kestrel", project="kestrel")
    proj = _project("kestrel", lead="kestrel-lead")
    name, checked = agent_names.next_name(preset, project=proj, env=env, comms=comms)
    assert (name, checked) == ("kestrel-helper", False)


def test_the_names_held_now_are_read_with_no_row_read_whole(monkeypatch, tmp_path):
    env = {"MOXI_HOME": str(tmp_path)}
    me = proc.identity(os.getpid())
    top = max(psutil.pids())
    conn = store.connect(env=env)
    try:
        for n in range(50):
            store.insert(conn, request_id=f"req-ended-{n}", by="you", harness="claude",
                         target="terminal", cwd=str(tmp_path), values={}, argv=("claude",),
                         env={}, posture="", session_id=f"sess-ended-{n}",
                         identity=f"ended-{n}", scope="proj")
            store.set_state(conn, f"req-ended-{n}", "started", pid=top + 1000 + 4 * n,
                            pid_started=1.0)
        for name, scope in (("kestrel-lead", None), ("kestrel-helper", "proj")):
            store.insert(conn, request_id=f"req-{name}", by="you", harness="claude",
                         target="terminal", cwd=str(tmp_path), values={}, argv=("claude",),
                         env={}, posture="", session_id=f"sess-{name}", identity=name,
                         scope=scope)
            store.set_state(conn, f"req-{name}", "started", pid=me.pid,
                            pid_started=me.started)
    finally:
        conn.close()
    made = []
    real = store._row
    monkeypatch.setattr(store, "_row", lambda *args, **kwargs: made.append(1) or real(
        *args, **kwargs))
    assert agent_names.running_identities(env=env) == {"kestrel-lead", "kestrel-helper@proj"}
    assert made == []


def test_without_comms_there_is_no_sequence():
    preset = _project_preset("kestrel", project="kestrel")
    proj = _project("kestrel", lead="kestrel-lead")
    assert agent_names.next_name(preset, project=proj, available=lambda m: False) == (None, False)
    assert agent_names.for_preset(preset, project=proj, available=lambda m: False) is None
    found = presets.Presets(
        path=presets.path(), defaults=MappingProxyType({}),
        seats=MappingProxyType({"planner": _seat_preset("planner", identity="planner")}),
        projects=MappingProxyType({"kestrel": preset}),
    )
    snap = agent_names.snapshot(found, available=lambda m: False)
    assert snap == agent_names.Snapshot(comms=False, checked=False, projects=(), seats=())


def test_preset_with_identity_returns_none_even_with_comms():
    fixed = _project_preset("kestrel", project="kestrel", identity="kestrel-fixed")
    comms = _comms_of({})
    assert agent_names.next_name(fixed, project=_project("kestrel"), comms=comms) == (None, False)
    assert agent_names.for_preset(fixed, project=_project("kestrel"), comms=comms) is None


# -- snapshot (one comms read) --------------------------------------------------------------

def test_snapshot_reads_comms_once_for_projects_and_seats(monkeypatch):
    roster_calls: list[float] = []

    def roster(*, timeout_s: float = 10.0):
        roster_calls.append(timeout_s)
        return SimpleNamespace(
            bound=(
                SimpleNamespace(qualified="kestrel-lead", name="kestrel-lead", scope="global"),
                SimpleNamespace(qualified="planner", name="planner", scope="global"),
                SimpleNamespace(qualified="scoped-seat@atlas", name="scoped-seat", scope="atlas"),
            ),
            standing=(
                SimpleNamespace(qualified="kestrel-helper", name="kestrel-helper",
                                scope="global", kind="send-only", module="notes", holder="module"),
                SimpleNamespace(qualified="worker-standing", name="worker-standing",
                                scope="global", kind="agent", module=None, holder=None),
                SimpleNamespace(qualified="reserved-seat", name="reserved-seat",
                                scope="global", kind="send-only", module="comms", holder="module"),
            ),
            waiting=(),
        )

    comms = SimpleNamespace(roster=roster, SEND_ONLY="send-only")
    proj_kestrel = _project("kestrel", lead="kestrel-lead")
    fake_projects = SimpleNamespace(
        list_projects=lambda: [proj_kestrel],
        get=lambda key: proj_kestrel,
        for_path=lambda p: None,
    )
    monkeypatch.setattr(presets, "projects_api", lambda what="this", avail=None: fake_projects)

    found = presets.Presets(
        path=presets.path(), defaults=MappingProxyType({}),
        seats=MappingProxyType({
            "planner": _seat_preset("planner", identity="planner"),
            "free-seat": _seat_preset("free-seat", identity="worker-standing"),
            "reserved": _seat_preset("reserved", identity="reserved-seat"),
            "scoped": _seat_preset("scoped", identity="scoped-seat", scope="atlas"),
            "unnamed": _seat_preset("unnamed"),
        }),
        projects=MappingProxyType({
            "kestrel": _project_preset("kestrel", project="kestrel"),
            "fixed": _project_preset("fixed", project="kestrel", identity="kestrel-fixed"),
            "sandbox": _project_preset("sandbox", cwd="/tmp/nope"),
        }),
    )

    snap = agent_names.snapshot(found, available=lambda m: True, comms=comms)
    assert roster_calls == [agent_names.COMMS_TIMEOUT_S]
    assert snap.comms is True
    assert snap.checked is True
    by_proj = dict(snap.projects)
    assert set(by_proj) == {"kestrel", "sandbox"}
    assert [(e.name, e.state, e.source) for e in by_proj["kestrel"].entries] == [
        ("kestrel-lead", "running", "lead"),
        ("kestrel-helper", "taken", "pattern"),
        ("kestrel-worker-1", "next", "pattern"),
        ("kestrel-worker-2", "then", "pattern"),
    ]
    assert [(e.name, e.state, e.source) for e in by_proj["sandbox"].entries] == [
        ("sandbox-lead", "next", "pattern"),
        ("sandbox-helper", "then", "pattern"),
    ]
    assert [(s.preset, s.identity, s.state) for s in snap.seats] == [
        ("free-seat", "worker-standing", "free"),
        ("planner", "planner", "running"),
        ("reserved", "reserved-seat", "taken"),
        ("scoped", "scoped-seat@atlas", "running"),
    ]


def test_snapshot_falls_back_when_roster_fails():
    def broken_roster(*, timeout_s: float = 10.0):
        raise FakeDaemonError("comms offline")

    comms = SimpleNamespace(roster=broken_roster)
    found = presets.Presets(
        path=presets.path(), defaults=MappingProxyType({}),
        seats=MappingProxyType({"planner": _seat_preset("planner", identity="planner")}),
        projects=MappingProxyType({"sandbox": _project_preset("sandbox")}),
    )
    snap = agent_names.snapshot(
        found, available=lambda m: m == "comms", comms=comms,
        running=("sandbox-lead", "planner"),
    )
    assert snap.comms is True
    assert snap.checked is False
    assert dict(snap.projects)["sandbox"].next_name == "sandbox-helper"
    assert [(s.preset, s.state) for s in snap.seats] == [("planner", "running")]


# -- the scope a launch binds its name in ---------------------------------------------------

def test_launch_scope_is_the_presets_own_else_the_defaults_else_global():
    assert agent_names.launch_scope(_project_preset("k", scope="kestrel")) == "kestrel"
    assert agent_names.launch_scope(_project_preset("k"), {"scope": "atlas"}) == "atlas"
    assert agent_names.launch_scope(_project_preset("k", scope="kestrel"),
                                    {"scope": "atlas"}) == "kestrel"
    assert agent_names.launch_scope(_project_preset("k", scope="global")) is None
    assert agent_names.launch_scope(_project_preset("k")) is None


def test_next_name_checks_each_name_in_the_scope_given():
    preset = _project_preset("kestrel", project="kestrel")
    proj = _project("kestrel", lead="kestrel-lead")
    calls: list[tuple] = []
    comms = _comms_of({"kestrel-lead": "held"}, calls=calls)
    # The fake answers by bare name, so a held lead stays held in any scope: what matters
    # here is the scope each name is asked in.
    assert agent_names.next_name(preset, project=proj, comms=comms,
                                 scope="kestrel") == ("kestrel-helper", True)
    assert calls and all(scope == "kestrel" for _, scope, _ in calls)


def test_next_name_without_a_comms_answer_reads_running_launches_in_the_scope():
    def down(name, scope=None, *, timeout_s=2.0):
        raise FakeDaemonError("down")

    preset = _project_preset("kestrel", project="kestrel")
    proj = _project("kestrel", lead="kestrel-lead")
    comms = SimpleNamespace(identity_state=down, DaemonError=FakeDaemonError)
    held = ("kestrel-lead",)
    assert agent_names.next_name(preset, project=proj, comms=comms, running=held,
                                 scope="kestrel") == ("kestrel-lead", False)
    assert agent_names.next_name(preset, project=proj, comms=comms,
                                 running=("kestrel-lead@kestrel",),
                                 scope="kestrel") == ("kestrel-helper", False)


def test_snapshot_reads_project_names_in_the_scope_their_launch_binds_them_in(monkeypatch):
    def roster(*, timeout_s: float = 10.0):
        return SimpleNamespace(
            bound=(SimpleNamespace(qualified="kestrel-lead", name="kestrel-lead",
                                   scope="global"),
                   SimpleNamespace(qualified="atlas-lead@atlas", name="atlas-lead",
                                   scope="atlas")),
            standing=(), waiting=())

    comms = SimpleNamespace(roster=roster, SEND_ONLY="send-only")
    kestrel, atlas = _project("kestrel", lead="kestrel-lead"), _project("atlas", lead="atlas-lead")
    by_key = {"kestrel": kestrel, "atlas": atlas}
    monkeypatch.setattr(presets, "projects_api", lambda what="this", avail=None: SimpleNamespace(
        list_projects=lambda: list(by_key.values()), get=by_key.__getitem__,
        for_path=lambda p: None))
    found = presets.Presets(
        path=presets.path(), defaults=MappingProxyType({"scope": "atlas"}),
        seats=MappingProxyType({}),
        projects=MappingProxyType({
            "kestrel": _project_preset("kestrel", project="kestrel", scope="kestrel"),
            "atlas": _project_preset("atlas", project="atlas"),
        }),
    )
    by_proj = dict(agent_names.snapshot(found, available=lambda m: True, comms=comms).projects)
    # The lead held at the global scope is free in kestrel's own scope.
    assert by_proj["kestrel"].next_name == "kestrel-lead"
    # `[defaults]` puts atlas's launches in the atlas scope, where its lead is held.
    assert by_proj["atlas"].next_name == "atlas-helper"


def test_snapshot_counts_a_name_a_live_launch_holds_that_comms_has_not_bound():
    found = presets.Presets(
        path=presets.path(), defaults=MappingProxyType({}),
        seats=MappingProxyType({"planner": _seat_preset("planner", identity="planner")}),
        projects=MappingProxyType({
            "sandbox": _project_preset("sandbox"),
            "scoped": _project_preset("scoped", scope="atlas"),
        }),
    )
    snap = agent_names.snapshot(found, available=lambda m: m == "comms", comms=_roster_of(),
                                running=("sandbox-lead", "scoped-lead@atlas", "planner"))
    assert snap.checked is True
    by_proj = dict(snap.projects)
    assert [(e.name, e.state) for e in by_proj["sandbox"].entries] == [
        ("sandbox-lead", "running"), ("sandbox-helper", "next"),
        ("sandbox-worker-1", "then")]
    assert by_proj["scoped"].next_name == "scoped-helper"
    assert [(s.preset, s.state) for s in snap.seats] == [("planner", "running")]


# -- a preset that names no project ---------------------------------------------------------

def test_a_preset_naming_no_project_keeps_its_own_names_under_a_projects_root(monkeypatch):
    kestrel = _project("kestrel", lead="kestrel-lead", root="/work/kestrel")
    monkeypatch.setattr(presets, "projects_api", lambda what="this", avail=None: SimpleNamespace(
        list_projects=lambda: [kestrel], get=lambda key: kestrel,
        for_path=lambda path: kestrel))
    inside = _project_preset("folderish", cwd="/work/kestrel/sub")
    comms = _comms_of({})
    assert agent_names.next_name(inside, comms=comms,
                                 available=lambda m: True) == ("folderish-lead", True)
    seq = agent_names.for_preset(inside, comms=comms, available=lambda m: True)
    assert seq is not None and seq.next_name == "folderish-lead"

    def roster(*, timeout_s: float = 10.0):
        return SimpleNamespace(bound=(), standing=(), waiting=())

    found = presets.Presets(
        path=presets.path(), defaults=MappingProxyType({}), seats=MappingProxyType({}),
        projects=MappingProxyType({"folderish": inside}))
    snap = agent_names.snapshot(found, available=lambda m: True,
                                comms=SimpleNamespace(roster=roster))
    assert dict(snap.projects)["folderish"].next_name == "folderish-lead"


# -- listed: a preset as the side sheet has it ----------------------------------------------

def _roster_of(*bound: str):
    def roster(*, timeout_s: float = 10.0):
        return SimpleNamespace(
            bound=tuple(SimpleNamespace(qualified=name, name=name, scope="global")
                        for name in bound),
            standing=(), waiting=())

    return SimpleNamespace(roster=roster)


def _projects_of(monkeypatch, *known: SimpleNamespace) -> None:
    by_key = {item.key: item for item in known}

    def get(key):
        if key not in by_key:
            raise LookupError(key)
        return by_key[key]

    monkeypatch.setattr(presets, "projects_api", lambda what="this", avail=None: SimpleNamespace(
        list_projects=lambda: list(by_key.values()), get=get, for_path=lambda path: None))


def _no_presets(**projects: presets.Preset) -> presets.Presets:
    return presets.Presets(path=presets.path(), defaults=MappingProxyType({}),
                           seats=MappingProxyType({}), projects=MappingProxyType(projects))


def test_listed_names_every_associated_agent_and_the_pattern_after_them(monkeypatch):
    _projects_of(monkeypatch, _project("kestrel", lead="kestrel-lead",
                                       associated=("kestrel-db", "kestrel-web", "kestrel-ops")))
    got = agent_names.listed(_no_presets(), project="kestrel", name="",
                             available=lambda m: True, comms=_roster_of())
    assert got is not None and got.project == "kestrel"
    assert got.as_json() == {
        "project": "kestrel", "next": "kestrel-lead", "then": "kestrel-db",
        "names": [
            {"name": "kestrel-lead", "state": "next", "source": "lead"},
            {"name": "kestrel-db", "state": "then", "source": "associated"},
            {"name": "kestrel-web", "state": "free", "source": "associated"},
            {"name": "kestrel-ops", "state": "free", "source": "associated"},
            {"name": "kestrel-worker-1", "state": "free", "source": "pattern"},
        ]}


def test_listed_runs_on_through_then_when_the_list_is_held(monkeypatch):
    _projects_of(monkeypatch, _project("kestrel", lead="kestrel-lead",
                                       associated=("kestrel-db",)))
    got = agent_names.listed(None, project="kestrel", name=None, available=lambda m: True,
                             comms=_roster_of("kestrel-lead", "kestrel-db"))
    assert got is not None and got.sequence.checked is True
    assert [(e.name, e.state) for e in got.sequence.entries] == [
        ("kestrel-lead", "running"), ("kestrel-db", "running"),
        ("kestrel-worker-1", "next"), ("kestrel-worker-2", "then")]


def test_listed_with_no_associated_agents_ends_at_the_helper(monkeypatch):
    _projects_of(monkeypatch, _project("atlas", lead="atlas-lead"))
    got = agent_names.listed(None, project="atlas", name="", available=lambda m: True,
                             comms=_roster_of())
    assert got is not None
    assert [e.name for e in got.sequence.entries] == ["atlas-lead", "atlas-helper"]


def test_listed_says_no_project_when_projects_does_not_know_the_key(monkeypatch):
    _projects_of(monkeypatch)
    got = agent_names.listed(None, project="nowhere", name="anywhere",
                             available=lambda m: True, comms=_roster_of())
    assert got is not None and got.project is None
    assert [e.name for e in got.sequence.entries] == ["anywhere-lead", "anywhere-helper"]
    stem_only = agent_names.listed(None, project="", name="scratch",
                                   available=lambda m: True, comms=_roster_of())
    assert stem_only is not None and stem_only.project is None
    assert stem_only.sequence.next_name == "scratch-lead"


def test_listed_takes_the_saved_preset_with_the_project_the_sheet_names(monkeypatch):
    _projects_of(monkeypatch, _project("kestrel", lead="kestrel-lead"),
                 _project("atlas", lead="atlas-lead"))
    found = _no_presets(kestrel=_project_preset("kestrel", project="kestrel", scope="kestrel"),
                        fixed=_project_preset("fixed", project="kestrel",
                                              identity="kestrel-fixed"))
    comms = SimpleNamespace(roster=lambda **kw: SimpleNamespace(
        bound=(SimpleNamespace(qualified="atlas-lead@kestrel", name="atlas-lead",
                               scope="kestrel"),), standing=(), waiting=()))
    got = agent_names.listed(found, project="atlas", name="kestrel",
                             available=lambda m: True, comms=comms)
    # The saved preset's own scope stays: its launch binds atlas-lead in kestrel's scope.
    assert got is not None and got.project == "atlas"
    assert got.sequence.next_name == "atlas-helper"
    assert agent_names.listed(found, project="kestrel", name="fixed",
                              available=lambda m: True, comms=comms) is None


def test_listed_answers_nothing_without_comms_or_without_a_preset():
    assert agent_names.listed(None, project="kestrel", name="",
                              available=lambda m: m != "comms") is None
    assert agent_names.listed(None, project="", name=" ", available=lambda m: True,
                              comms=_roster_of()) is None


def test_listed_falls_back_to_running_launches_when_comms_does_not_answer(monkeypatch):
    _projects_of(monkeypatch, _project("kestrel", lead="kestrel-lead"))

    def broken(*, timeout_s: float = 10.0):
        raise FakeDaemonError("comms offline")

    got = agent_names.listed(None, project="kestrel", name="", available=lambda m: True,
                             comms=SimpleNamespace(roster=broken), running=["kestrel-lead"])
    assert got is not None and got.sequence.checked is False
    assert [(e.name, e.state) for e in got.sequence.entries] == [
        ("kestrel-lead", "running"), ("kestrel-helper", "next"), ("kestrel-worker-1", "then")]
