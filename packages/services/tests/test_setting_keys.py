"""services' guards name every setting they read (`guards.SETTING_KEYS`).

Units are the conftest's fakes (`fake`), so asking for a turn-on reaches no supervisor;
each sample writes the rows and requests it needs in its own new home."""

from __future__ import annotations

from pathlib import Path

from moxi import modules
from moxi_dev.setting_keys import Sample, check_setting_keys

from moxi_services import background_shell, cli, guards, prompt_approval, schedule, store

from fake_units import Unit
from services_kit import add, adopted, written

turns = modules.load("turns").api


def shell(command: str, *, tool: str = "Bash", harness: str = "claude",
          script: str | None = None, prompts: tuple[str, ...] = (),
          agent_id: str | None = None, before=None, background: bool = False):
    """A sample's call: `command` run by `tool` in a folder of the new home, which holds
    `setup.sh` with `script` when given, with `prompts` typed at the session's terminal.
    `before()`, when given, runs first in the new home and returns what `prompts` may
    name as `{code}`."""
    def make(env):
        code = before() if before is not None else ""
        prompts_said = tuple(t.format(code=code) for t in prompts)
        work_dir = Path(env["HOME"]) / "work"
        work_dir.mkdir(parents=True, exist_ok=True)
        if script is not None:
            (work_dir / "setup.sh").write_text(script, encoding="utf-8")
        return turns.ToolCall(
            harness=harness, session_id="s1", agent_id=agent_id, tool=tool,
            tool_use_id="t1", input={"command": command, "run_in_background": background},
            cwd=str(work_dir), env=env,
            prompts=tuple(turns.Prompt(origin="composer", text=t) for t in prompts_said),
            turn_started_at=1_700_000_000.0)
    return make


def test_each_guard_names_the_settings_it_reads(fake, person, agent, monkeypatch, capsys):
    def held_row():
        add(**adopted("backup", unit="backup.timer"))

    def waiting():
        """A timer `nightly`, off, whose turn-on an agent in a Claude session asked for;
        the request's code."""
        add(**written("nightly", kind="timer", every="30m", enabled=False))
        fake.written["nightly"] = Unit("timer", enabled=False)
        person["answer"], agent["harness"] = False, "claude"
        assert cli.main(["enable", "nightly"]) == 3
        capsys.readouterr()
        return store.read_ledger().waiting("services/nightly").code

    def recorded(call):
        """The sample whose prompt says the code reached the record: the yes stands."""
        if any(p.text.startswith("Yes") for p in call.prompts):
            assert store.read_ledger().standing("services/nightly") is not None

    monkeypatch.setattr(prompt_approval, "launch_args", list)
    check_setting_keys("services", guards, {
        background_shell.NAME: [
            Sample("line", shell("echo hello", background=True)),
            Sample("pass", shell("echo hello")),
        ],
        schedule.NAME: [
            Sample("refuse", shell("systemctl --user enable --now x.timer")),
            Sample("refuse", shell("Enable-ScheduledTask -TaskName x", tool="PowerShell")),
            Sample("refuse", shell("crontab -e", harness="codex")),
            Sample("refuse", shell("systemctl --user enable backup.timer",
                                   before=held_row)),
            Sample("pass", shell("crontab -l")),
        ],
        schedule.SCRIPTS_NAME: [
            Sample("refuse", shell("bash setup.sh",
                                   script="systemctl --user enable --now x.timer\n")),
            Sample("pass", shell("bash setup.sh", script="echo hi\n")),
            Sample("pass", shell("systemctl --user enable x.timer")),
        ],
        prompt_approval.NAME: [
            Sample("pass", shell("moxi services enable nightly",
                                 prompts=("Yes, approve {code}.",), before=waiting)),
            Sample("pass", shell("moxi services enable nightly",
                                 prompts=("approve amber fox",))),
            Sample("pass", shell("moxi services enable nightly",
                                 prompts=("approve amber fox",), agent_id="a1")),
        ],
    }, also={prompt_approval.NAME: [recorded]})
