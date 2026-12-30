"""The start line: its text for each mix of machines, its cap, a cut by turns at a line
break, the row turns asks, `list --start-line`, and the preview turns' start count asks."""

from __future__ import annotations

import importlib
import json
import logging
import os
import platform
import subprocess
import sys
from pathlib import Path

import pytest
from moxi import modules, paths

from machines_kit import write_record
from moxi_machines import api, cli, listeners, record, start

moxi_turns = modules.load("turns").api
turns_listeners = importlib.import_module("moxi_turns.listeners")
turns_startcost = importlib.import_module("moxi_turns.startcost")

WHERE = ("A check that needs Windows runs on a Windows test machine below, and a Linux "
         "check asked to run off this machine runs on a Linux test machine below")
SSH_HOW = ("run it there over ssh yourself; moxi machines list gives each machine's ssh "
           "command.")
RECORD = ('[machines.nas]\nos = "linux"\nroles = ["backup"]\n'
          '[machines.box-a]\nos = "linux"\nroles = ["test"]\n'
          '[machines.lab-pc]\nreach = "none"\nos = "windows"\n'
          '[machines.win-test]\nhost = "tester@win-test.example"\nos = "windows"\n'
          'shell = "powershell"\nroles = ["test"]\n')


def machines(*tables):
    return [record.machine(None, name, table) for name, table in tables]


@pytest.fixture
def on_linux(monkeypatch):
    monkeypatch.setattr(start, "here_system", lambda: "Linux")


def test_the_line_for_test_machines_of_this_system_and_another(on_linux):
    write_record(RECORD)
    remote = modules.load("remote", interface=1)
    assert remote.ok
    how = remote.api.check_instructions()
    assert api.start_line() == "\n".join([
        f"Your machines (moxi machines list). This machine runs Linux. {WHERE}: {how} "
        'Mark a step "user required" only if it needs the person, such as a desktop '
        "sign-in or a password typed at the machine. Record a check as waiting for a "
        "machine only when that machine doesn't answer (moxi machines check NAME), and "
        "say so in the wait.",
        "- box-a (Linux, test)",
        "- win-test (Windows, PowerShell, Windows paths, test)",
        "- nas (Linux, roles backup)",
        "- lab-pc (Windows, Windows paths): not reached from here",
    ])


@pytest.mark.parametrize("name, interface, state", [
    ("nosuchmodule", 1, "absent"),
    ("remote", 10 ** 6, "broken"),
], ids=["missing", "too-old"])
def test_the_line_says_how_to_connect_without_remote_at_interface_one(
        on_linux, monkeypatch, name, interface, state):
    write_record(RECORD)
    found = modules.load(name, interface=interface)
    assert found.state == state

    def load(name, *, interface=None):
        assert (name, interface) == ("remote", 1)
        return found

    monkeypatch.setattr(modules, "load", load)
    paragraph = api.start_line().splitlines()[0]
    assert f"{WHERE}: {SSH_HOW}" in paragraph
    assert "moxi remote run" not in paragraph


@pytest.mark.parametrize("here, systems, where", [
    ("Linux", {"windows"}, "A check that needs Windows runs on a Windows test machine "
                           "below"),
    ("Linux", {"linux"}, "A Linux check asked to run off this machine runs on a Linux "
                         "test machine below"),
    ("macOS", {"macos"}, "A macOS check asked to run off this machine runs on a macOS "
                         "test machine below"),
    ("Windows", {"linux", "macos"}, "A check that needs Linux or macOS runs on a test "
                                    "machine of that system below"),
    ("Windows", {"linux", "macos", "windows"},
     "A check that needs Linux or macOS runs on a test machine of that system below, and "
     "a Windows check asked to run off this machine runs on a Windows test machine below"),
    ("macOS", set(), None),
])
def test_the_check_sentence_sends_away_only_what_this_machine_should_not_run(
        here, systems, where):
    remote = modules.load("remote", interface=1)
    sentence = None if where is None else f"{where}: {remote.api.check_instructions()}"
    assert start.check_sentence(here, systems) == sentence


def test_the_longest_paragraph_stays_short():
    tests = machines(*[(f"t-{s}", {"os": s, "roles": ["test"]})
                       for s in ("linux", "macos", "windows")])
    paragraph = start.text(tests, here="Windows").split("\n")[0]
    assert len(paragraph) < 900


def test_the_text_names_this_machines_system():
    box = machines(("box-a", {"os": "linux"}))
    expected = {"darwin": "macOS", "linux": "Linux", "win32": "Windows"}
    system = expected.get(sys.platform) or platform.system()
    assert f"This machine runs {system}." in start.text(box).splitlines()[0]


def test_with_no_test_machine_reached_by_ssh_one_sentence_says_run_nothing():
    found = machines(("box-a", {"os": "linux"}),
                     ("lab-pc", {"os": "windows", "reach": "none", "roles": ["test"]}))
    assert start.text(found, here="Linux").split("\n") == [
        "Your machines (moxi machines list). This machine runs Linux. None is a test "
        "machine reached from here (role test), so run nothing there unless the user asks.",
        "- box-a (Linux)",
        "- lab-pc (Windows, Windows paths, test): not reached from here",
    ]


def test_each_machine_line_names_what_is_not_the_default():
    found = machines(
        ("win-b", {"os": "windows", "shell": "posix", "roles": ["gpu", "check-lane"]}),
        ("win-c", {"os": "windows"}),
        ("box-d", {"os": "linux", "shell": "powershell"}),
        ("box-e", {"os": "macos", "ssh": ["C:\\Program Files\\ssh.exe", "-p", "22"]}))
    assert [start.machine_line(m) for m in found] == [
        "- win-b (Windows, POSIX shell, POSIX paths, roles gpu check-lane)",
        "- win-c (Windows, cmd, Windows paths)",
        "- box-d (Linux, PowerShell)",
        "- box-e (macOS)",
    ]


def test_at_most_twelve_machines_are_listed():
    found = machines(*[(f"box-{i:02}", {"os": "linux"}) for i in range(14)])
    lines = start.text(found, here="Linux").split("\n")
    assert len(lines) == 1 + 12 + 1
    assert lines[12] == "- box-11 (Linux)"
    assert lines[-1] == "- and 2 more (moxi machines list)"


def test_an_empty_record_has_no_line_and_an_unreadable_one_says_so():
    write_record("")
    assert api.start_line() is None
    write_record('[machines.box-a]\nos = "plan9"\n')
    line = api.start_line()
    assert line.startswith("Your machines record can't be read (is 'plan9', not a system)")
    assert line.endswith("; moxi config machines check names the fix.")


def test_turns_cut_drops_machines_and_keeps_the_paragraph(on_linux):
    write_record(RECORD)
    whole = api.start_line()
    kept = "\n".join(whole.split("\n")[:3])
    holds = next(n for n in range(len(kept), len(kept) + 200)
                 if n - 1 - len(f"[turns: machines cut at {n} characters]") == len(kept) + 5)
    cut = turns_listeners.cut(whole, holds, "machines")
    assert cut == f"{kept}\n[turns: machines cut at {len(kept)} characters]"
    assert "moxi remote run NAME -- <command>" in cut.splitlines()[0]


def test_the_row_is_registered_with_turns_and_answers_a_start(on_linux):
    assert listeners.LISTENERS == ((("start",), "moxi_machines.start:answer"),)
    write_record(RECORD)
    # Machines' own registration, found as turns finds it. Every other module's rows stay
    # out: a start tells each `ready` row on a thread nobody joins, and such a thread
    # would run on into the next test.
    ours = [ep for ep in modules.extensions(turns_listeners.GROUP) if ep.name == "machines"]
    registry = turns_listeners.load(ours, order=("machines",), limit=0)
    assert [ls.module for ls in registry.listeners] == ["machines"]
    event = moxi_turns.SessionEvent("start", "claude", "me", env=dict(os.environ))
    assert turns_listeners.ask(registry, event, 10.0) == api.start_line()
    assert start.answer(moxi_turns.SessionEvent("start", "claude", "me", env={})) == (
        api.start_line())


def test_list_start_line_prints_exactly_the_line_or_nothing(capsys, on_linux):
    write_record("")
    assert cli.main(["list", "--start-line"]) == 0
    assert capsys.readouterr().out == ""
    write_record(RECORD)
    assert cli.main(["list", "--start-line"]) == 0
    assert capsys.readouterr().out == api.start_line() + "\n"
    assert cli.main(["list", "--start-line", "--json"]) == 0
    assert json.loads(capsys.readouterr().out) == {"start_line": api.start_line()}
    assert cli.main(["list", "--start-line", "--role", "test"]) == 2


# -- the preview turns' start count asks -------------------------------------------------

NO_TEST_RECORD = ('[machines.nas]\nos = "linux"\nroles = ["backup"]\n'
                  '[machines.lab-pc]\nreach = "none"\nos = "windows"\nroles = ["test"]\n')
MANY_RECORD = "".join(f'[machines.box-{i:02}]\nos = "linux"\n' for i in range(12)) + (
    '[machines.t-a]\nos = "linux"\nroles = ["test"]\n'
    '[machines.t-b]\nos = "windows"\nroles = ["test"]\n')
UNREADABLE_RECORD = '[machines.box-a]\nos = "plan9"\n'


def _request(env=None, cwd=None):
    return moxi_turns.PreviewRequest("claude", cwd or os.getcwd(),
                                     env=dict(os.environ) if env is None else env)


def _answered(env=None):
    """What the `start` row gives a start in `env` (this process's when None)."""
    return start.answer(moxi_turns.SessionEvent(
        "start", "claude", "me", env=dict(os.environ) if env is None else env))


@pytest.mark.parametrize("text, count", [
    (RECORD, 4), (NO_TEST_RECORD, 2), (MANY_RECORD, 14), (UNREADABLE_RECORD, None),
], ids=["tests-and-others", "no-test", "past-twelve", "unreadable"])
def test_the_preview_gives_the_line_answer_gives(on_linux, text, count):
    write_record(text)
    parts = start.preview(_request())
    assert len(parts) == 1
    part = parts[0]
    assert isinstance(part, moxi_turns.StartPart)
    assert part.text == _answered() == api.start_line()
    assert (part.kind, part.route, part.kept, part.most_chars, part.later_text) == (
        "text", "start-list", False, None, "")
    assert part.note == ("your machines record can't be read" if count is None
                         else f"your {count} machines")
    assert part.if_off == ("it won't know your machines, where to run a check, or the "
                           "moxi remote run command")


def test_the_preview_counts_one_machine_and_every_machine_past_the_listed():
    write_record('[machines.box-a]\nos = "linux"\n')
    assert start.preview(_request())[0].note == "your 1 machine"
    write_record("".join(f'[machines.box-{i:02}]\nos = "linux"\n' for i in range(20)))
    part = start.preview(_request())[0]
    assert part.note == "your 20 machines"
    assert part.text.endswith("- and 8 more (moxi machines list)")


def test_an_empty_record_has_no_preview():
    write_record("")
    assert start.preview(_request()) is None
    assert _answered() is None


def _other_home(tmp_path: Path) -> dict[str, str]:
    """This process's environment with machines' own home elsewhere."""
    return {**os.environ, "MOXI_MACHINES_HOME": str(tmp_path / "elsewhere" / "machines")}


def test_the_preview_reads_the_record_of_the_requests_env(on_linux, tmp_path):
    write_record(RECORD)
    other = _other_home(tmp_path)
    path = paths.Layout("machines").config_file(other)
    path.parent.mkdir(parents=True)
    path.write_text('[machines.far-box]\nos = "macos"\n', encoding="utf-8")
    part = start.preview(_request(other))[0]
    assert part.text == _answered(other) == api.start_line(other)
    assert "- far-box (macOS)" in part.text.splitlines()
    assert "box-a" not in part.text
    assert part.note == "your 1 machine"
    # An empty environment reads this process's, as the row does.
    assert start.preview(_request({}))[0].text == _answered({}) == api.start_line()


def test_a_cwd_that_does_not_exist_gives_the_same_preview(on_linux, tmp_path):
    write_record(RECORD)
    there = start.preview(_request())
    missing = start.preview(_request(cwd=str(tmp_path / "no" / "such" / "folder")))
    assert [(p.text, p.note, p.if_off) for p in missing] == [
        (p.text, p.note, p.if_off) for p in there]


def _tree(*roots: Path) -> dict[str, bytes | None]:
    """Every folder (None) and file (its bytes) under `roots`."""
    out: dict[str, bytes | None] = {}
    for root in roots:
        for path in [root, *root.rglob("*")] if root.exists() else []:
            out[str(path)] = None if path.is_dir() else path.read_bytes()
    return out


@pytest.fixture
def no_start(monkeypatch):
    """Starting a process raises."""
    def refused(*_args, **_kwargs):
        raise AssertionError("the preview started a process")

    monkeypatch.setattr(subprocess, "Popen", refused)
    for name in dir(os):
        if (name in {"fork", "forkpty", "popen", "startfile", "system"}
                or name.startswith(("exec", "posix_spawn", "spawn"))):
            monkeypatch.setattr(os, name, refused)


def test_the_windows_preview_starts_nothing_with_a_cold_platform_cache(monkeypatch, no_start):
    write_record(RECORD)
    request = _request()
    expected = start.text(api.machines(), here="Windows")

    def wmi_unavailable(*_keys):
        raise OSError("WMI is disabled")

    with monkeypatch.context() as windows:
        windows.setattr(sys, "platform", "win32")
        windows.delattr(os, "uname", raising=False)
        if not hasattr(sys, "getwindowsversion"):
            windows.setattr(sys, "getwindowsversion", lambda: (10, 0, 22631), raising=False)
        windows.setattr(platform, "_wmi_query", wmi_unavailable)
        windows.setattr(platform, "_uname_cache", None)
        parts = start.preview(request)
        answer = _answered()

    assert len(parts) == 1
    assert parts[0].text == answer == expected


@pytest.mark.parametrize("text", [RECORD, UNREADABLE_RECORD, ""],
                         ids=["record", "unreadable", "empty"])
def test_the_preview_changes_nothing_logs_nothing_and_starts_nothing(
        on_linux, no_start, caplog, tmp_path, text):
    write_record(text)
    roots = [tmp_path, Path(os.environ["MOXI_MACHINES_HOME"])]
    before = _tree(*roots)
    with caplog.at_level(logging.DEBUG):
        found = start.preview(_request())
    assert (found is None) == (text == "")
    assert caplog.records == []
    assert _tree(*roots) == before


def _bare_home(tmp_path: Path) -> tuple[dict[str, str], Path]:
    """This process's environment with a home of its own, empty, and no Moxi home
    named: every Moxi folder would be made under it."""
    old = str(tmp_path / "home")
    bare = tmp_path / "bare"
    bare.mkdir()
    env = {}
    for key, value in os.environ.items():
        if value.startswith(old):
            env[key] = str(bare) + value[len(old):]
        elif not (key.startswith(("MOXI_", "XDG_")) and key.endswith(("_HOME", "_DIR"))):
            env[key] = value
    return env, bare


def test_a_home_without_moxi_stays_empty(no_start, caplog, tmp_path):
    env, bare = _bare_home(tmp_path)
    assert str(paths.Layout("machines").config_file(env)).startswith(str(bare))
    with caplog.at_level(logging.DEBUG):
        assert start.preview(_request(env)) is None
    assert caplog.records == []
    assert list(bare.iterdir()) == []


@pytest.mark.parametrize("name, interface", [
    ("nosuchmodule", 16),  # turns missing
    ("turns", 10 ** 6),  # a turns without the interface asked
])
def test_without_turns_at_its_interface_the_preview_gives_none(monkeypatch, name,
                                                               interface):
    write_record(RECORD)
    found = modules.load(name, interface=interface)
    assert not found.ok
    asked = []

    def load(name, *, interface=None):
        asked.append((name, interface))
        return found

    monkeypatch.setattr(modules, "load", load)
    assert start.preview(_request()) is None
    assert asked == [("turns", 16)]


def test_importing_start_loads_only_its_own_modules_and_the_standard_library():
    script = ("import json, sys\nbefore = set(sys.modules)\nimport moxi_machines.start\n"
              "print(json.dumps(sorted(set(sys.modules) - before)))\n")
    done = subprocess.run([sys.executable, "-I", "-c", script], capture_output=True,
                          text=True, timeout=60, check=True)
    loaded = json.loads(done.stdout)
    own = [name for name in loaded if name.split(".")[0] not in sys.stdlib_module_names]
    assert own == ["moxi_machines", "moxi_machines.start"]


@pytest.fixture
def only_machines(monkeypatch):
    """turns' listener and preview groups hold machines' own entries alone."""
    real = modules.extensions

    def extensions(group, **kwargs):
        found = real(group, **kwargs)
        if group in (turns_listeners.GROUP, turns_startcost.GROUP):
            return [ep for ep in found if ep.name == "machines"]
        return found

    monkeypatch.setattr(modules, "extensions", extensions)


def _turns_order(order):
    path = paths.Layout("turns").config_file()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(f"[start]\norder = {json.dumps(order)}\nlimit_chars = 0\n",
                    encoding="utf-8")


def test_the_installed_entry_is_in_turns_preview_group():
    ours = [ep for ep in modules.extensions(turns_startcost.GROUP) if ep.name == "machines"]
    assert [ep.target for ep in ours] == ["moxi_machines.start:preview"]
    assert ours[0].load() is start.preview


def test_turns_counts_the_line_on_the_start_list_and_none_off_it(on_linux, only_machines):
    write_record(RECORD)
    _turns_order(["machines"])
    parts = moxi_turns.start_parts(_request())
    cost = moxi_turns.start_cost(parts)
    assert [(r.name, r.kind, r.route) for r in cost.rows] == [
        ("machines", "text", "start-list")]
    row = cost.rows[0]
    assert row.is_known and not row.is_off
    assert row.chars == len(_answered())
    assert row.note == "your 4 machines"
    assert row.if_off == start.IF_OFF
    off = moxi_turns.start_cost(parts, off=("machines",)).rows
    assert [(r.name, r.is_off, r.chars, r.uncut_chars) for r in off] == [
        ("machines", True, 0, len(_answered()))]
    _turns_order([])
    cost = moxi_turns.start_cost(moxi_turns.start_parts(_request()))
    assert cost.rows == ()
    assert "machines" in cost.unlisted
