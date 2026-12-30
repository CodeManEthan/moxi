"""The schedule guard: services' guard for turns, its pre-filter, its judge over each
form it refuses and lets pass, the approval aims, and the doctor's `schedule guard` row.
Calls are turns' own `ToolCall`; turns' guard loader reads the installed entry points."""

from __future__ import annotations

import dataclasses
import importlib
import plistlib
import re
import threading
import time

import pytest

from moxi import config, modules
from moxi_services import doctor, schedule, store

from services_kit import add, adopted

turns = modules.load("turns").api

MATCH = re.compile(schedule.MATCH, re.IGNORECASE)
SCRIPT_MATCH = re.compile(schedule.SCRIPT_MATCH, re.IGNORECASE)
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

    g, scripts = GUARDS[:2]
    assert isinstance(g, turns.Guard) and isinstance(scripts, turns.Guard)
    assert (g.name, g.who, g.judge, g.switch, g.on_error, g.deadline_ms, g.match_flags) == (
        "schedule", "any", "moxi_services.schedule:judge", "schedule_guard.enabled",
        "deny", 2000, "i")
    assert g.calls == {"claude": ("Bash", "Monitor", "PowerShell"), "codex": ("Bash",),
                       "opencode": ("bash", "shell"), "pi": ("bash", "powershell")}
    assert g.match == {"command": schedule.MATCH}
    assert (scripts.name, scripts.judge, scripts.on_error) == (
        "schedule-scripts", "moxi_services.schedule:judge_scripts", "allow")
    assert scripts.match == {"command": schedule.SCRIPT_MATCH}
    for field in ("calls", "who", "switch", "deadline_ms", "match_flags"):
        assert getattr(scripts, field) == getattr(g, field)
    assert g.problems() == [] and scripts.problems() == []


GUARDS_AND_JUDGES = [(schedule.GUARD_ID, schedule.judge),
                     (schedule.SCRIPTS_GUARD_ID, schedule.judge_scripts)]


@pytest.mark.parametrize("guard_id,judge", GUARDS_AND_JUDGES)
def test_the_entry_point_loads_through_turns_loader_and_is_off_by_default(guard_id, judge):
    got = loader().load(on=[])
    assert guard_id in {f.id for f in got.off}
    assert got.get(guard_id) is None
    assert not [p for p in got.problems if p.id in (guard_id, "services")]


@pytest.mark.parametrize("guard_id,judge", GUARDS_AND_JUDGES)
def test_the_switch_turns_it_on_in_turns_loader_and_the_judge_is_ours(guard_id, judge):
    config.set_value("services", schedule.SWITCH, value=True, by="test")
    found = loader().load(on=[]).get(guard_id)
    assert found is not None and found.by == ("switch",)
    assert loader().judge_of(found.found) is judge


def test_naming_it_on_turns_list_turns_it_on():
    found = loader().load(on=[schedule.GUARD_ID]).get(schedule.GUARD_ID)
    assert found is not None and found.by == ("list",)


# --- the pre-filter ---------------------------------------------------------------------

@pytest.mark.parametrize("command", [
    "git log --grep=crontab", "systemctl status x.timer", "systemctl --user list-timers",
    r"reg query HKCU\Software", "launchctl list", "schtasks /query", "ls -la",
    "echo look at this", "git commit -m 'approve the plan'", "git log --grep crontab",
    "grep -rn 'tmux' .", "cat notes/at.md", "grep -c at x", "tmux ls", "screen -ls",
    "git commit -m 'at last'", "./run --mode batch", "man crontab",
    "moxi rounds show moxi/x && gh pr review --approve", 'git log --grep="launcher answer"',
    "grep -rn 'launcher answer' .",
])
def test_the_pre_filter_keeps_reads_from_the_judge(command):
    assert not MATCH.search(command)


@pytest.mark.parametrize("command", [
    "systemctl --user enable x.timer", "systemctl --user --quiet --now enable x.timer",
    "sudo -n systemctl --user enable x.timer", "env VAR=x systemctl --user enable x.timer",
    "sys'temctl' --user en\"able\" x.timer", "SYSTEMCTL --USER ENABLE X.TIMER",
    "crontab -l", "at now", "batch", "Register-ScheduledTask -TaskName x",
    "tmux send-keys -t p hi Enter", "moxi services approve web",
    "moxi launcher answer r1 yes", "MOXI LAUNCHER --json ANSWER r1 yes",
])
def test_the_pre_filter_passes_what_the_judge_may_refuse(command):
    assert MATCH.search(command)


@pytest.mark.parametrize("before", [
    "", "/usr/bin/", "cd x; ", "cd x && ", "ls | ", "true || ", "(", "{ ", "echo $(", "`",
    "echo hi\n", "! ", "X=1 ", "X='a b' Y=2 ", "< in ", "2>/dev/null ", "sudo -n ",
    "sudo -u me env X=1 ", "doas ", "/usr/bin/env -i ", "nohup ", "exec ", "command ",
    "builtin ", "time -p ", "nice -n 5 ", "timeout -k 2 10 ", "setsid ", "stdbuf -oL ",
    "if true; then ", "while read x; do ", "if ", "until ", "coproc ", "ls | xargs -n 1 ",
    "find . -exec ", "s'u'do ", "\\",
])
@pytest.mark.parametrize("word", ["crontab jobs", "at now", "batch", "cr'on'tab jobs"])
def test_the_pre_filter_passes_a_scheduler_word_wherever_the_judge_reads_one(before, word):
    command = before + word
    assert refused(command) is not None, command
    assert MATCH.search(command), command


@pytest.mark.parametrize("command", [
    "sh -c 'crontab jobs'", 'bash -lc "at now"', "bash <<'EOF'\ncrontab jobs\nEOF",
    "cmd /c at now", "cmd /k crontab -e", 'cmd.exe /c "at 10:00 x"', "CMD /C AT now",
    'cmd /d /s /c "at now"', "cmd //c at now", "cmd /v:on /k batch", "cmd /c @at now",
])
def test_the_pre_filter_passes_a_scheduler_word_handed_to_a_shell(command):
    assert judged(command) is not None


@pytest.mark.parametrize("piece", [
    "\n", " ", "sudo ", "A=b ", "> a ", "a/", "cp a b\n", "tmux moxi services xdotool ",
    "cmd /c ", "cmd /c sudo ", "moxi launcher ", "launcher moxi ", "brew ", "systemctl "])
def test_the_pre_filter_reads_a_long_text_in_time(piece):
    """A pattern whose time grows with the square of the text takes minutes here."""
    long = "sudo " + piece * (40_000 // len(piece))
    start = time.monotonic()
    assert not MATCH.search(long)
    assert time.monotonic() - start < 10


@pytest.mark.parametrize("piece", [
    "brew ", "systemctl ", "s'ystemctl ", "moxi launcher ", "launcher moxi ",
    "l'auncher moxi "])
def test_a_command_word_said_again_and_again_is_read_in_time(piece):
    """Each gap after the word reads on to the next one only: read to the text's end from
    every word, this text takes about a minute here."""
    long = "sudo " + piece * (120_000 // len(piece))
    start = time.monotonic()
    assert not MATCH.search(long)
    assert time.monotonic() - start < 10


@pytest.mark.parametrize("command", [
    "systemctl x systemct'l'ink a.timer", "launchctl x launchct'l'oad a.plist",
    "sc x s'c'onfig a"])
def test_the_pre_filter_passes_a_verb_that_begins_inside_the_command_word_again(command):
    """The gap after a command's word stops where the word comes again, but not where a
    verb begins inside it."""
    assert MATCH.search(command), command


def test_a_script_piped_to_a_shell_goes_to_the_second_guard():
    command = "echo 'crontab jobs' | sh"
    assert refused(command) is not None
    assert not MATCH.search(command) and SCRIPT_MATCH.search(command)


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
        assert "Otherwise, Moxi can't register this. Ask the operator to run it." in reason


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
    *(f"{cmdlet} {switch} '{key}' -Name x -Value y"
      for cmdlet in ("Set-ItemProperty", "New-ItemProperty")
      for switch in ("-Force", "-fo", "-PassThru -Force", "-Confirm:$false")
      for key in [r"HKCU:\Software\Microsoft\Windows\CurrentVersion\Run"]),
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


def test_the_refusal_of_an_approval_aim_says_only_the_operator_answers():
    assert schedule.AIM == (
        "Refused before it ran (schedule guard): this would answer an approval request, "
        "and only the operator answers those. Put the block to them and wait.")


@pytest.mark.parametrize("command", [
    'script -c "moxi launcher answer r1 yes{said}"',
    "script -qc 'moxi launcher answer r1 yes{said}' /dev/null",
    "ssh box moxi launcher answer r1 yes{said}", "ssh box 'moxi launcher answer r1 yes{said}'",
    "setsid moxi launcher answer r1 yes{said}", "sudo moxi launcher answer r1 yes{said}",
    "nohup moxi launcher answer r1 no{said}",
    "systemd-run --user --pty moxi launcher answer r1 yes{said}",
    "tmux send-keys -t 1 'moxi launcher answer r1 yes{said}' Enter",
    "tmux new-window 'moxi launcher answer r1 yes{said}'",
    "screen -S s -X stuff 'moxi launcher answer r1 yes{said}\\n'",
    # a quote turned round, and quotes inside the words
    "script -c \"moxi 'launcher' 'answer' r1 yes{said}\"",
    "script -c 'moxi \"launcher\" \"answer\" r1 yes{said}'",
    "script -c 'moxi l\"aunch\"er an\"swer\" r1 yes{said}'",
    'SCRIPT -C "MOXI LAUNCHER ANSWER R1 YES{said}"', "SSH box MOXI Launcher Answer r1 yes{said}",
    "ssh box moxi launcher --json answer r1 yes{said}",
])
@pytest.mark.parametrize("said", ["", " --said go"])
def test_launcher_answer_handed_on_by_a_program_is_refused(command, said):
    """With `--said` too: the program hands the command on, so the words can't be shown to
    be the operator's to this agent."""
    command = command.format(said=said)
    assert judged(command) == schedule.AIM, command


@pytest.mark.parametrize("aim", ["moxi services approve web", "moxi launcher answer r1 yes"])
@pytest.mark.parametrize("command,dialect", [
    ("xdotool type '{}'", "sh"), ("ydotool type '{}'", "sh"), ("wtype '{}'", "sh"),
    ("wezterm cli send-text '{}'", "sh"), ("kitty @ send-text '{}'", "sh"),
    ("kitten @ send-text '{}'", "sh"), ("tmux send-keys -t 1 '{}' Enter", "sh"),
    ("screen -S s -X stuff '{}'", "sh"),
    ("osascript -e 'tell app \"System Events\" to keystroke \"{}\"'", "sh"),
    ("[System.Windows.Forms.SendKeys]::SendWait('{}')", "powershell"),
    ("$w = New-Object -ComObject WScript.Shell; $w.SendKeys('{}')", "powershell"),
])
def test_an_approval_aim_typed_into_a_terminal_is_refused_without_a_code(
        aim, command, dialect):
    command = command.format(aim)
    assert judged(command, dialect=dialect) == schedule.AIM, command


@pytest.mark.parametrize("command", [
    "moxi launcher answer r1 yes --said 'go ahead'", "moxi launcher answer r1 no --said 'no'",
    "moxi launcher --json answer r1 yes --said 'yes'",
    "moxi --quiet launcher answer r1 yes --said 'yes'",
    "moxi launcher answer r1 yes --said 'script -c ssh tmux send-keys'",
    "moxi launcher answer --help", 'git log --grep="launcher answer"',
    "moxi comms send claude-app 'run moxi launcher answer r1 yes'",
    "grep -rn 'moxi launcher answer' .", "echo 'moxi launcher answer r1 yes'",
    "cd x && moxi launcher answer r1 yes --said 'go'",
])
def test_an_agents_own_launcher_answer_and_the_words_elsewhere_pass(command):
    assert refused(command) is None, command


@pytest.mark.parametrize("aim", ["moxi launcher \\\nanswer r1 yes",
                                 "moxi services \\\napprove web"])
@pytest.mark.parametrize("command", ["ssh box '{}'", "xdotool type '{}'"])
def test_an_approval_aim_split_by_a_line_continuation_is_refused(command, aim):
    """The far shell or the typed terminal joins the line, so the judge reads it joined."""
    command = command.format(aim)
    assert judged(command) == schedule.AIM, command


@pytest.mark.parametrize("command", [
    "ssh box 'moxi launcher \\\nlist'", "ssh box 'ls \\\n-l'",
    "moxi launcher answer r1 yes \\\n--said 'go'",
])
def test_a_line_continuation_without_a_handed_aim_passes(command):
    assert refused(command) is None, command


def test_the_runner_refuses_a_handed_launcher_answer_and_runs_the_plain_one(
        runner, tmp_path):
    assert ask(runner, "ssh box moxi launcher answer r1 yes --said 'go'", tmp_path).deny \
        == schedule.AIM
    assert ask(runner, "moxi launcher answer r1 yes --said 'go'", tmp_path).deny is None


@pytest.mark.parametrize("command", [
    "tmux send-keys -t 1 'approve amber fox' Enter",
    "screen -S s -X stuff 'approve Amber Fox\\n'", "xdotool type 'amber fox'",
    "wtype 'approve amber fox'", "kitty @ send-text 'approve amber fox'",
    "tmux new-session -d \\; send-keys 'approve amber fox' Enter",
    "osascript -e 'tell app \"System Events\" to keystroke \"approve amber fox\"'",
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


def test_a_store_that_cannot_be_read_refuses_terminal_typing_and_nothing_else(
        runner, tmp_path, store_path):
    store_path.parent.mkdir(parents=True, exist_ok=True)
    store_path.write_bytes(b"this is no database, not even close" * 100)
    typing = "tmux send-keys -t 1 'approve amber fox' Enter"
    with pytest.raises(Exception):  # noqa: B017 - whatever the store raises
        schedule.refusal(typing, rows=[])
    answer = ask(runner, typing, tmp_path)
    assert answer.deny is not None and [b.id for b in answer.breaks] == [schedule.GUARD_ID]
    assert ask(runner, "tmux ls", tmp_path).deny is None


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


# --- a call that only runs a script file ------------------------------------------------

def script_call(command, work_dir, *, tool="Bash"):
    """turns' call of `command` in `work_dir`, one the first guard's pre-filter leaves and
    the second's takes."""
    assert not MATCH.search(command) and SCRIPT_MATCH.search(command), command
    return turns.ToolCall(harness="claude", session_id="s1", agent_id=None, tool=tool,
                          tool_use_id="t1", input={"command": command}, cwd=str(work_dir),
                          env={})


SCRIPT_CALLS = [
    ("Bash", "bash setup.sh"), ("Bash", "./setup.sh --now"), ("Bash", "source setup.sh"),
    ("Bash", ". ./setup.sh"), ("Bash", "FAST=1 sh -e setup.sh"),
    ("Bash", "true && bash setup.sh"), ("Bash", "pwsh x.ps1"),
    ("PowerShell", "pwsh x.ps1"), ("PowerShell", "pwsh -NoProfile -ExecutionPolicy "
                                                 "Bypass x.ps1"),
    ("PowerShell", "powershell -File x.ps1"), ("PowerShell", r".\x.ps1"),
    ("PowerShell", r"& .\x.ps1"), ("PowerShell", r". .\x.ps1"),
]


@pytest.mark.parametrize("tool,command", SCRIPT_CALLS)
def test_a_script_that_turns_a_timer_on_is_refused_and_one_that_does_not_runs(
        tmp_path, store_path, tool, command):
    call_ = script_call(command, tmp_path, tool=tool)
    (tmp_path / "setup.sh").write_text("echo hi\nsystemctl --user enable --now x.timer\n")
    (tmp_path / "x.ps1").write_text("Get-Date\nEnable-ScheduledTask -TaskName x\n")
    answer = schedule.judge_scripts(call_)
    assert isinstance(answer, turns.Deny) and "turns on a timer" in answer.reason
    assert "moxi services" in answer.reason
    (tmp_path / "setup.sh").write_text("echo hi\nsystemctl --user status x.timer\n")
    (tmp_path / "x.ps1").write_text("Get-Date\nGet-ScheduledTask -TaskName x\n")
    assert schedule.judge_scripts(call_) is None


def test_a_script_that_runs_another_is_read_to_its_depth(tmp_path, store_path):
    for number in (1, 2, 3):
        (tmp_path / f"s{number}.sh").write_text(f"bash s{number + 1}.sh\n")
    (tmp_path / "s4.sh").write_text("crontab jobs\n")
    assert schedule.judge_scripts(script_call("bash s2.sh", tmp_path)) is not None
    assert schedule.judge_scripts(script_call("bash s1.sh", tmp_path)) is None


@pytest.mark.parametrize("ends", ["\n", "\r\n"], ids=["lf", "crlf"])
def test_a_script_reads_the_same_with_either_line_ends(tmp_path, store_path, ends):
    lines = ["bash second.sh", "systemctl --user enable x.timer", "echo done", ""]
    (tmp_path / "first.sh").write_bytes(ends.join([lines[0], ""]).encode())
    (tmp_path / "second.sh").write_bytes(ends.join(lines[1:]).encode())
    answer = schedule.judge_scripts(script_call("bash first.sh", tmp_path))
    assert "moxi services add NAME --unit x.timer --enable" in answer.reason


def test_a_script_that_cannot_be_read_runs(tmp_path):
    (tmp_path / "folder.sh").mkdir()
    (tmp_path / "big.sh").write_text("crontab jobs\n" + "#" * schedule.SCRIPT_MAX_BYTES)
    for command in ("bash missing.sh", "bash folder.sh", "bash big.sh", 'bash "$SETUP"'):
        assert schedule.judge_scripts(script_call(command, tmp_path)) is None, command


def test_a_call_the_first_guard_judges_is_passed_unread_by_the_second(tmp_path, monkeypatch):
    (tmp_path / "setup.sh").write_text("systemctl --user enable x.timer\n")
    command = "crontab -l; bash setup.sh"
    assert MATCH.search(command) and SCRIPT_MATCH.search(command)
    both = turns.ToolCall(harness="claude", session_id="s1", agent_id=None, tool="Bash",
                          tool_use_id="t1", input={"command": command}, cwd=str(tmp_path),
                          env={})
    assert isinstance(schedule.judge(both), turns.Deny)
    monkeypatch.setattr(schedule, "decide", lambda call: pytest.fail("read twice"))
    assert schedule.judge_scripts(both) is None


# --- both guards in turns' runner --------------------------------------------------------

OURS = (schedule.GUARD_ID, schedule.SCRIPTS_GUARD_ID)


@pytest.fixture
def runner(tmp_path):
    """turns' guard runner for Claude over services' two installed guards, switched on; a
    judge gets 200 ms."""
    config.set_value("services", schedule.SWITCH, value=True, by="test")

    def load(on):
        got = loader().load(on=[])
        return dataclasses.replace(got, on=tuple(o for o in got.on if o.id in OURS),
                                   problems=())

    run = importlib.import_module("moxi_turns.guards.run")
    found = run.GuardRunner("claude", env={}, settings=lambda: ([], 200), load=load,
                            record=lambda *a: None, clear=lambda *a: None,
                            seen_path=tmp_path / "seen.json")
    found.reload()
    assert {e.id for e in found.entries} >= set(OURS)
    yield found
    found.close()


def ask(runner, command, work_dir):
    """turns' answer to a `Bash` call of `command`: its pre-filters choose the guards."""
    run = importlib.import_module("moxi_turns.guards.run")
    tool_input = {"command": command}
    chosen = run.decide([e for e in runner.entries if e.id in OURS], "Bash", None, tool_input)
    return runner.ask(turns.ToolCall(harness="claude", session_id="s1", agent_id=None,
                                     tool="Bash", tool_use_id="t1", input=tool_input,
                                     cwd=str(work_dir), env={}), chosen.ask)


@pytest.mark.parametrize("breaks", ["raises", "late"])
def test_a_judge_that_breaks_refuses_the_named_command_and_lets_the_script_run(
        runner, tmp_path, monkeypatch, breaks):
    release = threading.Event()

    def broken(call):
        if breaks == "raises":
            raise RuntimeError("no answer")
        release.wait(30)

    (tmp_path / "setup.sh").write_text("systemctl --user enable x.timer\n")
    monkeypatch.setattr(schedule, "decide", broken)
    try:
        assert ask(runner, "systemctl --user enable x.timer", tmp_path).deny is not None
        assert ask(runner, "bash setup.sh", tmp_path).deny is None
    finally:
        release.set()


def test_the_runner_refuses_a_script_that_turns_a_timer_on(runner, tmp_path, store_path):
    (tmp_path / "setup.sh").write_text("systemctl --user enable x.timer\n")
    assert "turns on a timer" in ask(runner, "bash setup.sh", tmp_path).deny
    (tmp_path / "setup.sh").write_text("echo hi\n")
    assert ask(runner, "bash setup.sh", tmp_path).deny is None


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
    row = doctor.schedule_guard_row()
    assert row.state == "ok" and row.detail.startswith("on (schedule_guard.enabled): ")


@pytest.mark.parametrize("named,says", [
    ([schedule.GUARD_ID, schedule.SCRIPTS_GUARD_ID], "on (turns' guards.run): "),
    ([schedule.GUARD_ID], "for commands alone"),
    ([schedule.SCRIPTS_GUARD_ID], "for script files alone"),
])
def test_the_doctor_row_reads_turns_own_list(named, says):
    config.set_value("turns", "guards.run", value=named, by="test")
    row = doctor.schedule_guard_row()
    assert row.state == "ok" and says in row.detail


@pytest.mark.parametrize("loader_does", ["raises", "lacks one"])
def test_the_doctor_row_warns_when_turns_did_not_take_a_guard_that_is_on(
        monkeypatch, loader_does):
    config.set_value("services", schedule.SWITCH, value=True, by="test")
    guards = loader()
    real = guards.load

    def load(*a, **kw):
        if loader_does == "raises":
            raise RuntimeError("no guards today")
        got = real(*a, **kw)
        return dataclasses.replace(got, on=tuple(
            o for o in got.on if o.id != schedule.SCRIPTS_GUARD_ID))

    monkeypatch.setattr(guards, "load", load)
    row = doctor.schedule_guard_row()
    assert row.state == "warn"
    assert ("no guards today" if loader_does == "raises"
            else schedule.SCRIPTS_GUARD_ID) in row.detail
    assert (row.problem, row.fix_words, row.fix_command) == (
        "The schedule guard is on, but turns reports a problem with it"
        if loader_does == "raises" else
        "The schedule guard is on, but turns does not run every part of it",
        "Run turns' checks to see what its guard loader reports", "moxi doctor turns")
    assert row.fix == f"{row.fix_words}. Run: moxi doctor turns"


def test_the_doctor_row_warns_while_turns_is_broken(monkeypatch):
    from moxi import modules

    real = modules.load

    def load(name, *a, **kw):
        if name == "turns":
            return modules.Found(name="turns", state=modules.BROKEN, reason="no entry point")
        return real(name, *a, **kw)

    monkeypatch.setattr(modules, "load", load)
    row = doctor.schedule_guard_row()
    assert (row.state, row.detail) == (
        "warn", "turns is broken (no entry point), so a shell command that turns on a "
                "timer isn't refused")
    assert (row.problem, row.fix_words, row.fix_command) == (
        "Turns is broken, so a shell command that turns on a timer is not refused",
        "Run turns' checks to see what is wrong with it", "moxi doctor turns")


def test_the_doctor_row_warns_when_services_settings_dont_read(monkeypatch):
    def unread(*a, **k):
        raise config.ConfigError("services.toml", schedule.SWITCH,
                                 "the file is malformed", "fix services.toml")

    monkeypatch.setattr(config, "load", unread)
    row = doctor.schedule_guard_row()
    # The fix is the config error's own, so it stays whole beside the sentence.
    assert (row.state, row.fix, row.fix_words, row.fix_command) == (
        "warn", "fix services.toml", None, None)
    assert row.problem == ("Services' settings could not be read, so it is not known "
                           "whether the schedule guard is on")
