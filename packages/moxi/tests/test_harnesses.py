"""The harness table: the shipped rows, the setting's rows joined to them, and the
resolvers for a harness's own folder and the one it reads a person's files from."""

from __future__ import annotations

import os
from pathlib import Path

import pytest

import moxi.config
from moxi import harnesses, paths

HOME = "/users/someone"
NAMES = ["claude", "codex", "copilot", "opencode", "grok", "muse", "antigravity", "pi"]
#: The tool marks the codex row ships, which a setting row's marks join.
CODEX_MARKS = ("CODEX_CI", "CODEX_SESSION_ID", "CODEX_THREAD_ID")


def settings(*rows):
    """Core settings holding `rows` as the `harnesses` setting."""
    return {"harnesses": list(rows)}


def joined(*rows):
    return harnesses.table(settings=settings(*rows))


# -- the shipped rows ------------------------------------------------------------------------

def test_the_shipped_rows_in_order_with_their_facts():
    rows = harnesses.built_in()
    assert list(rows) == NAMES
    assert all(facts.built_in for facts in rows.values())
    claude = rows["claude"]
    assert (claude.display_name, claude.programs, claude.own_dir_env, claude.own_dir,
            claude.tool_marks) == ("Claude Code", ("claude",), "CLAUDE_CONFIG_DIR",
                                   "~/.claude", ("CLAUDECODE",))
    assert [rows[n].display_name for n in NAMES] == [
        "Claude Code", "Codex", "Copilot CLI", "OpenCode", "Grok Build", "Muse Code",
        "Antigravity", "Pi"]
    assert rows["antigravity"].programs == ("agy",)
    pi = rows["pi"]
    assert (pi.programs, pi.own_dir_env, pi.own_dir) == (
        ("pi",), "PI_CODING_AGENT_DIR", "~/.pi/agent")
    assert rows["grok"].own_dir_env == "GROK_HOME"
    assert rows["opencode"].own_dir == ""
    assert {n: rows[n].config_dir for n in NAMES if rows[n].config_dir} == {
        "opencode": "$XDG_CONFIG_HOME/opencode", "muse": "$XDG_CONFIG_HOME/muse",
        "antigravity": "~/.gemini/config"}
    assert {n: rows[n].tool_marks for n in NAMES} == {
        "claude": ("CLAUDECODE",),
        "codex": CODEX_MARKS,
        "opencode": ("OPENCODE", "OPENCODE_PID"),
        "grok": ("GROK_AGENT", "GROK_SESSION_ID"),
        "muse": ("MUSE_SESSION_ID", "MUSE_THREAD_ID", "MUSE_TOOL_USE_ID"),
        "copilot": (),
        "antigravity": (),
        "pi": ("PI_CODING_AGENT", "PI_SESSION_ID", "PI_SESSION_FILE")}


def test_the_default_setting_changes_no_shipped_row():
    rows, lines = harnesses.table(settings=settings(
        {"name": "claude", "skills": "", "agents": ""},
        {"name": "codex", "skills": "", "agents": ""}))
    assert rows == harnesses.built_in() and lines == []


# -- the join --------------------------------------------------------------------------------

def test_a_new_name_adds_a_harness_with_every_key():
    rows, lines = joined({"name": "kilo", "display_name": "Kilo CLI",
                          "programs": ["kilo"], "own_dir_env": "KILO_HOME",
                          "own_dir": "~/.kilo", "tool_marks": ["KILO_RUN"]})
    assert lines == []
    assert list(rows) == [*NAMES, "kilo"]
    assert rows["kilo"] == harnesses.Facts(
        "kilo", "Kilo CLI", ("kilo",), "KILO_HOME", "~/.kilo",
        ("KILO_RUN",), built_in=False)


def test_a_new_row_needs_no_key_but_its_name():
    rows, lines = joined({"name": "mine", "skills": "/x"})
    assert lines == []
    assert rows["mine"] == harnesses.Facts("mine", "mine", (), "", "", ())


def test_a_shipped_name_s_row_may_rename_it_and_add_programs_and_marks():
    rows, lines = joined({"name": "codex", "display_name": "My Codex",
                          "programs": ["codex", "codex-wrap"], "tool_marks": ["CODEX_RUN"]})
    assert lines == []
    codex = rows["codex"]
    assert (codex.display_name, codex.programs, codex.tool_marks) == (
        "My Codex", ("codex", "codex-wrap"), CODEX_MARKS + ("CODEX_RUN",))
    assert codex.built_in and list(rows) == NAMES


def test_a_shipped_name_s_home_variable_and_own_dir_are_not_read():
    rows, lines = joined({"name": "claude", "own_dir_env": "ELSEWHERE",
                          "own_dir": "/elsewhere", "skills": "/s"})
    assert (rows["claude"].own_dir_env, rows["claude"].own_dir) == (
        "CLAUDE_CONFIG_DIR", "~/.claude")
    assert lines == [
        "harnesses row 1 (claude): its own_dir_env is not read, since Claude Code's comes "
        "with Moxi",
        "harnesses row 1 (claude): its own_dir is not read, since Claude Code's comes "
        "with Moxi"]


def test_no_row_sets_config_dir():
    rows, lines = joined({"name": "muse", "config_dir": "/elsewhere"},
                         {"name": "claude", "config_dir": ""},
                         {"name": "kilo", "own_dir": "~/.kilo", "config_dir": "/elsewhere"})
    assert rows["muse"].config_dir == "$XDG_CONFIG_HOME/muse"
    assert (rows["claude"].config_dir, rows["kilo"].config_dir) == ("", "")
    assert lines == ["harnesses row 1 (muse): its config_dir is not read, since Muse "
                     "Code's comes with Moxi"]


def test_an_empty_list_on_a_shipped_name_removes_nothing():
    rows, lines = joined({"name": "claude", "programs": [], "tool_marks": []},
                         {"name": "antigravity", "programs": []})
    assert lines == []
    assert rows == harnesses.built_in()


@pytest.mark.parametrize("key, value", [("programs", ["agy"]), ("programs", ["AGY"]),
                                        ("tool_marks", ["CLAUDECODE"])])
def test_a_row_never_takes_a_program_or_mark_another_shipped_harness_has(key, value):
    name = "claude" if key == "programs" else "codex"
    rows, lines = joined({"name": name, key: [*value, "extra"]},
                         {"name": "kilo", key: value})
    owner = "antigravity" if key == "programs" else "claude"
    what = "program" if key == "programs" else "tool mark"
    assert getattr(rows[name], key)[-1] == "extra"
    assert value[0] not in getattr(rows[name], key)
    assert getattr(rows["kilo"], key) == ()
    assert lines == [
        f"harnesses row 1 ({name}): {what} {value[0]} is {owner}'s, which comes with Moxi, "
        "so it is not read",
        f"harnesses row 2 (kilo): {what} {value[0]} is {owner}'s, which comes with "
        "Moxi, so it is not read"]


def test_a_shipped_row_may_repeat_its_own_program():
    rows, lines = joined({"name": "claude", "programs": ["claude"]})
    assert lines == [] and rows["claude"].programs == ("claude",)


def test_of_two_new_rows_with_one_program_the_table_keeps_both():
    rows, _ = joined({"name": "one", "programs": ["tool"]}, {"name": "two", "programs": ["tool"]})
    assert rows["one"].programs == rows["two"].programs == ("tool",)


# -- rows that are skipped -------------------------------------------------------------------

@pytest.mark.parametrize("row", [
    "not a table", {"name": "Bad Name"}, {"name": ""}, {"skills": "/x"}, {"name": 3}])
def test_a_row_the_placer_skips_is_skipped_whole_and_the_placer_says_so(row):
    rows, lines = joined(row)
    assert rows == harnesses.built_in() and lines == []


def test_a_repeated_name_keeps_the_first_row():
    rows, lines = joined({"name": "mine", "display_name": "First"},
                         {"name": "mine", "display_name": "Second"})
    assert rows["mine"].display_name == "First" and lines == []


BAD = [
    ("display_name", ""), ("display_name", "  "), ("display_name", 3),
    ("programs", "kilo"), ("programs", [""]), ("programs", ["two words"]),
    ("programs", ["bin/kilo"]), ("programs", ["bin\\kilo"]),
    ("programs", ["kilo.exe"]), ("programs", ["kilo.EXE"]), ("programs", [3]),
    ("own_dir_env", "1HOME"), ("own_dir_env", "MY-HOME"), ("own_dir_env", 3),
    ("own_dir", "relative/dir"), ("own_dir", "~other/x"), ("own_dir", 3),
    ("tool_marks", "A_MARK"), ("tool_marks", ["MY-MARK"]), ("tool_marks", [""]),
]
PROBLEM = {
    "display_name": "not a string with words in it",
    "programs": "not a list of bare process names",
    "own_dir_env": "not a variable name",
    "own_dir": "not a ~-relative or absolute path",
    "tool_marks": "not a list of variable names",
}


@pytest.mark.parametrize("key, value", BAD)
def test_a_new_row_with_a_bad_key_is_skipped_with_one_line(key, value):
    rows, lines = joined({"name": "kilo", "programs": ["kilo"], key: value})
    assert "kilo" not in rows
    assert lines == [f"harnesses row 1 is skipped: its {key} is {PROBLEM[key]}"]


@pytest.mark.parametrize("key, value", BAD)
def test_a_shipped_name_s_bad_key_alone_is_not_read(key, value):
    rows, lines = joined({"name": "codex", "display_name": "Mine", "programs": ["cx"],
                          "tool_marks": ["CX"], key: value})
    codex = rows["codex"]
    assert lines[0] == f"harnesses row 1 (codex): its {key} is {PROBLEM[key]}, so it is not read"
    if key != "display_name":
        assert codex.display_name == "Mine"
    if key != "programs":
        assert codex.programs == ("codex", "cx")
    if key != "tool_marks":
        assert codex.tool_marks == CODEX_MARKS + ("CX",)
    assert (codex.own_dir_env, codex.own_dir) == ("CODEX_HOME", "~/.codex")


def test_good_keys_pass():
    rows, lines = joined({"name": "mine", "display_name": "Mine", "programs": ["mine-cli"],
                          "own_dir_env": "_MINE2", "own_dir": "~", "tool_marks": ["a_b"]},
                         {"name": "other", "own_dir": str(Path("/abs").resolve())})
    assert lines == [] and rows["mine"].own_dir == "~" and "other" in rows


# -- reading the setting ---------------------------------------------------------------------

def test_the_table_reads_the_setting_from_the_config_file():
    moxi.config.add_item("moxi", "harnesses", {"name": "kilo", "programs": ["kilo"]},
                         by="test")
    assert harnesses.known()["kilo"].programs == ("kilo",)
    assert harnesses.display_name("kilo") == "kilo"


def test_known_falls_back_to_the_shipped_rows_on_an_unreadable_config():
    config = paths.core().config_file()
    config.parent.mkdir(parents=True, exist_ok=True)
    config.write_text("harnesses = [\n", encoding="utf-8")
    with pytest.raises(moxi.config.ConfigError):
        harnesses.table()
    assert harnesses.known() == harnesses.built_in()
    assert harnesses.display_name("grok") == "Grok Build"


def test_display_name_gives_a_name_no_row_has_as_itself():
    assert harnesses.display_name("nobody") == "nobody"
    assert harnesses.display_name("claude") == "Claude Code"


# -- own_dir ---------------------------------------------------------------------------------

def linux(**extra):
    return dict(HOME=HOME, **extra)


@pytest.mark.parametrize("value", [None, ""])
def test_own_dir_unset_or_empty_is_the_default_under_the_env_s_home(value, monkeypatch):
    monkeypatch.setattr(paths, "_WINDOWS", False)
    given = linux() if value is None else linux(CODEX_HOME=value, GROK_HOME=value)
    assert harnesses.own_dir("codex", given) == Path(HOME, ".codex")
    assert harnesses.own_dir("grok", given) == Path(HOME, ".grok")
    assert harnesses.own_dir("claude", given) == paths.claude_home(given)


def test_own_dir_takes_the_variable_s_value():
    assert harnesses.own_dir("codex", linux(CODEX_HOME="/x/cx")) == Path("/x/cx")
    assert harnesses.own_dir("opencode", linux(OPENCODE_CONFIG_DIR="/x/oc")) == Path("/x/oc")
    assert harnesses.own_dir("pi", linux(PI_CODING_AGENT_DIR="/x/pi")) == Path("/x/pi")


@pytest.mark.parametrize("value", [None, ""])
def test_pi_s_own_dir_unset_or_empty_is_its_agent_dir_under_the_home(value, monkeypatch):
    monkeypatch.setattr(paths, "_WINDOWS", False)
    given = linux() if value is None else linux(PI_CODING_AGENT_DIR=value)
    assert harnesses.own_dir("pi", given) == Path(HOME, ".pi", "agent")


@pytest.mark.parametrize("value, under", [("~", ""), ("~/cx", "cx")])
def test_own_dir_places_a_tilde_by_the_env_s_home(value, under, monkeypatch):
    monkeypatch.setattr(paths, "_WINDOWS", False)
    assert str(paths.home()) != HOME  # the process's own home is the fence's
    assert harnesses.own_dir("codex", linux(CODEX_HOME=value)) == Path(HOME, under)


def test_own_dir_is_none_without_a_variable_value_or_a_default():
    assert harnesses.own_dir("opencode", linux()) is None
    assert harnesses.own_dir("muse", linux()) is None
    assert harnesses.own_dir("nobody", linux()) is None


def test_antigravity_s_own_dir_is_under_the_home(monkeypatch):
    monkeypatch.setattr(paths, "_WINDOWS", False)
    assert harnesses.own_dir("antigravity", linux()) == Path(
        HOME, ".gemini", "antigravity-cli")


def test_own_dir_on_macos(monkeypatch):
    monkeypatch.setattr(paths, "_WINDOWS", False)
    mac = dict(HOME="/Users/someone")
    assert harnesses.own_dir("codex", mac) == Path("/Users/someone/.codex")


def test_own_dir_on_windows_reads_the_profile_without_home(monkeypatch):
    monkeypatch.setattr(paths, "_WINDOWS", True)
    profile = "C:\\Users\\someone"
    win = {"USERPROFILE": profile}
    assert harnesses.own_dir("codex", win) == Path(profile + "/.codex")
    assert harnesses.own_dir("codex", {**win, "CODEX_HOME": "~\\cx"}) == Path(profile + "\\cx")
    assert harnesses.own_dir("codex", {**win, "CODEX_HOME": ""}) == Path(profile + "/.codex")
    assert paths.claude_home(win) == Path(profile + "/.claude")
    assert harnesses.own_dir("pi", win) == Path(profile + "/.pi/agent")


def test_own_dir_raises_when_nothing_places_the_home(monkeypatch):
    monkeypatch.setattr(paths, "_WINDOWS", False)
    monkeypatch.setattr(paths, "_account_home", lambda: None)
    with pytest.raises(LookupError):
        harnesses.own_dir("codex", {})
    assert harnesses.own_dir("codex", {"CODEX_HOME": "/x"}) == Path("/x")


def test_a_home_that_ends_in_a_separator_makes_no_double_separator(monkeypatch):
    monkeypatch.setattr(paths, "_WINDOWS", False)
    assert harnesses.own_dir("codex", dict(HOME="/")) == Path("/", ".codex")


def test_own_dir_of_a_configured_row_reads_the_setting():
    moxi.config.add_item("moxi", "harnesses", {"name": "kilo", "own_dir_env": "KILO_HOME",
                                               "own_dir": "~/.kilo"}, by="test")
    given = {**os.environ, **dict(HOME=HOME, USERPROFILE=HOME)}
    given.pop("KILO_HOME", None)
    assert harnesses.own_dir("kilo", given) == Path(HOME, ".kilo")
    assert harnesses.own_dir("kilo", {**given, "KILO_HOME": "/c"}) == Path("/c")


def test_a_shipped_name_s_own_dir_reads_no_config(monkeypatch):
    def refuse(*args, **kwargs):
        raise AssertionError("read the config")

    monkeypatch.setattr(harnesses, "known", refuse)
    monkeypatch.setattr(harnesses, "table", refuse)
    monkeypatch.setattr(paths, "_WINDOWS", False)
    assert harnesses.own_dir("codex", linux()) == Path(HOME, ".codex")


# -- config_dir ------------------------------------------------------------------------------

def test_config_dir_is_the_own_dir_where_the_row_names_none():
    moved = linux(CLAUDE_CONFIG_DIR="/x/cl", CODEX_HOME="", XDG_CONFIG_HOME="/x/config")
    assert harnesses.config_dir("claude", moved) == Path("/x/cl")
    for name in ("codex", "copilot", "grok", "pi"):
        assert harnesses.config_dir(name, moved) == harnesses.own_dir(name, moved)
        assert harnesses.config_dir(name, moved) is not None


@pytest.mark.parametrize("windows", [False, True])
@pytest.mark.parametrize("name", ["muse", "opencode"])
def test_config_dir_follows_xdg_config_home_else_dot_config(name, windows, monkeypatch):
    monkeypatch.setattr(paths, "_WINDOWS", windows)
    given = {"USERPROFILE": HOME, "HOME": "/not/this"} if windows else linux()
    given["OPENCODE_CONFIG_DIR"] = "/x/oc"  # moves OpenCode's own folder alone
    assert harnesses.config_dir(name, given) == Path(HOME, ".config", name)
    assert harnesses.config_dir(name, {**given, "XDG_CONFIG_HOME": ""}) == Path(
        HOME, ".config", name)
    assert harnesses.config_dir(name, {**given, "XDG_CONFIG_HOME": "/x/config"}) == Path(
        "/x/config", name)


def test_config_dir_of_antigravity_is_under_the_env_s_home():
    given = linux(XDG_CONFIG_HOME="/x/config", USERPROFILE=HOME)
    assert harnesses.config_dir("antigravity", given) == Path(HOME, ".gemini", "config")


def test_config_dir_of_a_row_of_the_setting_is_its_own_dir():
    moxi.config.add_item("moxi", "harnesses", {"name": "kilo", "own_dir": "~/.kilo"},
                         by="test")
    given = {**os.environ, **dict(HOME=HOME, USERPROFILE=HOME)}
    assert harnesses.config_dir("kilo", given) == Path(HOME, ".kilo")
    assert harnesses.config_dir("nobody", given) is None


def test_config_dir_raises_when_nothing_places_the_home(monkeypatch):
    monkeypatch.setattr(paths, "_WINDOWS", False)
    monkeypatch.setattr(paths, "_account_home", lambda: None)
    for name in ("antigravity", "muse", "codex"):
        with pytest.raises(LookupError):
            harnesses.config_dir(name, {})
    assert harnesses.config_dir("muse", {"XDG_CONFIG_HOME": "/x"}) == Path("/x/muse")
