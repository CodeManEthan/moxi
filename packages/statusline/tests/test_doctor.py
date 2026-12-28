"""statusline's doctor rows (the bytecode row's cases are with the install listener's)."""

from statusline_kit import write_config

import json
import os
import shlex
import sys

import pytest

from moxi import paths
from moxi.doctor import Row
from moxi_statusline import doctor, switch


def test_rows_are_rows_in_order():
    rows = doctor.rows()
    assert all(isinstance(r, Row) and r.module == "statusline" for r in rows)
    assert [r.name for r in rows] == ["command", "bytecode", "sample render", "show",
                                      "module names"]


def test_a_config_that_cant_be_read_is_one_warn_row_and_the_rest_read_the_default():
    write_config('show = ["row", "dir"]\n')
    rows = doctor.rows()
    assert rows[1].name == "config"
    assert rows[1].state == "warn"
    assert "'row' first" in rows[1].detail
    assert rows[1].problem == "Moxi could not load the status line settings"
    assert rows[1].fix_command == "moxi config statusline check"
    assert [r.name for r in rows[2:]] == ["bytecode", "sample render", "show",
                                          "module names"]


def test_the_sample_render_against_the_budget():
    row = doctor.sample_row(floor=10_000.0)
    assert row.state == "ok"
    assert "the budget is 30000.0 ms (3 times the 10000.0 ms start" in row.detail
    row = doctor.sample_row(floor=0.001)
    assert row.state == "warn"
    assert row.problem == "The status line took longer than expected to render the sample"
    assert row.fix_command == "moxi statusline preview"


def test_the_sample_render_fails_when_the_command_is_not_installed(monkeypatch):
    from moxi_statusline import preview

    monkeypatch.setattr(preview, "SCRIPT", "moxi-statusline-nothing")
    row = doctor.sample_row(floor=10.0)
    assert row.state == "fail"
    assert "moxi-statusline-nothing is not installed" in row.detail
    assert row.problem == "Moxi could not start the status line render"
    assert row.fix_words == (
        "Reinstall the moxi-statusline package with the tool that installed Moxi to restore the "
        "render script in this environment. If the error reports a permission problem, restore "
        "permission to run the script")
    assert row.fix_command is None


def test_the_sample_render_fails_when_the_command_cannot_start(monkeypatch):
    from moxi_statusline import preview

    def refuse_start(*args, **kwargs):
        raise PermissionError("permission denied")

    monkeypatch.setattr(preview.subprocess, "run", refuse_start)
    row = doctor.sample_row(floor=10.0)
    assert row.state == "fail"
    assert row.detail == "moxi-statusline-render could not start: permission denied"
    assert row.problem == "Moxi could not start the status line render"
    assert row.fix_words == (
        "Reinstall the moxi-statusline package with the tool that installed Moxi to restore the "
        "render script in this environment. If the error reports a permission problem, restore "
        "permission to run the script")
    assert row.fix_command is None


def test_the_sample_render_fails_when_the_command_times_out(monkeypatch):
    from moxi_statusline import preview

    def expire(argv, *, timeout, **kwargs):
        raise preview.subprocess.TimeoutExpired(argv, timeout)

    monkeypatch.setattr(preview.subprocess, "run", expire)
    row = doctor.sample_row(floor=10.0)
    assert row.state == "fail"
    assert row.detail == "moxi-statusline-render did not finish in 2 s"
    assert row.problem == "The sample status line render did not finish in time"
    assert row.fix_words == "Preview the status line again when the machine is quiet"
    assert row.fix_command == "moxi statusline preview"


def test_show_items_with_nothing_behind_them(seen):
    seen.module("alpha", "def from_input(p, n):\n    return None\n")
    seen.module("beta")
    assert doctor.show_row(["alpha"]).state == "ok"
    row = doctor.show_row(["alpha", "beta", "nosuchmodule"])
    assert row.state == "warn"
    assert "beta (no status line segment)" in row.detail
    assert "nosuchmodule (not installed)" in row.detail
    assert "alpha" not in row.detail
    assert row.detail == (
        "these items show nothing: beta (no status line segment), nosuchmodule (not installed)")
    assert row.problem == (
        "Some status line items name unavailable modules and others name modules with no segment")
    assert row.fix_words == (
        "Install or repair modules for the segments you want, then use moxi config set "
        "statusline show with a TOML list that leaves out the named items that still show nothing")
    assert row.fix_command is None


def test_show_items_whose_modules_have_no_segment(seen):
    seen.module("beta")
    row = doctor.show_row(["beta"])
    assert row.state == "warn"
    assert row.detail == "these items show nothing: beta (no status line segment)"
    assert row.problem == "Some configured status line items have no segment to display"
    assert row.fix_words == (
        "Pass the items you want to keep as a TOML list to moxi config set statusline show")
    assert row.fix_command is None


@pytest.mark.parametrize("item", ["nosuchmodule", "beta"])
def test_show_items_whose_modules_are_unavailable(seen, item):
    seen.module("beta", module="raise ImportError('cannot import beta')\n")
    row = doctor.show_row([item])
    assert row.state == "warn"
    assert row.detail == f"these items show nothing: {item} (not installed)"
    assert row.problem == (
        "Some configured status line items name modules that are missing or cannot load")
    assert row.fix_words == (
        "Install missing modules or repair broken ones if they provide segments you want, "
        "or pass the items you want to keep as a TOML list to moxi config set statusline show")
    assert row.fix_command is None


def test_an_installed_module_named_like_a_base_field(seen):
    assert doctor.names_row().state == "ok"
    seen.module("branch", "def from_input(p, n):\n    return None\n")
    row = doctor.names_row()
    assert row.state == "warn"
    assert row.detail.endswith(": branch")
    assert row.problem == "A built-in status line item hides a module with the same name"
    assert row.fix_command is None


# -- the statusLine command ------------------------------------------------------------

def _line(command):
    path = paths.claude_home() / "settings.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    value = {} if command is None else {"statusLine": {"type": "command",
                                                       "command": command}}
    path.write_text(json.dumps(value))


def test_no_status_line_is_ok():
    row = doctor.command_row()
    assert (row.name, row.state, row.detail) == ("command", "ok",
                                                 "Claude Code sets no status line")


def test_a_status_line_without_a_command_warns():
    _line(" ")
    row = doctor.command_row()
    assert row.state == "warn" and "has no command" in row.detail
    assert row.problem == "Claude Code's status line has no command to run"
    assert row.fix_command is None


def test_moxis_line_here_is_ok():
    command = switch.render_command()
    _line(command)
    row = doctor.command_row()
    assert (row.state, row.detail) == (
        "ok", f"Moxi's line, {switch.moxis_path({'command': command})}")


@pytest.mark.skipif(sys.platform != "win32", reason="Windows: the line's form follows "
                    "the shell Claude Code runs it with, Git Bash or PowerShell")
def test_moxis_line_written_for_the_other_shell_warns(monkeypatch):
    """Git for Windows installed or removed after the line was written: the line is
    Moxi's, but the shell Claude Code now runs it with can't read its form."""
    from moxi_statusline import shell

    for written, now in (("powershell", "bash"), ("bash", "powershell")):
        _line(switch.render_command(kind=written))
        monkeypatch.setattr(shell, "find", lambda env=None, now=now: shell.Shell(
            now, ("bash", "-c") if now == "bash" else shell.POWERSHELL))
        row = doctor.command_row()
        assert row.state == "warn", row.detail
        assert f"another shell than the one it runs a line with here ({now})" in row.detail
        assert row.problem == "The status line command is written for a different shell"
        assert row.fix_command == "moxi statusline use"
        _line(switch.render_command(kind=now))
        assert doctor.command_row().state == "ok"


def test_moxis_line_at_a_path_that_is_gone_fails():
    _line("/gone/env/bin/moxi-statusline-render")
    row = doctor.command_row()
    assert row.state == "fail"
    assert row.detail == ("Claude Code's status line runs "
                          "/gone/env/bin/moxi-statusline-render, which is not an "
                          "executable here")
    assert row.problem == "Claude Code cannot run the Moxi status line at its configured path"
    assert row.fix_command == "moxi statusline use"


def test_moxis_line_in_another_env_warns(tmp_path):
    other = tmp_path / "other" / "bin" / "moxi-statusline-render"
    other.parent.mkdir(parents=True)
    other.write_text("#!/bin/sh\n")
    other.chmod(0o755)
    _line(str(other))
    row = doctor.command_row()
    assert row.state == "warn" and "another environment's render" in row.detail
    assert row.problem == "Claude Code's status line runs from a different Moxi installation"
    assert row.fix_command == "moxi statusline use"


def test_an_own_line_is_checked_by_its_first_word(tmp_path, monkeypatch):
    script = tmp_path / "line.sh"
    script.write_text("#!/bin/sh\n")
    script.chmod(0o755)
    # Written as the shell reads it: Git Bash on Windows drops a bare backslash.
    _line(f"{shlex.quote(script.as_posix())} --flag")
    row = doctor.command_row()
    assert row.state == "ok" and script.as_posix() in row.detail
    tools_dir = tmp_path / "tools"
    tool = tools_dir / ("own-tool.exe" if sys.platform == "win32" else "own-tool")
    tools_dir.mkdir()
    tool.write_text("")
    tool.chmod(0o755)
    monkeypatch.setenv("PATH", str(tools_dir) + os.pathsep + os.environ.get("PATH", ""))
    _line("own-tool -c 'echo hi'")
    assert doctor.command_row().state == "ok"
    _line(str(tmp_path / "missing.sh"))
    row = doctor.command_row()
    assert row.state == "warn" and "doesn't resolve" in row.detail
    assert row.problem == "Moxi could not find the program your custom status line runs"
    assert row.fix_command is None
    _line("no-such-command-anywhere")
    row = doctor.command_row()
    assert row.state == "warn"
    assert row.problem == "Moxi could not find the program your custom status line runs"
    assert row.fix_command is None


def test_settings_that_cant_be_read_warn():
    path = paths.claude_home() / "settings.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("{bad")
    row = doctor.command_row()
    assert row.state == "warn" and "can't be checked" in row.detail
    assert row.problem == "Moxi could not read Claude Code's settings to check the status line"
    assert row.fix_command is None
