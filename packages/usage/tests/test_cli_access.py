"""Who may run `moxi usage`: the launch's `usage_cli` stamp, read before anything runs.

Each command is held at each level with a stand-in launcher's `own_sessions` (and once
with the real launcher's launch log), the refusal lines are compared whole, and each text
that names a usage command is read worded for the user where its reader would be
refused. The verbs' own work is stubbed out: only whether a command runs is under test.
"""

from __future__ import annotations

import argparse
import os
import sqlite3
import subprocess
import sys
from types import SimpleNamespace

import pytest

import moxi.store
from moxi import modules
from moxi.doctor import Row
from moxi_usage import access, cli, doctor, models, points, reports, store

PROG = "moxi usage"
OWN = "0190b000-0000-7000-8000-0000000000a1"
EARLIER = "0190b000-0000-7000-8000-0000000000a0"
JOB_RUN = "0190b000-0000-7000-8000-0000000000b1"
OTHER = "0190b000-0000-7000-8000-0000000000c1"
MINE = frozenset({OWN, EARLIER, JOB_RUN})
NOW = 1793400000.0

OFF_LINE = ("moxi usage: refused: this agent's launch sets usage_cli = off. Usage numbers "
            "are for the user to read at their own terminal; the launcher's queue reads "
            "the limits itself and starts or holds work on its own, so no agent needs "
            "them.")


def own_line(command: str) -> str:
    return (f"moxi usage {command}: refused: usage_cli = own admits only commands that "
            "name this agent's own session (context, restart-point, marks or requests "
            "with its id, terms --session with it). Account-wide numbers are for the user "
            "to read at their own terminal; the launcher's queue reads the limits itself.")


def none_own_line(command: str, why: str) -> str:
    return (f"moxi usage {command}: refused: usage_cli = own, and {why}, so no session is "
            "its own here.")


NO_ID = "the launch log knows no session id of this agent's launch"
BUSY = "the launch log was busy; try again"
TOO_NEW = "the launch log was written by a newer launcher"

#: Every handler `main` hands a parsed command to.
HANDLERS = ("_accounts", "_context", "_index", "_limits", "_marks_verb", "_points",
            "_prices", "_report", "_restart_point", "_room", "_skills", "_update")


@pytest.fixture(autouse=True)
def no_stamp(monkeypatch):
    for name in (access.CLI_ENV, "MOXI_LAUNCHER_REQUEST", "CLAUDECODE"):
        monkeypatch.delenv(name, raising=False)


@pytest.fixture
def ran(monkeypatch):
    """Each handler stubbed: it records the command it was handed and exits 0."""
    calls: list[str] = []
    for name in HANDLERS:
        monkeypatch.setattr(cli, name, lambda *args, _name=name, **kw: calls.append(_name)
                            or 0)
    return calls


class Busy(moxi.store.StoreError):
    """The stand-in launcher's busy launch log."""


class Launcher:
    """The launcher as `modules.load` gives it to usage: interface 9 answers `own_sessions`
    with `answer` (a set, or an error it raises), or no launcher at all with `ok` False."""

    def __init__(self, answer=MINE, *, ok: bool = True):
        self.answer, self.ok = answer, ok
        self.loads: list[dict] = []
        self.asked: list = []

    def load(self, real):
        def load(name, **kw):
            if name != "launcher":
                return real(name, **kw)
            self.loads.append(kw)
            if not self.ok or kw.get("interface") != access.OWN_LAUNCHER_INTERFACE:
                return SimpleNamespace(ok=False, api=None, state="absent")
            return SimpleNamespace(ok=True, state="present", api=SimpleNamespace(
                own_sessions=self.own_sessions, Busy=Busy))
        return load

    def own_sessions(self, env=None):
        self.asked.append(env)
        if isinstance(self.answer, BaseException):
            raise self.answer
        return frozenset(self.answer)


@pytest.fixture
def launcher(monkeypatch):
    def given(answer=MINE, *, ok: bool = True) -> Launcher:
        found = Launcher(answer, ok=ok)
        monkeypatch.setattr(modules, "load", found.load(modules.load))
        return found
    return given


def run(argv, capsys) -> tuple[int, str, str]:
    code = cli.main(argv, prog=PROG)
    out, err = capsys.readouterr()
    return code, out, err


# --- the level ----------------------------------------------------------------------------

@pytest.mark.parametrize("value", ["off", "own", "all"])
def test_each_of_the_three_words_is_its_level(value):
    assert access.level({access.CLI_ENV: value}) == value
    assert access.LEVELS == (access.CLI_OFF, access.CLI_OWN, access.CLI_ALL)


@pytest.mark.parametrize("value", ["", "some", "OWN", "All", " own", "all "],
                         ids=["empty", "unknown", "capitals", "mixed", "space-before",
                              "space-after"])
def test_any_other_value_reads_as_off(value):
    assert access.level({access.CLI_ENV: value}) == access.CLI_OFF


def test_no_stamp_is_no_limit_and_the_process_env_is_read_by_default(monkeypatch):
    assert access.level({}) is None
    assert access.level() is None
    monkeypatch.setenv(access.CLI_ENV, "own")
    assert access.level() == "own"


def test_no_stamp_under_a_harness_mark_is_not_limited(monkeypatch, ran, capsys):
    monkeypatch.setenv("CLAUDECODE", "1")
    assert run(["limits"], capsys) == (0, "", "")
    assert ran == ["_limits"]


@pytest.mark.parametrize("value", ["", "some", "OWN"])
def test_a_value_it_does_not_know_refuses_as_off(monkeypatch, ran, capsys, value):
    monkeypatch.setenv(access.CLI_ENV, value)
    assert run(["limits"], capsys) == (3, "", OFF_LINE + "\n")
    assert ran == []


# --- every command, sorted ----------------------------------------------------------------

#: The forms that name a session, with `{}` where the id goes.
SESSION_FORMS = [
    ["context", "{}"],
    ["context", "{}", "--agent", "a1"],
    ["restart-point", "{}"],
    ["restart-point", "{}", "--agent", "a1"],
    ["marks", "{}"],
    ["requests", "{}"],
    ["requests", "{}", "--agent", "a1"],
    ["terms", "--session", "{}"],
    ["terms", "--session", "{}", "--by", "agent"],
]
#: The forms own never admits, each with the command its refusal names.
NEVER_FORMS = [
    (["context"], "context"),
    (["restart-point"], "restart-point"),
    (["marks"], "marks"),
    (["terms"], "terms"),
    (["limits"], "limits"),
    (["accounts"], "accounts"),
    (["room", "claude"], "room"),
    (["points"], "points"),
    (["points", "group", "example/round:B1"], "points group"),
    (["points", "jobs"], "points jobs"),
    (["points", "record", "example"], "points record"),
    (["daily"], "daily"),
    (["monthly"], "monthly"),
    (["sessions"], "sessions"),
    (["models"], "models"),
    (["projects"], "projects"),
    (["skills"], "skills"),
    (["prices"], "prices"),
    (["prices", "claude-opus-5-5"], "prices"),
    (["prices", "update"], "prices update"),
    (["index"], "index"),
]


def with_id(form, session):
    return [session if word == "{}" else word for word in form]


@pytest.mark.parametrize("level", [None, "all"], ids=["no-stamp", "all"])
@pytest.mark.parametrize("argv", [with_id(f, s) for f in SESSION_FORMS for s in (OWN, OTHER)]
                         + [form for form, _command in NEVER_FORMS], ids=" ".join)
def test_with_no_stamp_and_at_all_every_command_runs(monkeypatch, ran, launcher, capsys,
                                                     level, argv):
    if level is not None:
        monkeypatch.setenv(access.CLI_ENV, level)
    found = launcher()
    code, out, err = run(argv, capsys)
    assert (code, err) == (0, "") and len(ran) == 1
    assert found.loads == []


@pytest.mark.parametrize("argv", [with_id(f, s) for f in SESSION_FORMS for s in (OWN, OTHER)]
                         + [form for form, _command in NEVER_FORMS] + [["requests"]],
                         ids=" ".join)
def test_at_off_every_command_is_refused_before_anything_runs(monkeypatch, ran, launcher,
                                                              capsys, argv):
    monkeypatch.setenv(access.CLI_ENV, "off")
    found = launcher()
    assert run(argv, capsys) == (3, "", OFF_LINE + "\n")
    assert ran == [] and found.loads == []


@pytest.mark.parametrize("form", SESSION_FORMS, ids=" ".join)
@pytest.mark.parametrize("session", [OWN, EARLIER, JOB_RUN], ids=["own", "earlier", "job-run"])
def test_at_own_a_form_naming_its_own_session_runs(monkeypatch, ran, launcher, capsys, form,
                                                   session):
    monkeypatch.setenv(access.CLI_ENV, "own")
    found = launcher()
    assert run(with_id(form, session), capsys) == (0, "", "")
    assert len(ran) == 1
    assert found.loads == [{"interface": 9}] and found.asked == [None]


@pytest.mark.parametrize("form", SESSION_FORMS, ids=" ".join)
def test_at_own_a_form_naming_another_session_is_refused(monkeypatch, ran, launcher, capsys,
                                                         form):
    monkeypatch.setenv(access.CLI_ENV, "own")
    launcher()
    assert run(with_id(form, OTHER), capsys) == (3, "", own_line(form[0]) + "\n")
    assert ran == []


@pytest.mark.parametrize(("argv", "command"), NEVER_FORMS, ids=[c for _f, c in NEVER_FORMS])
@pytest.mark.parametrize("answer", [MINE, frozenset()], ids=["own-set", "empty-set"])
def test_at_own_a_command_it_never_admits_is_refused_without_the_launch_log(
        monkeypatch, ran, launcher, capsys, argv, command, answer):
    monkeypatch.setenv(access.CLI_ENV, "own")
    found = launcher(answer)
    assert run(argv, capsys) == (3, "", own_line(command) + "\n")
    assert ran == [] and found.loads == [] and found.asked == []


def test_at_own_the_id_is_compared_as_written(monkeypatch, ran, launcher, capsys):
    monkeypatch.setenv(access.CLI_ENV, "own")
    launcher()
    assert run(["context", OWN.upper()], capsys)[0] == 3
    assert run(["context", f" {OWN}"], capsys)[0] == 3
    assert ran == []


def test_every_verb_the_parser_has_is_sorted(monkeypatch):
    class Built(Exception):
        pass

    def stop(self, *args, **kw):
        raise Built(self)

    monkeypatch.setattr(argparse.ArgumentParser, "parse_args", stop)
    with pytest.raises(Built) as built:
        cli.main(["limits"], prog=PROG)
    parser = built.value.args[0]

    def walk(parser, words=()):
        found = set()
        for action in parser._actions:
            if isinstance(action, argparse._SubParsersAction):
                for verb, child in action.choices.items():
                    found.add((*words, verb))
                    found |= walk(child, (*words, verb))
        return found

    # `prices update` has a parser of its own, which `main` takes before the others.
    assert set(access.COMMANDS) == walk(parser) | {("prices", "update")}


def test_an_unknown_verb_is_refused_at_own():
    env = {access.CLI_ENV: "own"}
    assert access.refusal(PROG, ("weekly",), OWN, env=env) == own_line("weekly")
    assert access.refusal(PROG, ("points", "later"), None, env=env) == own_line("points later")


# --- own against a stand-in launcher ------------------------------------------------------

def test_the_launch_log_is_read_for_this_processs_env(monkeypatch, ran, launcher, capsys):
    monkeypatch.setenv(access.CLI_ENV, "own")
    monkeypatch.setenv("MOXI_LAUNCHER_REQUEST", "r1")
    found = launcher()
    assert run(["marks", OWN], capsys)[0] == 0
    assert found.asked == [None]
    env = {access.CLI_ENV: "own", "MOXI_LAUNCHER_REQUEST": "r2"}
    assert access.refusal(PROG, ("marks",), OWN, env=env) is None
    assert found.asked[-1] == env


@pytest.mark.parametrize(("answer", "why"), [
    (frozenset(), NO_ID),
    (Busy("held"), BUSY),
    (moxi.store.StoreTooNew("/state/launcher.db", 9, 8), TOO_NEW),
    (sqlite3.OperationalError("disk I/O error"),
     "the launch log can't be read: disk I/O error"),
    (OSError("no room\non the disk"), "the launch log can't be read: no room on the disk"),
    (moxi.store.StoreError("a bad row"), "the launch log can't be read: a bad row"),
    (RuntimeError("surprise"), "the launch log can't be read: surprise"),
], ids=["empty", "busy", "too-new", "sqlite", "os", "store", "other"])
def test_at_own_a_launch_log_that_names_no_session_refuses_and_says_why(
        monkeypatch, ran, launcher, capsys, answer, why):
    monkeypatch.setenv(access.CLI_ENV, "own")
    launcher(answer)
    for form in SESSION_FORMS:
        assert run(with_id(form, OWN), capsys) == (3, "", none_own_line(form[0], why) + "\n")
    assert ran == []


def test_at_own_with_no_launcher_no_session_is_its_own(monkeypatch, ran, launcher, capsys):
    monkeypatch.setenv(access.CLI_ENV, "own")
    found = launcher(ok=False)
    assert run(["context", OWN], capsys) == (3, "", none_own_line("context", NO_ID) + "\n")
    assert found.loads == [{"interface": 9}] and found.asked == []


def test_at_own_a_launcher_without_interface_9_gives_no_session(monkeypatch, ran, capsys):
    real = modules.load
    asked = []

    def load(name, **kw):
        if name == "launcher":
            asked.append(kw)
            # A launcher that offers interfaces 1 to 8: asked for 9, it doesn't load.
            ok = kw.get("interface", 1) <= 8
            return SimpleNamespace(ok=ok, state="present" if ok else "too-old",
                                   api=SimpleNamespace() if ok else None)
        return real(name, **kw)

    monkeypatch.setattr(modules, "load", load)
    monkeypatch.setenv(access.CLI_ENV, "own")
    assert run(["requests", OWN], capsys) == (3, "", none_own_line("requests", NO_ID) + "\n")
    assert asked == [{"interface": 9}] and ran == []


def test_an_admitted_report_still_runs_the_pass_unless_no_pass(monkeypatch, launcher, capsys):
    monkeypatch.setenv(access.CLI_ENV, "own")
    launcher()
    fresh = []

    def report(kind, **kw):
        fresh.append(kw["fresh"])
        raise reports.ReportError("stop here")

    monkeypatch.setattr(reports, "report", report)
    assert run(["requests", OWN], capsys)[0] == 2
    assert run(["terms", "--session", OWN, "--no-pass"], capsys)[0] == 2
    assert fresh == [True, False]


# --- own against the real launcher --------------------------------------------------------

def test_at_own_the_real_launchers_log_admits_its_own_session_only(monkeypatch, ran, capsys):
    found = modules.load("launcher", interface=access.OWN_LAUNCHER_INTERFACE)
    if not found.ok:
        pytest.skip("the launcher with interface 9 is not installed here")
    launch_log = found.api.store                # the launcher's own launch log functions
    conn = launch_log.connect()
    try:
        for request_id, session_id in (("r-own", OWN), ("r-other", OTHER)):
            launch_log.insert(conn, request_id=request_id, by="alice", harness="claude",
                              target="headless", cwd="/work", values={"model": "opus"},
                              argv=["claude"], env={}, posture="operator",
                              session_id=session_id)
            launch_log.set_state(conn, request_id, "started")
    finally:
        conn.close()
    monkeypatch.setenv(access.CLI_ENV, "own")
    monkeypatch.setenv("MOXI_LAUNCHER_REQUEST", "r-own")
    assert run(["context", OWN], capsys) == (0, "", "")
    assert run(["context", OTHER], capsys) == (3, "", own_line("context") + "\n")
    monkeypatch.setenv("MOXI_LAUNCHER_REQUEST", "r-nobody")
    assert run(["context", OWN], capsys) == (3, "", none_own_line("context", NO_ID) + "\n")
    assert ran == ["_context"]


# --- the refusal --------------------------------------------------------------------------

@pytest.mark.parametrize("json_flag", [[], ["--json"]], ids=["text", "json"])
@pytest.mark.parametrize(("level", "argv", "line"), [
    ("off", ["limits"], OFF_LINE),
    ("own", ["limits"], own_line("limits")),
    ("own", ["points", "jobs"], own_line("points jobs")),
    ("own", ["prices", "update"], own_line("prices update")),
    ("own", ["context", OTHER], own_line("context")),
], ids=["off", "own-limits", "own-points-jobs", "own-prices-update", "own-other"])
def test_a_refusal_is_one_line_on_stderr_exit_3_and_nothing_on_stdout(
        monkeypatch, ran, launcher, capsys, level, argv, line, json_flag):
    monkeypatch.setenv(access.CLI_ENV, level)
    launcher()
    code, out, err = run(argv + json_flag, capsys)
    assert (code, out, err) == (3, "", line + "\n")
    assert err.count("\n") == 1


@pytest.mark.parametrize("json_flag", [[], ["--json"]], ids=["text", "json"])
@pytest.mark.parametrize(("answer", "why"), [(frozenset(), NO_ID), (Busy("held"), BUSY),
                                             (moxi.store.StoreTooNew("/x", 9, 8), TOO_NEW)],
                         ids=["empty", "busy", "too-new"])
def test_the_lines_naming_no_own_session_are_one_line(monkeypatch, ran, launcher, capsys,
                                                       answer, why, json_flag):
    monkeypatch.setenv(access.CLI_ENV, "own")
    launcher(answer)
    code, out, err = run(["context", OWN, *json_flag], capsys)
    assert (code, out, err) == (3, "", none_own_line("context", why) + "\n")


def test_the_lines_say_nothing_of_a_way_round():
    for line in (access.OFF_LINE, access.OWN_LINE, access.NONE_OWN_LINE):
        assert "MOXI_USAGE_CLI" not in line and "unset" not in line
        assert "\n" not in line


def test_at_off_help_and_a_bare_command_are_refused(monkeypatch, capsys):
    monkeypatch.setenv(access.CLI_ENV, "off")
    for argv in ([], ["--help"], ["limits", "--help"], ["prices", "update", "--help"]):
        assert run(argv, capsys) == (3, "", OFF_LINE + "\n")


@pytest.mark.parametrize("argv", [["--help"], ["-h"], ["limits", "--help"],
                                  ["points", "jobs", "-h"], ["prices", "update", "--help"],
                                  ["context", "--help"], ["index", "-h"]], ids=" ".join)
def test_at_own_help_exits_0(monkeypatch, launcher, capsys, argv):
    monkeypatch.setenv(access.CLI_ENV, "own")
    found = launcher()
    with pytest.raises(SystemExit) as caught:
        cli.main(argv, prog=PROG)
    assert caught.value.code == 0
    assert "usage:" in capsys.readouterr().out and found.loads == []


@pytest.mark.parametrize("argv", [[], ["context", "--bogus"], ["requests"],
                                  ["prices", "update", "--bogus"], ["weekly"]], ids=" ".join)
def test_at_own_an_argument_error_exits_2(monkeypatch, launcher, capsys, argv):
    monkeypatch.setenv(access.CLI_ENV, "own")
    found = launcher()
    with pytest.raises(SystemExit) as caught:
        cli.main(argv, prog=PROG)
    assert caught.value.code == 2 and found.loads == []
    assert "refused" not in capsys.readouterr().err


# --- texts that name a usage command ------------------------------------------------------

def behind_index() -> None:
    conn = store.open_index()
    try:
        conn.execute(f"PRAGMA user_version = {store.INDEX_VERSION - 1}")
        conn.commit()
    finally:
        conn.close()


def reports_no_index(_tmp_path) -> str:
    return reports.read("daily").index["note"]


def reports_behind(_tmp_path) -> str:
    behind_index()
    return reports.read("daily").index["note"]


def points_behind(_tmp_path) -> str:
    behind_index()
    with pytest.raises(ValueError) as caught:
        points._check_index(None)
    return str(caught.value)


def models_snapshot(tmp_path) -> str:
    path = tmp_path / "models-snapshot.json"
    path.write_text("[]", encoding="utf-8")
    return models.read_snapshot(path)[1].replace(str(path), "PATH")


def doctor_index(_tmp_path) -> str:
    [row] = [r for r in doctor.rows(now=NOW) if r.name == "index"]
    return row.detail


def doctor_index_fix(_tmp_path) -> tuple:
    behind_index()
    [row] = [r for r in doctor.rows(now=NOW) if r.name == "index"]
    return row.fix_words, row.fix_command, row.fix


def doctor_prices_fix(_tmp_path) -> tuple:
    row = Row("usage", "models.snapshot", "warn", "the table is old",
              problem="The price table in use is old",
              fix_words="Fetch the newest price table",
              fix_command=["moxi", "usage", "prices", "update"])
    found = doctor._for_reader(row, None)
    return found.fix_words, found.fix_command, found.fix


V, OLD = store.INDEX_VERSION, store.INDEX_VERSION - 1
#: Each site: what it says today, and what it says to a reader who would be refused.
SITES = {
    "reports-no-index": (reports_no_index,
                         "there is no index yet; run `moxi usage index` to build it",
                         "there is no index yet; the user builds it with moxi usage index "
                         "at their own terminal"),
    "reports-behind": (reports_behind,
                       f"the index is at version {OLD}, before this usage's {V}; run "
                       "`moxi usage index` to bring it up",
                       f"the index is at version {OLD}, before this usage's {V}; the user "
                       "brings it up with moxi usage index at their own terminal"),
    "points-behind": (points_behind,
                      f"the token index is at version {OLD}; run `moxi usage index` to "
                      f"bring it to {V}",
                      f"the token index is at version {OLD}; the user brings it to {V} "
                      "with moxi usage index at their own terminal"),
    "models-snapshot": (models_snapshot,
                        "the snapshot PATH is not a model table of schema 1; the shipped table rules; "
                        "run `moxi usage prices update` again, or `--revert` to remove it",
                        "the snapshot PATH is not a model table of schema 1; the shipped table rules; "
                        "the user runs moxi usage prices update again at their own "
                        "terminal, or with --revert to remove it"),
    "doctor-index": (doctor_index,
                     "no token index yet: `moxi usage index` builds it, and each report "
                     "builds it first",
                     "no token index yet: the user builds it with moxi usage index at "
                     "their own terminal, and each report builds it first"),
    "doctor-index-fix": (doctor_index_fix,
                         ("Bring the token index up to this usage", "moxi usage index",
                          "Bring the token index up to this usage. Run: moxi usage index"),
                         ("Bring the token index up to this usage: the user runs moxi "
                          "usage index at their own terminal", None,
                          "Bring the token index up to this usage: the user runs moxi "
                          "usage index at their own terminal")),
    "doctor-prices-fix": (doctor_prices_fix,
                          ("Fetch the newest price table", "moxi usage prices update",
                           "Fetch the newest price table. Run: moxi usage prices update"),
                          ("Fetch the newest price table: the user runs moxi usage prices "
                           "update at their own terminal", None,
                           "Fetch the newest price table: the user runs moxi usage prices "
                           "update at their own terminal")),
}


class Turns:
    """turns as `modules.load` gives it, with `refused_command` replaced (`helper`),
    taken away (`helper` None), or failing when it is read (`helper` an exception); every
    other name is the installed turns' own."""

    def __init__(self, real, helper):
        self._real, self._helper = real, helper
        self.asked: list = []

    def __getattr__(self, name):
        if name == "refused_command":
            if self._helper is None:
                raise AttributeError(name)
            if isinstance(self._helper, Exception):
                raise self._helper
            return self._call
        if self._real is None:
            raise AttributeError(name)
        return getattr(self._real, name)

    def _call(self, env, words):
        self.asked.append(list(words))
        return self._helper(env, words)


@pytest.fixture
def turns(monkeypatch):
    def given(helper) -> Turns:
        real = modules.load
        installed = real("turns")
        stand_in = Turns(installed.api if installed.ok else None, helper)

        def load(name, **kw):
            if name == "turns":
                return SimpleNamespace(ok=True, state="present", api=stand_in)
            return real(name, **kw)

        monkeypatch.setattr(modules, "load", load)
        return stand_in
    return given


def refusing(_env, words):
    return "lead" if list(words)[:2] == ["moxi", "usage"] else None


def failing(_env, _words):
    raise RuntimeError("the stamp would not read")


@pytest.mark.parametrize("site", SITES)
@pytest.mark.parametrize("level", ["off", "own"])
def test_a_text_names_the_user_where_the_level_refuses_its_command(monkeypatch, tmp_path,
                                                                  site, level):
    fn, _today, person = SITES[site]
    monkeypatch.setenv(access.CLI_ENV, level)
    assert fn(tmp_path) == person


@pytest.mark.parametrize("site", SITES)
def test_a_text_names_the_user_where_turns_refuses_its_command(turns, tmp_path, site):
    fn, _today, person = SITES[site]
    found = turns(refusing)
    assert fn(tmp_path) == person
    assert found.asked and all(words[:2] == ["moxi", "usage"] for words in found.asked)


@pytest.mark.parametrize("site", SITES)
@pytest.mark.parametrize("how", ["no-stamp", "all", "turns-admits", "turns-lacks-it",
                                 "turns-part-missing", "turns-fails"])
def test_a_text_is_as_it_was_where_nothing_refuses(monkeypatch, turns, tmp_path, site, how):
    fn, today, _person = SITES[site]
    if how == "all":
        monkeypatch.setenv(access.CLI_ENV, "all")
    elif how != "no-stamp":
        turns({"turns-admits": lambda _env, _words: None, "turns-lacks-it": None,
               "turns-part-missing": ModuleNotFoundError("import of moxi_turns halted"),
               "turns-fails": failing}[how])
    assert fn(tmp_path) == today


def test_the_helper_reads_the_mapping_its_caller_was_given(monkeypatch):
    monkeypatch.setenv(access.CLI_ENV, "off")
    assert access.is_refused("moxi usage index")
    assert not access.is_refused("moxi usage index", {})
    assert access.is_refused("moxi usage index", {access.CLI_ENV: "own"})
    assert access.wording("moxi usage index", run="run", person="person", env={}) == "run"
    assert access.wording("moxi usage index", run="run", person="person") == "person"


def test_the_helper_at_own_reads_the_session_a_text_names(launcher):
    launcher()
    env = {access.CLI_ENV: "own"}
    assert not access.is_refused(["moxi", "usage", "context", OWN], env)
    assert not access.is_refused(f"moxi usage terms --by agent --session {OWN}", env)
    assert not access.is_refused(f"moxi usage requests --utc {OWN}", env)
    assert access.is_refused(f"moxi usage context {OTHER}", env)
    assert access.is_refused("moxi usage context", env)
    assert access.is_refused("moxi usage prices update", env)
    assert access.is_refused("moxi usage index", env)


# --- the stamp's cost ---------------------------------------------------------------------

@pytest.mark.parametrize("level", [None, "all"], ids=["no-stamp", "all"])
def test_with_no_stamp_and_at_all_main_loads_neither_the_launcher_nor_turns(tmp_path, level):
    script = tmp_path / "probe.py"
    script.write_text(
        "import contextlib, io, sys\n"
        "from moxi_usage import cli\n"
        "with contextlib.redirect_stdout(io.StringIO()):\n"
        "    code = cli.main(['restart-point', '--json'])\n"
        "print(code, sorted(m for m in sys.modules\n"
        "                   if m.startswith(('moxi_launcher', 'moxi_turns'))))\n",
        encoding="utf-8")
    env = {k: v for k, v in os.environ.items() if k != access.CLI_ENV}
    if level is not None:
        env[access.CLI_ENV] = level
    done = subprocess.run([sys.executable, str(script)], env=env, capture_output=True,
                          text=True, timeout=120, check=False)
    assert done.returncode == 0, done.stderr
    assert done.stdout.strip() == "0 []"


# --- the launcher's stamp, held together with the real launcher ---------------------------

def real_option_stamps():
    """The real launcher's catalog and its composers' `option_stamps`, reached through
    its API module as `modules.load` gives it; skipped where it is not installed."""
    found = modules.load("launcher")
    if not found.ok:
        pytest.skip("the launcher is not installed here")
    return found.api.catalog, found.api.compose.common


def test_the_launcher_asks_for_interface_16_and_it_carries_the_stamps_name():
    catalog, _common = real_option_stamps()
    assert catalog.CLI_USAGE_INTERFACE == 16
    found = modules.load("usage", interface=catalog.CLI_USAGE_INTERFACE)
    assert found.ok and found.api.CLI_ENV == access.CLI_ENV


def test_a_launch_holding_no_level_is_stamped_off_by_the_real_launcher():
    _catalog, common = real_option_stamps()
    assert common.option_stamps({})[access.CLI_ENV] == access.CLI_OFF


@pytest.mark.parametrize("level", ["off", "own", "all"])
def test_the_real_launcher_stamps_each_level(level):
    catalog, common = real_option_stamps()
    assert common.option_stamps({catalog.USAGE_CLI: level})[access.CLI_ENV] == level
    row = catalog.launcher()[catalog.USAGE_CLI]
    assert row.values == access.LEVELS and row.default == access.CLI_OFF


def test_the_stamp_is_one_the_launcher_scrubs():
    if not modules.load("launcher").ok:
        pytest.skip("the launcher is not installed here")
    assert access.CLI_ENV in modules.load("launcher").session_env
