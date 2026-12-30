"""The announcement and the interfaces, as other modules reach them through `moxi.modules`."""

from __future__ import annotations

import importlib
import inspect
import subprocess
import sys
from importlib import metadata

import pytest

from conftest import write_config

from moxi import modules
from moxi.config import Schema
from moxi_sessions import api, module

CLAUDE_NAMES = {"parse_line", "iter_entries", "stream_entries", "parse_timestamp",
                "MALFORMED", "SAFE_ID_RE", "MISS"}
CODEX_NAMES = {"TOP_KINDS", "EVENT_KINDS", "RESPONSE_KINDS", "META_KEYS", "HISTORY_MODES",
               "CHECKED_VERSIONS"}


def test_the_announcement_offers_interfaces_2_to_23():
    assert module.INTERFACES == frozenset({2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16, 17, 18, 19, 20,
                                           21, 22, 23})
    assert module.API == "moxi_sessions.api"
    assert module.CLI == "moxi_sessions.cli:main"
    assert module.SETTINGS == "settings.toml"
    assert module.SETUP == "moxi_sessions.setup:setup"
    target, _, name = module.SETUP.partition(":")
    assert callable(getattr(importlib.import_module(target), name))
    assert set(module.OPTIONAL) == {"ui", "secrets", "turns", "projects", "connector",
                                    "comms"}
    assert module.RESERVED_NAMES == ["sessions"]
    assert module.GATED == {} and module.INTERNAL_ENV == {}


def test_the_announcement_declares_its_doctor_its_stores_and_the_cloud_timer():
    assert module.ANNOUNCES == 6
    assert module.STORES == {
        "descriptions": {"root": "state", "path": "descriptions.db", "kind": "sqlite",
                         "private": True, "retention": "keep", "rebuildable": False,
                         "lazy": True},
        "older-sessions": {"root": "state", "path": "archived.db", "kind": "sqlite",
                           "private": True, "retention": "keep", "rebuildable": True,
                           "lazy": True},
        "shell-tails": {"root": "state", "path": "shell-tails.jsonl", "kind": "jsonl",
                        "private": True, "retention": "8M", "rebuildable": False,
                        "lazy": True},
        "uploads": {"root": "data", "path": "uploads", "kind": "dir", "private": True,
                    "retention": "keep", "rebuildable": False, "lazy": True},
        "uploads-record": {"root": "state", "path": "uploads.json", "kind": "file",
                           "private": True, "retention": "keep", "rebuildable": False,
                           "lazy": True},
        "cloud": {"root": "data", "path": "cloud", "kind": "dir", "private": True,
                  "retention": "keep", "rebuildable": False, "lazy": True},
        "cloud-list": {"root": "state", "path": "cloud.json", "kind": "file",
                       "private": True, "retention": "keep", "rebuildable": False,
                       "lazy": True},
        "cloud-stop": {"root": "state", "path": "cloud-stop.json", "kind": "file",
                       "private": True, "retention": "keep", "rebuildable": False,
                       "lazy": True}}
    assert module.TIMERS == {"cloud": {
        "command": "moxi-sessions-cloud", "args": ["--due"], "every": "5m",
        "switch": "cloud.enabled",
        "title": "Cloud sessions pull",
        "purpose": "Copies the transcripts of your cloud Claude Code sessions onto this "
                   "machine every five minutes.",
        "doc": "pull the transcripts of the due cloud Claude Code sessions into the store"}}
    assert metadata.entry_points(group="console_scripts", name="moxi-sessions-cloud")
    assert module.CONFIG_CHECK == "moxi_sessions.settings:check_text"
    assert set(module.QUESTIONS) == {"guard.transcript_read", "cowork.enabled",
                                     "cloud.enabled"}
    for spec in (module.DOCTOR, module.CONFIG_CHECK):
        target, _, name = spec.partition(":")
        assert callable(getattr(importlib.import_module(target), name))
    assert module.DOCTOR == "moxi_sessions.doctor:rows"
    for name in ("DAEMONS", "HEALTH", "BUDGETS"):
        assert not hasattr(module, name)


def test_the_announcement_gives_the_short_line_and_the_timers_words():
    from moxi import units

    assert module.SHORT_SUMMARY == "reads each harness's session records"
    timer = module.TIMERS["cloud"]
    assert modules.words_schema_problem("TIMERS['cloud']", "timer", timer,
                                        module.ANNOUNCES) is None
    assert "needed_by" not in timer
    # The words ride along: no unit file and no digest changes with them.
    bare = {k: v for k, v in timer.items() if k not in ("title", "purpose")}
    assert units.digest(timer) == units.digest(bare)
    found = modules.load("sessions")
    assert found.ok and found.announces == 6


def test_the_package_is_version_0_2():
    assert metadata.version("moxi-sessions").startswith("0.2.")


def test_load_finds_the_module_and_its_api():
    modules.reset()
    found = modules.load("sessions", interface=2)
    assert found.ok, found
    assert found.api is api
    assert modules.load("sessions", interface=3).ok
    assert modules.load("sessions", interface=4).ok
    assert not modules.load("sessions", interface=1).ok
    assert modules.load("sessions", interface=5).ok
    assert modules.load("sessions", interface=6).ok
    assert modules.load("sessions", interface=7).ok
    assert modules.load("sessions", interface=8).ok
    assert modules.load("sessions", interface=10).ok
    assert modules.load("sessions", interface=11).ok
    assert modules.load("sessions", interface=12).ok
    assert modules.load("sessions", interface=13).ok
    assert modules.load("sessions", interface=14).ok
    assert modules.load("sessions", interface=15).ok
    assert modules.load("sessions", interface=16).ok
    assert modules.load("sessions", interface=17).ok
    assert modules.load("sessions", interface=18).ok
    assert modules.load("sessions", interface=19).ok
    assert modules.load("sessions", interface=20).ok
    assert modules.load("sessions", interface=21).ok
    assert modules.load("sessions", interface=22).ok
    assert modules.load("sessions", interface=23).ok
    assert not modules.load("sessions", interface=24).ok


def test_interface_23_adds_chat():
    from moxi_sessions import chat, formats, shape

    found = modules.load("sessions", interface=23)
    assert found.api.HARNESSES == shape.HARNESSES and "chat" in found.api.HARNESSES
    assert found.api.ChatSession is formats.ChatSession
    assert found.api.chat is chat
    assert found.api.chat.valid_key("claude:meeting")


def test_interface_22_adds_a_sessions_description():
    from moxi_sessions import descriptions

    assert {"save_description", "descriptions"} <= set(api.__all__)
    assert api.save_description is descriptions.save_description
    assert api.descriptions is descriptions.descriptions
    assert list(inspect.signature(api.save_description).parameters) == [
        "harness", "session_id", "text"]
    parameters = inspect.signature(api.descriptions).parameters
    assert list(parameters) == ["keys", "timeout_s"]
    assert parameters["timeout_s"].kind is inspect.Parameter.KEYWORD_ONLY


def test_interface_16_adds_uploads():
    from moxi_sessions import formats, uploads

    assert api.upload_files is uploads.upload_files
    assert api.uploads is uploads.uploads
    assert api.remove_upload is uploads.remove_upload
    assert api.formats is formats.formats
    assert (api.FORMATS_GROUP, api.STORED_GROUP) == ("moxi.sessions.formats",
                                                    "moxi.sessions.stored")
    for name in ("Member", "Pick", "FileSession", "OpenCodeSession", "MemberSession",
                 "UploadResult", "StoredSession"):
        assert getattr(api, name) is not None
    assert [f.name for f in api.formats()][:3] == ["claude-code", "codex", "opencode-export"]


def test_interface_3_adds_retention():
    from moxi_sessions import retention
    assert {"retention", "Retention"} <= set(api.__all__)
    assert api.retention is retention.retention and api.Retention is retention.Retention
    assert list(inspect.signature(api.retention).parameters) == ["env"]


def test_interface_8_adds_skill_loads_and_their_version():
    from moxi_sessions import shape
    assert api.SkillLoad is shape.SkillLoad
    assert api.SKILL_LOAD_VERSION == shape.SKILL_LOAD_VERSION == 1


def test_interface_9_adds_turn_end():
    from moxi_sessions import turnend
    assert {"turn_end", "TurnEnd"} <= set(api.__all__)
    assert api.turn_end is turnend.turn_end and api.TurnEnd is turnend.TurnEnd


def test_interface_11_adds_the_muse_builder_and_checked_versions():
    from moxi_sessions import muse
    from moxi_sessions import testing

    assert api.muse is muse
    assert api.muse.CHECKED_VERSIONS == ("1.4.25",)
    assert api.testing.MuseSession is testing.MuseSession


def test_interface_12_adds_the_cut_list():
    from moxi_sessions import cutlist

    names = {"make_cut_list", "CutListMade", "find_markers", "MarkerHits", "MarkerHit"}
    assert names <= set(api.__all__)
    for name in names:
        assert getattr(api, name) is getattr(cutlist, name), name
    assert list(inspect.signature(api.make_cut_list).parameters) == [
        "at", "dest", "exclude_sessions", "session_cuts", "harnesses"]
    assert list(inspect.signature(api.find_markers).parameters) == [
        "at", "markers", "harnesses"]


def test_interface_17_adds_the_cut_lists_check():
    from moxi_sessions import cutlist

    assert {"check_cut_list", "CutListCheck"} <= set(api.__all__)
    assert api.check_cut_list is cutlist.check_cut_list
    assert api.CutListCheck is cutlist.CutListCheck
    assert list(inspect.signature(api.check_cut_list).parameters) == ["path"]


def test_interface_19_adds_the_reads_of_a_subagents_end_and_its_plugin_mark():
    from moxi_sessions import catalog, find

    assert {"ended_tasks", "ended_subagent"} <= set(api.__all__)
    assert api.ended_tasks is catalog.ended_tasks
    assert api.ended_subagent is catalog.ended_subagent
    assert list(inspect.signature(api.ended_tasks).parameters) == ["text"]
    assert list(inspect.signature(api.ended_subagent).parameters) == ["tool_response"]
    assert api.Subagent is find.Subagent
    assert find.Subagent.__dataclass_fields__["plugin_steered"].default is None


def test_interface_14_adds_the_strict_reading_to_interface_12s_named_under():
    from moxi_sessions import pathcut, readguard, strictread

    assert {"named_under", "changed_env", "find_loopback"} <= set(api.__all__)
    assert api.named_under is readguard.named_under
    assert api.changed_env is strictread.changed_env
    assert api.find_loopback is pathcut.find_loopback
    parameters = inspect.signature(api.named_under).parameters
    assert list(parameters) == ["call", "roots", "reach", "escapes",
                                "exceptions", "strict"]
    # Left out, the two it adds keep the call a caller of interface 12 makes.
    assert parameters["exceptions"].default is None and parameters["strict"].default is False
    assert list(inspect.signature(api.changed_env).parameters) == ["call", "names"]
    assert list(inspect.signature(api.find_loopback).parameters) == ["text"]


def test_interface_18_adds_the_cloud_sessions_list():
    from moxi_sessions import cloud, cloudpull
    assert {"cloud_add", "cloud_sessions", "cloud_pull", "CloudRefused"} <= set(api.__all__)
    assert api.cloud_add is cloud.cloud_add
    assert api.cloud_sessions is cloud.cloud_sessions
    assert api.cloud_pull is cloudpull.cloud_pull
    assert api.CloudRefused is cloud.Refused
    assert list(inspect.signature(api.cloud_add).parameters)[:2] == ["session", "source"]
    assert (inspect.signature(api.cloud_add).parameters["source"].kind
            is inspect.Parameter.KEYWORD_ONLY)
    assert list(inspect.signature(api.cloud_pull).parameters)[:1] == ["session"]


def test_interface_8_holds_pis_session_file_reader():
    import moxi_sessions.pi

    assert "pi" in api.__all__
    assert api.pi is moxi_sessions.pi
def test_interface_9_adds_the_cloud_sessions_list():
    from moxi_sessions import cloud, cloudpull
    assert {"cloud_add", "cloud_sessions", "cloud_pull", "CloudRefused"} <= set(api.__all__)
    assert api.cloud_add is cloud.cloud_add
    assert api.cloud_sessions is cloud.cloud_sessions
    assert api.cloud_pull is cloudpull.cloud_pull
    assert api.CloudRefused is cloud.Refused
    assert list(inspect.signature(api.cloud_add).parameters)[:2] == ["session", "source"]
    assert (inspect.signature(api.cloud_add).parameters["source"].kind
            is inspect.Parameter.KEYWORD_ONLY)
    assert list(inspect.signature(api.cloud_pull).parameters)[:1] == ["session"]


LIST_READS = ("sessions_list", "sessions_more", "sessions_newest", "session_dirs",
              "session_opened")


def test_interface_4_adds_the_lists_reads_and_nothing_they_are_built_from():
    from moxi_sessions import lists

    before = {"find", "sources", "subagents", "window", "retention", "Retention"}
    assert before | set(LIST_READS) <= set(api.__all__)
    for name in ("Catalog", "list_recent_s", "catalog", "lists"):
        assert name not in api.__all__ and not hasattr(api, name), name
    for name in LIST_READS:
        read = getattr(api, name)
        assert read is getattr(lists, name)
        parameters = inspect.signature(read).parameters
        assert "cat" not in parameters, name
        assert all(p.kind is inspect.Parameter.KEYWORD_ONLY for p in parameters.values())
        if "recent_s" in parameters:
            assert parameters["recent_s"].default is None, name
    assert list(inspect.signature(api.sessions_list).parameters) == [
        "recent_s", "now", "harness", "since", "until", "work_dir", "find"]
    assert list(inspect.signature(api.session_opened).parameters) == [
        "harness", "session", "recent_s", "now"]
    assert "recent_s" not in inspect.signature(api.session_dirs).parameters


def test_the_list_answers_through_the_api_over_the_roots_the_process_names(
        tmp_path, monkeypatch, own_config):
    from moxi_sessions import catalog

    claude_home, codex_home, data = (tmp_path / name for name in ("claude", "codex",
                                                                  "data"))
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(claude_home))
    monkeypatch.setenv("CODEX_HOME", str(codex_home))
    monkeypatch.setenv("XDG_DATA_HOME", str(data))
    t = api.testing.ClaudeTranscript(claude_home / "projects", cwd="/work/proj-a")
    t.user("Do the thing.", origin="human")
    t.assistant("Done.")
    t.write()
    catalog.reset()
    try:
        answer = api.sessions_list()
        row = answer["groups"][0]["rows"][0]
        newest = api.sessions_newest(now=answer["now"])
        more = api.sessions_more(group="recent", now=answer["now"])
        session_dirs = api.session_dirs()
        opened = api.session_opened(harness="claude", session=row["session"],
                                    now=answer["now"])
        write_config(own_config, "[list]\nrecent_s = 0\n")
        by_setting = api.sessions_list(now=answer["now"] + 60)
        by_caller = api.sessions_list(now=answer["now"] + 60, recent_s=3600)
    finally:
        catalog.reset()

    assert (answer["all"], answer["total"]) == (1, 1)
    assert answer["harnesses"] == [{"harness": "claude", "count": 1}]
    assert answer["groups"][0]["key"] == "recent" and row["folder"] == "/work/proj-a"
    assert row["recent"] is True                  # the setting's hour
    assert newest["rows"] == [row] and more["rows"] == [row]
    assert session_dirs["folders"][0]["folder"] == "/work/proj-a"
    assert opened["reply"]["text"] == "Done."
    assert by_setting["groups"][0]["count"] == 0  # no session is recent at 0 seconds
    assert by_caller["groups"][0]["count"] == 1


def test_the_schema_holds_the_roots_the_guards_switch_and_escapes_and_the_recent_time():
    schema = Schema.from_resource("moxi_sessions", "settings.toml")
    assert list(schema.keys) == ["claude.projects", "claude.account_dirs",
                                 "claude.archives", "codex.sessions", "codex.archives",
                                 "opencode.database", "muse.sessions", "grok.sessions",
                                 "antigravity.sessions", "pi.root", "copilot.sessions",
                                 "archives.answer_wait_s", "guard.transcript_read",
                                 "guard.transcript_read_escapes", "list.recent_s",
                                 "cowork.enabled", "cowork.desktop_dirs",
                                 "cloud.enabled", "cloud.settle_days", "cloud.pull_wait_s",
                                 "cloud.keep_days",
                                 "uploads.max_file_mib", "uploads.max_read_mib",
                                 "cut_list"]
    assert {name: (schema.keys[name].type, schema.keys[name].default)
            for name in schema.keys if name.startswith("cloud.")} == {
        "cloud.enabled": ("bool", False), "cloud.settle_days": ("int", 7),
        "cloud.pull_wait_s": ("int", 120), "cloud.keep_days": ("int", 0)}
    account_dirs = schema.keys["claude.account_dirs"]
    assert account_dirs.retired == "move these folders to the core accounts list"
    assert account_dirs.left_out is True
    key = schema.keys["cut_list"]
    assert (key.type, key.default, key.read, key.env) == ("path", "", "use", None)
    for name in ("claude.archives", "codex.archives"):
        key = schema.keys[name]
        assert (key.type, key.items, key.default, key.read) == ("list", "str", [], "use")
    key = schema.keys["archives.answer_wait_s"]
    assert (key.type, key.default, key.read, key.env) == ("float", 5.0, "use", None)
    key = schema.keys["list.recent_s"]
    assert (key.type, key.default, key.read, key.env) == ("int", 3600, "use", None)
    for name in ("claude.projects", "codex.sessions", "opencode.database", "muse.sessions",
                 "grok.sessions", "antigravity.sessions", "pi.root", "copilot.sessions"):
        key = schema.keys[name]
        assert (key.type, key.default, key.read, key.env) == ("path", "", "use", None)
    key = schema.keys["guard.transcript_read"]
    assert (key.type, key.default, key.read, key.env) == ("bool", False, "use", None)
    key = schema.keys["guard.transcript_read_escapes"]
    assert (key.type, key.items, key.read, key.env) == ("list", "str", "use", None)
    assert list(key.default) == ["sessions"]


READ_NAMES = {"records", "records_back", "last_request", "records_since", "window", "Read",
              "Back", "LastRequest", "Batch", "Window", "CURSOR_VERSION", "BLOCK",
              "BACK_LIMIT", "WINDOW_LIMIT"}
SHAPE_NAMES = {"SHAPE", "UNKNOWN", "known", "Record", "Request", "Message", "ToolCall",
               "ToolResult", "Marker", "MARKERS", "LimitWindow", "Limits", "Malformed",
               "Other", "KINDS", "to_json", "from_json", "document"}


def test_interface_2_reads_and_holds_the_shape():
    from moxi_sessions import read, shape
    assert READ_NAMES | SHAPE_NAMES | {"opencode"} <= set(api.__all__)
    assert len(api.__all__) == len(set(api.__all__))
    for name in READ_NAMES:
        assert getattr(api, name) is getattr(read, name), name
    for name in SHAPE_NAMES:
        assert getattr(api, name) is getattr(shape, name), name
    assert api.SHAPE == 1
    assert set(api.KINDS) == {"request", "message", "tool_call", "tool_result", "marker",
                              "limits", "hook", "malformed", "other", "skill_load", "unmapped"}
    sig = inspect.signature(api.records_since)
    assert list(sig.parameters)[:4] == ["source", "cursor", "kinds", "max_bytes"]
    assert list(inspect.signature(api.last_request).parameters)[:3] == [
        "source", "synthetic", "limit"]
    assert list(inspect.signature(api.window).parameters)[:4] == [
        "source", "turns", "before", "limit"]


def test_the_api_lists_every_name_and_refuses_others():
    assert set(api.__all__) <= set(dir(api))
    with pytest.raises(AttributeError):
        api.no_such_name  # noqa: B018
    from moxi_sessions.api import Source, records  # noqa: F401  (resolves through import)


def test_importing_the_api_imports_none_of_its_names(tmp_path):
    probe = (
        "import sys\n"
        "import moxi_sessions.api as api\n"
        "print(sorted(m for m in sys.modules if m.startswith('moxi_sessions')))\n"
        "api.records, api.find, api.SHAPE\n"
        "print('sqlite3' in sys.modules)\n"
        "api.opencode.Snapshot\n"
        "print('sqlite3' in sys.modules)\n")
    out = subprocess.run([sys.executable, "-c", probe], capture_output=True, text=True,
                         cwd=tmp_path, check=True).stdout.splitlines()
    assert out == ["['moxi_sessions', 'moxi_sessions.api']", "False", "False"]


def test_the_builders_are_reached_through_the_api():
    """Another module's tests import only sessions' API module, so the builders are a name
    on it; importing the API alone loads none of them (the test above)."""
    from moxi_sessions import testing
    assert "testing" in api.__all__
    assert api.testing is testing
    assert {"ClaudeTranscript", "CodexRollout", "OpenCodeDb"} <= set(dir(api.testing))
