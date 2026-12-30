"""sessions' guard names every setting it reads (`guards.SETTING_KEYS`), and its file of
guards loads with the lowest turns sessions admits, whose loader knows no `SETTING_KEYS`."""

from __future__ import annotations

import importlib.util
from pathlib import Path
from types import SimpleNamespace

from moxi_dev.setting_keys import Sample, check_setting_keys
from moxi_dev.testing import toml_string

from moxi import modules
from moxi.paths import Layout
from moxi_sessions import guards, readguard

turns = modules.load("turns").api

#: The fields of `Guard` in moxi-turns 0.2.11, the first turns on PyPI, older than the
#: lowest sessions admits, and the most a judge's bound may be there (its
#: `guards.max_wait_ms` by default).
FLOOR_FIELDS = ("name", "calls", "who", "match", "match_flags", "judge", "deny", "wants",
                "on_error", "deadline_ms", "switch", "sessions", "doc", "step")
FLOOR_MAX_WAIT_MS = 3000


def config(text: str) -> None:
    path = Layout("sessions").config_file()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def read(path_of, text_of=None, *, tool: str = "Read"):
    """A sample call of `tool` naming `path_of(home)`, with `text_of(home)` as sessions'
    config (none when None)."""
    def make(env):
        readguard.reset()
        home = Path(env["HOME"])
        config(text_of(home) if text_of is not None else "")
        (home / ".claude" / "projects" / "-p").mkdir(parents=True, exist_ok=True)
        value = str(path_of(home))
        tool_input = {"command": value} if tool == "Bash" else {"file_path": value}
        return turns.ToolCall("claude", "s-1", None, tool, "t-1", tool_input,
                              str(home), None, env)
    return make


def transcript(home: Path) -> Path:
    return home / ".claude" / "projects" / "-p" / "a.jsonl"


#: Why each place the guard reads stays out: a place on the user's machine, which
#: another machine has its own of.
PLACE = "a place on the user's machine, which another machine has its own of"


def test_the_guard_names_the_settings_it_reads():
    check_setting_keys("sessions", guards, {
        "transcript-read": [
            Sample("refuse", read(transcript)),
            Sample("pass", read(lambda h: str(h / "notes.md"))),
            Sample("refuse", read(lambda h: f"cat {transcript(h).as_posix()}", tool="Bash")),
            Sample("pass", read(lambda h: f"moxi sessions read s-1 {transcript(h).as_posix()}",
                                tool="Bash")),
            Sample("refuse", read(lambda h: str(h / "old" / "a.jsonl"),
                                  lambda h: f"[claude]\narchives = [{toml_string(h / 'old')}]\n")),
            Sample("refuse", read(lambda h: str(h / "notes.md"),
                                  lambda h: f"cut_list = {toml_string(h / 'gone.json')}\n")),
            Sample("pass", read(lambda h: str(h / "notes.md"),
                                lambda h: "[cowork]\nenabled = true\n")),
            Sample("raise", read(lambda h: str(h / "notes.md"),
                                 lambda h: "[claude]\nunknown = 1\n")),
        ],
    }, left_out={"transcript-read": {
        **dict.fromkeys(("antigravity.sessions", "claude.archives", "claude.projects",
                         "codex.archives", "codex.sessions", "copilot.sessions",
                         "cowork.desktop_dirs",
                         "grok.sessions", "muse.sessions", "opencode.database", "pi.root"),
                        PLACE),
        "cowork.enabled": "it adds Claude Desktop's folders on the user's machine as roots, "
                          "places another machine has its own of",
        "cut_list": "a file on the user's machine: with a cut_list whose file isn't there "
                    "the guard refuses every call that names a path",
    }})


class FloorGuard:
    """A stand-in for moxi-turns 0.2.11's `Guard`: it takes only the fields that release
    knows, as its dataclass does."""

    def __init__(self, name, calls, **fields):
        unknown = sorted(set(fields) - set(FLOOR_FIELDS))
        if unknown:
            raise TypeError(f"Guard() got an unexpected keyword argument {unknown[0]!r}")
        self.name, self.calls, self.fields = name, calls, fields


def test_its_guards_load_with_the_lowest_turns_it_admits(monkeypatch):
    """A stand-in for 0.2.11's loader, which reads `GUARDS` alone and knows no
    `SETTING_KEYS`: the file runs on its `Guard` and gives a tuple of them."""
    real = modules.load

    def floor(name, **kwargs):
        if name == "turns":
            return SimpleNamespace(ok=True, state="present", reason=None,
                                   api=SimpleNamespace(Guard=FloorGuard))
        return real(name, **kwargs)

    monkeypatch.setattr(modules, "load", floor)
    spec = importlib.util.spec_from_file_location("moxi_sessions._floor_guards",
                                                  guards.__file__)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    rows = module.GUARDS
    assert isinstance(rows, tuple) and rows
    assert all(isinstance(g, FloorGuard) for g in rows)
    assert [g.name for g in rows] == [g.name for g in guards.GUARDS]
    assert all(g.fields.get("deadline_ms", 1) <= FLOOR_MAX_WAIT_MS for g in rows)
