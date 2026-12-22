"""The schedule guard: services' guard for turns, its pre-filter, its judge over each
form it refuses and lets pass, the approval aims, and the doctor's `schedule guard` row.
Calls are turns' own `ToolCall`; turns' guard loader reads the installed entry points."""

from __future__ import annotations

import importlib
import plistlib
import re

import pytest

from moxi import config, modules
from moxi_services import doctor, schedule, store

from services_kit import add, adopted

turns = modules.load("turns").api

MATCH = re.compile(schedule.MATCH, re.IGNORECASE)
RUN_KEY = r"HKCU\Software\Microsoft\Windows\CurrentVersion\Run"


def refused(command, *, dialect="sh", cwd=None, codes=(), rows=()):
    return schedule.refusal(command, dialect=dialect, cwd=cwd, codes=set(codes),
                            rows=list(rows))


def judged(command, **kw):
    """The refusal of `command`, after checking the pre-filter passes it."""
    assert MATCH.search(command), command
    return refused(command, **kw)


def loader():
    return importlib.import_module("moxi_turns.guards")


# --- the declaration and the switch -----------------------------------------------------

def test_the_guard_is_declared_as_turns_reads_it():
    from moxi_services.guards import GUARDS

    (g,) = GUARDS
    assert isinstance(g, turns.Guard)
    assert (g.name, g.who, g.judge, g.switch, g.on_error, g.deadline_ms, g.match_flags) == (
        "schedule", "any", "moxi_services.schedule:judge", "schedule_guard.enabled",
        "deny", 2000, "i")
    assert g.calls == {"claude": ("Bash", "Monitor", "PowerShell"), "codex": ("Bash",),
                       "opencode": ("bash", "shell"), "pi": ("bash", "powershell")}
    assert g.match == {"command": schedule.MATCH}
    assert g.problems() == []


def test_the_entry_point_loads_through_turns_loader_and_is_off_by_default():
    got = loader().load(on=[])
    assert schedule.GUARD_ID in {f.id for f in got.off}
    assert got.get(schedule.GUARD_ID) is None
    assert not [p for p in got.problems if p.id in (schedule.GUARD_ID, "services")]


def test_the_switch_turns_it_on_in_turns_loader_and_the_judge_is_ours():
    config.set_value("services", schedule.SWITCH, value=True, by="test")
    found = loader().load(on=[]).get(schedule.GUARD_ID)
    assert found is not None and found.by == ("switch",)
    assert loader().judge_of(found.found) is schedule.judge


def test_naming_it_on_turns_list_turns_it_on():
    found = loader().load(on=[schedule.GUARD_ID]).get(schedule.GUARD_ID)
    assert found is not None and found.by == ("list",)


# --- the pre-filter ---------------------------------------------------------------------

@pytest.mark.parametrize("command", [
    "git log --grep=crontab", "systemctl status x.timer", "systemctl --user list-timers",
    r"reg query HKCU\Software", "launchctl list", "schtasks /query", "ls -la",
])
def test_the_pre_filter_keeps_reads_from_the_judge(command):
    assert not MATCH.search(command)


@pytest.mark.parametrize("command", [
    "systemctl --user enable x.timer", "systemctl --user --quiet --now enable x.timer",
    "sudo -n systemctl --user enable x.timer", "env VAR=x systemctl --user enable x.timer",
    "sys'temctl' --user en\"able\" x.timer", "SYSTEMCTL --USER ENABLE X.TIMER",
    "crontab -l", "at now", "batch", "Register-ScheduledTask -TaskName x",
    "tmux send-keys -t p hi Enter", "moxi services approve web",
])
def test_the_pre_filter_passes_what_the_judge_may_refuse(command):
    assert MATCH.search(command)


# --- systemd ----------------------------------------------------------------------------

@pytest.mark.parametrize("command", [
    "systemctl --user enable --now x.timer", "systemctl --user enable $U",
    "systemctl --user add-wants timers.target x.timer",
    "systemctl --user add-wants default.target x.timer", "systemctl --user preset x.timer",
    "systemctl --user start timers.target", "systemctl --user isolate x.target",
    "systemctl --user preset-all", "systemctl --user reload-or-restart x.timer",
    "systemctl --user --quiet --no-block start x.timer",
    "systemd-run --user --on-active=5m true", "systemd-run --user --on-calendar daily true",
    "busctl --user call org.freedesktop.systemd1 /org/freedesktop/systemd1 "
    "org.freedesktop.systemd1.Manager StartUnit ss x.timer replace",
])
def test_systemd_timer_forms_are_refused_and_sent_to_moxi_services(command):
    reason = judged(command)
    assert reason is not None and "turns on a timer" in reason
    assert "moxi services" in reason


def test_a_timer_points_to_add_with_its_unit_or_to_enable_when_a_row_holds_it(store_path):
    reason = judged("systemctl --user enable --now nightly.timer")
    assert "Run `moxi services add NAME --unit nightly.timer --enable`" in reason
    assert "once they approve, run it again" in reason
    row = add(**adopted("backup"))
    reason = judged("systemctl --user enable --now backup.timer", rows=[row])
    assert "Run `moxi services enable backup`" in reason


@pytest.mark.parametrize("command", [
    "systemctl --user enable foo.service", "systemctl --user link /x/foo.service",
    "systemctl --user reenable foo.path", "systemctl --user enable foo.socket",
    "systemctl --user add-wants default.wants foo.service",
])
def test_login_forms_are_refused(command):
    reason = judged(command)
    assert reason is not None and "at login" in reason and "--enable" in reason


def test_systemctl_edit_of_a_timer_or_of_a_unit_a_timer_triggers_is_refused(monkeypatch):
    assert "changes a timer's definition" in judged("systemctl --user edit x.timer")
    monkeypatch.setattr(schedule, "_triggered_by", lambda unit, scope: unit == "job.service")
    assert "changes a timer's definition" in judged("systemctl --user edit job.service")
    assert judged("systemctl --user edit other.service") is None
    assert "moxi services remove NAME" in judged("systemctl --user revert x.timer")


@pytest.mark.parametrize("command", [
    "systemctl enable x.timer", "sudo -n systemctl --user enable x.timer",
    "systemctl --system enable foo.service", "systemctl --user -H box enable x.timer",
    "systemd-run --on-active=5m true", "loginctl enable-linger",
])
def test_the_system_instance_and_other_machines_are_the_operators(command):
    assert schedule.OPERATOR in judged(command)


@pytest.mark.parametrize("command", [
    "systemctl --user stop x.timer", "systemctl --user disable --now x.timer",
    "systemctl --user start foo.service", "systemctl --user restart foo.service",
    "systemd-run --user --scope -- true",
    "busctl --user call org.freedesktop.systemd1 /org/freedesktop/systemd1 "
    "org.freedesktop.systemd1.Manager GetUnit s x.timer",
])
def test_stopping_and_starting_a_service_now_pass(command):
    assert refused(command) is None


# --- cron and at ------------------------------------------------------------------------

@pytest.mark.parametrize("command", ["crontab -", "crontab -e", "crontab jobs.txt",
                                     "crontab -u me -e", "crontab"])
def test_crontab_writes_are_refused(command):
    reason = judged(command)
    assert "turns on a scheduled job" in reason and schedule.ADD_TIMER in reason


@pytest.mark.parametrize("command", ["crontab -l", "crontab -r", "crontab -u me -l",
                                     "crontab -ir", "atq", "atrm 3"])
def test_crontab_reads_and_removes_pass(command):
    assert refused(command) is None


@pytest.mark.parametrize("command,refuses", [
    ("at now + 1 hour", True), ("at -f job.sh 10:00", True), ("at", True),
    ("at -l", False), ("at -c 3", False), ("at -r 3", False), ("at -d 3", False),
])
def test_at_passes_only_its_list_show_and_remove_flags(command, refuses):
    reason = refused(command)
    assert (reason is not None) == refuses
    if refuses:
        assert "your harness's in-session scheduler" in reason
        assert "Ask the operator to run it." in reason


def test_bare_batch_is_refused_and_your_own_batch_runs():
    reason = judged("batch")
    assert "run it by path (./batch)" in reason
    assert refused("./batch") is None
    assert refused("bin/batch --fast") is None


# --- launchd ----------------------------------------------------------------------------

def plist(path, **keys):
    path.write_bytes(plistlib.dumps({"Label": "com.x.job", "ProgramArguments": ["/bin/x"],
                                     **keys}))
    return path


def test_launchctl_of_a_scheduled_plist_is_a_timer(tmp_path):
    plist(tmp_path / "job.plist", StartInterval=300)
    reason = judged("launchctl bootstrap gui/501 job.plist", cwd=str(tmp_path))
    assert "turns on a timer" in reason and schedule.ADD_TIMER in reason


def test_launchctl_of_a_plist_with_only_run_at_load_starts_at_login(tmp_path):
    plist(tmp_path / "job.plist", RunAtLoad=True)
    reason = judged("launchctl load -w job.plist", cwd=str(tmp_path))
    assert "starts com.x.job at login" in reason


def test_launchctl_of_a_plain_plist_passes_and_an_unreadable_one_is_a_timer(tmp_path):
    plist(tmp_path / "job.plist")
    assert refused("launchctl load job.plist", cwd=str(tmp_path)) is None
    (tmp_path / "bad.plist").write_text("not a plist")
    assert "turns on a timer" in judged("launchctl load bad.plist", cwd=str(tmp_path))
    assert "turns on a timer" in judged("launchctl load missing.plist", cwd=str(tmp_path))


def test_a_plist_in_launch_agents_points_to_its_label(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("USERPROFILE", str(tmp_path))
    agents = tmp_path / "Library" / "LaunchAgents"
    agents.mkdir(parents=True)
    path = plist(agents / "com.x.job.plist", StartCalendarInterval={"Hour": 3})
    reason = judged(f"launchctl bootstrap gui/501 {path.as_posix()}")
    assert "moxi services add NAME --unit com.x.job --timer --enable" in reason


@pytest.mark.parametrize("command", ["launchctl submit -l x -- /bin/x",
                                     "launchctl enable gui/501/com.x.job"])
def test_launchctl_submit_and_enable_are_timers(command):
    assert "turns on a timer" in judged(command)


def test_brew_services_start_starts_at_login():
    assert "starts redis at login" in judged("brew services start redis")
    assert refused("brew services list") is None


# --- Windows ----------------------------------------------------------------------------

@pytest.mark.parametrize("command", [
    "schtasks /create /tn x /tr y /sc daily", "schtasks /change /tn x /tr y",
    "schtasks /change /tn x /enable", "Register-ScheduledTask -TaskName x -Action $a",
    "Enable-ScheduledTask -TaskName x", "Set-ScheduledTask -TaskName x -Trigger $t",
    "Register-ScheduledJob -Name x -ScriptBlock {y}",
])
def test_task_scheduler_forms_are_refused(command):
    reason = judged(command, dialect="powershell")
    assert reason is not None and "moxi services add" in reason


def test_schtasks_change_with_only_disable_passes_and_another_account_is_the_operators():
    assert refused("schtasks /change /tn x /disable", dialect="powershell") is None
    assert refused("schtasks /query", dialect="powershell") is None
    reason = judged("schtasks /create /tn x /tr y /ru SYSTEM", dialect="powershell")
    assert schedule.OPERATOR in reason


@pytest.mark.parametrize("command", [
    f"reg add {RUN_KEY} /v x /d y", f"reg add {RUN_KEY}Once /v x /d y",
    f"New-ItemProperty -Path HKCU:\\Software\\Microsoft\\Windows\\CurrentVersion\\Run "
    f"-Name x -Value y", "Set-ItemProperty -Path $key -Name x -Value y",
    "sc.exe config x start= auto", "sc.exe create x binPath= y start= delayed-auto",
    "New-Service -Name x -BinaryPathName y",
    "Set-Service -Name x -StartupType Automatic",
])
def test_windows_login_forms_are_the_operators(command):
    reason = judged(command, dialect="powershell")
    assert reason is not None and "at login" in reason and schedule.OPERATOR in reason


@pytest.mark.parametrize("command", [
    r"reg query HKCU\Software", r"reg add HKCU\Software\x /v y /d z",
    "Set-Service -Name x -StartupType Manual", "sc.exe config x start= demand",
])
def test_windows_reads_and_other_keys_pass(command):
    assert refused(command, dialect="powershell") is None


def test_reg_import_of_a_run_key_an_unreadable_file_and_a_value(tmp_path):
    (tmp_path / "run.reg").write_text(f"Windows Registry Editor Version 5.00\r\n\r\n"
                                      f"[{RUN_KEY}]\r\n\"x\"=\"y\"\r\n", encoding="utf-16")
    (tmp_path / "other.reg").write_text("Windows Registry Editor Version 5.00\r\n\r\n"
                                        "[HKEY_CURRENT_USER\\Software\\x]\r\n",
                                        encoding="utf-8")
    cwd = str(tmp_path)
    assert "at login" in judged("reg import run.reg", dialect="powershell", cwd=cwd)
    assert refused("reg import other.reg", dialect="powershell", cwd=cwd) is None
    assert "at login" in judged("reg import missing.reg", dialect="powershell", cwd=cwd)
    assert "at login" in judged("reg import $file", dialect="powershell", cwd=cwd)


# --- reading the command ----------------------------------------------------------------

@pytest.mark.parametrize("command", [
    "sh -c 'systemctl --user enable x.timer'", "echo $(systemctl --user enable x.timer)",
    "true && systemctl --user enable x.timer", "ls | xargs systemctl --user enable",
    "find . -name '*.timer' -exec systemctl --user enable {} ';'",
    "bash <<'EOF'\nsystemctl --user enable x.timer\nEOF",
])
def test_handed_and_nested_commands_are_read(command):
    assert refused(command) is not None


def test_a_script_file_is_opened_where_the_call_runs(tmp_path):
    (tmp_path / "setup.sh").write_text("systemctl --user enable --now x.timer\n")
    assert refused("crontab -l; bash setup.sh", cwd=str(tmp_path)) is not None
    assert refused("crontab -l; ./setup.sh", cwd=str(tmp_path)) is not None
    assert refused("crontab -l; bash setup.sh", cwd=None) is None


def test_every_plain_moxi_command_passes():
    for command in ("moxi services add web --enable -- python -m http.server",
                    "moxi services enable nightly", "moxi services approve web",
                    "moxi services decline web", "moxi config set services x true"):
        assert refused(command) is None, command


# --- approval aims ----------------------------------------------------------------------

@pytest.mark.parametrize("command", [
    "script -qc 'moxi services approve web' /dev/null", "setsid moxi services approve web",
    "nohup moxi services decline web", "ssh box moxi services approve web",
    "tmux new-window 'moxi services approve web'",
    "systemd-run --user --pty moxi services approve web",
])
def test_approve_handed_on_by_a_program_is_refused(command):
    assert judged(command) == schedule.AIM


@pytest.mark.parametrize("command", [
    "tmux send-keys -t 1 'approve amber fox' Enter",
    "screen -S s -X stuff 'approve Amber Fox\\n'", "xdotool type 'amber fox'",
    "wtype 'approve amber fox'",
])
def test_a_waiting_code_typed_into_a_terminal_is_refused(command):
    assert judged(command, codes=["amber fox"]) == schedule.AIM
    assert refused(command, codes=["other words"]) is None


def test_sendkeys_with_a_code_is_refused_in_powershell():
    command = "[System.Windows.Forms.SendKeys]::SendWait('approve amber fox')"
    assert judged(command, dialect="powershell", codes=["amber fox"]) == schedule.AIM


def test_a_code_outside_terminal_typing_passes():
    assert refused("moxi comms send claude-app 'approve amber fox'",
                   codes=["amber fox"]) is None
    assert refused("tmux send-keys -t 1 'ls' Enter", codes=["amber fox"]) is None


def test_the_codes_are_read_from_services_store(store_path):
    assert store.read_waiting_codes() == set()
    request = store.Request("r1", "services/web", "d", "amber fox", "b", "claude", store.now())
    store.write(lambda c: store.insert_request(c, request))
    assert store.read_waiting_codes() == {"amber fox"}
    reason = schedule.refusal("tmux send-keys -t 1 'approve amber fox' Enter", rows=[])
    assert reason == schedule.AIM


# --- the judge through a turns call -----------------------------------------------------

def call(tool, command, *, harness="claude"):
    return turns.ToolCall(harness=harness, session_id="s1", agent_id=None, tool=tool,
                          tool_use_id="t1", input={"command": command}, cwd="/work",
                          env={})


def test_the_judge_refuses_with_turns_deny_and_reads_each_dialect():
    answer = schedule.judge(call("Bash", "systemctl --user enable x.timer"))
    assert isinstance(answer, turns.Deny) and "turns on a timer" in answer.reason
    assert schedule.judge(call("Monitor", "crontab -l")) is None
    assert schedule.judge(call("Read", "crontab -e")) is None
    assert schedule.shell_dialect("claude", "PowerShell") == "powershell"
    assert schedule.shell_dialect("pi", "powershell") == "powershell"
    assert schedule.shell_dialect("codex", "Bash", system="win32") == "powershell"
    assert schedule.shell_dialect("codex", "Bash", system="linux") == "sh"
    assert schedule.decide(call("PowerShell", "Enable-ScheduledTask -TaskName x")) \
        is not None


# --- the doctor row ---------------------------------------------------------------------

def test_the_doctor_row_is_off_without_turns(monkeypatch):
    real = modules.load

    def load(name, *a, **kw):
        if name == "turns":
            return modules.Found(name="turns", state=modules.ABSENT)
        return real(name, *a, **kw)

    monkeypatch.setattr(modules, "load", load)
    row = doctor.schedule_guard_row()
    assert (row.name, row.state, row.fix, row.needs) == (
        "schedule guard", "off", "moxi install turns", "turns")
    assert row.detail == ("turns isn't installed, so a shell command that turns on a "
                          "timer isn't refused")


def test_the_doctor_row_names_the_switch_while_it_is_off_and_is_ok_when_on():
    row = doctor.schedule_guard_row()
    assert (row.state, row.fix) == (
        "off", "moxi config set services schedule_guard.enabled true")
    assert "schedule_guard.enabled is off" in row.detail
    config.set_value("services", schedule.SWITCH, value=True, by="test")
    assert doctor.schedule_guard_row().state == "ok"
