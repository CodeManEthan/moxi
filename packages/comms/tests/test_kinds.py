"""The `moxi.comms.kinds` group: comms' own kinds declared as any module's are, the check
each declaration gets, and the daemon accepting what the group declares at register."""

from __future__ import annotations

import tomllib
from importlib.metadata import entry_points
from pathlib import Path

import pytest

from moxi import modules
from moxi_comms import cache, kinds
from moxi_comms.client import DaemonClient, DaemonError
from moxi_comms.daemon import ADAPTER_KINDS

PYPROJECT = tomllib.loads((Path(__file__).parents[1] / "pyproject.toml").read_text())


class Entry:
    """A stand-in entry point: a name, and what loading it gives."""

    def __init__(self, name, value=None, *, fails=None):
        self.name, self.value, self.fails = name, value, fails

    def load(self):
        if self.fails:
            raise self.fails
        return self.value


def test_comms_declares_its_own_kinds_in_the_group():
    declared = PYPROJECT["project"]["entry-points"][kinds.GROUP]
    assert declared == {"claude-shim": "moxi_comms.kinds:CLAUDE_SHIM",
                        "codex": "moxi_comms.kinds:CODEX",
                        "opencode": "moxi_comms.kinds:OPENCODE",
                        "pi": "moxi_comms.kinds:PI",
                        "copilot": "moxi_comms.kinds:COPILOT",
                        "muse": "moxi_comms.kinds:MUSE",
                        "antigravity": "moxi_comms.kinds:ANTIGRAVITY",
                        "grok": "moxi_comms.kinds:GROK",
                        "connector": "moxi_comms.kinds:CONNECTOR",
                        "speech": "moxi_comms.kinds:SPEECH"}
    assert tuple(declared) == tuple(kinds.BUILT_IN) == ADAPTER_KINDS


def test_the_installed_group_reads_as_the_built_ins():
    """This environment's metadata carries the group, and reading it changes nothing."""
    names = {ep.name for ep in entry_points(group=kinds.GROUP)}
    assert set(kinds.BUILT_IN) <= names
    got = kinds.load()
    assert got.names()[:len(ADAPTER_KINDS)] == ADAPTER_KINDS and got.broken == ()


def test_the_built_ins_are_known_with_no_metadata():
    got = kinds.load([])
    assert got.names() == ADAPTER_KINDS
    assert [(k.cache, k.harness) for k in got.kinds] == [
        ("harness", "claude"), ("harness", "codex"), ("harness", "opencode"),
        ("harness", "pi"), ("harness", "copilot"), ("harness", "muse"),
        ("harness", "antigravity"), ("harness", "grok"),
        ("person", None), ("person", None)]
    assert all(k.built_in and k.evidence is None for k in got.kinds)


def test_a_person_kind_and_a_harness_kind_are_accepted():
    got = kinds.load([
        Entry("person-kind", {"cache": "person"}),
        Entry("harness-kind", {"cache": "harness", "harness": "claude",
                               "evidence": "some_addon.kinds:harness_evidence"}),
    ])
    assert got.broken == ()
    assert got.get("person-kind") == kinds.Kind("person-kind", "person")
    assert got.get("harness-kind") == kinds.Kind("harness-kind", "harness", "claude",
                                                 "some_addon.kinds:harness_evidence")
    assert "harness-kind" in got and "nothing" not in got


@pytest.mark.parametrize("entry, reason", [
    (Entry("Bad_Name", {"cache": "person"}), "is not a kind name"),
    (Entry("listy", ["person"]), "not a table"),
    (Entry("extra", {"cache": "person", "colour": "red"}), "keys comms does not read"),
    (Entry("talker", {"cache": "person", "harness": "claude"}), "names no harness"),
    (Entry("pager", {"cache": "pager"}), "cache treatment is 'pager'"),
    (Entry("silent", {"cache": "send-only"}), "cache treatment is 'send-only'"),
    (Entry("gemini", {"cache": "harness", "harness": "gemini", "evidence": "a.b:c"}),
     "harness is 'gemini'"),
    (Entry("blind", {"cache": "harness", "harness": "claude"}), "evidence function"),
    (Entry("broken", fails=ImportError("no module")), "does not load"),
    (Entry("codex", {"cache": "person"}), "built-in kind of comms"),
])
def test_a_declaration_that_does_not_hold_is_left_out_with_its_reason(entry, reason):
    got = kinds.load([entry])
    assert got.names() == ADAPTER_KINDS
    (broken,) = got.broken
    assert broken.name == entry.name and reason in broken.reason, broken


def test_a_declaration_whose_module_is_missing_says_the_import_error():
    missing = modules.Extension(module="ghost", name="ghost", target="moxi_no_such_kind:KIND",
                                distribution="moxi-ghost")
    got = kinds.load([missing])
    assert got.names() == ADAPTER_KINDS
    assert got.broken == (kinds.Broken("ghost", "its declaration does not load: "
                                                "ModuleNotFoundError: No module named "
                                                "'moxi_no_such_kind'"),)


def test_an_injected_failure_is_said_as_raised():
    try:
        raise ValueError("bad table") from KeyError("inner")
    except ValueError as exc:
        fails = exc
    (broken,) = kinds.load([Entry("broken", fails=fails)]).broken
    assert broken.reason == "its declaration does not load: ValueError: bad table"


def test_two_declarations_of_one_kind_are_both_left_out():
    got = kinds.load([Entry("person-kind", {"cache": "person"}),
                      Entry("person-kind", {"cache": "person"})])
    assert "person-kind" not in got and got.broken[0].name == "person-kind"


def test_comms_own_entry_for_a_built_in_is_its_declaration():
    got = kinds.load([Entry("codex", dict(kinds.CODEX))])
    assert got.broken == () and got.names() == ADAPTER_KINDS


def test_the_daemon_accepts_a_declared_kind_and_refuses_an_unknown_one(rig):
    rig.daemon.kinds = kinds.load([Entry("person-kind", {"cache": "person"})])
    client = DaemonClient(rig.daemon.socket_path).connect()
    try:
        with pytest.raises(DaemonError) as e:
            client.bind(name="planner", scope="proj-a",
                            adapter="no-such-kind")
        assert "unknown adapter kind 'no-such-kind'" in str(e.value)
        assert ("claude-shim, codex, opencode, pi, copilot, muse, antigravity, grok, "
                "connector, speech, person-kind") in str(e.value)
        answer = client.bind(name="planner", scope="proj-a",
                                 adapter="person-kind")
        assert answer["identity"]["qualified"] == "planner@proj-a"
        # Read while the connection is open: closing it deregisters the binding, and
        # the daemon's thread can do that before a read after `close()` runs.
        assert rig.daemon.bindings["planner@proj-a"].adapter == "person-kind"
    finally:
        client.close()


def test_a_default_daemon_reads_the_group(rig):
    assert rig.daemon.kinds.names()[:len(ADAPTER_KINDS)] == ADAPTER_KINDS


def test_speech_binds_as_a_person_whose_cache_is_never_read(rig, monkeypatch):
    """An older comms' daemon took `speech` as a register kind, a person's binding such
    as the operator's, and its cold-cache read answered a speech binding `no-cache`
    without reading anything. comms keeps both: the default daemon binds a name as
    `speech`, and the read says `person` without asking the cache module."""
    def refuse():
        raise AssertionError("the seam asked for the cache module")
    monkeypatch.setattr(cache, "module", refuse)
    client = DaemonClient(rig.daemon.socket_path).connect()
    try:
        answer = client.bind(name="voice", scope="proj-a", adapter="speech")
        assert answer["identity"]["qualified"] == "voice@proj-a"
        assert rig.daemon.bindings["voice@proj-a"].adapter == "speech"
    finally:
        client.close()
    clock = cache.clock_state("speech", None, kinds=rig.daemon.kinds)
    assert (clock.kind, clock.code) == (cache.NO_CACHE, cache.PERSON)
    assert cache.clock_state("speech", None).code == cache.PERSON


def test_the_operator_binds_as_speech(rig, monkeypatch):
    """The binding the speech kind is for: the operator's own name, bound as a person
    whose cache is never read."""
    def refuse():
        raise AssertionError("the seam asked for the cache module")
    monkeypatch.setattr(cache, "module", refuse)
    client = DaemonClient(rig.daemon.socket_path).connect()
    try:
        answer = client.bind(name="operator", scope="global", adapter="speech")
        assert answer["identity"]["qualified"] == "operator"
        binding = rig.daemon.bindings["operator"]
        assert binding.adapter == "speech"
        clock = cache.clock_state(binding.adapter, None, kinds=rig.daemon.kinds)
        assert (clock.kind, clock.code) == (cache.NO_CACHE, cache.PERSON)
    finally:
        client.close()
