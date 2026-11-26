"""`moxi loadout push`: the settings, the patch reader, the result's words, the refusals
without repo or secrets, real pushes to a bare remote beside a work tree, and interface 1
(`push`, `push_state`, `reads`) with the doctor's push row.

The pushes run the real repo committer and secrets scan, so those rows are skipped where
either isn't installed, and they are `slow`: each builds real git repos. A planted
credential is put together at run time, so no test file holds one.
"""

from __future__ import annotations

import json
import random
import string
import subprocess
from pathlib import Path

import loadout_kit as kit
import pytest

from moxi_loadout import api, cli, doctor, push, pushscan, settings

GLOBS = ("packages/loadout/src/moxi_loadout/push.py",
         "packages/loadout/src/moxi_loadout/pushscan.py",
         "packages/loadout/tests/test_push.py")


def token(seed: int = 7) -> str:
    """A credential the `credentials` set finds (`github-pat`), made at run time."""
    r = random.Random(seed)
    return "gh" + "p_" + "".join(r.choice(string.ascii_letters + string.digits)
                                 for _ in range(36))


# -- the settings ---------------------------------------------------------------------------

def test_the_push_settings_default_to_origin_and_the_two_sets(tmp_path):
    kit.configure(tmp_path / "loadout-folder")
    machine = settings.read()
    assert machine.push_remote == "origin"
    assert machine.push_sets == ("credentials", "private-names")


@pytest.mark.parametrize("text, words", [
    ('[push]\nremote = "-x"\n', "push.remote"),
    ('[push]\nremote = "two words"\n', "push.remote"),
    ("[push]\nsets = []\n", "names no set"),
    ('[push]\nsets = ["credentials", "credentials"]\n', "more than once"),
])
def test_the_config_check_refuses_a_push_setting_that_cant_be_right(text, words):
    from moxi.config import ConfigError

    with pytest.raises(ConfigError, match=words):
        settings.check_text(text)


def test_the_config_check_refuses_a_set_secrets_does_not_have():
    pytest.importorskip("moxi_secrets")
    from moxi.config import ConfigError

    with pytest.raises(ConfigError, match="which secrets doesn't have"):
        settings.check_text('[push]\nsets = ["credentials", "passwords"]\n')
    settings.check_text('[push]\nsets = ["credentials", "broad"]\n')


# -- the patch reader -----------------------------------------------------------------------

def test_the_patch_reader_gives_each_added_line_with_its_number_and_path():
    patch = (b'diff --git a/x y.md b/x y.md\n--- a/x y.md\n+++ b/x y.md\n'
             b"@@ -1,0 +2,2 @@\n+one\n+@@ -9 +9 @@\n"
             b'diff --git "a/caf\\303\\251.md" "b/caf\\303\\251.md"\nnew file mode 100644\n'
             b"@@ -0,0 +1 @@\n+three\n\\ No newline at end of file\n"
             b"diff --git a/z b/z\n@@ -4 +4 @@\n-old\n+new\n")
    assert pushscan.parse_patch(patch) == [
        ("x y.md", 2, "one"), ("x y.md", 3, "@@ -9 +9 @@"), ("café.md", 1, "three"),
        ("z", 4, "new")]


def test_a_patch_naming_two_paths_for_one_file_is_refused():
    with pytest.raises(pushscan.ScanError):
        pushscan.parse_patch(b"diff --git a/x b/y\n")


# -- the result's words ---------------------------------------------------------------------

def hit(commit="0123456789abcdef0123", path="skills/a/SKILL.md", line=3):
    return pushscan.Hit(commit, path, line, "credentials/github-pat", "sha256:00112233aabbccdd")


def test_a_refusal_names_the_commit_path_line_and_rule_and_says_what_to_do():
    result = push.Result("refused", "2 hits", (hit(), hit(None, "notes.md", 1)),
                         remote="origin", branch="main", allow_file="/r/.git/x", at=0)
    assert result.line() == ("refused: not pushed: 0123456789ab skills/a/SKILL.md line 3 "
                             "credentials/github-pat; staged notes.md line 1 "
                             "credentials/github-pat")
    advice = "\n".join(result.advice())
    assert "fix the file" in advice
    assert "git rebase -i 0123456789ab~1" in advice and "stays in that commit" in advice
    assert "/r/.git/x" in advice
    assert "skills/a/SKILL.md\tcredentials/github-pat\tsha256:00112233aabbccdd\t" in advice
    assert result.exit_code == 3


def test_the_result_keeps_through_its_record():
    result = push.Result("pushed", pushed=2, remote="origin", branch="main", at=5.0)
    again = push.Result.from_dict(json.loads(json.dumps(result.as_dict())))
    assert again == result
    assert again.line() == "pushed 2 commits to origin main" and again.exit_code == 0


# -- without repo or secrets ----------------------------------------------------------------

@pytest.mark.parametrize("absent", [("secrets",), ("repo", "secrets")])
def test_the_push_refuses_without_repo_or_secrets_naming_the_install_line(
        absent, tmp_path, monkeypatch, capsys):
    from moxi import modules

    kit.configure(tmp_path / "loadout-folder")
    real = modules.available
    monkeypatch.setattr(modules, "available", lambda name: name not in absent and real(name))
    code = cli.main(["push"])
    out = capsys.readouterr().out.splitlines()
    names = " and ".join(absent)
    assert code == 3
    assert out[0].startswith(f"refused: not pushed: the push needs repo and secrets, and "
                             f"{names} ")
    assert out[1] == f"run: moxi install loadout --with {','.join(absent)}"
    assert push.last().missing == absent


# -- real pushes ----------------------------------------------------------------------------

def run(where: Path, *args: str) -> str:
    return subprocess.run(["git", "-C", str(where), *args], check=True, capture_output=True,
                          text=True).stdout


def commit_by_hand(work: Path, message: str) -> str:
    run(work, "add", "-A")
    run(work, "commit", "-q", "-m", message)
    return run(work, "rev-parse", "HEAD").strip()


class World:
    """A work tree whose `loadout/` folder is the loadout folder, and a bare remote."""

    def __init__(self, tmp_path: Path):
        pytest.importorskip("moxi_repo")
        pytest.importorskip("moxi_secrets")
        self.remote = tmp_path / "remote.git"
        self.work = tmp_path / "work"
        run(tmp_path, "init", "-q", "--bare", "-b", "main", str(self.remote))
        run(tmp_path, "init", "-q", "-b", "main", str(self.work))
        run(self.work, "remote", "add", "origin", str(self.remote))
        self.loadout_dir = kit.configure(self.work / "loadout")
        (self.loadout_dir / "global.md").write_text("Be brief.\n", encoding="utf-8")
        (self.work / "elsewhere.md").write_text("not the loadout folder\n", encoding="utf-8")
        self.first = commit_by_hand(self.work, "start")

    def remote_tip(self) -> str | None:
        done = subprocess.run(["git", "-C", str(self.remote), "rev-parse", "-q", "--verify",
                               "refs/heads/main"], capture_output=True, text=True)
        return done.stdout.strip() or None

    def remote_has(self, path: str) -> bool:
        done = subprocess.run(["git", "-C", str(self.remote), "cat-file", "-e",
                               f"main:{path}"], capture_output=True)
        return done.returncode == 0


@pytest.fixture
def world(tmp_path) -> World:
    return World(tmp_path)


@pytest.mark.slow
@pytest.mark.touches(*GLOBS)
def test_a_first_push_sends_every_commit_with_the_edits_and_then_is_clean(world):
    (world.loadout_dir / "global.claude.md").write_text("Claude part.\n", encoding="utf-8")
    (world.work / "elsewhere.md").write_text("changed outside\n", encoding="utf-8")
    result = push.push()
    assert result.status == "pushed", result.line()
    assert result.pushed == 2 and result.line() == "pushed 2 commits to origin main"
    assert world.remote_has("loadout/global.claude.md")
    # The committer commits the loadout folder alone.
    assert "elsewhere.md" in run(world.work, "status", "--porcelain")
    assert push.push().line() == "clean: origin main has every commit"
    assert push.last().status == "clean"


@pytest.mark.slow
@pytest.mark.touches(*GLOBS)
def test_a_credential_in_an_uncommitted_file_refuses_and_nothing_is_pushed(world, capsys):
    secret = token()
    (world.loadout_dir / "global.md").write_text(f"Be brief.\nkey {secret}\n", encoding="utf-8")
    code = cli.main(["push"])
    out = capsys.readouterr().out
    assert code == 3
    assert out.splitlines()[0] == ("refused: not pushed: staged loadout/global.md line 2 "
                                   "credentials/github-pat")
    assert secret not in out
    assert world.remote_tip() is None
    # The pass's commit was refused, so the edit is still only in the file.
    assert run(world.work, "rev-parse", "HEAD").strip() == world.first


@pytest.mark.slow
@pytest.mark.touches(*GLOBS)
def test_a_credential_in_a_hand_commit_refuses_naming_the_commit_even_once_fixed(world):
    secret = token(11)
    (world.loadout_dir / "global.md").write_text(f"key {secret}\n", encoding="utf-8")
    bad = commit_by_hand(world.work, "a hand commit")
    result = push.push()
    assert result.status == "refused"
    assert [h.words() for h in result.hits] == [
        f"{bad[:12]} loadout/global.md line 1 credentials/github-pat"]
    # Fixing the file leaves the commit that holds it, and the push would send that.
    (world.loadout_dir / "global.md").write_text("Be brief.\n", encoding="utf-8")
    commit_by_hand(world.work, "fixed")
    again = push.push()
    assert again.status == "refused" and again.hits[0].commit == bad
    assert f"git rebase -i {bad[:12]}~1" in "\n".join(again.advice())
    assert world.remote_tip() is None
    # Rewritten away, the push goes.
    run(world.work, "reset", "-q", "--hard", world.first)
    assert push.push().status == "pushed" and world.remote_tip() == world.first


@pytest.mark.slow
@pytest.mark.touches(*GLOBS)
def test_a_hit_the_private_allowlist_keeps_is_pushed(world):
    secret = token(13)
    (world.loadout_dir / "global.md").write_text(f"sample {secret}\n", encoding="utf-8")
    commit_by_hand(world.work, "a sample")
    refused = push.push()
    assert refused.status == "refused"
    line = refused.advice()[-1].strip()
    assert line.startswith("loadout/global.md\tcredentials/github-pat\tsha256:")
    Path(refused.allow_file).write_text(line.replace("<why it is no secret>", "a sample")
                                        + "\n", encoding="utf-8")
    result = push.push()
    assert result.status == "pushed", result.line()
    assert world.remote_tip() == run(world.work, "rev-parse", "HEAD").strip()


@pytest.mark.slow
@pytest.mark.touches(*GLOBS)
def test_a_remote_it_cant_read_fails_before_anything_is_committed(world, tmp_path):
    run(world.work, "remote", "set-url", "origin", str(tmp_path / "nowhere.git"))
    (world.loadout_dir / "global.md").write_text("changed\n", encoding="utf-8")
    result = push.push()
    assert result.status == "failed" and result.exit_code == 1
    assert result.line().startswith("failed: not pushed: can't read origin's tip: ")
    assert run(world.work, "rev-parse", "HEAD").strip() == world.first


@pytest.mark.slow
@pytest.mark.touches(*GLOBS)
def test_a_merge_is_judged_by_what_it_adds_and_the_merged_commit_by_its_own(world):
    secret = token(17)
    run(world.work, "checkout", "-q", "-b", "side")
    (world.loadout_dir / "side.md").write_text(f"key {secret}\n", encoding="utf-8")
    side = commit_by_hand(world.work, "side")
    run(world.work, "checkout", "-q", "main")
    (world.loadout_dir / "main.md").write_text("main\n", encoding="utf-8")
    commit_by_hand(world.work, "main")
    run(world.work, "merge", "-q", "--no-edit", "side")
    result = push.push()
    assert [h.commit for h in result.hits] == [side]


@pytest.mark.slow
@pytest.mark.touches(*GLOBS)
def test_a_missing_remote_and_a_detached_head_are_refused(world):
    from moxi import config

    config.set_value("loadout", "push.remote", "backup", by="test")
    result = push.push()
    assert result.status == "refused" and "backup is not a remote of" in result.line()
    config.set_value("loadout", "push.remote", "origin", by="test")
    run(world.work, "checkout", "-q", "--detach")
    assert "HEAD is detached" in push.push().line()


# -- interface 1 and the doctor's row -------------------------------------------------------

def test_the_announcement_offers_interface_1():
    import moxi.modules

    found = moxi.modules.load("loadout", interface=1)
    assert found.ok and found.api is api
    assert callable(found.api.push) and callable(found.api.push_state)


@pytest.mark.parametrize("mode", ["managed", "if-absent"])
def test_reads_lists_the_shared_file_then_the_harness_part(mode, tmp_path):
    loadout_dir = kit.configure(tmp_path / "loadout-folder")
    kit.manifest(loadout_dir, f'[global]\nmode = "{mode}"\n')
    assert api.reads("claude") == []
    (loadout_dir / "global.md").write_text("Shared.\n", encoding="utf-8")
    (loadout_dir / "global.claude.md").write_text("Claude.\n", encoding="utf-8")
    assert api.reads("claude") == [loadout_dir / "global.md", loadout_dir / "global.claude.md"]
    assert api.reads("codex") == [loadout_dir / "global.md"]
    assert api.reads("no-such-harness") == []


def test_reads_lists_nothing_while_the_global_mode_is_off(tmp_path):
    loadout_dir = kit.configure(tmp_path / "loadout-folder")
    (loadout_dir / "global.md").write_text("Shared.\n", encoding="utf-8")
    assert api.reads("claude") == []
    kit.manifest(loadout_dir, '[global]\nmode = "off"\n')
    assert api.reads("claude") == []


def test_the_push_row_is_off_without_secrets_naming_the_install_line(tmp_path, monkeypatch):
    from moxi import modules

    kit.configure(tmp_path / "loadout-folder")
    real = modules.available
    monkeypatch.setattr(modules, "available", lambda name: name != "secrets" and real(name))
    state = api.push_state()
    assert not state.enabled and state.missing == ("secrets",)
    row = doctor.push_row(state)
    assert (row.state, row.fix, row.needs) == ("off", "moxi install loadout --with secrets",
                                               "secrets")


def test_the_push_row_is_off_outside_a_git_work_tree(tmp_path):
    pytest.importorskip("moxi_repo")
    pytest.importorskip("moxi_secrets")
    kit.configure(tmp_path / "loadout-folder")
    row = doctor.push_row(api.push_state())
    assert row.state == "off" and "is in no git work tree" in row.detail


@pytest.mark.slow
@pytest.mark.touches(*GLOBS)
def test_the_push_state_reads_never_pushed_then_ahead_then_the_last_refusal(world):
    state = api.push_state()
    assert state.enabled and not state.pushed_before and state.last is None
    assert state.line() == "never pushed to origin main"
    assert doctor.push_row(state)[2:5] == ("ok", "never pushed to origin main",
                                           "moxi loadout push")
    assert api.push().status == "pushed"
    assert api.push_state().line().startswith("origin main has every commit; the last push")
    (world.loadout_dir / "skill.md").write_text("one\n", encoding="utf-8")
    commit_by_hand(world.work, "one")
    assert api.push_state().ahead == 1
    (world.loadout_dir / "skill.md").write_text(f"key {token(19)}\n", encoding="utf-8")
    commit_by_hand(world.work, "two")
    assert api.push().status == "refused"
    state = api.push_state()
    assert state.ahead == 2 and state.last.status == "refused"
    row = doctor.push_row(state)
    assert row.state == "warn" and "skill.md line 1 credentials/github-pat" in row.detail
    assert "push" in {r.name for r in doctor.rows()}
