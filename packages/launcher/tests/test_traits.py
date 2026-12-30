"""The harness traits: `[catalog.traits]` as the parser reads it, and every launcher site
that acts on a launch's session reading it through `catalog.traits`. Each site is probed
with a harness of no shipped name that carries Claude's, Codex's or no traits table, so a
site that decided by the harness's name, or by `catalog.plain`, fails here."""

from __future__ import annotations

import ast
import contextlib
import dataclasses
import json
import re
import tempfile
import tomllib
import uuid
from pathlib import Path
from types import SimpleNamespace

import launcher_plain_kit as kit
import pytest

from moxi_launcher import (agent_names, brief, catalog, exits, first, fork, joiner,
                           keepwarm, pagehandlers, parent_refuse, park, presets, recycle,
                           relaunch, resume, rotation, run_limit, store, target, targets,
                           tick, waits, watch, wrapup)
from moxi_launcher.catalog import CatalogError, Traits

SRC = Path(catalog.__file__).resolve().parent
FAKE = "fake"
SID = "5f0c3a1e-7f43-4c8e-9e0a-1d2b3c4d5e6f"
THREAD = "thr-0001"
PLAIN_HARNESSES = tuple(h for h in catalog.HARNESSES if catalog.plain(h))


class Asked(Exception):
    """A probe's sign that a site went on past its trait check to the next step."""


@pytest.fixture
def fake(monkeypatch):
    """Ship `fake`, Codex's file under another name, with the traits the test sets:
    `fake(traits)` sets them, `fake(None)` takes the table away."""
    real_load = catalog.load
    shipped = real_load("codex")
    held = {"traits": Traits()}

    def load(harness):
        if harness == FAKE:
            return dataclasses.replace(shipped, harness=FAKE, traits=held["traits"])
        return real_load(harness)

    monkeypatch.setattr(catalog, "load", load)
    monkeypatch.setattr(catalog, "HARNESSES", (*catalog.HARNESSES, FAKE))
    monkeypatch.setattr(store, "HARNESSES", (*store.HARNESSES, FAKE))
    monkeypatch.setattr(first, "WINDOWS", False)
    for module, name in ((recycle, "CACHE_ROOTS"),
                         (joiner, "CACHE_ESTIMATES"),
                         (joiner, "TRANSCRIPT_ROOTS")):
        if hasattr(module, name):
            table = getattr(module, name)
            monkeypatch.setitem(table, FAKE, table["claude"])

    def set_traits(traits: Traits | None) -> str:
        held["traits"] = Traits() if traits is None else traits
        return FAKE

    return set_traits


def launch_row(harness: str, **more) -> store.LaunchRow:
    return store.LaunchRow(**{**dict.fromkeys(store.COLUMNS), "request_id": "r1",
                              "harness": harness, "target": "slot", "slot": "3",
                              "session_id": SID, "values_json": json.dumps({"mode": "host"}),
                              **more})


def code(refused) -> str | None:
    return None if refused is None else refused.code


# -- the probes: one per site, each giving the site's answer for a harness ------------------


def probe_exit(harness, monkeypatch):
    """Exit: end the process tree at once, or ask turns for the session."""
    monkeypatch.setattr(target, "resolve_launch",
                        lambda conn, sid, turns=None: launch_row(harness))
    monkeypatch.setattr(exits, "end_plain", lambda *a, **k: "tree at once")

    def find(*a, **k):
        raise Asked("turns")

    monkeypatch.setattr(target, "find", find)
    conn = store.connect()
    try:
        return exits.exit_session(SID, conn=conn, turns=object(), slots_api=None,
                                  settings={})
    except Asked as exc:
        return str(exc)
    finally:
        conn.close()


def probe_host_process(harness, monkeypatch):
    """A host session with no exit ends by its host process."""
    return exits.codex_host(launch_row(harness, endpoint="4242@17.5")) is not None


def subagent_list():
    entry = SimpleNamespace(kind=waits.SUBAGENT_KINDS[0], final=None,
                            state=waits.LIVE_STATES[0], is_fork=False)
    return SimpleNamespace(entries=[entry])


def probe_works(harness, monkeypatch):
    """A directed wait: whether the session works with its turn open, and with it closed
    and a subagent at work."""
    return (waits.works(SimpleNamespace(turn_open=True), harness, None),
            waits.works(SimpleNamespace(turn_open=False), harness, subagent_list()))


def probe_lists(harness, monkeypatch):
    """A directed wait reads the session's agents list."""
    return waits._lists(SimpleNamespace(turn_open=False), harness)


def probe_wait_ready(harness, monkeypatch):
    """The first turn's sender: how turns finds the ready session."""
    turns = SimpleNamespace(wait_ready=lambda **kw: tuple(sorted(kw)))
    got = first._wait_ready(turns, launch_row(harness, pid=4242), None, 1.0)
    return "none" if isinstance(got, str) else got


def probe_learns(harness, monkeypatch):
    """The first turn's sender learns the session id from the ready session."""
    learned = []
    monkeypatch.setattr(store, "learn_session",
                        lambda conn, rid, sid, by: learned.append(sid))
    rid = uuid.uuid4().hex
    conn = store.connect()
    try:
        store.insert(conn, request_id=rid, by="ann", harness=harness, target="terminal",
                     cwd="/work", values={"mode": "host"}, argv=[harness], env={},
                     posture="go", session_id=str(uuid.uuid4()), brief="Start.")
        store.set_state(conn, rid, "started")
        store.set_facts(conn, rid, pid=4242)

        def deliver(*a, **k):
            raise RuntimeError("not delivered")

        session = SimpleNamespace(session_id=THREAD, deliver=deliver)
        first.send(conn, rid, turns=SimpleNamespace(wait_ready=lambda **kw: session),
                   ready_wait_s=1, first_wait_s=1)
        return learned == [THREAD]
    finally:
        conn.close()


def probe_ready(harness, monkeypatch):
    """The screens loop: how it asks turns whether the session is ready."""
    turns = SimpleNamespace(wait_ready=lambda **kw: tuple(sorted(kw)))
    launch = SimpleNamespace(composition=SimpleNamespace(harness=harness, mode="host"))
    ask = targets._ready(turns, launch, launch_row(harness), 4242)
    return None if ask is None else ask(1.0)


def probe_batch_prompt(harness, monkeypatch):
    """A first turn on the command line of a command found as npm's cmd-shim."""
    with tempfile.TemporaryDirectory() as npm_dir:
        Path(npm_dir, "node.exe").write_text("", encoding="utf-8")
        Path(npm_dir, "cli.js").write_text("", encoding="utf-8")
        shim = Path(npm_dir, f"{harness}.cmd")
        shim.write_text('@ECHO off\r\nSET "_prog=node"\r\n'
                        '"%_prog%"  "%dp0%\\cli.js" %*\r\n', encoding="utf-8")
        monkeypatch.setattr(targets, "find", lambda command, env: str(shim))
        composition = SimpleNamespace(argv=[harness], prompt="Start.", harness=harness)
        try:
            targets.command_of(composition, {})
        except targets.BatchPrompt:
            return "refused"
        return "runs"


def probe_resume(harness, monkeypatch):
    return code(resume.static_refusal(launch_row(harness), SID))


def probe_fork(harness, monkeypatch):
    return code(fork.refusal(launch_row(harness), SID))


def probe_park(harness, monkeypatch):
    """Park: the slot's session is parked, or left alone."""
    rid = uuid.uuid4().hex
    conn = store.connect()
    try:
        store.insert(conn, request_id=rid, by="ann", harness=harness, target="slot",
                     cwd="/w", values={}, argv=[harness], env={}, posture="",
                     session_id=str(uuid.uuid4()), slot="3")
        slot = SimpleNamespace(state="occupied", number=3,
                               last=SimpleNamespace(meta={"request_id": rid}))
        api = SimpleNamespace(list_slots=lambda: SimpleNamespace(ok=True, slots=[slot]))
        found, said = park._find(conn, api)
        return "parked" if found else said[0].outcome
    finally:
        conn.close()


def probe_relaunch(harness, monkeypatch):
    def supported():
        raise Asked("asks slots")

    try:
        relaunch.offered(SimpleNamespace(row=launch_row(harness)),
                         SimpleNamespace(supported=supported))
    except Asked as exc:
        return str(exc)
    except catalog.Refused as exc:
        return exc.code
    return "offered"


def unnamed(said: str | None, harness: str) -> str | None:
    """A site's words with the harness's name taken out, so two harnesses that answer
    alike read the same."""
    return None if said is None else said.replace(harness, "<harness>")


def queued_entry(harness: str) -> rotation.Entry:
    return rotation.Entry(name="e", harness=harness, usage_account=None,
                          in_rotation=True, preset=None,
                          off_posture=False, max_running=1, accepts=None, target="slot",
                          limit={"wrap_marks": [{"window": "5h", "percent": 92}]},
                          values={})


def test_wrap_marks_note_names_turns_reason_its_codex_host_cant_start(monkeypatch):
    """A headless Codex entry's wrap_marks note says why turns' host can't start here,
    as presets check does, and stays as it was when turns gives no reason."""
    entry = dataclasses.replace(queued_entry("codex"), target="headless")
    monkeypatch.setattr(presets, "codex_host_refusal",
                        lambda: "its app-server socket path is too long")
    assert tick.wrap_marks_note(entry, links=frozenset({"turns"}), host=None) == (
        "wrap_marks can't reach its runs: turns' Codex host can't start here"
        " (its app-server socket path is too long)")
    monkeypatch.setattr(presets, "codex_host_refusal", lambda: None)
    assert tick.wrap_marks_note(entry, links=frozenset({"turns"}), host=None) == (
        "wrap_marks can't reach its runs: turns' Codex host can't start here")


def probe_steer_reach(harness, monkeypatch):
    """A queued entry's check: why a wrap-up steer can't reach its runs."""
    monkeypatch.setattr(presets, "_host_installed", lambda: True)
    return unnamed(rotation.steer_unreachable(harness, "slot", available=lambda m: True),
                   harness)


def probe_wrap_marks(harness, monkeypatch):
    """The queue page's note on an entry whose `wrap_marks` can't reach its runs."""
    return unnamed(tick.wrap_marks_note(queued_entry(harness), links=frozenset({"turns"})),
                   harness)


def probe_steer(harness, monkeypatch):
    """A queued run's wrap-up steer: unreachable at once, or looked for through turns."""
    outcome, detail, _ = wrapup._steer(launch_row(harness, pid=4242), "why",
                                       turns=SimpleNamespace(find=lambda **kw: None))
    return outcome, unnamed(detail, harness)


def probe_turn_ended(harness, monkeypatch):
    """Whether a queued run's first turn has ended: False at once, or asked of turns."""
    def find(**kw):
        raise Asked("turns")

    try:
        return wrapup.first_turn_ended(launch_row(harness, pid=4242),
                                       turns=SimpleNamespace(find=find))
    except Asked as exc:
        return str(exc)


def probe_session_of(harness, monkeypatch):
    """A queued run's wrap-up: how turns finds its session."""
    turns = SimpleNamespace(find=lambda **kw: tuple(sorted(kw)))
    return wrapup.session_of(launch_row(harness, pid=4242), turns)


def probe_parent_refuse(harness, monkeypatch):
    """A parent's refusals: unjudged at once when turns reaches no session, else judged
    by a live tool-list column."""
    stub = SimpleNamespace(tool_map=lambda _h: SimpleNamespace(live=True))
    with monkeypatch.context() as patch:
        patch.setattr(parent_refuse, "_api", lambda: stub)
        why = parent_refuse.unreachable(harness)
    if why is None:
        return None
    return NO_SESSION if "does not reach" in why else why


def probe_run_limit(harness, monkeypatch):
    """A run limit: unenforced at once when turns reaches no session, else enforced
    under turns' host mode."""
    stub = SimpleNamespace(run_limit_stamp=lambda *a, **k: "stamp",
                           run_limit_covers=lambda _h: True)
    with monkeypatch.context() as patch:
        patch.setattr(run_limit, "_turns", lambda: stub)
        patch.setattr(presets, "mode_of", lambda *a, **k: ("host", True, None))
        why = run_limit.unreachable(harness, {})
    if why is None:
        return None
    return NO_SESSION if "does not reach" in why else why


def probe_cold_leads(harness, monkeypatch):
    """The watch's cold leads: a launch turns reaches no session of is skipped, else
    read as a cold lead."""
    @contextlib.contextmanager
    def reading(*a, **k):
        yield object()

    item = SimpleNamespace(identity="ann", session_id=SID, request_id="r1")
    with monkeypatch.context() as patch:
        patch.setattr(store, "reading", reading)
        patch.setattr(store, "get",
                      lambda conn, rid: launch_row(harness, identity="ann"))
        patch.setattr(watch, "is_lead", lambda identity, scope, leads: "ann")
        patch.setattr(watch, "read_cold",
                      lambda *a, **k: watch.ColdLead(
                          lead="ann", request_id="r1", session_id=SID,
                          last_request=1.0, cold_at=2.0))
        found = watch.cold_leads({"ann"}, cache=None, turns=None, comms=None, env={},
                                 now=3.0, cold_s=1.0, running=lambda: [item],
                                 say=lambda _said: None)
    return len(found)


def probe_keep_warm(harness, monkeypatch):
    """Keep-warm is offered only where the launcher reads a prompt cache."""
    monkeypatch.setattr(recycle, "resolved", lambda *a, **k: launch_row(harness))
    monkeypatch.setattr(keepwarm, "on", lambda *a, **k: False)
    verdict = keepwarm._ask(None, SID, None, None, None, None, None, {}, dry_run=False)
    return verdict.word


def probe_recycle_expiry(harness, monkeypatch):
    """Recycle on expiry is offered only where the launcher reads a prompt cache."""
    monkeypatch.setattr(recycle, "resolved", lambda *a, **k: launch_row(harness))
    verdict = recycle._expiry(None, SID, None, None, None, None, None, {}, dry_run=False)
    return verdict.word


def probe_cache_read(harness, monkeypatch):
    """A launch's prompt cache is read only when its cache trait says it is."""
    read = []
    api = SimpleNamespace(read=lambda *a, **k: read.append((a, k)) or object(),
                          projects_root=lambda env: "/cache/projects")
    row = launch_row(harness, env_json=json.dumps({"CLAUDE_CONFIG_DIR": "/cache"}))
    recycle.cache_read(api, row, SID, {})
    return bool(read)


def probe_cache_fact(harness, monkeypatch):
    """Home publishes a cache fact only when the harness has a cache."""
    clock = SimpleNamespace(kind="warm", ttl_s=300.0, age_s=10.0,
                            ttl_source="config", basis="measured")
    return joiner.cache_fact(harness, clock, 1_000.0) is not None


def probe_transcripts_root(harness, monkeypatch):
    """Home finds a transcript root only when the harness has a cache."""
    sessions = SimpleNamespace(projects_root=lambda env: "/cache/projects")
    row = launch_row(harness, env_json=json.dumps({"CLAUDE_CONFIG_DIR": "/cache"}))
    return joiner.transcripts_root(sessions, row, {}, session_id=SID) is not None


def probe_joiner_work(harness, monkeypatch):
    """Home makes a launch's reads when either cache or turns can give it facts; a plain
    harness's launch gets at most the activity read (`joiner.reads_activity`)."""
    made = []
    monkeypatch.setattr(joiner, "READS", (lambda each, launch: made.append(1) or {},))
    monkeypatch.setattr(joiner, "read_activity", lambda each, launch: {})
    launch = SimpleNamespace(session_id=SID, row=launch_row(harness))
    joiner.work(SimpleNamespace(), launch)
    return bool(made)


def probe_name_sequence(harness, monkeypatch):
    """A project preset on a slot draws a name when the harness carries an identity. One
    that sets no target, or sets `acp`, is read by `catalog.names_by` alone (below)."""
    preset = presets.Preset("project", "kestrel", {"harness": harness, "target": "slot"})
    return agent_names.has_sequence(preset)


def probe_default_identity(harness, monkeypatch):
    """Home offers a default identity only when the harness binds its own."""
    return harness in pagehandlers.default_harnesses()


def probe_fill_identity(harness, monkeypatch):
    """Preset resolution fills a name when the harness carries an identity."""
    preset = presets.Preset("project", "kestrel", {"harness": harness})
    values = {}
    sources = {}
    with monkeypatch.context() as patch:
        patch.setattr(agent_names, "has_sequence", lambda _preset: True)
        patch.setattr(agent_names, "next_name",
                      lambda *a, **k: ("kestrel-lead", "pattern"))
        patch.setattr(agent_names, "sequence_key", lambda *a, **k: "preset:kestrel")
        patch.setattr(presets, "mode_of", lambda *a, **k: ("mode", True, []))
        presets._settle_identity_and_mode(
            harness, "slot", None, preset=preset, project=None, values=values,
            sources=sources, warnings=[], env={}, available=lambda _name: True)
    return values.get("identity") is not None


NO_SESSION = "turns reaches no <harness> session"

#: Each site: the traits it reads, its probe, and today's answers for Claude, Codex and
#: every plain harness.
SITES = {
    "exits.exit_session": (("turns",), probe_exit,
                           ("turns", "turns", "tree at once")),
    "exits.codex_host": (("turns",), probe_host_process, (False, True, False)),
    "waits.works": (("agents", "turns"), probe_works,
                    ((True, True), (True, False), (False, False))),
    "waits._lists": (("agents",), probe_lists, (True, False, False)),
    "first._wait_ready": (("turns",), probe_wait_ready,
                          (("session_id", "timeout_s"), ("harness_pid", "timeout_s"),
                           "none")),
    "first.send": (("turns",), probe_learns, (False, True, False)),
    "targets._ready": (("turns",), probe_ready,
                       (("session_id", "timeout_s"), ("harness_pid", "timeout_s"), None)),
    "targets.command_of": (("batch_prompt",), probe_batch_prompt,
                           ("runs", "runs", "refused")),
    "resume.static_refusal": (("resume",), probe_resume, (None, None, "plain-harness")),
    "fork.refusal": (("fork",), probe_fork, (None, None, "plain-harness")),
    "park._find": (("resume",), probe_park, ("parked", "parked", "left-alone")),
    "relaunch.offered": (("resume",), probe_relaunch,
                         ("asks slots", "asks slots", "plain-harness")),
    "rotation.steer_unreachable": (("turns",), probe_steer_reach, (None, None, NO_SESSION)),
    "tick.wrap_marks_note": (("turns",), probe_wrap_marks,
                             (None, None,
                              "wrap_marks can't reach its runs: <harness> runs without turns")),
    "wrapup._steer": (("turns",), probe_steer,
                      (("unreachable", "turns finds no live session for the run"),
                       ("unreachable", "turns finds no live session for the run"),
                       ("unreachable", NO_SESSION))),
    "wrapup.first_turn_ended": (("turns",), probe_turn_ended, ("turns", "turns", False)),
    "wrapup.session_of": (("turns",), probe_session_of,
                          (("session_id",), ("harness_pid",), ("session_id",))),
    "parent_refuse.unreachable": (("turns",), probe_parent_refuse,
                                  (None, None, NO_SESSION)),
    "run_limit.unreachable": (("turns",), probe_run_limit, (None, None, NO_SESSION)),
    "watch.cold_leads": (("turns",), probe_cold_leads, (1, 1, 0)),
    "keepwarm._ask": (("cache",), probe_keep_warm,
                       ("off", "off", "plain-harness")),
    "recycle._expiry": (("cache",), probe_recycle_expiry,
                         ("off", "off", "plain-harness")),
    "recycle.cache_read": (("cache",), probe_cache_read, (True, True, False)),
    "joiner.cache_fact": (("cache",), probe_cache_fact, (True, True, False)),
    "joiner.transcripts_root": (("cache",), probe_transcripts_root, (True, True, False)),
    "joiner.work": (("cache", "turns"), probe_joiner_work, (True, True, False)),
    "agent_names.has_sequence": (("identity",), probe_name_sequence, (True, True, False)),
    "pagehandlers.default_harnesses": (("identity",), probe_default_identity,
                                       (True, False, False)),
    "presets._settle_identity_and_mode": (("identity",), probe_fill_identity,
                                           (True, True, False)),
}
#: The composer's sites: what composes a harness's launch, which `catalog.plain` names.
COMPOSER_SITES = ("cli._catalog", "compose.acp.compose", "compose.compose",
                  "compose.context", "presets._not_carried_problem", "presets.mode_of",
                  "tick.launch_request", "wrapup._first_turn_exit")


def same(answer):
    """An answer with a refusal's code for an act a trait doesn't allow read as one, so a
    harness with its own composer and no traits answers as a plain one."""
    return "plain-harness" if answer == "harness-not-reached" else answer


def answer(site, harness, monkeypatch):
    return SITES[site][1](harness, monkeypatch)


def traits_of(harness: str) -> Traits:
    return catalog.load(harness).traits


# -- the sites ------------------------------------------------------------------------------


@pytest.mark.parametrize("site", SITES)
def test_every_site_gives_today_s_answers_for_claude_codex_and_each_plain_harness(
        site, fake, monkeypatch):
    claude, codex, plain = SITES[site][2]
    assert answer(site, "claude", monkeypatch) == claude
    assert answer(site, "codex", monkeypatch) == codex
    for harness in PLAIN_HARNESSES:
        assert answer(site, harness, monkeypatch) == plain, harness


#: The sites where OpenCode still gets a plain harness's answer: its
#: `batch_prompt` trait stays a plain harness's, and it binds no identity of its
#: own, so the page offers it no default name. Its `identity` trait is `wrapper`,
#: so the name-sequence sites give it Codex's answer, and its `cache` trait is on,
#: so the cache sites do too.
OPENCODE_PLAIN_SITES = ("targets.command_of", "pagehandlers.default_harnesses")


@pytest.mark.parametrize("site", SITES)
def test_opencode_gets_section_4s_from_b3_column_at_every_site(
        site, fake, monkeypatch):
    del fake
    monkeypatch.setattr(recycle, "host_report",
                        lambda session_id, **kwargs: {"cache_source": "/data/opencode.db"})
    _, codex, plain = SITES[site][2]
    want = plain if site in OPENCODE_PLAIN_SITES else codex
    assert same(answer(site, "opencode", monkeypatch)) == same(want), site


def test_opencode_declares_the_traits_its_host_launch_has():
    assert traits_of("opencode") == Traits(cache=True, fork=True, identity="wrapper",
                                           resume=True, turns="host")


def test_opencode_s_cache_reads_take_the_live_host_s_report(monkeypatch):
    report = {"cache_source": "/data/opencode.db",
              "agent_model": {"agent": "build", "model": "openai/gpt-5.6"}}
    monkeypatch.setattr(recycle, "host_report", lambda session_id, **kwargs: dict(report))
    read = []
    api = SimpleNamespace(read=lambda *a, **k: read.append((a, k)) or object())
    recycle.cache_read(api, launch_row("opencode"), SID, {})
    assert read == [(("opencode", SID), report)]
    assert joiner.transcripts_root(object(), launch_row("opencode"), {},
                                   session_id=SID) == "/data/opencode.db"
    assert joiner.transcripts_root(object(), launch_row("opencode"), {}) is None
    clock = SimpleNamespace(kind="warm", ttl_s=1800.0, age_s=10.0,
                            ttl_source="config", basis="documented")
    assert joiner.cache_fact("opencode", clock, 1_000.0)["estimated"] is False


def test_opencode_s_cache_reads_pass_nothing_without_a_live_host(monkeypatch):
    monkeypatch.setattr(recycle, "host_report", lambda session_id, **kwargs: {})
    read = []
    api = SimpleNamespace(read=lambda *a, **k: read.append((a, k)) or object())
    recycle.cache_read(api, launch_row("opencode"), SID, {})
    assert read == [(("opencode", SID), {})]


class _Hosted:
    def __init__(self, info):
        self._info, self.closed = info, False

    @property
    def info(self):
        return dict(self._info)

    def close(self):
        self.closed = True


def test_the_host_report_keeps_the_set_keys_and_closes_the_session():
    hosted = _Hosted({"harness": "opencode", "cache_source": "/data/opencode.db",
                      "agent_model": None})
    asked = []
    turns = SimpleNamespace(find=lambda **k: asked.append(k) or hosted)
    assert recycle.host_report(SID, turns=turns) == {"cache_source": "/data/opencode.db"}
    assert asked == [{"session_id": SID}] and hosted.closed


def test_the_host_report_is_empty_with_no_turns_no_session_or_a_failed_find():
    def failing(**k):
        raise RuntimeError("no answer")

    assert recycle.host_report(SID, turns=None) == {}
    assert recycle.host_report(SID, turns=SimpleNamespace(find=lambda **k: None)) == {}
    assert recycle.host_report(SID, turns=SimpleNamespace(find=failing)) == {}


def test_pi_declares_the_traits_its_launch_has():
    assert traits_of("pi") == Traits(cache=True, fork=True, resume=True, turns="session-id")


#: The sites that judge, enforce or watch a reached harness's sessions, each of which
#: Pi's own composer reaches: Pi takes the reached answer, not a plain harness's.
PI_REACHED_SITES = ("parent_refuse.unreachable", "run_limit.unreachable",
                    "rotation.steer_unreachable", "tick.wrap_marks_note",
                    "watch.cold_leads", "wrapup._steer", "wrapup.first_turn_ended")


@pytest.mark.parametrize("site", PI_REACHED_SITES)
def test_each_reach_site_still_reaches_pi(site, monkeypatch):
    reached, _, plain = SITES[site][2]
    assert reached != plain, site
    assert answer(site, "pi", monkeypatch) == reached, site


@pytest.mark.parametrize("site", SITES)
@pytest.mark.parametrize("like", ["claude", "codex"])
def test_a_harness_of_another_name_with_shipped_traits_gets_that_harness_s_answer(
        site, like, fake, monkeypatch):
    harness = fake(traits_of(like))
    assert answer(site, harness, monkeypatch) == answer(site, like, monkeypatch)


@pytest.mark.parametrize("site", SITES)
def test_a_harness_with_no_traits_table_gets_a_plain_harness_s_answer(site, fake,
                                                                        monkeypatch):
    harness = fake(None)
    assert not catalog.plain(harness)
    assert same(answer(site, harness, monkeypatch)) == SITES[site][2][2]


def flips():
    """Each trait set alone to each of its other values, from Claude's, Codex's and an
    empty table."""
    for base in ("claude", "codex", None):
        for key, values in catalog.TRAITS.items():
            for value in values:
                yield base, key, value


@pytest.mark.parametrize(("base", "key", "value"), list(flips()))
def test_a_trait_changed_alone_changes_only_the_answers_of_the_sites_that_read_it(
        base, key, value, fake, monkeypatch):
    start = traits_of(base) if base else Traits()
    fake(start)
    before = {site: answer(site, FAKE, monkeypatch) for site in SITES}
    fake(dataclasses.replace(start, **{key: value}))
    for site, (reads, *_) in SITES.items():
        if key not in reads:
            assert answer(site, FAKE, monkeypatch) == before[site], site


@pytest.mark.parametrize("site", SITES)
def test_every_trait_a_site_reads_changes_its_answer(site, fake, monkeypatch):
    for key in SITES[site][0]:
        answers = set()
        for base in ("claude", "codex", None):
            start = traits_of(base) if base else Traits()
            for value in catalog.TRAITS[key]:
                fake(dataclasses.replace(start, **{key: value}))
                answers.add(same(answer(site, FAKE, monkeypatch)))
        assert len(answers) > 1, key


def test_every_trait_is_read_by_a_site():
    read = {key for reads, *_ in SITES.values() for key in reads}
    assert read == set(catalog.TRAITS)


def plain_reads() -> set[str]:
    """Every launcher function that calls `catalog.plain`, as `<module>.<function>`."""
    found = set()
    for path in sorted(SRC.rglob("*.py")):
        if path.name == "catalog.py":
            continue
        module = ".".join(path.relative_to(SRC).with_suffix("").parts)
        module = module.removesuffix(".__init__")
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for func in ast.walk(tree):
            if not isinstance(func, (ast.FunctionDef, ast.AsyncFunctionDef)):
                continue
            for node in ast.walk(func):
                if (isinstance(node, ast.Attribute) and node.attr in ("plain", "refuse_plain")
                        and isinstance(node.value, ast.Name) and node.value.id == "catalog"):
                    found.add(f"{module}.{func.name}")
    return found


@pytest.mark.parametrize("harness", catalog.HARNESSES)
def test_on_acp_every_harness_gets_its_name_through_the_wrapper_whatever_its_traits(harness):
    assert catalog.names_by(harness, catalog.ACP_TARGET) == "wrapper"
    for target in ("terminal", "slot", "headless", None):
        assert catalog.names_by(harness, target) == traits_of(harness).identity
    has_acp = "acp" in catalog.load(harness).modes
    named = catalog.named_on(harness)
    assert (catalog.ACP_TARGET in named) == has_acp
    preset = presets.Preset("project", "kestrel", {"harness": harness})
    assert agent_names.has_sequence(preset) == bool(named)
    on_acp = presets.Preset("project", "kestrel", {"harness": harness, "target": "acp"})
    assert agent_names.has_sequence(on_acp)


def test_no_launcher_site_reads_plain_but_the_composer_s():
    assert plain_reads() == set(COMPOSER_SITES)


def test_every_cached_harness_has_each_harness_specific_cache_detail():
    cached = {harness for harness in catalog.HARNESSES if catalog.traits(harness).cache}
    assert set(recycle.CACHE_ROOTS) == cached
    assert set(joiner.CACHE_ESTIMATES) == cached
    assert set(joiner.TRANSCRIPT_ROOTS) == cached


def test_pi_s_cache_details_are_its_shipped_answers():
    clock = SimpleNamespace(kind="warm", ttl_s=300.0, age_s=10.0,
                            ttl_source="default", basis=None)
    assert joiner.cache_fact("pi", clock, 1_000.0)["estimated"] is True
    assert joiner.transcripts_root(object(), launch_row("pi"), {}) is None
    read = []
    api = SimpleNamespace(read=lambda *a, **k: read.append((a, k)) or object())
    recycle.cache_read(api, launch_row("pi"), SID, {})
    assert read == [(("pi", SID), {})]


def test_cache_and_activity_reads_skip_independently_when_cache_is_false(
        fake, monkeypatch):
    harness = fake(Traits(turns="host"))
    launch = SimpleNamespace(session_id=SID, row=launch_row(harness))
    each = SimpleNamespace(cache=object(), sessions=object(),
                           call=lambda *a, **k: pytest.fail("made a cache read"))
    assert joiner.read_cache(each, launch) == {}
    assert joiner.read_activity(each, launch) == {}


def test_a_session_of_no_shipped_harness_is_read_as_one_with_every_trait_on():
    assert catalog.traits(None) == catalog.UNSHIPPED_TRAITS == catalog.traits("nonesuch")
    assert waits.works(SimpleNamespace(turn_open=False), None, subagent_list()) is True
    assert waits._lists(SimpleNamespace(turn_open=False), None) is True


def test_cache_details_of_a_row_only_harness_keep_the_unshipped_answers():
    harness = store.ROW_ONLY_HARNESSES[0]
    assert harness not in catalog.HARNESSES
    row = launch_row(harness, env_json=json.dumps({"CLAUDE_CONFIG_DIR": "/cache"}))
    reads = []
    cache = SimpleNamespace(
        read=lambda *args, **kwargs: reads.append((args, kwargs)) or object(),
        projects_root=lambda env: "/cache/projects",
    )

    recycle.cache_read(cache, row, SID, {})
    expected_root = str(Path("/cache") / "projects")
    assert reads == [((harness, SID), {"projects_root": expected_root})]
    assert joiner.transcripts_root(cache, row, {}) == expected_root
    clock = SimpleNamespace(kind="warm", ttl_s=300.0, age_s=10.0,
                            ttl_source="config", basis="measured")
    assert joiner.cache_fact(harness, clock, 1_000.0)["estimated"] is True


# -- the refusal ----------------------------------------------------------------------------


def test_an_act_a_trait_doesn_t_allow_is_refused_not_reached_worded_as_a_plain_one(fake):
    harness = fake(None)
    refused = catalog.not_reached(harness, "resume")
    assert (type(refused) is catalog.HarnessNotReached
            and refused.code == "harness-not-reached")
    assert refused.problem == "the launcher doesn't resume fake sessions"
    assert refused.hint == "a fake session is fake's own: use fake itself in a terminal"
    plain = catalog.not_reached(PLAIN_HARNESSES[0], "fork")
    assert isinstance(plain, catalog.HarnessNotReached) and plain.code == "plain-harness"


# -- the table ------------------------------------------------------------------------------


def codex_with(traits_table: str) -> str:
    """Codex's shipped file with its `[catalog.traits]` table replaced."""
    source, text = catalog._text("codex")
    head, _, tail = text.partition("[catalog.traits]\n")
    rest = tail.split("\n\n", 1)[1]
    return head + traits_table + "\n" + rest


def parse_codex(traits_table: str) -> catalog.Catalog:
    return catalog.parse_text(codex_with(traits_table), harness="codex", source="codex.toml")


def test_claude_and_codex_declare_every_trait():
    for harness in ("claude", "codex"):
        _, text = catalog._text(harness)
        table = tomllib.loads(text)["catalog"]["traits"]
        assert set(table) == set(catalog.TRAITS), harness


def test_an_absent_table_or_key_takes_each_trait_s_first_value():
    assert parse_codex("").traits == Traits()
    assert parse_codex('[catalog.traits]\nresume = true\n').traits == Traits(resume=True)
    assert Traits() == Traits(**{key: values[0] for key, values in catalog.TRAITS.items()})


@pytest.mark.parametrize("key", catalog.TRAITS)
def test_every_value_of_every_trait_parses(key):
    for value in catalog.TRAITS[key]:
        table = f"[catalog.traits]\n{key} = {catalog.toml_literal(value)}\n"
        assert getattr(parse_codex(table).traits, key) == value


@pytest.mark.parametrize(("table", "said"), [
    ("[catalog.traits]\nsessions = true\n", "unknown key(s) sessions"),
    ('[catalog.traits]\nturns = "pid"\n', "turns is 'pid'"),
    ('[catalog.traits]\nresume = "yes"\n', "resume is 'yes'"),
    ("[catalog.traits]\nagents = 1\n", "agents is 1"),
    ("[catalog.traits]\nidentity = false\n", "identity is False"),
])
def test_a_bad_traits_table_is_refused(table, said):
    with pytest.raises(CatalogError, match=re.escape(said)):
        parse_codex(table)


def test_traits_that_are_not_a_table_are_refused():
    text = codex_with("").replace('harness = "codex"\n', 'harness = "codex"\ntraits = 1\n')
    with pytest.raises(CatalogError, match=r"\[catalog.traits\] is not a table"):
        catalog.parse_text(text, harness="codex", source="codex.toml")


def test_a_plain_harness_s_file_takes_no_traits_table():
    with pytest.raises(CatalogError, match="not taken with composer"):
        kit.parse(meta="\n[catalog.traits]\nresume = true\n")


@pytest.mark.parametrize("harness", catalog.HARNESSES)
def test_wrapped_headless_reads_every_catalog_harness(harness):
    wrapped = ["moxi", "comms", harness, "--name", "ann", "--headless",
               "--brief", "do it"]
    assert brief.wrapped_headless(wrapped)
    assert not brief.wrapped_headless(wrapped[:-3] + ["--brief", "do it"])
    assert not brief.wrapped_headless(["moxi", "comms", "no-such", "--headless"])


# -- the wrapper rule, generated from the catalog ---------------------------------------


def wrapper_harnesses() -> list[str]:
    """Every harness whose catalog traits bind its name through comms' wrapper."""
    return [h for h in catalog.HARNESSES
            if catalog.traits(h).identity == "wrapper"]


def compose_named(harness: str, *, offered: bool, extra=()):
    """A named launch of `harness`, composed with comms offering its wrapper or not."""
    from moxi_launcher.compose import Context, codex, common, opencode

    values = {"harness": harness, "cwd": "/work", "identity": "ann",
              "target": "terminal", catalog.EXTRA: list(extra)}
    ctx = Context(request_id="r1", session_id=SID, actor="ann",
                  runs_dir="/state/runs", skills_dir="/state/skills", brief="hi",
                  modules=frozenset({"turns", "comms"}),
                  host="/env/bin/moxi-turns-host", comms_headless=True,
                  comms_codex=offered, comms_wrapper=offered)
    composer = {"codex": codex, "opencode": opencode}.get(harness)
    assert composer is not None, f"no composer setup in this test for {harness}"
    return composer.compose(values, ctx), common


def test_every_wrapper_harness_composes_a_named_launch_through_comms():
    assert wrapper_harnesses(), "the catalog names no wrapper harness"
    for harness in wrapper_harnesses():
        got, _common = compose_named(harness, offered=True)
        assert list(got.argv[:4]) == ["moxi", "comms", harness, "--name"], harness
        assert got.argv[4] == "ann", harness
        assert got.mode == "host", harness


def test_every_wrapper_harness_refuses_a_named_launch_comms_does_not_offer():
    from moxi_launcher.compose import common

    for harness in wrapper_harnesses():
        with pytest.raises(common.NotYet) as caught:
            compose_named(harness, offered=False)
        assert "moxi-comms" in caught.value.hint, harness


def test_every_wrapper_harness_refuses_extra_flags_on_a_named_launch():
    for harness in wrapper_harnesses():
        with pytest.raises(catalog.WrapperFlags) as caught:
            compose_named(harness, offered=True, extra=["--mini"])
        assert caught.value.harness == harness, harness
        assert f"moxi comms {harness}" in caught.value.hint, harness


def test_a_standin_wrapper_harness_gets_the_wrapper_rules(fake):
    harness = fake(Traits(fork=True, identity="wrapper", resume=True, turns="host"))
    assert harness in wrapper_harnesses()
    with pytest.raises(catalog.WrapperFlags) as caught:
        catalog.refuse_wrapper_flags(harness, "ann", ["--mini"])
    assert caught.value.harness == harness
    catalog.refuse_wrapper_flags(harness, None, ["--mini"])
    catalog.refuse_wrapper_flags(harness, "ann", [])


# -- which harnesses cache times ------------------------------------------------------------


def loaded(api, *, ok=True):
    return lambda name, *, interface=None: SimpleNamespace(ok=ok, api=api, reason="")


@pytest.mark.parametrize("api, ok, want", [
    (SimpleNamespace(TIMED_HARNESSES=("claude", "opencode")), True, ("claude", "opencode")),
    (SimpleNamespace(TIMED_HARNESSES=("claude", "opencode"), TIMED_HEADLESS_HARNESSES=(
        "codex",)), True, ("claude", "opencode", "codex")),
    (SimpleNamespace(TIMED_HARNESSES=("claude",), TIMED_HEADLESS_HARNESSES=(
        "codex", "claude")), True, ("claude", "codex")),
    (SimpleNamespace(TIMED_HARNESSES=("claude",), TIMED_HEADLESS_HARNESSES="codex"), True,
     ("claude",)),
    (SimpleNamespace(TIMED_HEADLESS_HARNESSES=("codex",)), True, ("claude",)),
    (SimpleNamespace(), True, ("claude",)),
    (SimpleNamespace(TIMED_HARNESSES="claude"), True, ("claude",)),
    (None, False, ("claude",)),
])
def test_the_timed_harnesses_are_cache_s_else_claude_alone(monkeypatch, api, ok, want):
    from moxi import modules

    monkeypatch.setattr(modules, "load", loaded(api, ok=ok))
    assert catalog.cache_timed() == want


def test_the_cache_rows_are_offered_on_opencode_only_where_cache_times_it(monkeypatch):
    monkeypatch.setattr(catalog, "cache_timed", lambda: ("claude", "opencode"))
    assert catalog.CONDITIONS["cache-timer"]("opencode") is None
    assert catalog.CONDITIONS["cache-timer"]("codex") == (
        "needs cache to time codex sessions, and cache times only claude, opencode sessions")
    monkeypatch.setattr(catalog, "cache_timed", lambda: ("claude",))
    assert catalog.CONDITIONS["cache-timer"]("opencode") == (
        "needs cache to time opencode sessions, and cache times only claude sessions")
    assert catalog.CONDITIONS["cache-timer"](None) is None


def test_the_cache_rows_are_offered_on_codex_where_cache_times_it_headless(monkeypatch):
    monkeypatch.setattr(catalog, "cache_timed", lambda: ("claude", "opencode", "codex"))
    assert catalog.CONDITIONS["cache-timer"]("codex") is None
