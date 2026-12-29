"""The walk: what it finds above a run, over process views the tests hand in, and live.

A view here is a table of processes. Each chain is listed from the run up: the run is pid
100, its parent 101, and so on, the last one's parent 0 (no visible parent), each started
a second before the one below it.
"""

from __future__ import annotations

import io
import os
import subprocess
import sys
import textwrap
import threading
import zipfile

import psutil
import pytest

import moxi.config
from moxi import _mark, harnesses, paths, proc
from moxi.terminal import Blocked, Evidence, Run, Undecided, walk, walk_moxi
from moxi.terminal import _view, _walk
from moxi.terminal._view import Gone, Proc, Unread

import walk_probe

RUN = 100
#: What the script an installer writes for the command holds.
ENTRY = "#!/x/python\nimport sys\nfrom moxi.cli import main\nsys.exit(main())\n"
VENV = "/home/ada/.local/share/uv/tools/moxi/bin"
WIN_SCRIPTS = r"C:\Users\ada\.local\bin"
WIN_EXE = r"C:\Users\ada\AppData\Roaming\uv\tools\moxi\Scripts\python.exe"
WIN_BASE = r"C:\Users\ada\AppData\Roaming\uv\python\cpython-3.12\python.exe"
WIN_MOXI = WIN_SCRIPTS + r"\moxi.exe"
#: The program a macOS framework build's `bin/python3.12` starts, as a CI runner's view
#: read it: it is the first argument of every process that Python runs.
FRAMEWORK = ("/Library/Frameworks/Python.framework/Versions/3.12/Resources/Python.app/"
             "Contents/MacOS/Python")
MAC_VENV = "/Users/ada/work/moxi/.venv/bin"
#: Each shipped program with the harness the agent test names for it.
PROGRAMS = [(program, name) for name, row in harnesses.built_in().items()
            for program in row.programs]


class Table:
    """A process view over a table: `read` answers each listed pid, raises `Gone` for an
    unlisted one and what `errors` names for a listed one; `parent` re-reads a pid's
    parent, from `reparented` first; `image` is the file a listed pid runs; `script_text`
    answers from `scripts`, and an empty text for any other path. `session` answers
    `first`, the pid of the first process of the run's session (None: nothing to see).
    `started_by_launchd` answers from `jobs`, the pids `launchctl list` names, and raises
    `Unread` when `jobs` is None."""

    def __init__(self, procs, *, is_windows=False, loose=False, errors=None, reparented=None,
                 scripts=None, first=None, jobs=()):
        self.scripts = {f"{VENV}/moxi": ENTRY, WIN_MOXI: ENTRY} if scripts is None else scripts
        self.procs = {p.pid: p for p in procs}
        self.windows = is_windows
        self.loose = loose
        self.errors = errors or {}
        self.reparented = reparented or {}
        self.first = first
        self.jobs = jobs
        self.reads: list[int] = []
        self.asked_slots = 0

    def read(self, pid):
        self.reads.append(pid)
        if pid in self.errors:
            raise self.errors[pid]
        if pid not in self.procs:
            raise Gone(pid)
        return self.procs[pid]

    def parent(self, pid):
        if pid in self.reparented:
            return self.reparented[pid]
        found = self.procs.get(pid)
        return None if found is None else found.parent

    def image(self, pid):
        return self.procs[pid].image

    def script_text(self, path):
        return self.scripts.get(path, "")

    def session(self, pid):
        return self.first

    def started_by_launchd(self, pid):
        if self.jobs is None:
            raise Unread(pid, "launchctl list failed (exit 1)")
        return pid in self.jobs

    def slots_loose(self):
        self.asked_slots += 1
        return self.loose


def p(argv, *, env=None, unit=None, image=None, shielded=False, name=""):
    """One process's fields but its pid, parent and start time, which `chain` gives."""
    return dict(argv=None if argv is None else tuple(argv),
                env=None if shielded else ({} if env is None else env), unit=unit,
                image=image, shielded=shielded, name=name)


def chain(*procs, first=RUN, top_parent=0):
    out = []
    for at, fields in enumerate(procs):
        pid = first + at
        parent = pid + 1 if at + 1 < len(procs) else top_parent
        out.append(Proc(pid=pid, parent=parent, started=1000.0 - at, **fields))
    return out


def run(**kw):
    values = dict(pid=RUN, executable=f"{VENV}/python", argv0=f"{VENV}/moxi",
                  started_by=None)
    values.update(kw)
    return Run(**values)


ME = p([f"{VENV}/python", f"{VENV}/moxi", "modules"])
SHELL = p(["-bash"])
TERMINAL = p(["/usr/libexec/gnome-terminal-server"])
USER_MANAGER = p(["/usr/lib/systemd/systemd", "--user"], shielded=True)
INIT = p(["/usr/lib/systemd/systemd", "rhgb", "--switched-root"], shielded=True)
PERSON = (SHELL, TERMINAL, USER_MANAGER, INIT)


def found(*procs, view_kw=None, **run_kw):
    return walk(Table(chain(*procs), **(view_kw or {})), run(**run_kw))


# -- a person's own terminal ---------------------------------------------------------------

def test_a_persons_chain_records():
    assert found(ME, *PERSON) is None


def test_an_ssh_login_and_a_sudo_hop_record():
    sshd = p(["sshd-session: ada@pts/0"], shielded=True)
    sudo = p(["sudo", "-u", "ada", "-i"], shielded=True)
    assert found(ME, SHELL, sudo, SHELL, sshd, p(["sshd: /usr/sbin/sshd -D"],
                                                    shielded=True), INIT) is None


def test_a_shielded_process_with_no_command_line_is_passed():
    assert found(ME, SHELL, p(None, shielded=True), INIT) is None


def test_uv_waiting_above_the_run_passes():
    assert found(ME, p(["uv", "run", "moxi", "modules"]), *PERSON) is None
    assert found(ME, p(["/home/ada/.cargo/bin/uvx", "moxi", "modules"]), *PERSON) is None


def test_the_run_itself_is_never_judged_by_its_command_line():
    assert found(p([f"{VENV}/python", "-m", "moxi", "modules"]), *PERSON) is None


# -- E1 ------------------------------------------------------------------------------------

@pytest.mark.parametrize("argv, detail, module", [
    ([f"{VENV}/python", f"{VENV}/moxi", "config"], "moxi", None),
    (["/usr/bin/python3", "-I", f"{VENV}/moxi-slots-server"], "moxi-slots-server", "slots"),
    ([f"{VENV}/python3.12", "-m", "moxi", "run", "x"], "-m moxi", None),
    (["python3", "-m", "moxi.doctor"], "-m moxi.doctor", None),
    (["python", "-I", "-m", "moxi_repo.run"], "-m moxi_repo.run", "repo"),
    (["python", "-Im", "moxi_loadout.pagejob"], "-m moxi_loadout.pagejob", "loadout"),
    (["python", "-W", "ignore", "-mmoxi_loadout"], "-m moxi_loadout", "loadout"),
    ([f"{VENV}/moxi-launcher-job", "x"], "moxi-launcher-job", "launcher"),
    ([FRAMEWORK, f"{MAC_VENV}/moxi-slots-server"], "moxi-slots-server", "slots"),
    ([FRAMEWORK, "-m", "moxi", "run", "x"], "-m moxi", None),
], ids=["moxi", "module-script", "m-moxi", "m-moxi-name", "m-module", "Im", "W-value",
        "script-itself", "framework-script", "framework-m-moxi"])
def test_a_moxi_program_above_the_run_stops_it(argv, detail, module):
    got = found(ME, SHELL, p(argv), *PERSON[1:])
    # The program named is the script an interpreter runs, else the interpreter.
    program = os.path.basename(argv[0]) if detail.startswith("-m") else detail
    assert got == Evidence("E1", RUN + 2, program, detail, module)


@pytest.mark.parametrize("argv", [
    ["python", "-c", "import moxi"],
    ["python", "-m", "moxie"],
    ["python", "-m", "pytest", "moxi"],
    ["python", "/home/ada/moxi-notes.py"],
    ["/usr/bin/moxie"],
    ["moxi-dev", "check"],
    ["vim", "/home/ada/moxi"],
], ids=["c", "m-other", "m-pytest", "script-other", "other", "moxi-dev", "an-argument"])
def test_what_is_not_a_moxi_program_passes(argv):
    assert found(ME, SHELL, p(argv), *PERSON[1:]) is None


def test_a_windows_moxi_exe_is_e1():
    got = walk(Table(chain(p([WIN_EXE, WIN_MOXI], image=WIN_EXE),
                           p([r"C:\WINDOWS\System32\cmd.exe"]),
                           p([r"C:\Other\Scripts\MOXI.EXE", "slots"],
                             image=r"C:\Other\Scripts\MOXI.EXE"),
                           p([r"C:\WINDOWS\explorer.exe"])), is_windows=True),
               run(executable=WIN_EXE, argv0=r"C:\elsewhere\moxi.exe"))
    assert got == Evidence("E1", RUN + 2, "moxi", "moxi")


# -- E2 ------------------------------------------------------------------------------------

@pytest.mark.parametrize(("program", "harness"), PROGRAMS)
def test_an_agent_above_the_run_stops_it(program, harness):
    by_program = found(ME, SHELL, p([f"/home/ada/.local/bin/{program}", "--resume"]),
                       *PERSON[1:])
    by_title = found(ME, SHELL, p([f"{program} --resume x"]), *PERSON[1:])
    for got in (by_program, by_title):
        assert got == Evidence("E2", RUN + 2, program, harness)


def test_an_undumpable_codex_is_still_an_agent():
    got = found(ME, SHELL, p(["codex"], shielded=True), *PERSON[1:])
    assert got == Evidence("E2", RUN + 2, "codex", "codex")


def test_a_harness_resetting_its_tool_shells_env_is_met_above_the_hop():
    hop = p(["env", "-i", "bash"], env={})
    got = found(ME, SHELL, hop, p(["codex", "exec"]), SHELL, *PERSON[1:])
    assert got.kind == "E2" and got.pid == RUN + 3


def test_a_windows_harness_exe_is_an_agent():
    got = walk(Table(chain(p([WIN_EXE, WIN_MOXI], image=WIN_EXE),
                           p([r"C:\Users\ada\bin\Claude.exe"]),
                           p([r"C:\WINDOWS\explorer.exe"])), is_windows=True),
               run(executable=WIN_EXE, argv0=WIN_MOXI))
    assert got == Evidence("E2", RUN + 1, "claude", "claude")


# Codex's Linux tool sandbox runs each tool command in a new pid namespace whose first
# process is `codex-linux-sandbox`: the walk sees no parent above it, and nothing of Codex.
SANDBOX_TOOL = p(["/bin/bash", "-c", "moxi modules"])
HIDDEN = 4242  # a parent pid the view doesn't answer for, and that stays the parent


@pytest.mark.parametrize("top_parent", [0, HIDDEN], ids=["pid-0", "hidden-parent"])
@pytest.mark.parametrize("argv0", ["codex-linux-sandbox",
                                   "/home/ada/.local/bin/codex-linux-sandbox"])
def test_a_namespace_top_a_harness_names_after_itself_stops_it(top_parent, argv0):
    procs = chain(ME, SANDBOX_TOOL, p([argv0, "--sandbox-policy", "{}", "--", "bash"]),
                  top_parent=top_parent)
    got = walk(Table(procs), run())
    assert got == Evidence("E2", RUN + 2, "codex-linux-sandbox", "codex")


def test_a_shielded_namespace_top_is_known_by_its_command_line():
    top = p(["codex-linux-sandbox", "--", "bash"], shielded=True)
    assert found(ME, SANDBOX_TOOL, top) == Evidence("E2", RUN + 2, "codex-linux-sandbox",
                                                    "codex")


def test_under_codexs_sandbox_a_typed_moxi_records_nothing(monkeypatch):
    from moxi.terminal import _record

    monkeypatch.setattr(_record, "keyboard", lambda stdin=None: True)
    view = Table(chain(ME, SANDBOX_TOOL, p(["codex-linux-sandbox", "--", "bash"])))
    env = dict(os.environ)
    outcome = _record.step(env, view=view, run=run())
    assert outcome.kind == _record.FOUND and outcome.found.kind == "E2"
    assert not outcome.path.exists()


def test_a_helpers_line_names_its_harness():
    from moxi.terminal import _lines

    got = found(ME, SANDBOX_TOOL, p(["codex-linux-sandbox", "--", "bash"]))
    what, _ = _lines.found_words(got)
    assert what.startswith("this command runs under Codex (pid 102), an agent")


@pytest.mark.parametrize("suffix", ["", "-", "-x", "-linux-sandbox"])
@pytest.mark.parametrize(("program", "harness"), PROGRAMS)
def test_a_harness_alone_or_followed_by_a_dash_is_an_agent(program, harness, suffix):
    got = found(ME, SHELL, p([f"/usr/local/bin/{program}{suffix}", "x"]), *PERSON[1:])
    assert got == Evidence("E2", RUN + 2, f"{program}{suffix}", harness)


@pytest.mark.parametrize("name", ["codexx", "codexfoo", "claudette", "opencoder", "xcodex",
                                  "my-codex", "codex_x", "codex.exe", "Codex"])
def test_a_near_miss_is_not_an_agent(name):
    # On Linux and macOS a name is matched as spelled: no `.exe` drop and no case folding.
    assert found(ME, SHELL, p([f"/usr/local/bin/{name}"]), *PERSON[1:]) is None


@pytest.mark.parametrize(("argv0", "program", "harness"), [
    (r"C:\Users\ada\bin\codex.exe", "codex", "codex"),
    (r"C:\Users\ada\bin\CODEX.EXE", "codex", "codex"),
    ("codex-command-runner.exe", "codex-command-runner", "codex"),
    (r"C:\x\Codex-Command-Runner.EXE", "codex-command-runner", "codex"),
    (r"C:\x\OpenCode-x.Exe", "opencode-x", "opencode"),
    ("Claude", "claude", "claude"),
])
def test_on_windows_a_harness_matches_without_exe_and_case(argv0, program, harness):
    got = walk(Table(chain(p([WIN_EXE, WIN_MOXI], image=WIN_EXE), p([argv0]),
                           p([r"C:\WINDOWS\explorer.exe"])), is_windows=True),
               run(executable=WIN_EXE, argv0=WIN_MOXI))
    assert got == Evidence("E2", RUN + 1, program, harness)


@pytest.mark.parametrize("argv0", [r"C:\x\codexx.exe", r"C:\x\My-Codex.exe",
                                   r"C:\x\codex.exe.bak"])
def test_on_windows_a_near_miss_is_not_an_agent(argv0):
    got = walk(Table(chain(p([WIN_EXE, WIN_MOXI], image=WIN_EXE), p([argv0]),
                           p([r"C:\WINDOWS\explorer.exe"])), is_windows=True),
               run(executable=WIN_EXE, argv0=WIN_MOXI))
    assert got is None


# Claude Code's Linux sandbox runs the tool command under its own binary run from a file
# descriptor, so its namespace's first process is named `/proc/self/fd/3`; and Claude Code
# sets `CLAUDECODE` for every tool command. Either sign alone stops the record.
FD_TOP = p(["/proc/self/fd/3", "--sandbox", "--", "bash"])


@pytest.mark.parametrize("fd", ["/proc/self/fd/3", "/proc/self/fd/12"])
@pytest.mark.parametrize("top_parent", [0, HIDDEN], ids=["pid-0", "hidden-parent"])
def test_a_namespace_top_run_from_a_file_descriptor_stops_it(fd, top_parent):
    procs = chain(ME, SANDBOX_TOOL, p([fd, "--", "bash"]), top_parent=top_parent)
    got = walk(Table(procs), run())  # no tool mark in the run's environment
    assert got == Evidence("E2", RUN + 2, fd.rsplit("/", 1)[1], fd)


def test_a_shielded_top_run_from_a_file_descriptor_is_known_by_its_command_line():
    top = p(["/proc/self/fd/3"], shielded=True)
    assert found(ME, SANDBOX_TOOL, top) == Evidence("E2", RUN + 2, "3", "/proc/self/fd/3")


@pytest.mark.parametrize("procs", [
    # Not a top: something visible is above it.
    (SANDBOX_TOOL, p(["/proc/self/fd/3"]), *PERSON),
    # A top whose first argument is something else.
    (SHELL, TERMINAL, USER_MANAGER, p(["/sbin/init", "/proc/self/fd/3"], shielded=True)),
    # Near misses, as tops.
    (SANDBOX_TOOL, p(["/proc/selfx/fd/3"])),
    (SANDBOX_TOOL, p(["/proc/self/fd/"])),
    (SANDBOX_TOOL, p(["/proc/self/fd/3x"])),
    (SANDBOX_TOOL, p(["/proc/1/fd/3"])),
], ids=["not-a-top", "later-argument", "selfx", "no-number", "not-a-number", "other-pid"])
def test_a_file_descriptor_path_elsewhere_records(procs):
    assert found(ME, *procs) is None


@pytest.mark.parametrize("value", ["1", ""], ids=["one", "empty"])
def test_a_tool_mark_in_the_runs_start_env_stops_it_before_any_read(value):
    from moxi import _mark

    marks = _mark.present({"CLAUDECODE": value}, ["CLAUDECODE"])
    view = Table(chain(ME, *PERSON))
    got = walk(view, run(tool_marks=marks))
    assert got == Evidence("E2", RUN, "moxi", "CLAUDECODE")
    assert view.reads == []


def test_the_runs_own_mark_comes_before_its_tool_mark_and_before_any_read():
    view = Table(chain(ME, *PERSON))
    got = walk(view, run(started_by="", tool_marks=("CLAUDECODE",)))
    assert got == Evidence("E4", RUN, "moxi", "")
    assert view.reads == []


def test_a_run_with_neither_mark_records():
    view = Table(chain(ME, *PERSON))
    assert walk(view, run(started_by=None, tool_marks=())) is None
    assert view.reads == [RUN, RUN + 1, RUN + 2, RUN + 3, RUN + 4]


@pytest.mark.parametrize(("env", "fold", "marks"), [
    ({"CLAUDECODE": "1"}, False, ("CLAUDECODE",)),
    ({"CLAUDECODE": ""}, False, ("CLAUDECODE",)),
    ({"claudecode": "1"}, False, ()),
    ({"claudecode": "1"}, True, ("CLAUDECODE",)),
    ({"CLAUDECODEX": "1", "CLAUDE": "1"}, True, ()),
    ({}, False, ()),
], ids=["set", "empty", "posix-case", "windows-case", "near-miss", "none"])
def test_which_tool_marks_an_env_holds(env, fold, marks):
    from moxi import _mark

    assert _mark.present(env, ["CLAUDECODE"], fold=fold) == marks


def test_the_run_carries_the_table_s_tool_marks_its_start_env_held(monkeypatch):
    monkeypatch.setattr(_mark, "start_names", frozenset({"CLAUDECODE", "PATH", "CODEX_RUN"}))
    assert Run.here().tool_marks == ("CLAUDECODE",)
    monkeypatch.setattr(_mark, "start_names", frozenset({"PATH"}))
    assert Run.here().tool_marks == ()


@pytest.mark.parametrize(("procs", "marks"), [
    ((ME, SANDBOX_TOOL, FD_TOP), ()),
    ((ME, *PERSON), ("CLAUDECODE",)),
], ids=["fd-top", "tool-mark"])
def test_under_claude_codes_sandbox_a_typed_moxi_records_nothing(monkeypatch, procs, marks):
    from moxi.terminal import _record

    monkeypatch.setattr(_record, "keyboard", lambda stdin=None: True)
    outcome = _record.step(dict(os.environ), view=Table(chain(*procs)),
                           run=run(tool_marks=marks))
    assert outcome.kind == _record.FOUND and outcome.found.kind == "E2"
    assert not outcome.path.exists()


def test_an_agent_s_words_name_it_by_the_table_s_display_name():
    from moxi.terminal import _lines

    for program, words in [("claude", "Claude Code"), ("codex", "Codex"),
                           ("opencode", "OpenCode"), ("grok", "Grok Build"),
                           ("muse", "Muse Code"), ("agy", "Antigravity"), ("pi", "Pi")]:
        what, step = _lines.found_words(found(ME, SHELL, p([program]), *PERSON[1:]))
        assert what == (f"this command runs under {words} (pid {RUN + 2}), an agent, and "
                        "nothing an agent runs records")
        assert step == "type it in a terminal of your own"


def test_the_words_for_a_row_of_yours_and_its_mark():
    from moxi.terminal import _lines

    moxi.config.add_item("moxi", "harnesses", {
        "name": "kilo", "display_name": "Kilo CLI", "programs": ["kilo"],
        "tool_marks": ["KILO_RUN"]}, by="test")
    what, _ = _lines.found_words(found(ME, SHELL, p(["kilo"]), *PERSON[1:]))
    assert what.startswith("this command runs under Kilo CLI (pid 102), an agent")
    what, _ = _lines.found_words(Evidence("E2", RUN, "moxi", "KILO_RUN"))
    assert what.startswith("this command runs in a Kilo CLI tool command (its "
                           "environment carries KILO_RUN)")
    what, _ = _lines.found_words(Evidence("E2", RUN, "moxi", "nobody"))
    assert what.startswith("this command runs under nobody (pid 100)")


def test_each_sign_has_its_own_line():
    from moxi.terminal import _lines

    by_fd, _ = _lines.found_words(found(ME, SANDBOX_TOOL, FD_TOP))
    by_mark, _ = _lines.found_words(found(ME, *PERSON, tool_marks=("CLAUDECODE",)))
    assert by_fd.startswith("this command runs under a program started from a file "
                            "descriptor (pid 102)")
    assert by_mark.startswith("this command runs in a Claude Code tool command (its "
                              "environment carries CLAUDECODE)")


# -- E3 ------------------------------------------------------------------------------------

def test_a_cgroup_naming_a_moxi_unit_stops_it():
    tmux = p(["/usr/bin/tmux", "-D", "-S", "/run/user/1000/moxi/slots/tmux"],
             unit="moxi-slots-server.service")
    got = found(ME, SHELL, tmux, USER_MANAGER, INIT)
    assert got == Evidence("E3", RUN + 2, "tmux", "moxi-slots-server.service", "slots")


@pytest.mark.parametrize("unit", ["moxi-h3f9a2c1d-slots-server.service",
                                  "moxi.h3f9a2c1d.slots.server"])
def test_a_tagged_homes_unit_names_its_module_not_the_tag(unit):
    tmux = p(["tmux"], unit=unit)
    got = found(ME, SHELL, tmux, USER_MANAGER, INIT)
    assert got == Evidence("E3", RUN + 2, "tmux", unit, "slots")


def test_the_runs_own_unit_stops_it():
    me = p(ME["argv"], unit="moxi-slots-server.service")
    assert found(me, *PERSON).kind == "E3"


def test_a_launchd_job_naming_the_tmux_pid_stops_it():
    listed = _view.launchd_units(textwrap.dedent("""\
        PID\tStatus\tLabel
        -\t0\tcom.apple.something
        4121\t0\tmoxi.slots.server
        77\t0\tcom.example.moxi.slots.server
        """))
    assert listed == {4121: "moxi.slots.server"}
    procs = chain(ME, SHELL, p(["tmux"], unit=listed[4121]), USER_MANAGER)
    assert walk(Table(procs), run()) == Evidence("E3", RUN + 2, "tmux", "moxi.slots.server",
                                                 "slots")


def test_launchd_list_names_every_running_pid_and_the_view_reads_it_once(monkeypatch):
    text = textwrap.dedent("""\
        PID\tStatus\tLabel
        -\t0\tcom.apple.something
        4121\t0\tmoxi.slots.server
        77\t0\tcom.example.other
        """)
    assert _view.launchd_pids(text) == {4121, 77}
    calls = []

    def fake_run(argv, **_kw):
        calls.append(list(argv))
        return subprocess.CompletedProcess(argv, 0, stdout=text.encode(), stderr=b"")

    monkeypatch.setattr("moxi.proc.run", fake_run)
    view = _view.MacView(uid=501)
    assert view._launchd_units() == {4121: "moxi.slots.server"}
    assert view.started_by_launchd(4121) is True
    assert view.started_by_launchd(77) is True
    assert view.started_by_launchd(3) is False
    assert calls == [["launchctl", "list"]]


def test_a_launchd_list_the_view_cannot_read_is_unread(monkeypatch):
    def fake_run(argv, **_kw):
        return subprocess.CompletedProcess(argv, 1, stdout=b"", stderr=b"no")

    monkeypatch.setattr("moxi.proc.run", fake_run)
    with pytest.raises(Unread) as caught:
        _view.MacView(uid=501).started_by_launchd(12)
    assert caught.value.error == "launchctl list failed (exit 1)"
    assert _view._View().started_by_launchd(1) is True


@pytest.mark.parametrize("line, unit", [
    (b"0::/user.slice/user-1000.slice/user@1000.service/app.slice/moxi-slots-server.service\n",
     "moxi-slots-server.service"),
    (b"12:pids:/x\n1:name=systemd:/user.slice/user@1000.service/moxi-ui-shell.service\n",
     "moxi-ui-shell.service"),
    (b"0::/user.slice/user-1000.slice/user@1000.service/app.slice/vte-spawn-1.scope\n", None),
    (b"0::/user.slice/user-1000.slice/user@1000.service/app.slice/moxi.service\n", None),
])
def test_the_cgroup_reader_finds_the_cores_unit(line, unit):
    assert _view._cgroup_unit(line) == unit


def test_a_unit_that_is_not_the_cores_passes():
    assert found(ME, SHELL, p(["tmux"], unit="tmux-server.service"), USER_MANAGER) is None


# -- E4 ------------------------------------------------------------------------------------

def test_an_ancestors_start_env_with_the_mark_stops_it():
    marked = p(["/usr/bin/script", "-q"], env={_mark.STARTED_BY_ENV: "moxi-launcher-job"})
    got = found(ME, SHELL, marked, *PERSON[1:])
    assert got == Evidence("E4", RUN + 2, "script", "moxi-launcher-job")


def test_the_runs_own_env_is_read_from_what_moxi_noted_at_import():
    # The run's own start environment in the view is not what decides; the noted value is.
    me = p(ME["argv"], env={_mark.STARTED_BY_ENV: "ignored"})
    assert found(me, *PERSON) is None
    got = found(ME, *PERSON, started_by="by hand")
    assert got == Evidence("E4", RUN, "moxi", "by hand")


def test_a_shielded_process_is_not_judged_by_the_mark():
    hidden = Proc(pid=RUN + 1, parent=0, started=1.0, argv=("sudo",),
                  env={_mark.STARTED_BY_ENV: "x"}, shielded=True)
    assert walk(Table([*chain(ME, top_parent=RUN + 1), hidden]), run()) is None


def test_on_windows_any_spelling_of_the_mark_counts():
    got = walk(Table(chain(p([WIN_EXE, WIN_MOXI], image=WIN_EXE),
                           p([r"C:\x\pwsh.exe"], env={"moxi_started_by": "m"}),
                           p([r"C:\WINDOWS\explorer.exe"])), is_windows=True),
               run(executable=WIN_EXE, argv0=WIN_MOXI))
    assert got == Evidence("E4", RUN + 1, "pwsh", "m")


# -- the Windows entry chain ---------------------------------------------------------------

PWSH = p([r"C:\Program Files\PowerShell\7\pwsh.exe"])
WT = p([r"C:\Program Files\WindowsApps\Microsoft.WindowsTerminal\WindowsTerminal.exe"])
EXPLORER = p([r"C:\WINDOWS\explorer.exe"])


def windows(*procs, executable=WIN_EXE, argv0=WIN_MOXI, **run_kw):
    return walk(Table(chain(*procs), is_windows=True),
                run(executable=executable, argv0=argv0, **run_kw))


def test_the_interpreter_under_its_own_moxi_exe_records():
    me = p([WIN_EXE, WIN_MOXI, "modules"], image=WIN_EXE)
    launcher = p([WIN_MOXI, "modules"], image=WIN_MOXI)
    assert windows(me, launcher, PWSH, WT, EXPLORER) is None


def test_the_interpreter_under_a_venv_redirector_under_its_moxi_exe_records():
    me = p([WIN_BASE, WIN_MOXI, "modules"], image=WIN_BASE)
    redirector = p([WIN_EXE, WIN_MOXI, "modules"], image=WIN_EXE)
    launcher = p([WIN_MOXI, "modules"], image=WIN_MOXI)
    assert windows(me, redirector, launcher, PWSH, WT, EXPLORER) is None


def test_images_compare_after_folding_case_and_slashes():
    me = p([WIN_EXE, WIN_MOXI], image=WIN_EXE)
    launcher = p([WIN_MOXI], image=WIN_MOXI.upper().replace("\\", "/"))
    assert windows(me, launcher, PWSH, EXPLORER) is None


def test_a_moxi_exe_that_is_not_the_runs_own_launcher_is_e1():
    me = p([WIN_EXE, WIN_MOXI], image=WIN_EXE)
    other = p([r"C:\Other\moxi.exe"], image=r"C:\Other\moxi.exe")
    got = windows(me, other, PWSH, EXPLORER)
    assert got == Evidence("E1", RUN + 1, "moxi", "moxi")


# The uv and pip launchers strip a trailing `.exe` (case sensitively) from `sys.argv[0]`
# before the run's `cli.main` reads it, so a typed `moxi` gives `...\moxi`.
WIN_STRIPPED = WIN_SCRIPTS + r"\moxi"


def test_the_launchers_stripped_argv0_still_names_it():
    me = p([WIN_EXE, WIN_MOXI, "modules"], image=WIN_EXE)
    launcher = p(["moxi", "modules"], image=WIN_MOXI)
    assert windows(me, launcher, PWSH, WT, EXPLORER, argv0=WIN_STRIPPED) is None


def test_the_stripped_argv0_names_the_launcher_above_a_venv_redirector():
    me = p([WIN_BASE, WIN_MOXI, "modules"], image=WIN_BASE)
    redirector = p([WIN_EXE, WIN_MOXI, "modules"], image=WIN_EXE)
    launcher = p(["moxi", "modules"], image=WIN_MOXI.upper())
    assert windows(me, redirector, launcher, PWSH, EXPLORER, argv0=WIN_STRIPPED) is None


@pytest.mark.parametrize("argv0", [WIN_MOXI, WIN_SCRIPTS + r"\moxi.EXE"])
def test_an_unstripped_argv0_names_the_launcher(argv0):
    # `moxi.EXE` (as `shutil.which` spells it from PATHEXT) is left alone by the strip.
    me = p([WIN_EXE, argv0], image=WIN_EXE)
    launcher = p([argv0], image=WIN_MOXI)
    assert windows(me, launcher, PWSH, EXPLORER, argv0=argv0) is None


@pytest.mark.parametrize("argv0", [WIN_STRIPPED, WIN_MOXI])
def test_another_paths_moxi_exe_is_e1_whatever_the_argv0(argv0):
    me = p([WIN_EXE, WIN_MOXI], image=WIN_EXE)
    other = p([r"C:\Other\moxi.exe"], image=r"C:\Other\moxi.exe")
    got = windows(me, other, PWSH, EXPLORER, argv0=argv0)
    assert got == Evidence("E1", RUN + 1, "moxi", "moxi")


def test_exe_is_put_back_only_when_argv0_lacks_it():
    me = p([WIN_EXE, WIN_MOXI], image=WIN_EXE)
    # Skipped as the launcher it would pass; judged above the chain, its `moxi` is E1.
    doubled = p(["moxi"], image=WIN_SCRIPTS + r"\moxi.EXE.exe")
    got = windows(me, doubled, PWSH, EXPLORER, argv0=WIN_SCRIPTS + r"\moxi.EXE")
    assert got == Evidence("E1", RUN + 1, "moxi", "moxi")


# `py -m moxi modules`: py.exe starts the interpreter as a child and waits.
PY = r"C:\Users\ada\AppData\Local\Programs\Python\Launcher\py.exe"
WIN_PY312 = r"C:\Users\ada\AppData\Local\Programs\Python\Python312\python.exe"
WIN_MAIN = (r"C:\Users\ada\AppData\Local\Programs\Python\Python312\Lib\site-packages"
            r"\moxi\__main__.py")
PY_RUN = dict(executable=WIN_PY312, argv0=WIN_MAIN,
              orig_argv=(WIN_PY312, "-m", "moxi", "modules"))


@pytest.mark.parametrize("argv", [
    ["py", "-m", "moxi", "modules"],
    [PY, "-3.12", "-m", "moxi", "modules"],
    ["py.exe", "-3", "-m", "moxi", "modules"],
    ["py", "-V:3.12", "-m", "moxi", "modules"],
])
def test_py_m_moxi_under_its_own_py_exe_records(argv):
    me = p([WIN_PY312, "-m", "moxi", "modules"], image=WIN_PY312)
    launcher = p(argv, image=PY.upper())
    assert windows(me, launcher, PWSH, EXPLORER, **PY_RUN) is None


def test_py_m_moxi_under_a_venv_redirector_under_its_own_py_exe_records():
    me = p([WIN_BASE, "-m", "moxi", "modules"], image=WIN_BASE)
    redirector = p([WIN_EXE, "-m", "moxi", "modules"], image=WIN_EXE)
    launcher = p(["py", "-m", "moxi", "modules"], image=PY)
    got = windows(me, redirector, launcher, PWSH, EXPLORER, executable=WIN_EXE,
                  argv0=WIN_MAIN, orig_argv=(WIN_BASE, "-m", "moxi", "modules"))
    assert got is None


@pytest.mark.parametrize(("argv", "detail", "module"), [
    (["py", "-m", "moxi_comms.adapters.window"], "-m moxi_comms.adapters.window", "comms"),
    (["py", "-m", "moxi", "slots"], "-m moxi", None),
    (["py", "-3.12", "-m", "moxi", "modules", "--all"], "-m moxi", None),
    # Interpreter options the run was not given: not its own launcher, so judged (E1).
    (["py", "-X", "utf8", "-m", "moxi", "modules"], "-m moxi", None),
])
def test_a_py_exe_running_another_module_or_other_arguments_stops_it(argv, detail, module):
    me = p([WIN_PY312, "-m", "moxi", "modules"], image=WIN_PY312)
    launcher = p(argv, image=PY)
    got = windows(me, launcher, PWSH, EXPLORER, **PY_RUN)
    assert got == Evidence("E1", RUN + 1, "py", detail, module)


def test_a_py_exe_running_a_script_is_judged_as_any_process():
    me = p([WIN_PY312, "-m", "moxi", "modules"], image=WIN_PY312)
    launcher = p(["py", r"C:\x\tool.py", "-m", "moxi", "modules"], image=PY)
    assert windows(me, launcher, PWSH, EXPLORER, **PY_RUN) is None
    above = p([WIN_MOXI, "slots"], image=WIN_MOXI)
    got = windows(me, launcher, above, PWSH, EXPLORER, **PY_RUN)
    assert got == Evidence("E1", RUN + 2, "moxi", "moxi")


PYW = r"C:\Users\ada\AppData\Local\Programs\Python\Launcher\pyw.exe"


@pytest.mark.parametrize(("argv", "program", "detail", "module"), [
    # The very command line `py.exe` would be matched for as the run's own launcher.
    (["pyw", "-m", "moxi", "modules"], "pyw", "-m moxi", None),
    ([PYW, "-3.12", "-m", "moxi", "modules"], "pyw", "-m moxi", None),
    (["pyw.exe", "-m", "moxi_comms.adapters.window"], "pyw", "-m moxi_comms.adapters.window",
     "comms"),
    # No `-m moxi`: a Moxi module's GUI script, run by pyw.
    (["pyw", WIN_SCRIPTS + r"\moxi-slots-server-script.pyw"], "moxi-slots-server",
     "moxi-slots-server", "slots"),
])
def test_pyw_above_the_run_is_e1_and_never_its_own_launcher(argv, program, detail, module):
    # Only py.exe is matched as the run's own launcher: pyw has no console, so a run typed
    # at a keyboard never sits under it, and one that does stops at it.
    me = p([WIN_PY312, "-m", "moxi", "modules"], image=WIN_PY312)
    launcher = p(argv, image=PYW)
    got = windows(me, launcher, PWSH, EXPLORER, **PY_RUN)
    assert got == Evidence("E1", RUN + 1, program, detail, module)


def test_a_py_version_tag_is_passed_over_whole():
    # `-V:Company/Tag` holds an `m`, which is no `-m`.
    got = windows(p([WIN_PY312, "-m", "moxi", "modules"], image=WIN_PY312),
                  p(["py", "-V:Company/Tag", "tool.py"]), PWSH, EXPLORER, **PY_RUN)
    assert got is None


def test_a_py_exe_that_is_not_the_direct_parent_stops_it():
    me = p([WIN_PY312, "-m", "moxi", "modules"], image=WIN_PY312)
    between = p([r"C:\x\conhost.exe"])
    launcher = p(["py", "-m", "moxi", "modules"], image=PY)
    got = windows(me, between, launcher, PWSH, EXPLORER, **PY_RUN)
    assert got == Evidence("E1", RUN + 2, "py", "-m moxi", None)


def test_a_py_exe_is_matched_only_for_a_run_started_with_m():
    me = p([WIN_EXE, WIN_MOXI, "modules"], image=WIN_EXE)
    launcher = p(["py", "-m", "moxi", "modules"], image=PY)
    got = windows(me, launcher, PWSH, EXPLORER, argv0=WIN_STRIPPED,
                  orig_argv=(WIN_EXE, WIN_MOXI, "modules"))
    assert got is not None and got.kind == "E1"


def test_a_launcher_that_is_not_the_direct_parent_is_e1():
    me = p([WIN_EXE, WIN_MOXI], image=WIN_EXE)
    between = p([r"C:\x\conhost.exe"])
    launcher = p([WIN_MOXI], image=WIN_MOXI)
    assert windows(me, between, launcher, PWSH, EXPLORER).kind == "E1"


def test_a_redirector_that_is_not_the_direct_parent_is_e1():
    me = p([WIN_BASE, WIN_MOXI], image=WIN_BASE)
    launcher = p([WIN_MOXI], image=WIN_MOXI)
    redirector = p([WIN_EXE, WIN_MOXI], image=WIN_EXE)
    # Launcher first, then a redirector: only the order redirector, launcher is the chain.
    got = windows(me, launcher, redirector, PWSH, EXPLORER)
    assert got == Evidence("E1", RUN + 2, "moxi", "moxi")


def test_no_redirector_is_skipped_when_the_run_is_its_own_image():
    me = p([WIN_EXE, WIN_MOXI], image=WIN_EXE)
    twin = p([WIN_EXE, WIN_MOXI], image=WIN_EXE)
    assert windows(me, twin, PWSH, EXPLORER).kind == "E1"


def test_a_moxi_program_above_the_runs_own_launcher_is_e1():
    me = p([WIN_EXE, WIN_MOXI], image=WIN_EXE)
    launcher = p([WIN_MOXI], image=WIN_MOXI)
    adapter = p([r"C:\x\python.exe", "-m", "moxi_comms.adapters.window"])
    got = windows(me, launcher, PWSH, adapter, EXPLORER)
    assert got == Evidence("E1", RUN + 3, "python", "-m moxi_comms.adapters.window", "comms")


def test_the_entry_chain_is_judged_by_the_mark():
    me = p([WIN_EXE, WIN_MOXI], image=WIN_EXE)
    launcher = p([WIN_MOXI], image=WIN_MOXI, env={_mark.STARTED_BY_ENV: "moxi"})
    got = windows(me, launcher, PWSH, EXPLORER)
    assert got == Evidence("E4", RUN + 1, "moxi", "moxi")


def test_on_windows_a_parent_started_after_its_child_ends_the_walk():
    procs = chain(p([WIN_EXE, WIN_MOXI], image=WIN_EXE), PWSH,
                  p([r"C:\Other\moxi.exe"], image=r"C:\Other\moxi.exe"))
    procs[2] = Proc(**{**procs[2].__dict__, "started": 5000.0})
    assert walk(Table(procs, is_windows=True), run(executable=WIN_EXE, argv0=WIN_MOXI)) is None


def test_on_windows_a_parent_pid_with_no_process_ends_the_walk():
    procs = chain(p([WIN_EXE, WIN_MOXI], image=WIN_EXE), PWSH, top_parent=999)
    assert walk(Table(procs, is_windows=True), run(executable=WIN_EXE, argv0=WIN_MOXI)) is None


# -- the walk's limits on Linux and macOS -------------------------------------------------

def test_over_posix_nothing_above_the_run_is_skipped():
    # A moxi script above the run's own process is a Moxi program, even with the run's
    # own script and interpreter: on Linux and macOS no launcher process exists.
    got = found(ME, p([f"{VENV}/python", f"{VENV}/moxi", "config"]), *PERSON)
    assert got.kind == "E1" and got.pid == RUN + 1


def test_a_parent_that_ended_during_the_walk_is_n1():
    procs = chain(ME, SHELL, TERMINAL, INIT)
    view = Table([q for q in procs if q.pid != RUN + 2], reparented={RUN + 1: 1})
    assert walk(view, run()) == Undecided("N1", "ended", RUN + 2)


def test_a_parent_started_after_its_child_is_n1():
    procs = chain(ME, SHELL, TERMINAL, INIT)
    procs[2] = Proc(**{**procs[2].__dict__, "started": 5000.0})
    assert walk(Table(procs), run()) == Undecided("N1", "ended", RUN + 2,
                                                 "gnome-terminal-server")


def test_a_parent_the_system_hides_ends_the_walk():
    procs = chain(ME, SHELL, TERMINAL, INIT)
    view = Table([q for q in procs if q.pid != RUN + 2])
    assert walk(view, run()) is None


# -- a run whose starter has ended ---------------------------------------------------------

CUT = Undecided("N1", "cut", RUN, "moxi")
SYSTEMD = "/usr/lib/systemd/systemd"
#: Each manager that adopts a process, as its processes' chain above the adopted one.
ADOPTERS = {
    "systemd-user": [p([SYSTEMD, "--user"], shielded=True), INIT],
    "systemd": [INIT],
    "init": [p(["/sbin/init"], shielded=True)],
    "launchd": [p(None, shielded=True, name="launchd")],
}


def cut_chain(*procs):
    """`procs` from the run up, the last one the first process (pid 1)."""
    out = chain(*procs)
    top = out[-1]
    out[-1] = Proc(**{**top.__dict__, "pid": 1})
    out[-2] = Proc(**{**out[-2].__dict__, "parent": 1})
    return out


@pytest.mark.parametrize("adopter", ADOPTERS)
def test_a_run_whose_sessions_first_process_is_not_above_it_is_cut_off(adopter):
    assert walk(Table(cut_chain(ME, *ADOPTERS[adopter]), first=77), run()) == CUT


@pytest.mark.parametrize("adopter", ADOPTERS)
@pytest.mark.parametrize("below", [(ME,), (ME, SHELL)], ids=["the-run", "a-shell"])
def test_a_session_a_manager_adopted_is_cut_off(adopter, below):
    procs = cut_chain(*below, *ADOPTERS[adopter])
    assert walk(Table(procs, first=RUN + len(below) - 1), run()) == CUT


@pytest.mark.parametrize(("below", "jobs", "expected"), [
    ((ME,), (), CUT),
    ((ME, SHELL), (), CUT),
    ((ME, SHELL), "under", None),
], ids=["the-run", "a-shell", "a-launchd-job"])
def test_launchds_own_session_cuts_off_what_launchd_adopted(below, jobs, expected):
    procs = cut_chain(*below, *ADOPTERS["launchd"])
    if jobs == "under":
        jobs = {RUN + len(below) - 1}
    assert walk(Table(procs, first=1, jobs=jobs), run()) == expected


def test_an_unreadable_launchd_list_ends_the_walk_unread():
    procs = cut_chain(ME, *ADOPTERS["launchd"])
    got = walk(Table(procs, first=1, jobs=None), run())
    assert got == Undecided("N1", "unread", RUN, "moxi", "launchctl list failed (exit 1)")


def test_a_topmost_session_leader_that_is_not_launchd_records():
    assert walk(Table(cut_chain(ME, SHELL, p(["/usr/bin/tini", "--", "bash"])),
                      first=1), run()) is None


def test_what_the_climb_finds_in_launchds_session_still_wins():
    view = Table(cut_chain(ME, p(["claude"]), *ADOPTERS["launchd"]), first=1)
    assert walk(view, run()) == Evidence("E2", RUN + 1, "claude", "claude")
    assert _walk.agent(view, run()) == "claude"
    assert _walk.first_module(view, run()) is None


@pytest.mark.parametrize("host", [
    ["/usr/libexec/gnome-terminal-server"], ["tmux: server (/tmp/tmux-1/default)"],
    ["mosh-server", "new"], ["/init"]], ids=["terminal", "tmux", "mosh", "wsl-relay"])
def test_a_shell_under_what_opened_its_terminal_records(host):
    for adopter in ADOPTERS.values():
        procs = cut_chain(ME, SHELL, p(host), *adopter)
        assert walk(Table(procs, first=RUN + 1), run()) is None


def test_a_console_login_that_systemd_started_records():
    procs = cut_chain(ME, SHELL, p(["login", "-p", "--"], shielded=True), INIT)
    assert walk(Table(procs, first=RUN + 2), run()) is None


@pytest.mark.parametrize(("own", "expected"), [(True, None), (False, CUT)])
def test_a_shell_systemd_started_records_and_one_that_inherited_the_variable_not(
        own, expected):
    env = {"SYSTEMD_EXEC_PID": str(RUN + 1 if own else 4242)}
    procs = cut_chain(ME, p(["-bash"], env=env), INIT)
    assert walk(Table(procs, first=RUN + 1), run()) == expected


@pytest.mark.parametrize("host", [["ttyd", "bash"], ["/usr/bin/tini", "--", "bash"],
                                  ["/usr/bin/python3", "/usr/local/bin/jupyter-lab"]])
def test_a_containers_first_process_that_opened_the_terminal_records(host):
    assert walk(Table(cut_chain(ME, SHELL, p(host)), first=RUN + 1), run()) is None


def test_a_session_begun_outside_the_namespace_records():
    assert walk(Table(cut_chain(ME, SHELL, p(["bash"])), first=None), run()) is None


@pytest.mark.parametrize(("seen", "expected"), [(False, None), (True, CUT)])
def test_below_a_hidden_parent_only_a_first_process_in_sight_shows_a_cut(seen, expected):
    procs = chain(ME, SHELL, top_parent=999)
    if seen:
        procs.append(Proc(pid=77, parent=1, started=1.0, argv=("bash",), env={}))
    assert walk(Table(procs, first=77), run()) == expected


def test_what_the_climb_finds_wins_over_a_cut():
    view = Table(cut_chain(ME, p(["claude"]), *ADOPTERS["systemd-user"]), first=77)
    assert walk(view, run()) == Evidence("E2", RUN + 1, "claude", "claude")


@pytest.mark.parametrize("how", ["gone", "started-later"])
@pytest.mark.parametrize("launched", [False, True], ids=["bare", "under-its-launcher"])
def test_on_windows_a_run_with_no_living_starter_is_cut_off(how, launched):
    me = p([WIN_EXE, WIN_MOXI, "modules"], image=WIN_EXE)
    entry = [me] + [p([WIN_MOXI, "modules"], image=WIN_MOXI)] * launched
    if how == "gone":
        procs = chain(*entry, top_parent=999)
    else:
        procs = chain(*entry, PWSH)
        procs[-1] = Proc(**{**procs[-1].__dict__, "started": 5000.0})
    assert walk(Table(procs, is_windows=True),
                run(executable=WIN_EXE, argv0=WIN_MOXI)) == Undecided(
                    "N1", "cut", RUN, "moxi")


#: Starts the code it is given, in a session of its own when told so, and ends at once.
_STARTER = textwrap.dedent("""\
    import os, subprocess, sys
    subprocess.Popen([sys.executable, "-c", sys.argv[1], str(os.getpid())],
                     start_new_session=sys.argv[2] == "own")
""")
#: Waits until the process it is given, its starter, has ended, then walks.
_CUT_OFF = textwrap.dedent("""\
    import dataclasses, json, os, sys, time
    import psutil
    import moxi.terminal as t
    starter, end = int(sys.argv[1]), time.monotonic() + 30
    while (psutil.pid_exists(starter) if sys.platform == "win32"
           else os.getppid() == starter):
        assert time.monotonic() < end, "the starter never ended"
        time.sleep(0.02)
    found = t.walk()
    print(json.dumps([os.getpid(), found and dataclasses.asdict(found)]), flush=True)
""")


@pytest.mark.parametrize("session", ["shared", "own"])
def test_live_a_run_whose_starter_ended_is_not_a_persons(session):
    """The run's environment holds no mark, yet the walk doesn't let it record: its
    starter has ended. What adopts such a run can itself be an agent, as where Claude
    Code is the first process of a container; the climb then finds it, which wins."""
    import json

    marks = {mark for row in harnesses.built_in().values() for mark in row.tool_marks}
    env = {k: v for k, v in os.environ.items() if k not in {*marks, _mark.STARTED_BY_ENV}}
    done = subprocess.run([sys.executable, "-c", _STARTER, _CUT_OFF, session], env=env,
                          capture_output=True, text=True, timeout=90)
    assert done.stdout.strip(), done.stderr
    pid, got = json.loads(done.stdout.strip().splitlines()[-1])
    assert got is not None, done.stderr
    if "reason" in got:
        assert (got["reason"], got["pid"]) == ("cut", pid), (got, done.stderr)
    else:
        assert got["pid"] != pid, (got, done.stderr)


def test_an_unreadable_process_that_is_not_shielded_is_n1():
    view = Table(chain(ME, *PERSON), errors={RUN + 2: Unread(RUN + 2, "EIO", "kitty")})
    assert walk(view, run()) == Undecided("N1", "unread", RUN + 2, "kitty", "EIO")


def test_a_loop_is_n1():
    procs = chain(ME, SHELL, TERMINAL, top_parent=RUN + 1)
    assert walk(Table(procs), run()) == Undecided("N1", "loop", RUN + 1)


@pytest.mark.parametrize("depth, result", [(64, None), (65, Undecided("N1", "deep", RUN + 64))])
def test_a_walk_reads_at_most_64_processes(depth, result):
    procs = chain(ME, *[SHELL] * (depth - 1))
    assert len(procs) == depth
    assert walk(Table(procs), run()) == result


def test_an_unreadable_run_is_n1():
    view = Table(chain(ME, *PERSON), errors={RUN: Unread(RUN, "EIO")})
    assert walk(view, run()).kind == "N1"


# -- N2 ------------------------------------------------------------------------------------

TMUX = p(["tmux", "new-session"])
TMUX_TITLE = p(["tmux: server (/tmp/tmux-1000/default)"])


@pytest.mark.parametrize("tmux", [TMUX, TMUX_TITLE], ids=["argv", "title"])
def test_a_tmux_server_nothing_places_is_n2_while_slots_runs_outside_a_unit(tmux):
    got = found(ME, SHELL, tmux, USER_MANAGER, INIT, view_kw={"loose": True})
    assert got == Undecided("N2", "tmux", RUN + 2, "tmux")


def test_the_persons_own_tmux_records_where_slots_server_runs_as_a_unit():
    view = Table(chain(ME, SHELL, TMUX, USER_MANAGER, INIT), loose=False)
    assert walk(view, run()) is None
    assert view.asked_slots == 1


def test_a_tmux_server_e3_places_is_e3_and_slots_is_not_asked():
    tmux = p(["tmux"], unit="moxi-slots-server.service")
    view = Table(chain(ME, SHELL, tmux, USER_MANAGER), loose=True)
    assert walk(view, run()).kind == "E3"
    assert view.asked_slots == 0


def test_slots_is_asked_only_at_a_tmux_server():
    view = Table(chain(ME, *PERSON), loose=True)
    assert walk(view, run()) is None
    assert view.asked_slots == 0


def test_slots_loose_without_slots_installed_is_false(monkeypatch):
    from moxi import modules

    monkeypatch.setattr(modules, "present", lambda name: False)
    assert _view._View().slots_loose() is False


@pytest.mark.parametrize("backend, state, loose", [
    (None, None, True), ("systemd", "missing", True), ("systemd", "active", False),
    ("systemd", "inactive", False), ("systemd", "unknown", True), ("systemd", "none", True)])
def test_slots_loose_asks_the_service_manager(monkeypatch, backend, state, loose):
    from moxi import modules, units

    class State:
        kind, name = "daemon", "server"

    State.state = state
    monkeypatch.setattr(modules, "present", lambda name: name == "slots")
    monkeypatch.setattr(units, "backend", lambda: backend)
    monkeypatch.setattr(units, "status",
                        lambda module: [] if state == "none" else [State()])
    assert _view._View().slots_loose() is loose


def test_slots_loose_that_fails_is_true(monkeypatch):
    from moxi import modules

    def fail(name):
        raise RuntimeError("metadata")

    monkeypatch.setattr(modules, "present", fail)
    assert _view._View().slots_loose() is True


# -- the Linux reader ----------------------------------------------------------------------

LINUX = pytest.mark.skipif(not sys.platform.startswith("linux"), reason="reads /proc")


def _fake(root, pid, *, ppid=1, start=500, state="S", comm="bash", cmdline=b"bash\0",
          env=b"A=1\0", cgroup=b"0::/user.slice/x.scope\n"):
    d = root / str(pid)
    d.mkdir()
    (d / "stat").write_bytes(f"{pid} ({comm}) {state} {ppid} ".encode()
                             + b" ".join(b"0" for _ in range(17)) + f" {start} 0\n".encode())
    for name, raw in (("cmdline", cmdline), ("environ", env), ("cgroup", cgroup)):
        if raw is not None:
            (d / name).write_bytes(raw)
    return d


@LINUX
def test_the_linux_reader_reads_a_process(tmp_path):
    _fake(tmp_path, 12, ppid=7, start=4321, comm="tmux: server",
          cmdline=b"/usr/bin/tmux\0-D\0", env=b"MOXI_STARTED_BY=x\0",
          cgroup=b"0::/user.slice/user@1000.service/app.slice/moxi-slots-server.service\n")
    got = _view.LinuxView(str(tmp_path), uid=os.geteuid()).read(12)
    assert got == Proc(12, 7, 4321.0, ("/usr/bin/tmux", "-D"), {"MOXI_STARTED_BY": "x"},
                       unit="moxi-slots-server.service", name="tmux: server")


@LINUX
def test_the_linux_reader_shields_another_uids_process(tmp_path):
    _fake(tmp_path, 12, cmdline=b"sshd-session: ada\0")
    got = _view.LinuxView(str(tmp_path), uid=os.geteuid() + 1).read(12)
    assert got.shielded and got.argv == ("sshd-session: ada",) and got.env is None
    assert got.unit is None


@LINUX
def test_the_linux_reader_shields_a_process_whose_env_is_refused(tmp_path):
    d = _fake(tmp_path, 12, cmdline=b"/usr/lib/systemd/systemd\0--user\0")
    (d / "environ").chmod(0)
    if os.access(d / "environ", os.R_OK):
        pytest.skip("this account reads a file with no permissions")
    got = _view.LinuxView(str(tmp_path), uid=os.geteuid()).read(12)
    assert got.shielded and got.argv == ("/usr/lib/systemd/systemd", "--user")


@LINUX
@pytest.mark.parametrize("what", ["gone", "zombie", "no-environ"])
def test_the_linux_reader_says_gone(tmp_path, what):
    if what == "zombie":
        _fake(tmp_path, 12, state="Z", cmdline=b"", env=b"")
    elif what == "no-environ":
        _fake(tmp_path, 12, env=None)
    view = _view.LinuxView(str(tmp_path), uid=os.geteuid())
    with pytest.raises(Gone):
        view.read(12)


@LINUX
def test_the_linux_reader_of_a_shapeless_stat_is_unread(tmp_path):
    d = tmp_path / "12"
    d.mkdir()
    (d / "stat").write_bytes(b"12 (x) S")
    with pytest.raises(Unread):
        _view.LinuxView(str(tmp_path), uid=os.geteuid()).read(12)


@LINUX
def test_the_linux_reader_reads_this_process():
    got = _view.LinuxView().read(os.getpid())
    assert got.parent == os.getppid() and got.argv and got.env is not None


# -- live ----------------------------------------------------------------------------------

_CHILD = textwrap.dedent("""\
    import json, os, subprocess, sys
    env = {k: v for k, v in os.environ.items() if k.upper() != "MOXI_STARTED_BY"}
    code = ("import dataclasses, json, moxi.terminal as t; r = t.walk(); "
            "print(json.dumps(r and dataclasses.asdict(r)))")
    out = subprocess.run([sys.executable, "-c", code], env=env, capture_output=True,
                         text=True, timeout=60)
    print(out.stdout.strip() or out.stderr)
    """)


@pytest.mark.skipif(sys.platform not in ("linux", "win32", "darwin"), reason="no reader")
def test_live_a_process_started_with_the_mark_stops_its_childs_record():
    import json

    env = {**os.environ, _mark.STARTED_BY_ENV: "a test"}
    done = subprocess.run([sys.executable, "-c", _CHILD], env=env, capture_output=True,
                          text=True, timeout=90)
    got = json.loads(done.stdout.strip().splitlines()[-1])
    assert got is not None, done.stdout
    # The run started without the mark; its parent, this test's child, started with it.
    assert (got["kind"], got["detail"]) == ("E4", "a test"), got


def test_live_a_run_that_started_with_the_mark_stops_at_itself():
    env = {**os.environ, _mark.STARTED_BY_ENV: "by hand"}
    code = ("import dataclasses, json, moxi.terminal as t; r = t.walk(); "
            "print(json.dumps(r and dataclasses.asdict(r)))")
    done = subprocess.run([sys.executable, "-c", code], env=env, capture_output=True,
                          text=True, timeout=60)
    import json

    got = json.loads(done.stdout)
    assert (got["kind"], got["detail"]) == ("E4", "by hand"), done.stderr


# -- live, through the real console script -------------------------------------------------

_SITE = textwrap.dedent("""\
    import atexit, dataclasses, json, os, sys

    def _walk():
        # Every interpreter started with this site runs this; only the moxi run writes.
        if not os.path.basename(sys.argv[0]).lower().startswith("moxi"):
            return
        import moxi.terminal as t
        from moxi.terminal import _view
        found = t.walk()
        view, me, chain = _view.default_view(), os.getpid(), []
        try:
            while me > 0 and len(chain) < 8:
                p = view.read(me)
                chain.append([p.pid, p.image or (p.argv or [""])[0]])
                me = p.parent
        except Exception as error:
            chain.append(repr(error))
        with open(os.environ["WALK_OUT"], "w") as f:
            json.dump({"found": found and dataclasses.asdict(found), "chain": chain,
                       "me": os.getpid(), "argv0": sys.argv[0]}, f)

    if os.environ.get("WALK_OUT"):
        atexit.register(_walk)
    """)

_HOP = textwrap.dedent("""\
    import os, subprocess, sys
    env = {k: v for k, v in os.environ.items() if k.upper() != "MOXI_STARTED_BY"}
    sys.exit(subprocess.run(sys.argv[1:], env=env, timeout=120).returncode)
    """)


@pytest.mark.parametrize("form", ["bare", "path"])
def test_live_the_walk_skips_exactly_the_real_console_scripts_entry_chain(tmp_path, form):
    """`moxi version` run through the installed console script as a person's terminal runs
    it, below a process that started with the mark: the walk passes the run's own entry
    chain and finds the mark on that process, not E1 on the launcher. On Windows the
    script is its `.exe` launcher (and a venv redirector where there is one), typed in
    lower case: `bare` is `moxi` found on PATH by the system, `path` its full path. The
    launchers strip a lower-case `.exe` from `sys.argv[0]`, so this is the form a typed
    command gives the walk."""
    import json

    bin_dir = os.path.dirname(sys.executable)
    name = "moxi.exe" if sys.platform == "win32" else "moxi"
    if not any(entry.lower() == name for entry in os.listdir(bin_dir)):
        pytest.skip("no moxi console script beside this interpreter")
    site = tmp_path / "site"
    site.mkdir()
    (site / "sitecustomize.py").write_text(_SITE)
    out = tmp_path / "walk.json"
    keep = ("SYSTEMROOT", "SYSTEMDRIVE", "WINDIR", "TEMP", "TMP", "HOME",
            "USERPROFILE", "LOCALAPPDATA", "APPDATA", "MOXI_HOME", "XDG_DATA_HOME",
            "XDG_STATE_HOME", "XDG_CONFIG_HOME", "XDG_CACHE_HOME", "XDG_RUNTIME_DIR",
            "PATHEXT")
    env = {k: os.environ[k] for k in keep if k in os.environ}
    env.update(PATH=os.pathsep.join([bin_dir, os.environ.get("PATH", "")]),
               PYTHONPATH=str(site), WALK_OUT=str(out), **{_mark.STARTED_BY_ENV: "the hop"})
    script = "moxi" if form == "bare" else os.path.join(bin_dir, name)
    done = subprocess.run([sys.executable, "-c", _HOP, script, "version"], env=env,
                          cwd=tmp_path, capture_output=True, text=True, timeout=150)
    assert done.returncode == 0, done.stderr
    got = json.loads(out.read_text())
    if sys.platform == "win32":
        # The form a typed command gives: the launcher has stripped `.exe`.
        assert not got["argv0"].lower().endswith(".exe"), got
    found_ = got["found"]
    assert found_ is not None, got
    assert (found_["kind"], found_["detail"]) == ("E4", "the hop"), got
    # Found on the process that started with the mark, above the run's entry chain.
    assert found_["pid"] != got["me"]
    assert found_["pid"] in [step[0] for step in got["chain"][1:] if isinstance(step, list)]


# -- the agent test ------------------------------------------------------------------------

def agent_found(*procs, view_kw=None, **run_kw):
    return _walk.agent(Table(chain(*procs), **(view_kw or {})), run(**run_kw))


def test_the_agent_test_is_the_cores_public_function():
    from moxi import terminal

    assert terminal.agent is _walk.agent


def test_a_persons_terminal_names_no_harness():
    assert agent_found(ME, *PERSON) is None


@pytest.mark.parametrize(("program", "harness"), PROGRAMS)
def test_a_harness_above_the_run_is_named(program, harness):
    assert agent_found(ME, SHELL, p([f"/home/ada/.local/bin/{program}", "x"]),
                       *PERSON[1:]) == harness
    assert agent_found(ME, SHELL, p([f"{program} --resume x"]), *PERSON[1:]) == harness
    assert agent_found(ME, SHELL, p([f"/opt/{program}-helper"]), *PERSON[1:]) == harness


@pytest.mark.parametrize(("program", "harness"), PROGRAMS)
def test_on_windows_a_harness_is_named_without_its_exe_and_case(program, harness):
    view_kw = dict(is_windows=True)
    upper = p([rf"C:\Tools\{program.upper()}.EXE", "x"])
    assert agent_found(ME, upper, view_kw=view_kw) == harness
    title = p([rf"C:\Tools\{program.title()}-Helper.exe"])
    assert agent_found(ME, title, view_kw=view_kw) == harness
    assert agent_found(ME, p([rf"C:\Tools\{program}x.exe"]), view_kw=view_kw) is None


def test_an_agy_process_is_named_antigravity():
    assert agent_found(ME, SHELL, p(["agy"]), *PERSON[1:]) == "antigravity"
    assert agent_found(ME, SHELL, p(["/usr/local/bin/agy", "acp"]), *PERSON[1:]) == (
        "antigravity")
    assert agent_found(ME, SHELL, p(["antigravity"]), *PERSON[1:]) is None


def test_grok_and_muse_shells_are_named():
    assert agent_found(ME, SHELL, p(["/home/ada/.grok/bin/grok-linux-x86_64"]),
                       *PERSON[1:]) == "grok"
    assert agent_found(ME, SHELL, p(["muse-bin-1.4.2"]), *PERSON[1:]) == "muse"


# The tool marks each harness was seen to set on every tool command, sandbox on and off.
# Muse's Linux sandbox runs the command in its own pid namespace under `/proc/self/exe`,
# so its mark is the only sign there.
@pytest.mark.parametrize(("mark", "harness"), [
    ("CODEX_THREAD_ID", "codex"), ("OPENCODE", "opencode"), ("GROK_SESSION_ID", "grok"),
    ("MUSE_SESSION_ID", "muse"), ("MUSE_THREAD_ID", "muse"), ("PI_CODING_AGENT", "pi"),
    ("PI_SESSION_FILE", "pi"), ("PI_SESSION_ID", "pi")])
def test_a_shipped_tool_mark_names_its_harness_with_no_tree_above(mark, harness):
    sandbox_top = p(["/proc/self/exe", "__tbh_internal_bwrap", "--", "bash"])
    assert _walk.agent(Table(chain(ME, SANDBOX_TOOL, sandbox_top)),
                       run(tool_marks=(mark,))) == harness
    assert _walk.agent(Table(chain(ME, SANDBOX_TOOL, sandbox_top)), run()) is None


# On Windows, Pi started through npm's shim runs as node.exe, so its mark is its only sign.
def test_on_windows_pi_under_node_is_named_by_its_mark():
    node = p([r"C:\Program Files\nodejs\node.exe",
              r"C:\Users\ada\AppData\Roaming\npm\node_modules\pi\dist\cli.js"])
    view_kw = dict(is_windows=True)
    assert agent_found(ME, node, view_kw=view_kw) is None
    assert agent_found(ME, node, view_kw=view_kw, tool_marks=("PI_CODING_AGENT",)) == "pi"


def test_a_row_of_yours_names_its_program_and_its_mark(monkeypatch):
    moxi.config.add_item("moxi", "harnesses", {
        "name": "kilo", "programs": ["kilo"], "tool_marks": ["KILO_RUN"]}, by="test")
    assert agent_found(ME, SHELL, p(["kilo", "x"]), *PERSON[1:]) == "kilo"
    assert found(ME, SHELL, p(["kilo"]), *PERSON[1:]) == Evidence(
        "E2", RUN + 2, "kilo", "kilo")
    monkeypatch.setattr(_mark, "start_names", frozenset({"KILO_RUN"}))
    monkeypatch.delenv(_mark.TEST_RUN_PID_ENV, raising=False)
    view = Table(chain(ME, *PERSON))
    here = Run.here()
    assert _walk.agent(view, here) == "kilo" and view.reads == [here.pid]
    import dataclasses

    assert walk(view, dataclasses.replace(here, started_by=None)).detail == (
        "KILO_RUN")


def test_a_program_and_mark_a_row_adds_to_a_shipped_harness_name_it(monkeypatch):
    moxi.config.set_value("moxi", "harnesses", [
        {"name": "codex", "programs": ["cx"], "tool_marks": ["CX_RUN"]}], by="test")
    assert agent_found(ME, SHELL, p(["cx"]), *PERSON[1:]) == "codex"
    assert agent_found(ME, SHELL, p(["codex"]), *PERSON[1:]) == "codex"
    monkeypatch.setattr(_mark, "start_names", frozenset({"CX_RUN"}))
    monkeypatch.delenv(_mark.TEST_RUN_PID_ENV, raising=False)
    assert _walk.agent(Table(chain(ME, *PERSON)), Run.here()) == "codex"


def test_a_persons_tool_mark_does_not_relabel_a_shipped_harness():
    moxi.config.add_item("moxi", "harnesses", {
        "name": "kilo", "programs": ["kilo"], "tool_marks": ["CODEX_RUN"]},
        by="test")
    marked = run(tool_marks=("CODEX_RUN",))
    assert _walk.agent(Table(chain(ME, SHELL, p(["codex"]), *PERSON[1:])), marked) == (
        "codex")
    assert _walk.agent(Table(chain(ME, *PERSON)), marked) == "kilo"


def test_a_row_can_t_take_another_harness_s_program():
    moxi.config.set_value("moxi", "harnesses", [{"name": "claude", "programs": ["agy"]}],
                          by="test")
    assert agent_found(ME, SHELL, p(["agy"]), *PERSON[1:]) == "antigravity"


def test_an_unreadable_config_leaves_the_shipped_rows():
    moxi.config.add_item("moxi", "harnesses", {"name": "kilo", "programs": ["kilo"]},
                         by="test")
    assert agent_found(ME, SHELL, p(["kilo"]), *PERSON[1:]) == "kilo"
    paths.core().config_file().write_text("harnesses = [\n", encoding="utf-8")
    assert agent_found(ME, SHELL, p(["kilo"]), *PERSON[1:]) is None
    assert agent_found(ME, SHELL, p(["grok"]), *PERSON[1:]) == "grok"
    assert found(ME, SHELL, p(["muse"]), *PERSON[1:]).kind == "E2"


def test_the_walk_reads_the_table_once_per_call(monkeypatch):
    calls = []
    real = harnesses.known

    def counted(env=None):
        calls.append(env)
        return real(env)

    monkeypatch.setattr(harnesses, "known", counted)
    _walk.agent(Table(chain(ME, *PERSON)))
    assert len(calls) == 1
    walk(Table(chain(ME, *PERSON)))
    assert len(calls) == 2


def test_the_agent_test_climbs_past_what_stops_the_walk():
    # A session a Moxi launcher started carries the start mark, and a Moxi program or unit
    # may sit between the run and the harness: none of them hides the harness.
    launcher = p([f"{VENV}/python", f"{VENV}/moxi", "launcher", "run"])
    marked_shell = p(["-bash"], env={_mark.STARTED_BY_ENV: "moxi"})
    tmux = p(["tmux"], unit="moxi-slots-server.service")
    claude = p(["claude"], env={_mark.STARTED_BY_ENV: "moxi"})
    assert agent_found(ME, marked_shell, claude, launcher, tmux, *PERSON[1:],
                       started_by="moxi") == "claude"
    assert walk(Table(chain(ME, marked_shell, claude, *PERSON[1:])),
                run(started_by="moxi")).kind == "E4"


def test_a_tool_mark_names_its_harness_before_any_read():
    view = Table(chain(ME, *PERSON))
    assert _walk.agent(view, run(started_by="moxi", tool_marks=("CLAUDECODE",))) == "claude"
    assert view.reads == []


def test_a_shielded_harness_is_known_by_its_command_line():
    assert agent_found(ME, SHELL, p(["codex"], shielded=True), *PERSON[1:]) == "codex"


@pytest.mark.parametrize("top_parent", [0, HIDDEN], ids=["pid-0", "hidden-parent"])
def test_sandbox_tops_name_their_harness(top_parent):
    for top, harness in ((p(["codex-linux-sandbox", "--", "bash"]), "codex"),
                         (FD_TOP, "claude")):
        procs = chain(ME, SANDBOX_TOOL, top, top_parent=top_parent)
        assert _walk.agent(Table(procs), run()) == harness


@pytest.mark.parametrize("argv0, harness", [(r"C:\Users\ada\bin\Claude.exe", "claude"),
                                            (r"C:\x\Codex-Command-Runner.EXE", "codex"),
                                            (r"C:\x\codexx.exe", None)])
def test_on_windows_the_agent_test_matches_without_exe_and_case(argv0, harness):
    launcher = p([WIN_MOXI, "services"], image=WIN_MOXI)
    got = _walk.agent(Table(chain(p([WIN_EXE, WIN_MOXI], image=WIN_EXE), launcher, p([argv0]),
                                  p([r"C:\WINDOWS\explorer.exe"])), is_windows=True),
                      run(executable=WIN_EXE, argv0=WIN_MOXI))
    assert got == harness


def test_on_macos_a_launchd_job_does_not_hide_the_harness():
    procs = chain(ME, p(["-zsh"]), p(["/Applications/Codex.app/Contents/MacOS/codex"]),
                  p(["tmux"], unit="moxi.slots.server"),
                  p(["/sbin/launchd"], shielded=True))
    assert _walk.agent(Table(procs), run()) == "codex"


@pytest.mark.parametrize("error", [Unread(102, "denied"), Gone(102)])
def test_where_the_walk_cant_go_on_no_harness_is_named(error):
    procs = chain(ME, SHELL, p(["claude"]), *PERSON[1:])
    assert _walk.agent(Table(procs, errors={102: error}), run()) is None


# -- the agent test inside a pytest run a test kit names -----------------------------------

CLAUDE = p(["claude"])
#: Processes that call themselves pytest, each with whether it is a pytest run.
PYTEST_FORMS = {
    "exec-a": (p(["pytest", "tests"]), True),
    "copied-interpreter-c": (p(["/home/ada/tmp/pytest", "-c", "import os"]), True),
    "python-script": (p([f"{VENV}/python", "/home/ada/tmp/pytest"]), True),
    "shell-script": (p(["/bin/sh", "/home/ada/tmp/pytest"]), False),
    "python-m": (p(["python3", "-m", "pytest", "-q"]), True),
    "python-mpytest": (p(["python3", "-mpytest"]), True),
    "py.test-script": (p([f"{VENV}/python", f"{VENV}/py.test"]), True),
    "framework-script": (p([FRAMEWORK, f"{MAC_VENV}/pytest", "-n", "auto"]), True),
    "framework-mpytest": (p([FRAMEWORK, "-mpytest", "-p", "no:cacheprovider"]), True),
    "framework-c": (p([FRAMEWORK, "-c", "import pytest"]), False),
    "app-program-python": (p(["/Applications/Tool.app/Contents/MacOS/Python", "-mpytest"]),
                           False),
}
NAMED = str(RUN + 1)


@pytest.mark.parametrize("form", PYTEST_FORMS)
def test_a_process_called_pytest_alone_passes_nothing(form):
    proc, _ = PYTEST_FORMS[form]
    assert agent_found(ME, proc, CLAUDE, *PERSON[1:]) == "claude"


@pytest.mark.parametrize("form", PYTEST_FORMS)
def test_the_pytest_run_the_value_names_stops_the_climb(form):
    proc, is_run = PYTEST_FORMS[form]
    got = agent_found(ME, proc, CLAUDE, *PERSON[1:], test_run_pid=NAMED)
    assert got == (None if is_run else "claude")


def test_on_windows_a_pytest_exe_is_a_pytest_run_without_case():
    procs = (p([WIN_EXE, WIN_MOXI], image=WIN_EXE), p([r"C:\Users\ada\bin\PYTEST.EXE"]),
             p([r"C:\Users\ada\bin\claude.exe"]), p([r"C:\WINDOWS\explorer.exe"]))
    kw = dict(executable=WIN_EXE, argv0=WIN_MOXI)
    assert _walk.agent(Table(chain(*procs), is_windows=True), run(**kw)) == "claude"
    assert _walk.agent(Table(chain(*procs), is_windows=True),
                       run(test_run_pid=NAMED, **kw)) is None


def test_a_pytest_run_with_a_tool_mark_names_its_harness_without_the_value():
    pytest_run = ("python3", "-m", "pytest")
    assert agent_found(p(list(pytest_run)), *PERSON, orig_argv=pytest_run,
                       tool_marks=("CLAUDECODE",)) == "claude"


@pytest.mark.parametrize("value", ["999", "abc", "", "-101", "101x", " 101", "１０１"])
def test_a_value_naming_no_pytest_run_in_the_chain_changes_nothing(value):
    pytest_run = PYTEST_FORMS["python-m"][0]
    assert agent_found(ME, pytest_run, CLAUDE, *PERSON[1:], test_run_pid=value) == "claude"


def test_a_value_naming_a_process_that_is_no_pytest_run_changes_nothing():
    assert agent_found(ME, SHELL, CLAUDE, *PERSON[1:], test_run_pid=NAMED) == "claude"


def test_a_harness_below_the_named_run_is_named_first():
    pytest_run = PYTEST_FORMS["python-m"][0]
    above = str(RUN + 2)
    assert agent_found(ME, CLAUDE, pytest_run, *PERSON[1:], test_run_pid=above) == "claude"
    # A fake harness a test started, between the run and the named pytest run.
    fake = p(["/home/ada/tmp/claude", "--print"])
    assert agent_found(ME, fake, pytest_run, *PERSON[1:], test_run_pid=above) == "claude"


def test_a_tool_mark_below_the_named_run_is_named():
    pytest_run = PYTEST_FORMS["python-m"][0]
    assert agent_found(ME, pytest_run, *PERSON[1:], test_run_pid=NAMED,
                       tool_marks=("CLAUDECODE",)) == "claude"


def test_the_named_run_itself_names_no_harness_before_its_tool_marks():
    pytest_run = ("python3", "-m", "pytest")
    view = Table(chain(p(list(pytest_run)), CLAUDE, *PERSON[1:]))
    own = dict(orig_argv=pytest_run, tool_marks=("CLAUDECODE",))
    assert _walk.agent(view, run(test_run_pid_now=str(RUN), **own)) is None
    assert view.reads == []
    # Named only in its start environment, it is never met on the climb.
    assert _walk.agent(view, run(test_run_pid=str(RUN), **own)) == "claude"
    # Named now, but its command line is no pytest run.
    assert _walk.agent(view, run(test_run_pid_now=str(RUN), tool_marks=("CLAUDECODE",))) == (
        "claude")
    assert agent_found(ME, CLAUDE, *PERSON[1:], test_run_pid_now=str(RUN)) == "claude"


def test_a_framework_pythons_run_named_now_names_no_harness_before_its_tool_marks():
    """The named run's own command line, as a macOS framework build's Python gives it."""
    pytest_run = (FRAMEWORK, f"{MAC_VENV}/pytest", "-n", "auto")
    view = Table(chain(p(list(pytest_run)), CLAUDE, *PERSON[1:]))
    assert _walk.agent(view, run(test_run_pid_now=str(RUN), orig_argv=pytest_run,
                                 tool_marks=("CLAUDECODE",))) is None
    assert view.reads == []


def test_a_framework_pythons_pytest_run_is_the_run_a_value_names():
    view = Table(chain(p([FRAMEWORK, f"{MAC_VENV}/pytest", "-n", "auto"])))
    assert _walk.pytest_run_named(str(RUN), view) == RUN
    assert _walk.pytest_run_named(str(RUN), Table(chain(p([FRAMEWORK, "-c", "pass"])))) is None


def test_an_xdist_worker_stops_at_the_run_that_started_it():
    worker = ("/usr/bin/python3", "-c", "import sys;exec(eval(sys.stdin.readline()))")
    pytest_run = PYTEST_FORMS["python-m"][0]
    assert agent_found(p(list(worker)), pytest_run, CLAUDE, *PERSON[1:], orig_argv=worker,
                       test_run_pid=NAMED) is None
    assert agent_found(p(list(worker)), pytest_run, CLAUDE, *PERSON[1:],
                       orig_argv=worker) == "claude"


@pytest.mark.parametrize("procs", [(ME, *PERSON), (ME, PYTEST_FORMS["python-m"][0], CLAUDE,
                                                   *PERSON[1:]),
                                   (ME, PYTEST_FORMS["python-m"][0], *PERSON[1:])],
                         ids=["person", "under-claude", "pytest-alone"])
def test_the_value_never_changes_the_walk(procs):
    assert walk(Table(chain(*procs)), run(test_run_pid=NAMED, test_run_pid_now=str(RUN))) == (
        walk(Table(chain(*procs)), run()))


def test_the_run_carries_the_value_noted_at_import_and_the_value_now(monkeypatch):
    monkeypatch.setattr(_mark, "test_run_pid", "42")
    monkeypatch.setenv(_mark.TEST_RUN_PID_ENV, "43")
    here = Run.here()
    assert (here.test_run_pid, here.test_run_pid_now) == ("42", "43")
    monkeypatch.delenv(_mark.TEST_RUN_PID_ENV)
    assert Run.here().test_run_pid_now is None


def test_the_terminal_exports_the_cores_copy_of_the_kits_name():
    from moxi import terminal

    assert terminal.TEST_RUN_PID_ENV == _mark.TEST_RUN_PID_ENV == "MOXI_TEST_RUN_PID"


_PRINT_AGENT = "import moxi.terminal as t; print(t.agent())"
#: What the asking child's view reads up its tree, on stderr for the row's message.
_PRINT_CHAIN = "import sys; print(chain(), file=sys.stderr)\n"
_START = textwrap.dedent("""\
    import subprocess, sys
    sys.exit(subprocess.run(sys.argv[1:], timeout=120).returncode)
    """)


def stand_in_python() -> str:
    """The interpreter a stand-in harness runs on, so the first argument it is given is
    what the walk reads: where this run's Python is a macOS framework build's
    `Python.app/Contents/MacOS/Python`, which that build's `bin/python3.x` starts with its
    first argument replaced, that program as this run's command line gives it; else
    `sys.executable`."""
    first = sys.orig_argv[0] if sys.orig_argv else ""
    return first if _walk.FRAMEWORK_PYTHON.fullmatch(first) else sys.executable


@pytest.mark.parametrize("first, framework", [(FRAMEWORK, True), (f"{MAC_VENV}/python", False),
                                              ("python3", False)])
def test_a_stand_in_runs_on_a_framework_pythons_own_program(monkeypatch, first, framework):
    monkeypatch.setattr(sys, "orig_argv", [first, "-m", "pytest"])
    assert stand_in_python() == (FRAMEWORK if framework else sys.executable)


def test_live_a_script_named_pytest_under_a_harness_passes_nothing(tmp_path):
    """A process named `claude` (an interpreter whose first argument says so, as a
    harness sets its title) starts a Python script named `pytest`, which starts a child
    that asks the agent test: it names `claude`, whatever value of the test kit's this
    process passes on."""
    pytest_script = tmp_path / "pytest"
    pytest_script.write_text(_START)
    claude = os.path.join(os.path.dirname(sys.executable), "claude")
    done = subprocess.run(
        [claude, "-c", _START, sys.executable, str(pytest_script), sys.executable, "-c",
         walk_probe.SOURCE + _PRINT_CHAIN + _PRINT_AGENT], executable=stand_in_python(),
        env=dict(os.environ), capture_output=True, text=True, timeout=150)
    assert done.returncode == 0, done.stderr
    assert done.stdout.strip().splitlines()[-1] == "claude", done.stdout + done.stderr


# -- the programs a process tree holds ---------------------------------------------------------

def test_held_programs_names_the_programs_above_a_process_as_the_agent_test_matches():
    view = Table(chain(ME, p(["bash"]), p(["tmux: server (/tmp/tmux-1/default)"]),
                       p(["copilot-helper", "x"]), *PERSON))
    assert _walk.held_programs(["zsh", "copilot", "tmux", "bash"], view, pid=RUN) == (
        "copilot", "tmux", "bash")
    assert _walk.held_programs([], view, pid=RUN) == ()


def test_held_programs_on_windows_drops_exe_and_case():
    view = Table(chain(ME, p([r"C:\Tools\Copilot.EXE"]), p([r"C:\Windows\explorer.exe"])),
                 is_windows=True)
    assert _walk.held_programs(["copilot", "Explorer", "cmd"], view, pid=RUN) == (
        "copilot", "Explorer")


def test_held_programs_stops_where_the_walk_cannot_read():
    view = Table(chain(ME, p(["bash"]), p(["copilot"])), errors={102: Unread(102, "x", "no")})
    assert _walk.held_programs(["bash", "copilot"], view, pid=RUN) == ("bash",)
    assert _walk.held_programs(["bash"], Table([]), pid=RUN) == ()


# -- the first Moxi program or unit, the start mark aside ----------------------------------

#: The Settings page's write child, run by ui's shell, carrying the start mark as every
#: program the shell starts does.
UI_CHILD = p([f"{VENV}/python", "-P", "-m", "moxi", "config", "set", "--by", "ui"],
             env={_mark.STARTED_BY_ENV: "moxi-ui-shell"})
UI_SHELL = p([f"{VENV}/python", f"{VENV}/moxi-ui-shell"],
             env={_mark.STARTED_BY_ENV: "moxi-launcher-job"})


def first(*procs, view_kw=None, **run_kw):
    run_kw.setdefault("started_by", "moxi-ui-shell")
    return _walk.first_module(Table(chain(*procs), **(view_kw or {})), run(**run_kw))


def test_the_ui_shell_above_the_run_is_its_first_module():
    assert first(UI_CHILD, UI_SHELL, *PERSON[1:]) == "ui"


def test_the_ui_shell_s_unit_on_the_run_itself_is_its_first_module():
    child = dict(UI_CHILD, unit="moxi-ui-shell.service")
    assert first(child, USER_MANAGER, INIT) == "ui"


def test_a_marked_run_under_a_plain_shell_has_no_first_module():
    marked = p(["-bash"], env={_mark.STARTED_BY_ENV: "moxi-ui-shell"})
    assert first(UI_CHILD, marked, *PERSON[1:]) is None
    assert first(UI_CHILD, *PERSON) is None


def test_an_agent_before_ui_gives_no_first_module():
    agent = p(["claude"])
    assert first(UI_CHILD, SHELL, agent, UI_SHELL, *PERSON[1:]) is None


def test_another_module_s_program_first_is_that_module():
    assert first(UI_CHILD, p([f"{VENV}/moxi-launcher-job", "x"]), UI_SHELL,
                 *PERSON[1:]) == "launcher"


def test_on_windows_the_redirector_carrying_the_mark_is_passed_for_the_shell():
    me = p([WIN_BASE, "-P", "-m", "moxi", "config", "set"], image=WIN_BASE)
    redirector = p([WIN_EXE, "-P", "-m", "moxi", "config", "set"], image=WIN_EXE,
                   env={_mark.STARTED_BY_ENV: "moxi-ui-shell"})
    shell = p([WIN_EXE, WIN_SCRIPTS + r"\moxi-ui-shell.exe"], image=WIN_EXE)
    got = _walk.first_module(Table(chain(me, redirector, shell, EXPLORER), is_windows=True),
                             run(executable=WIN_EXE, argv0="-m",
                                 started_by="moxi-ui-shell"))
    assert got == "ui"


# -- the page's mark ------------------------------------------------------------------------

@pytest.mark.parametrize("env, procs, passes", [
    ({"MOXI_UI_PERSON": "1"}, (UI_CHILD, UI_SHELL, *PERSON[1:]), True),
    ({"MOXI_UI_PERSON": "1"}, (UI_CHILD, SHELL, p(["claude"]), *PERSON[1:]), False),
    ({"MOXI_UI_PERSON": "1"}, (UI_CHILD, UI_SHELL, p(["claude"]), *PERSON[1:]), False),
    ({"MOXI_UI_PERSON": "1"}, (UI_CHILD, *PERSON), False),
    ({"MOXI_UI_PERSON": "1"}, (UI_CHILD, p([f"{VENV}/moxi-launcher-job"]), UI_SHELL,
                               *PERSON[1:]), False),
    ({"MOXI_UI_PERSON": "0"}, (UI_CHILD, UI_SHELL, *PERSON[1:]), False),
    ({}, (UI_CHILD, UI_SHELL, *PERSON[1:]), False),
], ids=["ui-shell", "agent-sets-it", "agent-above-ui", "bash-parent", "other-module",
        "not-1", "no-mark"])
def test_the_page_s_mark_counts_only_from_ui_s_shell_with_no_agent(env, procs, passes):
    from moxi.units import _turn_on

    view = Table(chain(*procs))
    assert _turn_on.page_person(env, view, run(started_by="moxi-ui-shell")) is passes


# -- a step an install starts ----------------------------------------------------------------

PYTHON = "/usr/lib/python3.12/bin/python3.12"
STEP = p([f"{VENV}/python", "-P", "-m", "moxi._settle", "demo"], image=PYTHON,
         env={_mark.STARTED_BY_ENV: "moxi"})
TYPED = p([f"{VENV}/python", f"{VENV}/moxi", "install", "demo"], image=PYTHON)


def typed(*procs, view_kw=None, **run_kw):
    given = {"argv0": f"{VENV}/_settle.py", "started_by": "moxi", **run_kw}
    return _walk.under_typed_install(Table(chain(*procs), **(view_kw or {})), run(**given))


@pytest.mark.parametrize("argv", [
    [f"{VENV}/python", f"{VENV}/moxi", "install", "demo", "--replace"],
    [f"{VENV}/python", "-P", "-m", "moxi", "install", "demo"],
    ["python3.12", "-mmoxi", "install", "demo"],
    ["py3", "-m", "moxi.__main__", "install", "demo"],
    [FRAMEWORK, "-m", "moxi", "install", "demo"]])
def test_a_step_of_a_typed_install_has_its_person(argv):
    assert typed(STEP, p(argv, image=PYTHON), *PERSON) is True


@pytest.mark.parametrize("image", [
    f"{VENV}/python3", f"{VENV}/python3.14t", f"{VENV}/python3.12d", "/opt/pypy/bin/pypy3.10-c",
    "/Library/Frameworks/Python.framework/Versions/3.12/bin/python3.12-intel64", FRAMEWORK])
def test_an_install_runs_under_any_file_that_is_a_python(image):
    assert typed(STEP, p(TYPED["argv"], image=image), *PERSON) is True


def test_a_python_of_another_name_counts_when_the_step_runs_it_too():
    odd = "/opt/graal/bin/graalpy"
    install = p(TYPED["argv"], image=odd)
    assert typed(dict(STEP, image=odd), install, *PERSON) is True
    assert typed(STEP, install, *PERSON) is False


@pytest.mark.parametrize("name", ["/home/ada/bin/mx", f"{VENV}/moxi", "moxi"])
@pytest.mark.parametrize("text, person", [
    (ENTRY, True), ("import moxi.cli\nmoxi.cli.main()\n", True), ("", False),
    ("import moxi\n# from moxi.cli import main\n", False),
    ("from moxi.cli import maintain\n", False),
    ("from moxi_launcher.run import main\n", False)],
    ids=["an installer's", "an archive's", "no text", "a comment", "another import",
         "a module's script"])
def test_a_script_counts_by_what_it_holds_and_not_by_its_name(name, text, person):
    how = {"scripts": {name: text}}
    install = p([f"{VENV}/python", name, "install", "demo"], image=PYTHON)
    assert typed(STEP, install, *PERSON, view_kw=how) is person
    other = p([f"{VENV}/python", name, "launcher", "install"], image=PYTHON)
    assert typed(STEP, other, *PERSON, view_kw=how) is False


@pytest.mark.parametrize("above", [
    SHELL, p(["moxi", "install", "demo"], image="/usr/bin/bash"),
    p(TYPED["argv"], image="/usr/bin/bash"), p(TYPED["argv"], image="/usr/bin/xpython3"),
    p(["moxi", "-c", "x"], image=PYTHON),
    p([f"{VENV}/python", "-m", "moxi", "install", "demo"], image="/usr/bin/bash"),
    p([f"{VENV}/python", "-m", "moxi", "install", "demo"], image=None),
    p([f"{VENV}/python", "-c", "x", "-m", "moxi", "install"], image=PYTHON),
    p([f"{VENV}/python", f"{VENV}/moxi", "launcher", "install"], image=PYTHON),
    p([f"{VENV}/python", f"{VENV}/moxi"], image=PYTHON),
    p([f"{VENV}/python", "-m", "moxi._settle", "install"], image=PYTHON),
    p([f"{VENV}/python", "-m", "moxi_launcher", "install"], image=PYTHON),
    p([f"{VENV}/python", f"{VENV}/moxi-launcher-run", "install"], image=PYTHON),
    p([f"{VENV}/python", f"{VENV}/moxi", "install", "demo"], image=PYTHON, shielded=True),
    p(None, image=PYTHON)])
def test_a_step_that_no_install_started_has_nobody(above):
    assert typed(STEP, above, *PERSON) is False
    assert typed(STEP, above, TYPED, *PERSON) is False


@pytest.mark.parametrize("procs", [
    (p(TYPED["argv"], image=PYTHON, env={_mark.STARTED_BY_ENV: ""}), *PERSON),
    (p(TYPED["argv"], image=PYTHON, env={"CLAUDECODE": "1"}), *PERSON),
    (p(TYPED["argv"], image=PYTHON, unit="moxi-launcher-run.service"), *PERSON),
    (TYPED, p(["-bash"], env={_mark.STARTED_BY_ENV: "moxi-launcher"}), TERMINAL, INIT),
    (TYPED, SHELL, p(["claude"]), *PERSON),
    (TYPED, SHELL, p([f"{VENV}/python", f"{VENV}/moxi", "run", "x"]), *PERSON),
    (TYPED, TYPED, *PERSON),
    (TYPED, SHELL, p(["-bash"], unit="moxi-slots-server.service"), INIT)],
    ids=["the mark", "a tool mark", "a unit", "a marked shell", "an agent", "a program",
         "another install", "a unit above"])
def test_a_step_of_an_install_nobody_typed_has_nobody(procs):
    assert typed(STEP, *procs) is False


def test_a_mark_of_a_harness_a_person_added_leaves_a_step_with_nobody():
    """The install's own environment held it, though the step's no longer does."""
    marked = p(TYPED["argv"], image=PYTHON, env={"KILO_RUN": "1"})
    assert typed(STEP, marked, *PERSON) is True
    moxi.config.set_value("moxi", "harnesses", [{
        "name": "kilo", "programs": ["kilo"], "tool_marks": ["KILO_RUN"]}], by="test")
    assert typed(STEP, marked, *PERSON) is False


def test_a_step_whose_install_ended_or_cannot_be_read_has_nobody():
    assert typed(STEP) is False
    assert typed(STEP, TYPED, *PERSON, view_kw={"errors": {RUN: Gone(RUN)}}) is False
    for at in (1, 2):
        for error in (Gone(RUN + at), Unread(RUN + at, "refused")):
            assert typed(STEP, TYPED, *PERSON, view_kw={
                "errors": {RUN + at: error}, "reparented": {RUN + at - 1: 1}}) is False
    # A process that took the pid of the install that ended started after the step.
    late = [Proc(**{**vars(proc), "started": 2000.0}) if proc.pid == RUN + 1 else proc
            for proc in chain(STEP, TYPED, *PERSON)]
    assert _walk.under_typed_install(Table(late), run()) is False


def test_a_tmux_nothing_places_leaves_a_step_with_nobody():
    chained = (STEP, TYPED, SHELL, p(["tmux", "new"]), INIT)
    assert typed(*chained) is True
    assert typed(*chained, view_kw={"loose": True}) is False


MARKED = {"Moxi_Started_By": "moxi.exe"}
WIN_STEP = (p([WIN_EXE, "-P", "-m", "moxi._settle", "demo"], image=WIN_BASE, env=MARKED),
            p([WIN_EXE, "-P", "-m", "moxi._settle", "demo"], image=WIN_EXE, env=MARKED))
WIN_SHELL = p([r"C:\Windows\System32\cmd.exe"], image=r"C:\Windows\System32\cmd.exe")


def win_typed(*procs, scripts=None):
    return typed(*procs, view_kw={"is_windows": True, "scripts": scripts},
                 executable=WIN_EXE, argv0="x.py")


def win_install(*, env=None, redirector_env=None, launcher_env=None, script=WIN_MOXI,
                python=WIN_EXE):
    """An install typed as `moxi install demo`: its Python, that one's venv redirector and
    the script launcher, each with the environment the view shows."""
    argv = [python, script, "install", "demo"]
    return (p(argv, image=WIN_BASE, env=MARKED if env is None else env),
            p(argv, image=python, env=redirector_env),
            p(["moxi", "install", "demo"], image=script, env=launcher_env))


def test_on_windows_an_install_s_own_mark_is_not_read():
    """The view shows its environment as it is now, and importing the core marks it."""
    assert win_typed(*WIN_STEP, *win_install(), WIN_SHELL) is True


def test_on_windows_py_and_a_plain_python_type_an_install_too():
    words = ["-m", "moxi", "install", "demo"]
    venv = (p([WIN_EXE, *words], image=WIN_BASE, env=MARKED), p([WIN_EXE, *words], image=WIN_EXE))
    assert win_typed(*WIN_STEP, *venv, WIN_SHELL) is True
    py = p(["py", "-3.12", *words], image=r"C:\Windows\py.exe")
    assert win_typed(*WIN_STEP, p([WIN_BASE, *words], image=WIN_BASE, env=MARKED), py,
                     WIN_SHELL) is True


def test_on_windows_a_renamed_copy_of_the_launcher_types_an_install():
    copy = r"C:\Users\ada\.local\bin\moxi-dev.exe"
    chained = (*WIN_STEP, *win_install(script=copy), WIN_SHELL)
    assert win_typed(*chained, scripts={copy: ENTRY}) is True
    assert win_typed(*chained) is False
    marked = (*WIN_STEP, *win_install(script=copy, launcher_env=MARKED), WIN_SHELL)
    assert win_typed(*marked, scripts={copy: ENTRY}) is False


@pytest.mark.parametrize("name", ["python3.exe", "python3.12.exe", "pythonw.exe"])
def test_on_windows_the_env_s_python_has_any_name(name):
    python = WIN_SCRIPTS + "\\" + name
    assert win_typed(*WIN_STEP, *win_install(python=python), WIN_SHELL) is True
    words = [python, "-m", "moxi", "install", "demo"]
    base = p(words, image=WIN_BASE, env=MARKED)
    assert win_typed(*WIN_STEP, base, p(words, image=python), WIN_SHELL) is True
    # A redirector has the install's own words and carries no mark.
    marked = p(words, image=python, env=MARKED)
    assert win_typed(*WIN_STEP, base, marked, WIN_SHELL) is False
    other = p([*words, "--replace"], image=python)
    assert win_typed(*WIN_STEP, base, other, WIN_SHELL) is False
    agent = p(["claude", *words[1:]], image=r"C:\x\claude.exe")
    assert win_typed(*WIN_STEP, base, agent, WIN_SHELL) is False


@pytest.mark.parametrize("procs", [
    (*win_install(redirector_env=MARKED), WIN_SHELL),
    (*win_install(launcher_env=MARKED), WIN_SHELL),
    (*win_install(env={**MARKED, "ClaudeCode": "1"}), WIN_SHELL),
    (*win_install(), p(["powershell.exe"], image=r"C:\p\powershell.exe", env=MARKED)),
    (*win_install(), p([r"C:\x\claude.exe"], image=r"C:\x\claude.exe"), WIN_SHELL),
    (p(["powershell.exe"], image=r"C:\p\powershell.exe"), WIN_SHELL),
    (p([WIN_EXE, "-m", "moxi", "install"], image=r"C:\p\powershell.exe"), WIN_SHELL)],
    ids=["marked redirector", "marked launcher", "a tool mark", "a marked shell", "an agent",
         "a shell", "a shell with an install's command line"])
def test_on_windows_nobody_typed_these(procs):
    assert win_typed(*WIN_STEP, *procs) is False


def test_the_system_names_the_file_a_process_runs():
    view = _view.default_view()
    assert os.path.samefile(view.image(os.getpid()), psutil.Process().exe())
    assert view.image(2 ** 22 + 7) is None


@pytest.mark.skipif(sys.platform == "win32", reason="a link stands for the file")
def test_a_program_file_that_is_gone_keeps_its_name(work):
    (work / "7").mkdir()
    (work / "7/exe").symlink_to("/opt/x/bin/python3.12 (deleted)")
    assert _view.LinuxView(str(work)).image(7) == "/opt/x/bin/python3.12"
    raw = (1).to_bytes(4, sys.byteorder) + b"/opt/x/bin/python3\0\0\0\0\0\0python3\0A=1\0\0"
    assert proc._procargs2_path(raw) == "/opt/x/bin/python3"


def test_a_script_is_read_through_links_and_in_an_installer_s_launcher(work, monkeypatch):
    view = _view.default_view()
    plain = work / "moxi"
    plain.write_bytes(ENTRY.encode())
    monkeypatch.chdir(work)
    assert view.script_text(str(plain)) == view.script_text("moxi") == ENTRY
    if sys.platform != "win32":
        (work / "mx").symlink_to("moxi")
        (work / "my").symlink_to("mx")
        assert view.script_text(str(work / "my")) == ENTRY
    # An installer's launcher: a program, the archive with the text, and words after it.
    packed = io.BytesIO()
    with zipfile.ZipFile(packed, "w") as archive:
        archive.writestr("__main__.py", ENTRY)
    launcher = work / "moxi-dev.exe"
    launcher.write_bytes(b"MZ" + bytes(5000) + packed.getvalue() + b"C:\\x\\python.exeUVSC")
    assert view.script_text(str(launcher)) == ENTRY
    assert view.script_text(str(work)) == view.script_text(str(work / "missing")) == ""
    (work / "__main__.py").write_bytes(ENTRY.encode())
    assert view.script_text(str(work)) == ENTRY


@pytest.mark.skipif(sys.platform == "win32", reason="a named pipe is a POSIX file")
def test_a_named_pipe_with_no_writer_gives_no_text_at_once(work):
    pipe = work / "moxi"
    os.mkfifo(pipe)
    read = []
    reader = threading.Thread(target=lambda: read.append(_view.default_view().script_text(str(pipe))),
                              daemon=True)
    reader.start()
    reader.join(timeout=5)
    if reader.is_alive():
        # A reader that opened the pipe waits for a writer: be one, so that it ends.
        os.close(os.open(pipe, os.O_WRONLY | os.O_NONBLOCK))
        reader.join(timeout=5)
        pytest.fail("the read of a named pipe waited for a writer")
    assert read == [""]


def test_the_command_s_own_text_is_known():
    """The script this environment's installer wrote, and the module's own file."""
    for held in (paths.script("moxi"), moxi.__path__[0]):
        assert _walk._ENTRY_IMPORT.search(_view.default_view().script_text(str(held)))


# -- the climb past a harness -------------------------------------------------------------

@pytest.mark.parametrize("is_windows", [False, True])
def test_walk_moxi_reads_the_harness_start_mark_with_a_tool_mark(*, is_windows):
    program = "CODEX.EXE" if is_windows else "codex"
    mark = _mark.STARTED_BY_ENV.lower() if is_windows else _mark.STARTED_BY_ENV
    view = Table(chain(ME, SHELL, p([program], env={mark: "launcher"}), INIT),
                 is_windows=is_windows)
    caller = run(tool_marks=("CLAUDECODE",))
    assert walk(view, caller).kind == "E2"
    assert walk_moxi(view, caller) == Evidence("E4", RUN + 2, "codex", "launcher")


@pytest.mark.parametrize("above, expected", [
    (p(["moxi-launcher-run"]), Evidence("E1", RUN + 2, "moxi-launcher-run",
                                       "moxi-launcher-run", "launcher")),
    (p(["zsh"], unit="moxi.launcher.test"),
     Evidence("E3", RUN + 2, "zsh", "moxi.launcher.test", "launcher")),
    (TERMINAL, None),
])
def test_walk_moxi_climbs_above_the_harness(above, expected):
    view = Table(chain(ME, p(["claude"]), above, INIT))
    assert walk(view, run()).kind == "E2"
    assert walk_moxi(view, run()) == expected


@pytest.mark.parametrize("top, tool_marks", [
    (p(["codex-linux-sandbox"]), ()),
    (p(["/proc/self/fd/7"]), ()),
    (p(["bwrap"]), ("CLAUDECODE",)),
])
def test_walk_moxi_reports_a_blocked_namespace(top, tool_marks):
    procs = chain(ME, SHELL, top)
    procs[-2:] = [
        Proc(pid=RUN + 1, parent=1, started=999, **SHELL),
        Proc(pid=1, parent=0, started=998, **top),
    ]
    got = walk_moxi(Table(procs), run(tool_marks=tool_marks))
    assert isinstance(got, Blocked)
    assert got.pid == 1


def test_walk_moxi_takes_evidence_above_a_shielded_harness():
    shielded = p(None, shielded=True, name="codex")
    assert walk_moxi(Table(chain(ME, shielded, INIT)), run()) == Blocked(RUN + 1, "codex")
    launcher = p(["moxi-launcher-run"])
    got = walk_moxi(Table(chain(ME, shielded, launcher, INIT)), run())
    assert got == Evidence("E1", RUN + 2, "moxi-launcher-run", "moxi-launcher-run", "launcher")


def test_walk_moxi_preserves_an_unread_ancestor_above_a_harness():
    view = Table(chain(ME, p(["claude"]), TERMINAL, INIT),
                 errors={RUN + 2: Unread(RUN + 2, "unreadable", "terminal")})
    assert walk(view, run()).kind == "E2"
    assert walk_moxi(view, run()) == Undecided("N1", "unread", RUN + 2, "terminal", "unreadable")
