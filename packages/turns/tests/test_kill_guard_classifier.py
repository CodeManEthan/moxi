"""The kill guard's shell classifier, with no process-table reads or signals."""

from __future__ import annotations

import re
import sys

import pytest

from moxi_turns.guards import KILL_MATCH
from moxi_turns.guards.kill import (GIT_BASH_PID, RUNTIME_PID, SESSION_ENDING,
                                    KillAction, KillTarget, classify)


def actions(text, *, dialect="sh", system="linux"):
    found = classify(text, dialect=dialect, system=system, local_names=("workbox",))
    if found:
        assert re.search(KILL_MATCH, text, re.IGNORECASE), text
    return found


def target(kind, value=None, *args):
    return KillTarget(kind, value, tuple(args))


@pytest.mark.parametrize("text", [
    "systemctl --user exit",
    "systemctl --user isolate rescue.target",
    "systemctl --user stop default.target",
    "systemctl --user restart user@1000.service",
    "systemctl poweroff",
    "loginctl terminate-session 4",
    "loginctl kill-user 1000",
    "launchctl bootout gui/501",
    "launchctl bootout -k gui/501",
    "launchctl reboot logout",
    "reboot",
    "poweroff",
    "halt",
    "logoff",
    "shutdown /l",
    "Stop-Computer",
    "Restart-Computer",
    "osascript -e 'tell application \"System Events\" to log out'",
    "tmux kill-server",
    "kill -1",
    "kill -- -1",
])
def test_session_ending_shapes_are_refused(text):
    dialect = "powershell" if text.startswith(("Stop-", "Restart-")) else "sh"
    [action] = actions(text, dialect=dialect)
    assert action.refusal == SESSION_ENDING


@pytest.mark.parametrize("text", [
    "systemctl suspend",
    "systemctl hibernate",
    "loginctl suspend",
])
def test_non_stopping_manager_shapes_pass(text):
    assert actions(text) == ()


def test_system_manager_exit_and_isolate_are_not_user_manager_shapes():
    assert actions("systemctl exit; systemctl isolate rescue.target") == ()


def test_literal_pids_and_groups_are_normalized():
    assert actions("kill -TERM 211 212") == (
        KillAction("kill", (target("pid", 211), target("pid", 212))),)
    assert actions("kill 0; kill -- -45") == (
        KillAction("kill", (target("group", 0),)),
        KillAction("kill", (target("group", 45),)),
    )


@pytest.mark.parametrize("text", [
    "kill -0 211",
    "kill -s 0 211",
    "kill --signal=NULL 211",
    "kill -l",
    "kill -L",
    "kill $!",
    "kill %2",
])
def test_kills_that_send_nothing_or_name_the_same_shell_are_empty(text):
    assert actions(text) == (KillAction("kill"),)


def test_a_variable_assigned_from_last_background_pid_is_own_until_reassigned():
    assert actions("sleep 1 & child=$!; kill $child") == (KillAction("kill"),)
    assert actions("child=$!; other=x; kill ${child}") == (KillAction("kill"),)
    assert actions("child=$!; child=211; kill $child") == (
        KillAction("kill", refusal=RUNTIME_PID),)
    assert actions("child=$! other=value; kill $child") == (KillAction("kill"),)


@pytest.mark.parametrize("reassignment", [
    "for child in 211; do kill $child; done",
    "select child in 211; do kill $child; done",
    "read child; kill $child",
    "unset child; kill $child",
    "printf -v child 211; kill $child",
    "declare child=211; kill $child",
    "export child=211; kill $child",
    "child+=1; kill $child",
    "child[0]=211; kill $child",
    "let child=211; kill $child",
    "((child=211)); kill $child",
    "((child = 211)); kill $child",
    "mapfile child; kill $child",
    "getopts x child; kill $child",
    "child=211 kill $child",
    "for ((child=1; child<=1; child++)); do kill $child; done",
])
def test_every_syntactic_reassignment_drops_last_background_pid_trust(reassignment):
    assert actions(f"child=$!; {reassignment}")[-1] == KillAction(
        "kill",
        refusal=RUNTIME_PID,
    )


@pytest.mark.parametrize("middle", [
    "echo child=211",
    "ps -o child= -p $child",
    "echo $child ${child} ${#child}",
    "wait $child",
    "bash -c 'child=211'",
    "if true; then :; fi",
    "case x in a) :;; esac",
    "end=$((SECONDS + 5))",
])
def test_non_assigning_arguments_do_not_drop_last_background_pid_trust(middle):
    assert actions(f"child=$!; {middle}; kill $child")[-1] == KillAction("kill")


@pytest.mark.parametrize("write", [
    "if true; then child=211; fi",
    "if false; then :; else child=211; fi",
    "while :; do child=211; break; done",
    "until child=211; do :; done",
    "{ child=211; }",
    "! child=211",
    "time child=211",
    "f() { child=211; }; f",
    "function f { child=211; }; f",
    "case x in x) child=211;; esac",
    "true && child=211",
    "((child<<=1))",
    "((child <<= 1))",
    "((child>>=1))",
    "let 'child<<=1'",
    "((child==211))",
    ": $((child=211))",
    "echo $((child=211))",
    "x=$((child=211))",
    ": ${child:=211}",
    "eval child=211",
    "eval 'child=211'",
    "a=chi; eval \"${a}ld=211\"",
    "printf -vchild 211",
    "wait -n -p child",
    "wait -n -pchild",
    "coproc child { :; }",
    "declare -n r=child; r=211",
    "printf -v \"$name\" 211",
    "x='child=211'; : $((x))",
    "f() { (( $1 = 211 )); }; f child",
    "read -p child other",
    "mapfile -C child rows",
    "cat <<E\n${child:=211}\nE",
    "child=$! child=211",
])
def test_a_write_the_reader_cannot_place_drops_last_background_pid_trust(write):
    assert actions(f"sleep 9 & child=$!\n{write}\nkill $child")[-1] == KillAction(
        "kill",
        refusal=RUNTIME_PID,
    )


@pytest.mark.parametrize("text", [
    "if true; then sleep 9 & child=$!; fi; kill $child",
    "true && child=$!; kill $child",
    "child=$! | cat; kill $child",
    "{ child=$!; }; kill $child",
])
def test_a_last_background_pid_write_off_the_top_level_is_not_trusted(text):
    assert actions(text)[-1] == KillAction("kill", refusal=RUNTIME_PID)


def test_a_placed_last_background_pid_write_keeps_trust_past_a_compound_command():
    assert actions("sleep 9 & child=$!\nwhile false; do :; done\nkill $child") == (
        KillAction("kill"),)


def test_an_unread_assignment_keeps_the_variable_distrusted_for_the_call():
    assert actions("((child = 211)); child=$!; kill $child")[-1] == KillAction(
        "kill",
        refusal=RUNTIME_PID,
    )


@pytest.mark.parametrize("text", [
    "kill $pid",
    "kill $(cat worker.pid)",
    "kill `cat worker.pid`",
    "cat worker.pid | xargs kill",
    "find . -name '*.pid' -exec kill {} +",
    "fuser -k socket",
])
def test_targets_known_only_when_the_command_runs_are_refused(text):
    assert any(action.refusal == RUNTIME_PID for action in actions(text))


def test_pgrep_and_pidof_feeders_stay_resolvable():
    assert actions("kill $(pgrep -f worker)") == (
        KillAction("kill", (target("pgrep", None, "-f", "worker"),)),)
    assert actions("pidof python node | xargs -r kill") == (
        KillAction("kill", (target("pidof", None, "python", "node"),)),)


def test_pattern_kills_keep_their_arguments_for_the_process_reader():
    assert actions("pkill -9 -f worker; killall -I python") == (
        KillAction("pkill", (target("pkill", None, "-9", "-f", "worker"),)),
        KillAction("killall", (target("killall", None, "-I", "python"),)),
    )
    assert actions("killall -l") == ()


@pytest.mark.parametrize("text", [
    "pkill -f \"$needle\"",
    "killall \"$name\"",
    "kill $(pgrep -f \"$needle\")",
    "pidof \"$name\" | xargs kill",
])
def test_dynamic_pattern_values_are_refused(text):
    assert any(action.refusal == RUNTIME_PID for action in actions(text))


def test_single_quoted_pattern_values_are_literal():
    [action] = actions("pkill -f '$needle'")
    assert action.targets == (target("pkill", None, "-f", "$needle"),)


def test_substitutions_and_scripts_handed_to_shells_are_walked():
    got = actions("echo $(kill 211); sh -c 'kill 212'; echo 'kill 213' | bash")
    assert got == (
        KillAction("kill", (target("pid", 211),)),
        KillAction("kill", (target("pid", 212),)),
        KillAction("kill", (target("pid", 213),)),
    )


def test_command_words_are_found_past_wrappers_and_assignments():
    assert actions("X=1 sudo -n env Y=2 timeout 5 nohup kill 211") == (
        KillAction("kill", (target("pid", 211),)),)


def test_ssh_to_another_machine_passes_and_ssh_here_is_read_as_local():
    assert actions("ssh elsewhere kill 211") == ()
    assert actions("ssh you@localhost kill 211") == (
        KillAction("kill", (target("pid", 211),)),)
    assert actions("ssh workbox 'kill 212'") == (
        KillAction("kill", (target("pid", 212),)),)
    assert actions('ssh localhost "sh -c \'kill 213\'"') == (
        KillAction("kill", (target("pid", 213),)),)
    assert actions("ssh -q localhost kill 214; ssh -f localhost kill 215") == (
        KillAction("kill", (target("pid", 214),)),
        KillAction("kill", (target("pid", 215),)),
    )


def test_git_bash_numeric_kills_are_refused_but_its_safe_forms_stay_safe():
    assert actions("kill 211", system="win32") == (
        KillAction("kill", refusal=GIT_BASH_PID),)
    assert actions("kill -0 211", system="win32") == (KillAction("kill"),)
    assert actions("kill $!", system="win32") == (KillAction("kill"),)


def test_taskkill_reads_pids_images_filters_and_git_bash_switches():
    assert actions("taskkill /PID 211 /F") == (
        KillAction("taskkill", (target("pid", 211),)),)
    assert actions("taskkill //PID 211,212 //F") == (
        KillAction("taskkill", (target("pid", 211), target("pid", 212))),)
    [image] = actions("taskkill /IM python*.exe /F")
    assert image.targets[0].kind == "taskkill-im"
    [filtered] = actions('taskkill /FI "USERNAME eq you" /F')
    assert filtered.targets[0].kind == "taskkill-fi"
    assert actions("taskkill /PID %PID%") == (
        KillAction("taskkill", refusal=RUNTIME_PID),)
    assert actions("taskkill.exe /PID 213", system="win32") == (
        KillAction("taskkill", (target("pid", 213),)),)


@pytest.mark.parametrize("text, expected", [
    ("Stop-Process -Id 211,212 -Force", (target("pid", 211), target("pid", 212))),
    ("spps 211", (target("pid", 211),)),
    ("kill -Id:211", (target("pid", 211),)),
])
def test_powershell_pid_forms(text, expected):
    assert actions(text, dialect="powershell", system="win32") == (
        KillAction("stop-process", expected),)


def test_powershell_names_and_pipelines_are_resolvable_patterns():
    [named] = actions("Stop-Process -Name python*", dialect="powershell", system="win32")
    assert named.targets[0].kind == "stop-process-name"
    [piped] = actions("Get-Process node | Stop-Process", dialect="powershell",
                      system="win32")
    assert piped.targets == (target("get-process", None, "node"),)
    [method] = actions("(Get-Process python).Kill()", dialect="powershell",
                       system="win32")
    assert method.targets == (target("get-process", None, "python"),)


def test_powershell_comma_continuation_and_common_parameters():
    assert actions("Stop-Process -Id 211, 212 -Confirm:$false",
                   dialect="powershell", system="win32") == (
        KillAction("stop-process", (target("pid", 211), target("pid", 212))),)
    assert actions("Stop-Process -Name python, node -Confirm:$false",
                   dialect="powershell", system="win32") == (
        KillAction("stop-process", (
            target("stop-process-name", "python",
                   "-Name", "python,", "node", "-Confirm:$false"),
            target("stop-process-name", "node",
                   "-Name", "python,", "node", "-Confirm:$false"),
        )),)
    assert actions("Stop-Process -Force -Confirm:$false 213",
                   dialect="powershell", system="win32") == (
        KillAction("stop-process", (target("pid", 213),)),)
    assert actions("Stop-Process -ErrorAction Stop 214",
                   dialect="powershell", system="win32") == (
        KillAction("stop-process", (target("pid", 214),)),)


@pytest.mark.parametrize("text", [
    "Stop-Process -Name $name",
    "Get-Process $name | Stop-Process",
    "(Get-Process $name).Kill()",
    "wmic process where \"name='$name'\" delete",
])
def test_powershell_dynamic_patterns_are_refused(text):
    [action] = actions(text, dialect="powershell", system="win32")
    assert action.refusal == RUNTIME_PID


@pytest.mark.parametrize("text", [
    "Stop-Process -Id $p.Id",
    "Get-Content worker.pid | Stop-Process",
    "$p.Kill()",
])
def test_powershell_runtime_pids_are_refused(text):
    assert actions(text, dialect="powershell", system="win32") == (
        KillAction("stop-process" if "Stop-Process" in text else ".kill",
                   refusal=RUNTIME_PID),)


@pytest.mark.parametrize("text, kind", [
    ("wmic process where name='python.exe' call terminate", "wmic"),
    ("wmic process where name='python.exe' delete", "wmic"),
    ("Invoke-CimMethod -ClassName Win32_Process -MethodName Terminate", "win32-process"),
    ("Get-CimInstance Win32_Process | Invoke-CimMethod -MethodName Terminate",
     "win32-process"),
    ("Get-CimInstance Win32_Process | Remove-CimInstance", "win32-process"),
])
def test_windows_process_name_forms_are_pattern_queries(text, kind):
    [action] = actions(text, dialect="powershell", system="win32")
    assert action.targets[0].kind == kind


@pytest.mark.parametrize("text", [
    "shutdown /l",
    "logoff",
])
def test_cmd_session_ending_verbs_are_refused(text):
    assert actions(text, dialect="cmd", system="win32") == (
        KillAction(text.split()[0], refusal=SESSION_ENDING),)


def test_windows_executable_suffixes_are_normalized():
    assert actions("shutdown.exe /l", dialect="cmd", system="win32") == (
        KillAction("shutdown", refusal=SESSION_ENDING),)


def test_system_defaults_to_the_running_platform(monkeypatch):
    monkeypatch.setattr(sys, "platform", "win32")
    found = classify("kill 213")
    assert re.search(KILL_MATCH, "kill 213", re.IGNORECASE)
    assert found == (
        KillAction("kill", refusal=GIT_BASH_PID),)


def test_cmd_wmic_process_forms_and_dynamic_selectors():
    [literal] = actions(
        'wmic process where "name=\'python.exe\'" call terminate',
        dialect="cmd", system="win32")
    assert literal.targets == (target(
        "wmic", None, "process", "where", "name='python.exe'", "call", "terminate"),)
    assert actions(
        'wmic process where "name=\'%PROCESS_NAME%\'" delete',
        dialect="cmd", system="win32") == (
            KillAction("wmic", refusal=RUNTIME_PID),)
    assert actions(
        'wmic process where "name=\'!PROCESS_NAME!\'" delete',
        dialect="cmd", system="win32") == (
            KillAction("wmic", refusal=RUNTIME_PID),)


def test_whatif_sends_nothing():
    assert actions("Stop-Process -Id 211 -WhatIf", dialect="powershell",
                   system="win32") == (KillAction("stop-process"),)
    assert actions("Get-Process node | Stop-Process -WhatIf",
                   dialect="powershell", system="win32") == (
        KillAction("stop-process"),)
