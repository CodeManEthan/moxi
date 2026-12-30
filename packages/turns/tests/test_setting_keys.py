"""Turns' own guards name every setting they read (`guards.SETTING_KEYS`)."""

from __future__ import annotations

import os
import time

from moxi.paths import Layout
from moxi_dev.setting_keys import Sample, check_setting_keys

from moxi_turns import guards, run_limit, tool_list
from moxi_turns.guards import Prompt, ToolCall


def config(text: str) -> None:
    path = Layout("turns").config_file()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)


def shell(command: str):
    return lambda env: ToolCall("claude", "s-1", None, "Bash", "t-1", {"command": command},
                                os.getcwd(), None, env)


def asked(text: str, own: str = "composer"):
    def make(env):
        config(f'[prompt]\nown_origins = ["{own}"]\n')
        return ToolCall("claude", "s-1", None, "AskUserQuestion", env=env,
                        prompts=(Prompt("composer", text),))
    return make


def limited(calls: int):
    def make(env):
        run_limit._reset()
        config("[run_limit]\nwarn_percent = 1\n")
        env = {**env, run_limit.RUN_LIMIT_ENV: run_limit.run_limit_stamp(0, calls)
               if calls else "nonsense"}
        return ToolCall("claude", "s-1", None, "Read", env=env,
                        turn_started_at=time.time() - 1)
    return make


def listed(tool: str):
    return lambda env: ToolCall("claude", "s-1", None, tool, "t-1", {}, os.getcwd(), None, {
        **env, tool_list.TOOLS_ENV: tool_list.stamp(["read"], None)})


def typed(command: str):
    """A shell call from a session in tmux pane %5 of a server that is not running, so no
    target resolves and only a target fed at run time is refused."""
    def make(env):
        socket = os.path.join(env.get("HOME", os.getcwd()), "no-such-tmux-socket")
        return ToolCall("claude", "s-1", None, "Bash", "t-1", {"command": command},
                        os.getcwd(), None, {**env, "TMUX": f"{socket},1,0",
                                            "TMUX_PANE": "%5"})
    return make


def test_each_guard_names_the_settings_it_reads():
    check_setting_keys("turns", guards, {
        "removal": [Sample("refuse", shell("cd build && rm -rf *")),
                    Sample("pass", shell("rm notes.txt"))],
        "kill": [Sample("refuse", shell("kill -9 1")), Sample("pass", shell("ls"))],
        "question-mode": [Sample("pass", asked("ask me a question about it")),
                          Sample("refuse", asked("ask me a question about it", "page")),
                          Sample("refuse", asked("go on"))],
        "tool-list": [Sample("pass", listed("Read")), Sample("refuse", listed("Write"))],
        "run-limit": [Sample("pass", limited(5)), Sample("refuse", limited(0))],
        "own-pane-keys": [Sample("refuse", typed('tmux send-keys -t "$PANE" y')),
                          Sample("pass", typed("tmux send-keys -t %5 y")),
                          Sample("pass", typed("tmux list-panes"))],
    }, also={"run-limit": [run_limit.admit]})
