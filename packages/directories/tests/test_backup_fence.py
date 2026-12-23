"""A kind's backup command is the operator's: an agent's `moxi config set` or `unset` of
`kinds.<kind>.backup` that sets, changes or takes the command away is asked through the
launcher's shared approval and writes nothing; `--request` after a yes makes that change
once; the person's own change and any other setting or row go through. The kinds hook's
`preview`, `person_only` and `base`. A stand-in takes the launcher's place."""

from __future__ import annotations

import os
from types import SimpleNamespace

import pytest
from moxi.config import ConfigChanged, ConfigError

from moxi_directories import kinds

from dirs_kit import moxi_cmd, set_row, write_kinds

RCLONE = '["rclone", "sync", "{root}", "remote:media"]'
RESTIC = '["restic", "backup", "{root}"]'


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
    until the harness is None. The core loads the stand-in in the launcher's place."""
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


def file_bytes() -> bytes | None:
    path = kinds.path()
    return path.read_bytes() if path.exists() else None


# -- an agent's change of a backup command is held -------------------------------------

@pytest.mark.parametrize(("held", "argv", "after"), [
    (None, ("set", "directories", "kinds.media.backup", RCLONE), RCLONE),
    (RCLONE, ("set", "directories", "kinds.media.backup", RESTIC), RESTIC),
    (RCLONE, ("set", "directories", "kinds.media.backup", "[]"), "[]"),
    (RCLONE, ("unset", "directories", "kinds.media.backup"), None),
    (None, ("set", "directories", "kinds.datasets.backup", RESTIC), RESTIC),
], ids=["set", "changed", "emptied", "taken away", "a new kind"])
def test_an_agents_change_of_a_backup_command_is_held_with_nothing_written(
        agent, held, argv, after):
    if held is not None:
        set_row("media.backup", held)
    before = file_bytes()
    code, out, err = moxi_cmd("config", *argv)
    assert code == 75, out + err
    assert file_bytes() == before
    (module, words, _, command), = agent.launcher.asked
    kind = argv[2].split(".")[1]
    assert module == "moxi" and command == ["moxi", "config", *argv]
    assert words.startswith(f"Changing `kinds.{kind}.backup`, the backup command "
                            "directories runs on its timer and at session ends.\n")
    assert f"\nsetting: directories kinds.{kind}.backup\n" in words
    if after is None:
        assert words.endswith("\nafter: not set (the default)")
    else:
        assert "\nafter: [" in words
    assert "needs the operator's approval. Nothing has changed." in err


def test_after_a_yes_the_request_sets_that_command_once(agent):
    argv = ("config", "set", "directories", "kinds.media.backup", RCLONE)
    assert moxi_cmd(*argv)[0] == 75
    agent.launcher.answer("R1")
    code, out, err = moxi_cmd(*argv, "--request", "R1")
    assert code == 0, out + err
    assert kinds.raw()["media"]["backup"] == ["rclone", "sync", "{root}", "remote:media"]
    written = file_bytes()
    code, out, err = moxi_cmd("config", "set", "directories", "kinds.media.backup", RESTIC,
                              "--request", "R1")
    assert code == 3 and "its yes was used already" in err
    assert file_bytes() == written


def test_a_yes_doesnt_cover_the_change_once_the_command_before_it_has_moved(agent):
    argv = ("config", "set", "directories", "kinds.media.backup", RCLONE)
    assert moxi_cmd(*argv)[0] == 75
    agent.launcher.answer("R1")
    set_row("media.backup", RESTIC)
    written = file_bytes()
    code, out, err = moxi_cmd(*argv, "--request", "R1")
    assert code == 3, out + err
    assert "the value before it has moved since" in err
    assert file_bytes() == written


def test_the_person_sets_a_backup_command_at_once(agent):
    agent.harness = None
    code, out, err = moxi_cmd("config", "set", "directories", "kinds.media.backup", RCLONE)
    assert code == 0, out + err
    assert kinds.raw()["media"]["backup"][0] == "rclone"
    assert agent.launcher.asked == []


@pytest.mark.parametrize("argv", [
    ("set", "directories", "kinds.media.cap_mib", "500"),
    ("set", "directories", "kinds.media.backed_up_elsewhere", "true"),
    ("set", "directories", "kinds.datasets.root", "~/datasets"),
    ("unset", "directories", "kinds.media.cap_mib"),
    ("set", "directories", "kinds.media.backup", "[]"),
], ids=["another setting", "backed up elsewhere", "another row", "unset another",
        "an empty command where none is"])
def test_another_setting_or_row_beside_it_passes_for_an_agent(agent, argv):
    set_row("media.cap_mib", "100")
    code, out, err = moxi_cmd("config", *argv)
    assert code == 0, out + err
    assert agent.launcher.asked == []


def test_a_refused_command_is_refused_as_before_and_nothing_is_asked(agent):
    code, out, err = moxi_cmd("config", "set", "directories", "kinds.media.backup",
                              "rclone sync")
    assert code == 2 and "not one TOML list" in out + err
    assert agent.launcher.asked == [] and file_bytes() is None


# -- the hook --------------------------------------------------------------------------

def test_preview_works_the_change_out_and_writes_nothing():
    env = os.environ
    before, after, was_set, is_set, stamp = kinds.TABLE.preview(
        "media.backup", "set", RCLONE, env)
    assert (before, was_set, is_set) == (None, False, True)
    assert after == ["rclone", "sync", "{root}", "remote:media"]
    assert file_bytes() is None
    set_row("media.backup", RCLONE)
    seen = kinds.TABLE.preview("media.backup", "unset", None, env)
    assert seen[:4] == (after, None, True, False)
    assert seen[4] != stamp
    assert kinds.TABLE.preview("media.backup", "set", RCLONE, env)[:4] == (
        after, after, True, True)
    with pytest.raises(ConfigError, match="not one TOML list"):
        kinds.TABLE.preview("media.backup", "set", "rclone", env)
    with pytest.raises(ConfigError, match="not a directory kind's name"):
        kinds.TABLE.preview("Media.backup", "set", RCLONE, env)


def test_person_only_names_the_backup_command_alone():
    command = ["restic", "backup", "{root}"]
    assert kinds.TABLE.person_only("media.backup", None, command).startswith(
        "Changing `kinds.media.backup`")
    assert kinds.TABLE.person_only("media.backup", command, None) is not None
    assert kinds.TABLE.person_only("media.backup", command, ["restic"]) is not None
    assert kinds.TABLE.person_only("media.backup", command, command) is None
    assert kinds.TABLE.person_only("media.backup", None, []) is None
    assert kinds.TABLE.person_only("media.cap_mib", 1, 2) is None
    assert kinds.TABLE.person_only("media.root", "~/a", "~/b") is None


def test_change_refuses_a_file_changed_since_the_preview():
    env = os.environ
    stamp = kinds.TABLE.preview("media.backup", "set", RCLONE, env)[4]
    written = write_kinds("[media]\ncap_mib = 5\n").read_bytes()
    assert written.decode("utf-8").splitlines() == ["[media]", "cap_mib = 5"]
    with pytest.raises(ConfigChanged):
        kinds.TABLE.change("media.backup", "set", RCLONE, by="test", env=env, base=stamp)
    assert file_bytes() == written
    stamp = kinds.TABLE.preview("media.backup", "set", RCLONE, env)[4]
    assert kinds.TABLE.change("media.backup", "set", RCLONE, by="test", env=env,
                              base=stamp)[0] is True
