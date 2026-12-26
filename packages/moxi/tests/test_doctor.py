"""moxi.doctor's light half: Row, record and clear."""

from __future__ import annotations

import json
import os
import stat
import subprocess
import sys
import textwrap

import pytest

from moxi import doctor


@pytest.fixture(autouse=True)
def home(tmp_path, monkeypatch):
    """Every root under the test's tmp: no real home, no real state."""
    for name in list(os.environ):
        # The test kit's anchor stays: it keeps the core's record off the real account.
        if (name.startswith(("MOXI_", "XDG_"))) and name != "MOXI_ANCHOR_HOME":
            monkeypatch.delenv(name)
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    monkeypatch.setenv("MOXI_DEMO_STATE_HOME", str(tmp_path / "state"))
    return tmp_path / "state"


def records(state):
    return json.loads((state / "demo" / "doctor.json").read_text())


def test_row_fields_and_default_fix():
    row = doctor.Row("demo", "socket", "ok", "serving")
    assert (row.module, row.name, row.state, row.detail, row.fix) \
        == ("demo", "socket", "ok", "serving", None)
    assert doctor.Row(module="demo", name="n", state="fail", detail="d", fix="run x").fix \
        == "run x"
    assert row == doctor.Row("demo", "socket", "ok", "serving", None)
    assert row._asdict()["detail"] == "serving"


def test_row_keeps_four_states():
    assert doctor.STATES == ("ok", "warn", "fail", "off")
    for state in doctor.STATES:
        doctor.Row("demo", "n", state, "d")
    with pytest.raises(ValueError, match="state"):
        doctor.Row("demo", "n", "info", "d")


def test_a_row_carries_needs_by_keyword_and_none_by_default():
    assert doctor.Row("demo", "n", "ok", "d").needs is None
    row = doctor.Row("repo", "projects", "off", "projects is not installed",
                     "moxi install projects", needs="projects")
    assert (row.state, row.fix, row.needs) == ("off", "moxi install projects", "projects")
    assert doctor.Row("ui", "gateway", "off", "d", needs="ui[gateway]").needs == "ui[gateway]"
    assert doctor.Row("secrets", "personal-data", "off", "d",
                      needs="secrets[personal-data]").needs == "secrets[personal-data]"
    assert row._asdict()["needs"] == "projects"
    with pytest.raises(TypeError):
        doctor.Row("repo", "projects", "off", "d", None, "projects")


@pytest.mark.parametrize("state", ["ok", "warn", "fail"])
def test_needs_is_refused_on_a_row_that_is_not_off(state):
    with pytest.raises(ValueError, match=f"only an off row carries needs, not a {state}"):
        doctor.Row("repo", "projects", state, "d", needs="projects")


@pytest.mark.parametrize("value", ["", "Projects", "my-module", "ui[]", "ui[Gateway]",
                                   "ui[gate_way]", "ui[-gateway]", "ui[gateway",
                                   "ui[a][b]", "ui[gateway]x", "[gateway]", "/home/x/proj",
                                   "ui[a b]", 3])
def test_needs_is_refused_when_it_is_not_a_module_or_a_module_with_an_extra(value):
    assert not doctor.is_needs_value(value)
    with pytest.raises(ValueError, match="needs is a module name or <module>"):
        doctor.Row("demo", "n", "off", "d", needs=value)


@pytest.mark.parametrize("value", ["projects", "m2", "ui[gateway]", "secrets[personal-data]",
                                   "a[b-c-d]", "a[1]"])
def test_needs_values_in_the_core_s_form(value):
    assert doctor.is_needs_value(value)


def test_a_row_with_needs_copies_and_pickles_whole():
    import copy
    import pickle

    row = doctor.Row("ui", "gateway", "off", "d", "moxi install ui --with gateway",
                     needs="ui[gateway]")
    plain = doctor.Row("demo", "n", "ok", "d")
    for got in (copy.copy(row), copy.deepcopy(row), pickle.loads(pickle.dumps(row))):
        assert got == row and got.needs == "ui[gateway]" and type(got) is doctor.Row
    assert pickle.loads(pickle.dumps(plain)) == plain


def test_a_rebuilt_row_keeps_the_refusals():
    row = doctor.Row("repo", "projects", "off", "d", "moxi install projects", needs="projects")
    assert row._replace(detail="e") == doctor.Row("repo", "projects", "off", "e",
                                                  "moxi install projects", needs="projects")
    assert row._replace(state="warn", needs=None).needs is None
    assert type(row._replace(detail="e")) is doctor.Row
    with pytest.raises(ValueError, match="only an off row carries needs, not a warn"):
        row._replace(state="warn")
    with pytest.raises(ValueError, match="state is one of"):
        row._replace(state="info")
    with pytest.raises(ValueError, match="needs is a module name or <module>"):
        row._replace(needs="/home/x/proj")
    with pytest.raises(TypeError, match="unexpected field names"):
        row._replace(colour="red")


def test_a_row_made_from_a_sequence_keeps_the_refusals():
    assert doctor.Row._make(("ui", "gateway", "off", "d", None, "ui[gateway]", None, None,
                             None)) == doctor.Row("ui", "gateway", "off", "d",
                                                  needs="ui[gateway]")
    with pytest.raises(ValueError, match="only an off row carries needs, not a fail"):
        doctor.Row._make(("a", "n", "fail", "d", None, "projects", None, None, None))
    with pytest.raises(ValueError, match="needs is a module name or <module>"):
        doctor.Row._make(("a", "n", "off", "d", None, "/home/x/proj", None, None, None))
    with pytest.raises(ValueError, match="state is one of"):
        doctor.Row._make(("a", "n", "info", "d", None, None, None, None, None))
    with pytest.raises(TypeError, match="Expected 9 arguments, got 6"):
        doctor.Row._make(("a", "n", "ok", "d", None, None))
    with pytest.raises(TypeError, match="Expected 9 arguments, got 5"):
        doctor.Row._make(("a", "n", "ok", "d", None))


def test_record_writes_one_entry_per_key(home):
    doctor.record("demo", "the committer failed", key="commit:abc", fix="repo check")
    doctor.record("demo", "another", key="other")
    got = records(home)
    assert set(got) == {"commit:abc", "other"}
    assert got["commit:abc"]["text"] == "the committer failed"
    assert got["commit:abc"]["fix"] == "repo check"
    assert got["other"]["fix"] is None
    at = got["other"]["at"]
    assert len(at) == 20 and at.endswith("Z") and at[10] == "T"


def test_a_newer_record_replaces_the_older(home):
    doctor.record("demo", "first", key="k")
    doctor.record("demo", "second", key="k", fix="f")
    assert records(home) == {"k": {"text": "second", "fix": "f",
                                   "at": records(home)["k"]["at"]}}


def test_clear_removes_one_record(home):
    doctor.record("demo", "a", key="a")
    doctor.record("demo", "b", key="b")
    doctor.clear("demo", "a")
    assert set(records(home)) == {"b"}
    doctor.clear("demo", "missing")
    assert set(records(home)) == {"b"}


def test_clear_with_no_records_writes_nothing(home):
    doctor.clear("demo", "k")
    assert not (home / "demo").exists()


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX permission bits")
def test_the_records_file_is_private(home):
    doctor.record("demo", "a", key="a")
    assert stat.S_IMODE(os.stat(home / "demo" / "doctor.json").st_mode) == 0o600


def test_an_unreadable_records_file_starts_again(home):
    (home / "demo").mkdir(parents=True)
    (home / "demo" / "doctor.json").write_text("not json")
    doctor.record("demo", "a", key="a")
    assert set(records(home)) == {"a"}


def test_bad_names_and_keys_are_refused():
    with pytest.raises(ValueError):
        doctor.record("Not-A-Module", "t", key="k")
    with pytest.raises(ValueError):
        doctor.record("demo", "t", key="")
    with pytest.raises(ValueError):
        doctor.clear("demo", None)


def test_importing_the_package_stays_light():
    code = ("import sys, moxi.doctor; "
            "print(' '.join(m for m in ('json', 'moxi.paths', 'moxi.files', 'logging') "
            "if m in sys.modules))")
    out = subprocess.run([sys.executable, "-I", "-c", code], capture_output=True,
                         text=True, check=True).stdout.strip()
    assert out == ""


def test_the_core_s_records_are_in_the_core_s_state_dir(tmp_path, monkeypatch):
    """A module-style variable for the name `moxi` doesn't move the core's records."""
    from moxi import paths

    monkeypatch.setenv("MOXI_HOME", str(tmp_path / "moxi-home"))
    monkeypatch.setenv("MOXI_MOXI_STATE_HOME", str(tmp_path / "elsewhere"))
    doctor.record("moxi", "the core's own row", key="k")
    written = paths.core().state_dir() / "doctor.json"
    assert json.loads(written.read_text())["k"]["text"] == "the core's own row"
    assert not (tmp_path / "elsewhere").exists()


# -- a row's problem and its fix in parts ------------------------------------------------------

#: A command whose words a shell would act on unquoted: a space, a quote and a `$`.
TRICKY = ["moxi", "config", "set", "demo", "relay name", "it's $HOME"]


def line_of(words):
    from moxi.terminal import pasted_line

    return pasted_line(words)


def test_the_three_fields_default_to_none_after_the_six_of_today():
    assert doctor.Row._fields == ("module", "name", "state", "detail", "fix", "needs",
                                  "problem", "fix_words", "fix_command")
    row = doctor.Row("demo", "n", "fail", "d")
    assert (row.problem, row.fix_words, row.fix_command) == (None, None, None)
    with pytest.raises(TypeError):
        doctor.Row("demo", "n", "fail", "d", None, None, "a problem")


def test_a_fix_in_words_and_a_command_writes_the_whole_fix():
    row = doctor.Row("demo", "relay", "warn", "relay.enabled is false",
                     fix_words="Turn the relay on",
                     fix_command=["moxi", "config", "set", "demo", "relay.enabled", "true"])
    assert row.fix_command == "moxi config set demo relay.enabled true"
    assert row.fix_words == "Turn the relay on"
    assert row.fix == "Turn the relay on. Run: moxi config set demo relay.enabled true"


def test_a_fix_in_words_alone_is_the_words():
    row = doctor.Row("demo", "lock", "fail", "d", fix_words="Remove the lock file")
    assert (row.fix, row.fix_words, row.fix_command) == ("Remove the lock file",
                                                         "Remove the lock file", None)


def test_a_fix_that_is_a_command_alone_is_the_line():
    row = doctor.Row("demo", "n", "fail", "d", fix_command=TRICKY)
    assert row.fix == row.fix_command == line_of(TRICKY)
    assert row.fix_words is None


def test_a_row_with_no_fix_has_none():
    row = doctor.Row("demo", "n", "fail", "d", problem="The relay is down")
    assert (row.fix, row.fix_words, row.fix_command) == (None, None, None)


def test_the_command_is_quoted_for_this_systems_shell():
    row = doctor.Row("demo", "n", "fail", "d", fix_command=TRICKY)
    assert row.fix_command == line_of(TRICKY)
    if sys.platform == "win32":
        assert row.fix_command == "moxi config set demo 'relay name' 'it''s $HOME'"
    else:
        assert row.fix_command == "moxi config set demo 'relay name' 'it'\"'\"'s $HOME'"


def test_a_ready_made_fix_and_a_command_are_refused():
    with pytest.raises(ValueError, match="fix_command does not go with fix"):
        doctor.Row("demo", "n", "fail", "d", "run x", fix_command=["moxi", "x"])


def test_a_ready_made_fix_takes_words_above_it_and_stays_as_given():
    row = doctor.Row("demo", "shell", "fail", "d", "/tmp/shell.log",
                     fix_words="Read the shell's log")
    assert (row.fix, row.fix_words, row.fix_command) == ("/tmp/shell.log",
                                                         "Read the shell's log", None)


def test_a_problem_stands_beside_a_ready_made_fix():
    row = doctor.Row("demo", "n", "fail", "d", "run x", problem="The relay is down")
    assert (row.problem, row.fix) == ("The relay is down", "run x")


@pytest.mark.parametrize("call", ["row", "record"])
def test_a_string_command_is_a_type_error_and_an_empty_one_a_value_error(home, call):
    def make(command):
        if call == "row":
            doctor.Row("demo", "n", "fail", "d", fix_command=command)
        else:
            doctor.record("demo", "t", key="k", fix_command=command)

    with pytest.raises(TypeError, match="give a list of words"):
        make("moxi doctor")
    with pytest.raises(ValueError, match="at least the program's word"):
        make([])
    assert not (home / "demo").exists()


def test_record_refuses_a_ready_made_fix_with_a_command(home):
    with pytest.raises(ValueError, match="fix_command does not go with fix"):
        doctor.record("demo", "t", key="k", fix="run x", fix_command=["moxi", "x"])
    assert not (home / "demo").exists()


@pytest.mark.parametrize(("state", "kept"), [("warn", True), ("fail", True), ("ok", False),
                                             ("off", False)])
def test_a_problem_is_kept_on_warn_and_fail_and_dropped_on_ok_and_off(state, kept):
    problem = "The relay is down" if kept else None
    assert doctor.Row("demo", "n", state, "d", problem="The relay is down").problem \
        == problem
    other = "ok" if kept else "fail"
    assert doctor.Row("demo", "n", other, "d", problem="The relay is down")._replace(
        state=state).problem == (problem if other == "fail" else None)
    assert doctor.Row._make(("demo", "n", state, "d", None, None, "The relay is down",
                             None, None)).problem == problem


def test_a_rebuilt_row_drops_its_problem_when_it_turns_ok():
    row = doctor.Row("demo", "n", "fail", "d", problem="The relay is down")
    assert row._replace(state="ok").problem is None
    assert row._replace(state="warn").problem == "The relay is down"


def test_a_line_break_in_the_problem_and_the_words_becomes_a_space():
    row = doctor.Row("demo", "n", "fail", "d", problem="The relay\nis down",
                     fix_words="Turn it\r\non")
    assert (row.problem, row.fix_words, row.fix) == ("The relay is down", "Turn it on",
                                                     "Turn it on")
    assert row._replace(fix_words="Turn it\noff").fix_words == "Turn it off"
    assert doctor.Row._make(("demo", "n", "fail", "d", None, None, "a\nb", "c\rd",
                             None))[6:8] == ("a b", "c d")


def ways_of_rebuilding(row):
    import copy
    import pickle

    yield "_replace", row._replace(detail=row.detail)
    yield "copy", copy.copy(row)
    yield "deepcopy", copy.deepcopy(row)
    yield "__replace__", row.__replace__()
    if hasattr(copy, "replace"):
        yield "copy.replace", copy.replace(row)
    for protocol in range(2, pickle.HIGHEST_PROTOCOL + 1):
        yield f"pickle {protocol}", pickle.loads(pickle.dumps(row, protocol))
    yield "_make", doctor.Row._make(tuple(row))
    yield "_make from JSON", doctor.Row._make(json.loads(json.dumps(row)))
    yield "_make from its JSON object", doctor.Row._make(
        json.loads(json.dumps(row._asdict())).values())


@pytest.mark.parametrize("words", [None, "Rename the relay"])
def test_nothing_is_quoted_twice(words):
    row = doctor.Row("demo", "n", "fail", "d", problem="The relay is down",
                     fix_words=words, fix_command=TRICKY)
    for how, got in ways_of_rebuilding(row):
        assert got == row and type(got) is doctor.Row, how
        assert (got.fix_command, got.fix) == (line_of(TRICKY), row.fix), how


def test_a_ready_made_fix_and_its_words_rebuild_whole():
    row = doctor.Row("demo", "n", "warn", "d", "/tmp/shell.log",
                     fix_words="Read the shell's log", problem="The shell stopped")
    for how, got in ways_of_rebuilding(row):
        assert got == row, how


def test_each_way_of_rebuilding_keeps_the_refusals():
    import copy
    import pickle

    bad = tuple.__new__(doctor.Row, ("a", "n", "info", "d", None, None, None, None, None))
    wrong_needs = tuple.__new__(doctor.Row, ("a", "n", "fail", "d", None, "projects", None,
                                             None, None))
    for row, match in ((bad, "state is one of"),
                       (wrong_needs, "only an off row carries needs")):
        for rebuild in (copy.copy, copy.deepcopy, lambda r: pickle.loads(pickle.dumps(r)),
                        lambda r: r._replace(detail="e"),
                        lambda r: doctor.Row._make(tuple(r))):
            with pytest.raises(ValueError, match=match):
                rebuild(row)
    dropped = tuple.__new__(doctor.Row, ("a", "n", "ok", "d", None, None, "The relay is down",
                                         None, None))
    for got in (copy.copy(dropped), pickle.loads(pickle.dumps(dropped)),
                dropped._replace(detail="e"), doctor.Row._make(tuple(dropped))):
        assert got.problem is None


def test_replace_keeps_a_field_that_is_not_named():
    row = doctor.Row("demo", "n", "fail", "d", problem="The relay is down",
                     fix_words="Rename the relay", fix_command=TRICKY)
    got = row._replace(name="m")
    assert got == row._make((row.module, "m", *row[2:]))


def test_replace_of_the_fix_drops_both_parts():
    row = doctor.Row("demo", "n", "fail", "d", fix_words="Rename the relay",
                     fix_command=TRICKY)
    got = row._replace(fix="see the log")
    assert (got.fix, got.fix_words, got.fix_command) == ("see the log", None, None)
    assert row._replace(fix=None)[4:] == (None, None, None, None, None)


def test_replace_of_the_fix_keeps_words_named_beside_it():
    row = doctor.Row("demo", "n", "fail", "d", fix_words="Rename the relay",
                     fix_command=TRICKY)
    got = row._replace(fix="/tmp/shell.log", fix_words="Read the shell's log")
    assert (got.fix, got.fix_words, got.fix_command) == ("/tmp/shell.log",
                                                         "Read the shell's log", None)


def test_replace_refuses_a_ready_made_fix_with_a_command():
    row = doctor.Row("demo", "n", "fail", "d")
    with pytest.raises(ValueError, match="fix_command does not go with fix"):
        row._replace(fix="run x", fix_command="moxi x")


def test_replace_of_a_part_writes_the_fix_again():
    row = doctor.Row("demo", "n", "fail", "d", fix_words="Rename the relay",
                     fix_command=TRICKY)
    line = line_of(TRICKY)
    assert row._replace(fix_words="Rename it").fix == f"Rename it. Run: {line}"
    assert row._replace(fix_words=None).fix == line
    assert row._replace(fix_command=None).fix == "Rename the relay"
    assert row._replace(fix_command="moxi other").fix == "Rename the relay. Run: moxi other"
    assert row._replace(fix_words=None, fix_command=None).fix is None


def test_replace_of_the_words_leaves_a_ready_made_fix():
    row = doctor.Row("demo", "n", "fail", "d", "/tmp/shell.log")
    got = row._replace(fix_words="Read the shell's log")
    assert (got.fix, got.fix_words) == ("/tmp/shell.log", "Read the shell's log")
    assert got._replace(fix_words="Read the log").fix == "/tmp/shell.log"


def test_replace_of_the_command_takes_a_ready_made_fix_s_place():
    row = doctor.Row("demo", "n", "fail", "d", "/tmp/shell.log",
                     fix_words="Read the shell's log")
    got = row._replace(fix_command="moxi shell log")
    assert (got.fix, got.fix_command) == ("Read the shell's log. Run: moxi shell log",
                                          "moxi shell log")


def test_replace_takes_a_held_line_and_no_list():
    row = doctor.Row("demo", "n", "fail", "d")
    with pytest.raises(TypeError, match=r"Row\(\.\.\.\)"):
        row._replace(fix_command=["moxi", "x"])
    with pytest.raises(TypeError, match=r"Row\(\.\.\.\)"):
        doctor.Row._make(("demo", "n", "fail", "d", None, None, None, None, ["moxi", "x"]))
    assert row._replace(fix_command="moxi 'a b'").fix == "moxi 'a b'"


# -- records with the fields -------------------------------------------------------------------

def test_a_record_without_the_new_keys_is_written_as_before(home):
    doctor.record("demo", "second", key="k", fix="f")
    doctor.record("demo", "plain", key="p")
    got = records(home)
    assert got["k"] == {"text": "second", "fix": "f", "at": got["k"]["at"]}
    assert got["p"] == {"text": "plain", "fix": None, "at": got["p"]["at"]}


def test_a_record_holds_the_problem_the_words_the_command_and_the_whole_fix(home):
    command = ["moxi", "repo", "check", "c:\\a b", "$x"]
    doctor.record("demo", "the committer failed", key="both", problem="Commits stopped",
                  fix_words="Check the repo", fix_command=command)
    doctor.record("demo", "t", key="words", fix_words="If no git is running\nin /r, "
                  "remove /r/.git/index.lock")
    doctor.record("demo", "t", key="command", fix_command=command)
    doctor.record("demo", "t", key="ready", fix="see /r/log", fix_words="Read the log",
                  problem="The pass failed")
    got = records(home)
    at = got["both"]["at"]
    assert got["both"] == {"text": "the committer failed", "at": at,
                           "problem": "Commits stopped", "fix_words": "Check the repo",
                           "fix_command": command,
                           "fix": f"Check the repo. Run: {line_of(command)}"}
    words = "If no git is running in /r, remove /r/.git/index.lock"
    assert got["words"] == {"text": "t", "at": got["words"]["at"], "fix_words": words,
                            "fix": words}
    assert got["command"] == {"text": "t", "at": got["command"]["at"],
                              "fix_command": command, "fix": line_of(command)}
    assert got["ready"] == {"text": "t", "at": got["ready"]["at"], "fix": "see /r/log",
                            "fix_words": "Read the log", "problem": "The pass failed"}


def test_a_row_or_record_without_a_command_loads_nothing_more(home):
    code = textwrap.dedent("""
        import sys
        import moxi.doctor
        before = set(sys.modules)
        moxi.doctor.Row("demo", "n", "fail", "d", "run x", problem="It broke",
                        fix_words="Do it")
        moxi.doctor.Row("demo", "n", "warn", "d", fix_words="Do it")
        print("row", sorted(set(sys.modules) - before))
        moxi.doctor.record("demo", "t", key="a")
        plain = set(sys.modules)
        moxi.doctor.record("demo", "t", key="b", problem="It broke", fix_words="Do it")
        moxi.doctor.record("demo", "t", key="c", fix="run x", fix_words="Do it")
        print("record", sorted(set(sys.modules) - plain))
        print("terminal", "moxi.terminal" in sys.modules)
    """)
    # The `home` fixture has the records go to the test's own state directory.
    out = subprocess.run([sys.executable, "-I", "-c", code], capture_output=True,
                         text=True, check=True).stdout.split("\n")
    assert out[:3] == ["row []", "record []", "terminal False"]
    assert set(records(home)) == {"a", "b", "c"}
