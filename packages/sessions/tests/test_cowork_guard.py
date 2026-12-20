"""Transcript-read guard coverage of Cowork roots and per-harness refusal text."""

from __future__ import annotations

import builtins
import os
from types import SimpleNamespace

from moxi_sessions import readguard

CW_ROOT = ("C:/Users/alex/AppData/Roaming/Claude/local-agent-mode-sessions"
           if os.name == "nt" else "/home/alex/.config/Claude/local-agent-mode-sessions")
SESSION_DIR = f"{CW_ROOT}/org-1/user-1/local_0190abc"
DITTO_DIR = f"{CW_ROOT}/org-1/user-1/agent/local_ditto_u1"


def _call(tool: str, tool_input: dict, *, cwd: str | None = None,
          home: str | None = None, harness: str = "claude"):
    cwd = cwd or ("C:/work/app" if os.name == "nt" else "/work/app")
    home = home or ("C:/Users/alex" if os.name == "nt" else "/home/alex")
    return SimpleNamespace(
        tool=tool,
        input=tool_input,
        cwd=cwd,
        harness=harness,
        env={"HOME": home},
    )


def _decide(tool: str, tool_input: dict, *, roots=(), cowork_roots=(("claude", CW_ROOT),)):
    return readguard.decide(
        _call(tool, tool_input),
        roots=roots,
        archives=(),
        cowork_roots=cowork_roots,
    )


def test_covered_cowork_paths_are_refused_for_every_tool():
    covered = [
        f"{SESSION_DIR}/audit.jsonl",
        f"{SESSION_DIR}/.claude/projects/proj/sess.jsonl",
        f"{SESSION_DIR}/.claude/projects",
        f"{DITTO_DIR}/audit.jsonl",
        f"{DITTO_DIR}/.claude/projects/p/s.jsonl",
    ]
    for path in covered:
        assert _decide("Read", {"file_path": path}) is not None, f"Read {path}"
        assert _decide("Grep", {"pattern": "x", "path": path}) is not None, f"Grep {path}"
        assert _decide("Glob", {"pattern": "*", "path": path}) is not None, f"Glob {path}"
        assert _decide("Bash", {"command": f"cat {path}"}) is not None, f"Bash {path}"


def test_dirs_that_may_hold_covered_paths_refuse_grep_glob_bash_but_pass_read():
    # Root itself, org/user/agent folders above session folders, session folder, .claude
    may_hold = [
        CW_ROOT,
        f"{CW_ROOT}/org-1",
        f"{CW_ROOT}/org-1/user-1",
        f"{CW_ROOT}/org-1/user-1/agent",
        SESSION_DIR,
        f"{SESSION_DIR}/.claude",
        DITTO_DIR,
        f"{DITTO_DIR}/.claude",
    ]
    for path in may_hold:
        assert _decide("Grep", {"pattern": "x", "path": path}) is not None, f"Grep {path}"
        assert _decide("Glob", {"pattern": "**/audit.jsonl", "path": path}) is not None, f"Glob {path}"
        assert _decide("Bash", {"command": f"ls {path}"}) is not None, f"Bash {path}"
        assert _decide("Read", {"file_path": path}) is None, f"Read {path}"

    # Glob and shell wildcard patterns rooted at CW_ROOT
    assert _decide("Glob", {"pattern": f"{CW_ROOT}/**/audit.jsonl"}) is not None
    assert _decide("Bash", {"command": f"cat {CW_ROOT}/*/*/local_*/audit.jsonl"}) is not None


def test_non_covered_cowork_files_and_outputs_pass():
    # Read of metadata, skills-plugin, outputs, uploads, agent/memory passes
    for path in (
        f"{CW_ROOT}/org-1/user-1/local_0190abc.json",
        f"{CW_ROOT}/skills-plugin/u/o/plugin.json",
        f"{CW_ROOT}/org-1/user-1/agent/memory/note.md",
        f"{SESSION_DIR}/outputs/report.md",
        f"{SESSION_DIR}/uploads/brief.txt",
        f"{SESSION_DIR}/.claude/settings.json",
    ):
        assert _decide("Read", {"file_path": path}) is None, f"Read {path}"

    # Inside a session folder: outputs, uploads and .claude's other folders pass EVERY tool
    for safe_dir in (
        f"{SESSION_DIR}/outputs",
        f"{SESSION_DIR}/uploads",
        f"{SESSION_DIR}/.claude/plugins",
    ):
        assert _decide("Grep", {"pattern": "x", "path": safe_dir}) is None, f"Grep {safe_dir}"
        assert _decide("Glob", {"pattern": "**/*", "path": safe_dir}) is None, f"Glob {safe_dir}"
        assert _decide("Bash", {"command": f"cat {safe_dir}/file.txt"}) is None, f"Bash {safe_dir}"


def test_local_json_metadata_is_not_a_session_dir():
    meta = f"{CW_ROOT}/org-1/user-1/local_0190abc.json"
    assert _decide("Read", {"file_path": meta}) is None


def test_judging_cowork_paths_never_touches_desktop_dir(monkeypatch):
    real_open = builtins.open
    real_scandir = os.scandir
    real_stat = os.stat
    real_lstat = os.lstat

    def guard(real):
        def wrapped(path, *args, **kw):
            text = os.fspath(path) if isinstance(path, (str, bytes, os.PathLike)) else ""
            if isinstance(text, bytes):
                text = text.decode("utf-8", "replace")
            assert CW_ROOT not in text, f"Desktop folder touched: {text}"
            return real(path, *args, **kw)
        return wrapped

    monkeypatch.setattr(builtins, "open", guard(real_open))
    monkeypatch.setattr(os, "scandir", guard(real_scandir))
    monkeypatch.setattr(os, "stat", guard(real_stat))
    monkeypatch.setattr(os, "lstat", guard(real_lstat))

    assert _decide("Read", {"file_path": f"{SESSION_DIR}/audit.jsonl"}) is not None
    assert _decide("Read", {"file_path": f"{SESSION_DIR}/outputs/a.txt"}) is None
    assert _decide("Grep", {"pattern": "x", "path": f"{SESSION_DIR}/outputs"}) is None


def test_refusal_names_matched_harness_flag():
    claude_msg = _decide("Read", {"file_path": f"{SESSION_DIR}/audit.jsonl"})
    assert claude_msg is not None
    assert "`moxi sessions read <session>`" in claude_msg
    assert "--harness claude" not in claude_msg

    codex_root = ("C:/Users/alex/.codex/sessions" if os.name == "nt"
                  else "/home/alex/.codex/sessions")
    codex_msg = _decide("Read", {"file_path": f"{codex_root}/r.jsonl"},
                        roots=(("codex", codex_root),), cowork_roots=())
    assert codex_msg is not None and "--harness codex" in codex_msg

    chat_root = ("C:/Users/alex/AppData/Local/moxi/sessions/uploads/chat"
                 if os.name == "nt" else "/home/alex/.local/share/moxi/sessions/uploads/chat")
    chat_msg = _decide("Read", {"file_path": f"{chat_root}/c.jsonl"},
                       roots=(("chat", chat_root),),
                       cowork_roots=())
    assert chat_msg is not None and "--harness chat" in chat_msg
