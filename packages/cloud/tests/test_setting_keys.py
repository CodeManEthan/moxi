"""cloud's guard names every setting it reads (`guards.SETTING_KEYS`), and its guards file
loads with the lowest turns its floor admits."""

from __future__ import annotations

import dataclasses
import importlib
import os
import subprocess

import pytest
from moxi import modules
from moxi.paths import Layout
from moxi_dev.setting_keys import Sample, check_setting_keys

guards = pytest.importorskip("moxi_cloud.guards")
ToolCall = modules.load("turns").api.ToolCall

ENV = "env_0123"
#: Why the keys `settings.read` reads beside the judge's are left out.
READ_WHOLE = ("settings.read reads every key of cloud's at once, to check them and fill "
              "Cloud; the gate's judge doesn't use it")


def configured(text: str = "", *, round_on: bool = False, setup_on: bool = False,
               env_name: str = ENV) -> None:
    path = Layout("cloud").config_file()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(f'loadout_repo = "acme/loadout"\nenvironment = "{env_name}"\n{text}'
                    f"[triggers_guard]\nround = {str(round_on).lower()}\n"
                    f"setup = {str(setup_on).lower()}\n")


def body(brief: str, urls: list[str], env: str = ENV) -> dict:
    return {"name": "a task", "job_config": {"ccr": {
        "environment_id": env,
        "events": [{"data": {"message": {"content": brief, "role": "user"}}}],
        "session_context": {"sources": [{"git_repository": {"url": url}} for url in urls]}}}}


def sample(tool: str, tool_input: dict, *, cwd: str | None = None, **switches):
    def make(env):
        configured(**switches)
        return ToolCall("claude", "s-1", None, tool, "t-1", tool_input,
                        cwd or os.getcwd(), None, env)
    return make


def trigger(action: str, found_body: dict | None = None, **switches):
    tool_input = {"action": action, **({} if found_body is None else {"body": found_body})}
    return sample("RemoteTrigger", tool_input, **switches)


API = ["https://github.com/acme/api"]
WITH_LOADOUT = [*API, "https://github.com/acme/loadout"]


@pytest.fixture
def repo_dir(tmp_path):
    """A git work tree with a GitHub origin: a shell start is judged by the repo it is in."""
    root = tmp_path / "api"
    root.mkdir()
    subprocess.run(["git", "init", "-q"], cwd=root, check=True)
    subprocess.run(["git", "remote", "add", "origin", "git@github.com:acme/api.git"],
                   cwd=root, check=True)
    return str(root)


def test_each_guard_names_the_settings_it_reads(repo_dir):
    check_setting_keys("cloud", guards, {
        "triggers": [
            # A read passes from the call's input alone.
            Sample("pass", trigger("list")),
            # The setup half: without the loadout repo, then with it and the environment.
            Sample("refuse", trigger("create", body("Fix it.", API), setup_on=True)),
            Sample("pass", trigger("create", body("Not a build: look.", WITH_LOADOUT),
                                   setup_on=True)),
            Sample("refuse", trigger("create", body("Not a build: look.", WITH_LOADOUT,
                                                    env="env_other"), setup_on=True)),
            # environment as a name, not an env_ id: its check is off.
            Sample("pass", trigger("create", body("Not a build: look.", WITH_LOADOUT,
                                                  env="env_other"),
                                   setup_on=True, env_name="mine")),
            # The round half: a brief that names no build, and one that isn't one.
            Sample("refuse", trigger("create", body("Fix it.", API), round_on=True)),
            Sample("pass", trigger("create", body("Not a build: look.", API),
                                   round_on=True)),
            # The shell: no cloud in it, and claude --cloud with each half.
            Sample("pass", sample("Bash", {"command": "ls"}, round_on=True)),
            Sample("pass", sample("Bash", {"command": "claude --cloud 'Fix it'"},
                                  cwd=repo_dir, setup_on=True)),
            Sample("refuse", sample("Bash", {"command": "claude --cloud 'Fix it'"},
                                    cwd=repo_dir, round_on=True)),
        ],
    }, left_out={"triggers": dict.fromkeys(
        ("cli_wait_s", "env", "extras", "install_from", "modules", "session_guards.enabled",
         "tasks", "triggers_check.fresh_s", "triggers_check.tell"), READ_WHOLE)})


#: The fields of turns' `Guard` in moxi-turns 0.2.11, the lowest turns cloud's `turns`
#: extra admits.
FLOOR_FIELDS = ("name", "calls", "who", "match", "match_flags", "judge", "deny", "wants",
                "on_error", "deadline_ms", "switch", "sessions", "doc", "step")


def floor_load(module: str) -> list:
    """The guards of `module` as moxi-turns 0.2.11's loader reads them: it imports the
    module, takes its `GUARDS`, a tuple or list of `Guard`s, and reads no other name. A
    guard that sets a field 0.2.11's `Guard` doesn't have fails, as that turns refuses the
    whole file."""
    space = importlib.import_module(module)
    rows = getattr(space, "GUARDS", None)
    assert isinstance(rows, (tuple, list)), "it defines no GUARDS tuple"
    for row in rows:
        assert dataclasses.is_dataclass(row) and type(row).__name__ == "Guard"
        unknown = [f.name for f in dataclasses.fields(row) if f.name not in FLOOR_FIELDS
                   and getattr(row, f.name) != f.default]
        assert not unknown, f"{row.name} sets {unknown}, which turns 0.2.11 doesn't know"
    return list(rows)


def test_the_guards_load_with_the_floors_turns():
    rows = floor_load("moxi_cloud.guards")
    assert [g.name for g in rows] == ["triggers"]
    assert set(guards.SETTING_KEYS) == {g.name for g in rows}
    assert guards.SETTING_KEYS == {"triggers": (
        "environment", "loadout_repo", "triggers_guard.round", "triggers_guard.setup")}
