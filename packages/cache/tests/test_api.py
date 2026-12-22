"""The announcement and read interfaces, as other modules reach them through
`moxi.modules`."""

from __future__ import annotations

import inspect
import json
import os
import re
import subprocess
import time
import tomllib
from importlib import metadata
from pathlib import Path

import pytest

from moxi import modules, paths as core_paths
from moxi.config import Schema
from moxi_cache import api, claude, clock, codex, module, opencode, records, timer
from moxi_sessions import api as sessions_api

from conftest import claude_config, write_cache_config

SRC = Path(api.__file__).parent


def test_the_announcement_offers_interfaces_1_and_2():
    assert module.INTERFACES == frozenset({1, 2})
    assert module.API == "moxi_cache.api"
    assert module.CLI == "moxi_cache.cli:main"
    assert module.SETTINGS == "settings.toml"
    assert module.GATED == {} and module.INTERNAL_ENV == {}
    assert set(module.OPTIONAL) == {"ui", "turns"}


def test_load_finds_the_module_and_its_api():
    modules.reset()
    found = modules.load("cache", interface=1)
    assert found.ok, found
    assert found.api is api
    modules.reset()
    assert modules.load("cache", interface=2).api is api
    modules.reset()
    assert not modules.load("cache", interface=3).ok


def test_interface_1_holds_its_names():
    assert {"read", "KINDS", "CODES", "MISSING", "open_store", "projects_root",
            "clock_records", "asking", "last_requests", "Requests", "SubagentRequest",
            "REQUESTS_KINDS"} <= set(api.__all__)
    assert api.REQUESTS_KINDS == ("read", "unknown")
    assert "subagents-unreadable" in api.CODES
    assert api.KINDS == ("warm", "cold", "fresh", "no-cache", "unknown")
    assert repr(api.MISSING) == "MISSING"


def test_interface_2_adds_lifetime_and_uncovered():
    assert {"lifetime_s", "uncovered", "uncovered_fix", "claude_dir_words"} <= set(api.__all__)


@pytest.mark.parametrize("public_module", [api, codex, opencode])
def test_touched_export_lists_are_sorted_one_entry_per_line(public_module):
    source = Path(public_module.__file__).read_text(encoding="utf-8")
    match = re.search(r"^__all__ = \[\n(?P<body>.*?)^\]$", source, re.MULTILINE | re.DOTALL)
    assert match is not None
    assert match.group("body").splitlines() == [
        f'    "{name}",' for name in sorted(public_module.__all__)
    ]


def test_the_last_requests_signature_is_fixed():
    sig = inspect.signature(api.last_requests)
    assert list(sig.parameters) == ["harness", "session_id", "projects_root",
                                    "cache_source", "now"]
    assert all(sig.parameters[n].kind is inspect.Parameter.KEYWORD_ONLY
               and sig.parameters[n].default is None
               for n in ("projects_root", "cache_source", "now"))
    assert list(api.Requests.__dataclass_fields__) == [
        "kind", "main_at", "subagents", "reason", "code"]
    assert list(api.SubagentRequest.__dataclass_fields__) == ["agent_id", "at"]


def test_the_read_signature_is_fixed():
    sig = inspect.signature(api.read)
    assert list(sig.parameters) == [
        "harness", "session_id", "now", "projects_root", "turned", "cache_source",
        "new_session", "agent_model", "bound_at", "store"]
    params = sig.parameters
    assert all(params[n].kind is inspect.Parameter.KEYWORD_ONLY
               for n in list(params)[2:])
    assert (params["turned"].default, params["new_session"].default,
            params["agent_model"].default, params["store"].default) == (
        True, False, api.MISSING, None)
    assert list(inspect.signature(api.open_store).parameters) == ["learn"]


def test_projects_root_is_sessions_rule_re_exported(tmp_path, monkeypatch):
    monkeypatch.setattr(core_paths, "_WINDOWS", False)
    env = {"HOME": "/home/someone"}
    assert Path(api.projects_root(env)) == Path("/home/someone/.claude/projects")
    env = {"HOME": "/home/someone", "CLAUDE_CONFIG_DIR": "~/elsewhere"}
    assert Path(api.projects_root(env)) == Path("/home/someone/elsewhere/projects")
    assert Path(api.projects_root(env)) == sessions_api.projects_root(env)
    assert Path(api.projects_root(None)) == claude_config() / "projects"


def test_an_unknown_harness_reads_no_cache():
    for harness in ("claude-shim", "speech", "", None):
        got = api.read(harness, "aaaaaaaa-1111-4111-8111-111111111111")
        assert (got.kind, got.code) == ("no-cache", "unknown-harness"), harness
        assert got.reason == f"cache has no clock for {harness or 'unknown'} sessions"


def test_read_never_raises(monkeypatch):
    def boom(*a, **k):
        raise RuntimeError("inside")

    for name in ("claude", "codex", "opencode", "pi"):
        target = getattr(api, name)
        monkeypatch.setattr(target, "read", boom)
        got = api.read(name, "x")
        assert (got.kind, got.code) == ("unknown", "read-failed")
        assert got.reason == "the cache read failed (RuntimeError: inside)"


def test_every_code_the_readers_give_is_in_codes():
    """A code is given only by name from `clock`; each such name is in CODES."""
    used = set()
    for path in SRC.glob("*.py"):
        used |= set(re.findall(r"_clock\.([A-Z_]+)\b", path.read_text()))
    used -= {"CLOCK_BLOCK", "CLOCK_SCAN_LIMIT"}
    assert used, "the readers name their codes through `clock`"
    for name in used:
        assert getattr(clock, name) in api.CODES, name


def test_a_clock_is_json(tmp_path):
    got = api.read("claude", "", new_session=True)
    doc = json.loads(json.dumps(got.as_dict()))
    assert doc["kind"] == "fresh" and set(doc) >= {"code", "ttl_source", "lowering"}


def test_the_schema_holds_the_first_releases_keys():
    schema = Schema.from_resource("moxi_cache", "settings.toml")
    assert [key.name for key in schema.live()] == ["claude.ttl_s", "lifetime", "watch.tick_s",
                                                   "segment.warn_before_s", "timer.subscriber"]
    subscribers = schema.keys["timer.subscriber"]
    assert (subscribers.type, subscribers.default, subscribers.read) == ("list", [], "use")
    ttl = schema.keys["claude.ttl_s"]
    assert (ttl.type, ttl.default, ttl.read) == ("int", 3600, "use")
    rows = schema.keys["lifetime"]
    assert (rows.type, rows.default, rows.read) == ("list", [], "use")
    tick = schema.keys["watch.tick_s"]
    assert (tick.type, tick.default, tick.read) == ("int", 10, "use")
    warn = schema.keys["segment.warn_before_s"]
    assert (warn.type, warn.default, warn.read) == ("int", 900, "use")


def test_the_tiers_are_one_hour_and_five_minutes():
    assert claude.TIER_1H == ("cache_creation_1h_input_tokens", 3600)
    assert claude.TIER_5M == ("cache_creation_5m_input_tokens", 300)


def test_the_installed_version_is_the_one_the_pyproject_declares():
    pyproject = Path(__file__).resolve().parents[1] / "pyproject.toml"
    declared = tomllib.loads(pyproject.read_text(encoding="utf-8"))["project"]["version"]
    assert metadata.version("moxi-cache") == declared
    assert module.INTERFACES == frozenset({1, 2})


# --- asking -----------------------------------------------------------------------------------

@pytest.fixture
def subscribed(own_roots, tmp_path, monkeypatch):
    """Four config subscriptions: one plain, one needing the request stamp, one needing a
    value, and one `load` refuses, since its run[0] is not executable. The requires_env
    rule is read as where an environment can be read; where it can't, see the test of
    the unconditional names."""
    monkeypatch.setattr(timer, "env_checkable", lambda: True)
    exe = tmp_path / "bin" / "verb"
    exe.parent.mkdir()
    exe.write_text("#!/bin/sh\nexit 0\n")
    exe.chmod(0o755)
    write_cache_config(own_roots, f"""
[[timer.subscriber]]
name = "plain"
at = 0
run = ['{exe}']

[[timer.subscriber]]
name = "stamped"
at = -900
requires_env = {{ MOXI_LAUNCHER_REQUEST = "*" }}
run = ['{exe}', "{{session}}"]

[[timer.subscriber]]
name = "valued"
at = 0
requires_env = {{ V = "on" }}
run = ['{exe}']

[[timer.subscriber]]
name = "refused"
at = 0
run = ['{tmp_path / "missing"}']
""")
    return exe


def test_asking_names_what_the_env_meets(subscribed):
    assert api.asking({"MOXI_LAUNCHER_REQUEST": "doctor"}) == ("plain", "stamped")
    assert api.asking({"MOXI_LAUNCHER_REQUEST": "doctor", "V": "on"}) == (
        "plain", "stamped", "valued")
    assert api.asking({"MOXI_LAUNCHER_REQUEST": "", "V": "off"}) == ("plain",)
    assert api.asking({}) == ("plain",)


def test_asking_reads_the_config_as_it_is_now(subscribed, own_roots):
    assert "stamped" in api.asking({"MOXI_LAUNCHER_REQUEST": "x"})
    write_cache_config(own_roots, "")
    assert api.asking({"MOXI_LAUNCHER_REQUEST": "x"}) == ()


def test_asking_gives_the_unconditional_names_where_an_env_cannot_be_read(subscribed,
                                                                           monkeypatch):
    monkeypatch.setattr(timer, "env_checkable", lambda: False)
    assert api.asking({"MOXI_LAUNCHER_REQUEST": "doctor", "V": "on"}) == ("plain",)


def test_asking_starts_no_process_and_writes_no_file(subscribed, monkeypatch, tmp_path):
    def refuse(*a, **k):
        raise AssertionError("asking started a process")

    monkeypatch.setattr(subprocess, "Popen", refuse)
    monkeypatch.setattr(timer, "spawn", refuse)
    monkeypatch.setattr(timer._proc, "spawn", refuse)

    def files():
        return sorted((root, name, os.stat(os.path.join(root, name)).st_mtime_ns)
                      for root, _, names in os.walk(tmp_path) for name in names)

    before = files()
    assert api.asking({"MOXI_LAUNCHER_REQUEST": "doctor"}) == ("plain", "stamped")
    assert files() == before


def test_cache_publishes_the_harnesses_its_watcher_times():
    assert api.TIMED_HARNESSES == ("claude", "opencode")
    assert set(api.TIMED_HARNESSES) <= set(api.HARNESSES)
    assert "TIMED_HARNESSES" in api.__all__


def test_cache_publishes_the_headless_harnesses_its_watcher_times_apart():
    """A launcher that knows only `TIMED_HARNESSES` offers no cache setting on Codex; one
    that knows the second name offers them only where it refuses them in a window."""
    assert api.TIMED_HEADLESS_HARNESSES == ("codex",)
    assert api.TIMED_HARNESSES == ("claude", "opencode")
    assert set(api.TIMED_HEADLESS_HARNESSES) <= set(api.HARNESSES)
    assert not set(api.TIMED_HARNESSES) & set(api.TIMED_HEADLESS_HARNESSES)
    assert "TIMED_HEADLESS_HARNESSES" in api.__all__
    assert module.INTERFACES == frozenset({1, 2}), "the name takes no interface number"


# --- uncovered --------------------------------------------------------------------------------

def put_reading(*, tick_at: float, listed_at: float | None, **more) -> None:
    path = records.reading_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"v": 1, "pid": 7, "tick_at": tick_at, "listed_at": listed_at,
                                "stale_after": 30, **more}))


def test_uncovered_is_the_readings_while_the_watcher_reads():
    now = time.time()
    entry = {"session": "s", "pid": 7, "folder": None}
    put_reading(tick_at=now, listed_at=now, uncovered=[entry])
    assert api.uncovered() == [entry]
    put_reading(tick_at=now, listed_at=now, uncovered=[])
    assert api.uncovered() == []


def test_uncovered_is_none_while_the_watcher_does_not_read():
    """Whether it covers a session isn't known then, which an empty list would hide."""
    assert api.uncovered() is None
    now = time.time()
    entry = {"session": "s", "pid": 7, "folder": None}
    for tick_at, listed_at in ((now, now - 600), (now, None), (now - 600, now - 600)):
        put_reading(tick_at=tick_at, listed_at=listed_at, uncovered=[entry])
        assert api.uncovered() is None
def test_uncovered_fix_and_claude_dir_words_are_cache_s_own_row_s(monkeypatch):
    """Another module's row names some of the entries; it gives cache's words for those."""
    from moxi_cache import health

    home = Path("/home/you").resolve()
    monkeypatch.setattr(core_paths, "home", lambda env=None: home)
    placed = {"session": "a", "pid": 7, "folder": str(home / ".claude-other")}
    unplaced = {"session": "b", "pid": 8, "folder": None}
    assert api.uncovered_fix([]) is None
    assert api.uncovered_fix([placed]) == health.UNLISTED_FIX
    assert api.uncovered_fix([placed, unplaced]) == health.uncovered_fix(
        {records.UNCOVERED: [placed, unplaced]})
    assert api.uncovered_fix([unplaced]).endswith("moxi cache read b")
    assert api.claude_dir_words(placed["folder"]) == f"folder ~{os.sep}.claude-other"
    assert api.claude_dir_words("/elsewhere/.claude") == "folder /elsewhere/.claude"
    assert api.claude_dir_words(None) == "its folder can't be read"


# --- lifetime_s -------------------------------------------------------------------------------

USER_ROW = """
[[lifetime]]
harness = "opencode"
provider = "google"
models = ["gemini-a"]
seconds = 900
anchor = "request-start"
source = "https://example.com/caching"
checked = 2026-10-05
"""


@pytest.mark.parametrize("harness, provider, model, want", [
    ("opencode", "openai", "gpt-6-astra", 1800),
    ("opencode", "anthropic", "any-model", 300),
    ("opencode", "opencode", "big-pickle", 0),
    ("opencode", "google", "gemini-a", None),
    ("opencode", "openai", "another-model", None),
    ("codex", "openai", "gpt-5.6-sol", 5400),
    ("claude", "anthropic", "any-model", None),
    ("pi", "anthropic", "any-model", None),
])
def test_lifetime_s_gives_the_rows_seconds_zero_for_free_and_none_for_no_row(
        harness, provider, model, want):
    assert api.lifetime_s(harness, provider, model) == want
    assert "lifetime_s" in api.__all__


def test_lifetime_s_reads_the_users_own_rows(own_roots):
    write_cache_config(own_roots, USER_ROW)
    assert api.lifetime_s("opencode", "google", "gemini-a") == 900


def test_lifetime_s_raises_for_a_table_that_does_not_load(own_roots):
    write_cache_config(own_roots, USER_ROW.replace("seconds = 900", "seconds = 0"))
    with pytest.raises(ValueError, match="seconds"):
        api.lifetime_s("opencode", "openai", "gpt-6-astra")
