"""`timer.subscriber` is the operator's: an agent's `moxi config set` (`--add` and
`--remove` included) or `unset` of it is asked through the launcher's shared approval and
writes nothing; `--request` after a yes makes that change once; the person's own change
and a change of any other key go through. A stand-in takes the launcher's place."""

from __future__ import annotations

import sys
from types import SimpleNamespace

import pytest

from moxi_cache import settings

from conftest import write_cache_config

#: A subscription the watcher would start every minute, as an agent would add it.
ENTRY = ('{name = "warm", at = -900, every = 60, '
         'run = ["/usr/local/bin/warm", "{session}"]}')
#: A config file that already holds one subscription.
HELD = """\
[[timer.subscriber]]
name = "old"
at = -600
run = ["/usr/local/bin/old"]
"""


class Launcher:
    """The launcher's shared approval as the core calls it; `answer` stands in for the
    operator."""

    def __init__(self):
        self.rows: dict[str, dict] = {}
        self.asked: list[tuple] = []

    def words_limit(self):
        return 14000

    def typed_yes(self):
        return SimpleNamespace(found=False, window=False)

    def ask_approval(self, module, words, digest, command):
        self.asked.append((module, words, digest, list(command)))
        rid = f"R{len(self.rows) + 1}"
        self.rows[rid] = {"module": module, "digest": digest, "state": "asked"}
        return SimpleNamespace(id=rid, outcome="asked", replies=True,
                               lines=(f"request {rid}: sent to the operator's chat",))

    def answer(self, rid):
        self.rows[rid]["state"] = "allowed"

    def use_approval(self, module, rid, digest):
        row = self.rows.get(rid)
        if row is None or row["module"] != module:
            return SimpleNamespace(outcome="refused", stopped="unknown")
        if row["state"] != "allowed":
            return SimpleNamespace(outcome="refused", stopped=row["state"])
        if row["digest"] != digest:
            return SimpleNamespace(outcome="refused", stopped="other-digest")
        row["state"] = "used"
        return SimpleNamespace(outcome="used")

    def free_approval(self, module, rid):
        self.rows[rid]["state"] = "allowed"
        return SimpleNamespace(outcome="freed")


@pytest.fixture
def agent(monkeypatch):
    """An agent's run: the core's agent test names a harness and the person test fails,
    until `as_person`. The core loads the stand-in in the launcher's place."""
    from moxi import modules, terminal

    found = SimpleNamespace(harness="claude", launcher=Launcher())
    load = modules.load

    def with_launcher(name, **kwargs):
        if name == "launcher":
            return SimpleNamespace(state="present", api=found.launcher, reason=None)
        return load(name, **kwargs)

    monkeypatch.setattr(terminal, "agent", lambda *a, **k: found.harness)
    monkeypatch.setattr(terminal, "person", lambda *a, **k: found.harness is None)
    monkeypatch.setattr(modules, "load", with_launcher)
    return found


def run(capsys, *argv: str) -> tuple[int, str]:
    from moxi import cli

    capsys.readouterr()
    code = cli.main(["config", *argv])
    return code, capsys.readouterr().err


def config_bytes(home) -> bytes | None:
    path = home / "config" / "cache" / "config.toml"
    return path.read_bytes() if path.exists() else None


def test_an_agents_add_of_a_program_with_an_every_is_held_with_nothing_written(
        own_roots, agent, capsys):
    code, err = run(capsys, "set", "cache", "timer.subscriber", "--add", ENTRY)
    assert code == 75, err
    assert config_bytes(own_roots) is None
    (module, words, _, command), = agent.launcher.asked
    assert module == "moxi"
    assert words.startswith("Changing `timer.subscriber`, which starts programs on a "
                            "schedule.\nsetting: cache timer.subscriber\n")
    assert '"every": 60' in words and "/usr/local/bin/warm" in words
    assert command == ["moxi", "config", "set", "cache", "timer.subscriber",
                       f"--add={ENTRY}"]
    assert "needs the operator's approval. Nothing has changed." in err
    # The core quotes the command for PowerShell on Windows, where a word starting with -
    # is quoted, and for sh elsewhere; each line shown after a yes ends with the request.
    tail = "'--request' R1" if sys.platform == "win32" else "--request R1"
    after = err.partition("After a yes, run:")[2].strip().splitlines()
    assert after and all(line.endswith(tail) for line in after), err


@pytest.mark.parametrize("argv", [
    ("set", "cache", "timer.subscriber", "[]"),
    ("set", "cache", "timer.subscriber", "--remove", '{name = "old", at = -600, '
                                                     'run = ["/usr/local/bin/old"]}'),
    ("unset", "cache", "timer.subscriber"),
], ids=["set", "remove", "unset"])
def test_every_other_change_of_the_subscriptions_by_an_agent_is_held(
        own_roots, agent, capsys, argv):
    write_cache_config(own_roots, HELD)
    before = config_bytes(own_roots)
    code, err = run(capsys, *argv)
    assert code == 75, err
    assert config_bytes(own_roots) == before
    assert len(agent.launcher.asked) == 1


def test_after_a_yes_the_request_makes_that_change_once(own_roots, agent, capsys):
    argv = ("set", "cache", "timer.subscriber", "--add", ENTRY)
    assert run(capsys, *argv)[0] == 75
    agent.launcher.answer("R1")
    code, err = run(capsys, *argv, "--request", "R1")
    assert code == 0, err
    written = config_bytes(own_roots).decode("utf-8")
    assert 'name = "warm"' in written and "every = 60" in written
    code, err = run(capsys, "set", "cache", "timer.subscriber", "--add",
                    ENTRY.replace("warm", "other"), "--request", "R1")
    assert code == 3 and "its yes was used already" in err
    assert config_bytes(own_roots).decode("utf-8") == written


def test_the_person_changes_the_subscriptions_at_once(own_roots, agent, capsys):
    agent.harness = None
    code, err = run(capsys, "set", "cache", "timer.subscriber", "--add", ENTRY)
    assert code == 0, err
    assert 'name = "warm"' in config_bytes(own_roots).decode("utf-8")
    assert agent.launcher.asked == []


def test_another_setting_beside_them_passes_for_an_agent(own_roots, agent, capsys):
    write_cache_config(own_roots, HELD)
    code, err = run(capsys, "set", "cache", "watch.tick_s", "7")
    assert code == 0, err
    written = config_bytes(own_roots).decode("utf-8")
    assert "tick_s = 7" in written and 'name = "old"' in written
    assert agent.launcher.asked == []


def test_the_fence_names_a_change_of_the_subscriptions_and_nothing_else(own_roots):
    from moxi.config import check_text

    schema = settings.schema()
    empty = check_text("cache", schema, "")
    held = check_text("cache", schema, HELD)
    tick = check_text("cache", schema, HELD + "\n[watch]\ntick_s = 7\n")
    assert settings.subscriber_changed(empty, held).startswith("Changing `timer.subscriber`")
    assert settings.subscriber_changed(held, empty) is not None
    assert settings.subscriber_changed(held, tick) is None
    assert settings.subscriber_changed(empty, empty) is None


def test_the_announcement_names_the_fence():
    from moxi import modules

    assert modules.load("cache").config_fence == "moxi_cache.settings:subscriber_changed"
