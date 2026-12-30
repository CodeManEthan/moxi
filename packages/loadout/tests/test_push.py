"""`moxi loadout push`: the settings, a message's lines, the result's words, the refusals
without repo or secrets, real pushes to a bare remote beside a work tree, and interface 1
(`push`, `push_state`, `reads`) with the doctor's push row.

The pushes run the real repo committer and secrets scan, so those rows are skipped where
either isn't installed, and they are `slow`: each builds real git repos. A planted
credential is put together at run time, so no test file holds one.
"""

from __future__ import annotations

import json
import os
import random
import string
import subprocess
from pathlib import Path

import loadout_kit as kit
import pytest

from moxi_loadout import api, cli, doctor, push, settings

GLOBS = ("packages/loadout/src/moxi_loadout/push.py",
         "packages/loadout/tests/test_push.py",
         "packages/repo/src/moxi_repo/added.py",
         "packages/repo/src/moxi_repo/outgoing.py")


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


# -- a message's lines ----------------------------------------------------------------------

def batch(message: str, encoding: str | None = None, *, converts: bool = True):
    """A commit as repo's reader gives it: the stored bytes as UTF-8 with surrogates."""
    from types import SimpleNamespace

    headers = (("author", "a <a@example.invalid> 1 +0000"),
               *((("encoding", encoding),) if encoding else ()))
    return SimpleNamespace(message=message, headers=headers, converts=converts)


def stored(data: bytes) -> str:
    return data.decode("utf-8", "surrogateescape")


@pytest.mark.parametrize("message, encoding, converts, lines", [
    # Trailing newlines go; a CR stays, as git log prints it.
    ("subject\n\nbody\r\nend\n\n", None, True, ["subject", "", "body\r", "end"]),
    # %B ends at a NUL byte.
    ("one\0two\n", None, True, ["one"]),
    # Converted from the encoding git converts the commit from.
    (stored("Gärtner\n".encode("latin-1")), "ISO-8859-1", True, ["Gärtner"]),
    (stored("Gärtner\n".encode("latin-1")), "ISO-8859-1//TRANSLIT", True, ["Gärtner"]),
    # Kept as stored where git keeps it, or where Python has no such encoding.
    (stored(b"G\xe4rtner\n"), "ISO-8859-1", False, [stored(b"G\xe4rtner")]),
    (stored(b"G\xe4rtner\n"), "x-no-such-encoding", True, [stored(b"G\xe4rtner")]),
    (stored(b"G\xe4rtner\n"), "UTF-8", True, [stored(b"G\xe4rtner")]),
])
def test_a_message_is_scanned_as_git_log_prints_its_body(message, encoding, converts,
                                                           lines):
    assert push.message_lines(batch(message, encoding, converts=converts)) == [
        (push.MESSAGE, n, line) for n, line in enumerate(lines, 1)]


# -- the result's words ---------------------------------------------------------------------

def hit(commit="0123456789abcdef0123", path="skills/a/SKILL.md", line=3):
    return push.Hit(commit, path, line, "credentials/github-pat", "sha256:00112233aabbccdd")


def test_a_refusal_names_the_commit_path_line_and_rule_and_says_what_to_do():
    result = push.Result("refused", "2 hits", (hit(), hit(None, "notes.md", 1)),
                         remote="origin", branch="main", allow_file="/r/.git/x", at=0)
    assert result.line() == ("refused: not pushed: 0123456789ab skills/a/SKILL.md line 3 "
                             "credentials/github-pat; staged notes.md line 1 "
                             "credentials/github-pat")
    advice = "\n".join(result.advice())
    assert "fix the file" in advice
    assert "git rebase -i --rebase-merges 0123456789ab~1" in advice
    assert "stays in that commit" in advice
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


def commit_by_hand(work: Path, message: str, env: dict | None = None) -> str:
    run(work, "add", "-A")
    subprocess.run(["git", "-C", str(work), "commit", "-q", "--allow-empty", "-m", message],
                   check=True, capture_output=True, env={**os.environ, **(env or {})})
    return run(work, "rev-parse", "HEAD").strip()


def private_names(*words: str) -> None:
    from moxi import config

    config.set_value("secrets", "private_names.words", list(words), by="test")


def push_sets(*sets: str) -> None:
    from moxi import config

    config.set_value("loadout", "push.sets", list(sets), by="test")


def anonymous_read_answer(monkeypatch, *, answer) -> list[str]:
    """Make the repo API loaded through loadout give one anonymous-read answer, or the
    answer `answer(url)` gives when it is a function, and return the URLs asked."""
    real_links = push.links
    asked = []

    def links():
        apis, missing, broken = real_links()
        repo = apis["repo"]

        class AnsweringRepo:
            def __getattr__(self, name):
                return getattr(repo, name)

            def reads_anonymously(self, url):
                asked.append(url)
                return answer(url) if callable(answer) else answer

        return {**apis, "repo": AnsweringRepo()}, missing, broken

    monkeypatch.setattr(push, "links", links)
    return asked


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
    assert f"git rebase -i --rebase-merges {bad[:12]}~1" in "\n".join(again.advice())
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
def test_a_public_remote_checks_private_names_without_private_allowances(
        world, monkeypatch):
    push_sets("credentials")
    private_names("quillfeather")
    (world.work / ".git" / push.PRIVATE_ALLOW).write_text(
        "*\tprivate-names/private-name\ttext:quillfeather\t2026-01-01\tprivate repo\n",
        encoding="utf-8")
    (world.loadout_dir / "global.md").write_text("Quillfeather notes.\n", encoding="utf-8")
    asked = anonymous_read_answer(monkeypatch, answer=True)

    result = push.push()

    assert result.status == "refused"
    assert [h.words() for h in result.hits] == [
        "staged loadout/global.md line 1 private-names/private-name"]
    assert result.notes[-1] == push.PUBLIC_REMOTE_NOTE
    assert asked == [str(world.remote)]
    assert not any("allowlist" in line for line in result.advice())
    assert world.remote_tip() is None


PRIVATE_ALLOW_LINES = (
    "*\tprivate-names/private-name\ttext:quillfeather\t2026-01-01\tprivate repo\n"
    "@author\tprivate-names/private-name\ttext:quillfeather\t2026-01-01\tprivate repo\n")


@pytest.mark.slow
@pytest.mark.touches(*GLOBS)
def test_a_public_remote_refuses_a_private_name_in_an_outgoing_commits_file_line(
        world, monkeypatch):
    push_sets("credentials")
    private_names("quillfeather")
    (world.work / ".git" / push.PRIVATE_ALLOW).write_text(PRIVATE_ALLOW_LINES,
                                                          encoding="utf-8")
    (world.loadout_dir / "global.md").write_text("Quillfeather notes.\n", encoding="utf-8")
    bad = commit_by_hand(world.work, "a hand commit")
    anonymous_read_answer(monkeypatch, answer=True)

    result = push.push()

    assert result.status == "refused"
    assert [h.words() for h in result.hits] == [
        f"{bad[:12]} loadout/global.md line 1 private-names/private-name"]
    assert result.notes[-1] == push.PUBLIC_REMOTE_NOTE
    assert world.remote_tip() is None


@pytest.mark.slow
@pytest.mark.touches(*GLOBS)
def test_a_public_remote_refuses_a_private_name_in_an_outgoing_commits_author(
        world, monkeypatch):
    push_sets("credentials")
    private_names("quillfeather")
    (world.work / ".git" / push.PRIVATE_ALLOW).write_text(PRIVATE_ALLOW_LINES,
                                                          encoding="utf-8")
    bad = commit_by_hand(world.work, "by another name", env={
        "GIT_AUTHOR_NAME": "Quillfeather Jones", "GIT_AUTHOR_EMAIL": "aj@example.invalid",
        "GIT_COMMITTER_NAME": "sample-user", "GIT_COMMITTER_EMAIL": "c@example.invalid"})
    anonymous_read_answer(monkeypatch, answer=True)

    result = push.push()

    assert result.status == "refused"
    assert [h.words() for h in result.hits] == [
        f"{bad[:12]} author private-names/private-name"]
    assert result.hits[0].path == "@author"
    assert result.notes[-1] == push.PUBLIC_REMOTE_NOTE
    assert world.remote_tip() is None


@pytest.mark.slow
@pytest.mark.touches(*GLOBS)
def test_a_remote_with_a_public_second_push_url_is_public(world, monkeypatch, tmp_path):
    push_sets("credentials")
    private_names("quillfeather")
    public = tmp_path / "public.git"
    run(tmp_path, "init", "-q", "--bare", "-b", "main", str(public))
    run(world.work, "remote", "set-url", "--add", "--push", "origin", str(world.remote))
    run(world.work, "remote", "set-url", "--add", "--push", "origin", str(public))
    (world.loadout_dir / "global.md").write_text("Quillfeather notes.\n", encoding="utf-8")
    asked = anonymous_read_answer(monkeypatch, answer=lambda url: url == str(public))

    result = push.push()

    assert result.status == "refused"
    assert [h.words() for h in result.hits] == [
        "staged loadout/global.md line 1 private-names/private-name"]
    assert result.notes[-1] == push.PUBLIC_REMOTE_NOTE
    assert asked == [str(world.remote), str(public)]
    assert world.remote_tip() is None


def held_at_the_fetch_address(world) -> str:
    """A planted credential committed by hand, then taken out, both on the remote's fetch
    address already: the commit that holds it."""
    (world.loadout_dir / "global.md").write_text(f"key {token(21)}\n", encoding="utf-8")
    planted = commit_by_hand(world.work, "a hand commit")
    (world.loadout_dir / "global.md").write_text("Be brief.\n", encoding="utf-8")
    commit_by_hand(world.work, "fixed")
    run(world.work, "push", "-q", "origin", "main")
    return planted


def bare(tmp_path: Path, name: str) -> Path:
    path = tmp_path / name
    run(tmp_path, "init", "-q", "--bare", "-b", "main", str(path))
    return path


def tip_of(remote: Path) -> str | None:
    done = subprocess.run(["git", "-C", str(remote), "rev-parse", "-q", "--verify",
                           "refs/heads/main"], capture_output=True, text=True)
    return done.stdout.strip() or None


@pytest.mark.slow
@pytest.mark.touches(*GLOBS)
def test_a_separate_push_address(world, tmp_path):
    planted = held_at_the_fetch_address(world)
    other = bare(tmp_path, "other.git")
    run(world.work, "remote", "set-url", "--push", "origin", str(other))
    (world.loadout_dir / "global.md").write_text("changed\n", encoding="utf-8")

    result = push.push()

    assert result.status == "refused", result.line()
    assert [h.commit for h in result.hits] == [planted]
    assert tip_of(other) is None


@pytest.mark.slow
@pytest.mark.touches(*GLOBS)
def test_a_second_push_address(world, tmp_path):
    planted = held_at_the_fetch_address(world)
    sent = world.remote_tip()
    other = bare(tmp_path, "other.git")
    run(world.work, "remote", "set-url", "--add", "--push", "origin", str(world.remote))
    run(world.work, "remote", "set-url", "--add", "--push", "origin", str(other))

    result = push.push()

    assert result.status == "refused", result.line()
    assert [h.commit for h in result.hits] == [planted]
    assert tip_of(other) is None and world.remote_tip() == sent


@pytest.mark.slow
@pytest.mark.touches(*GLOBS)
def test_a_push_address_that_gives_no_answer_fails_with_nothing_sent(world, tmp_path,
                                                                      monkeypatch):
    monkeypatch.setattr("moxi_repo.outgoing._sleep", lambda s: None)
    gone = tmp_path / "gone.git"
    run(world.work, "remote", "set-url", "--push", "origin", str(gone))
    (world.loadout_dir / "global.md").write_text("changed\n", encoding="utf-8")

    result = push.push()

    assert result.status == "failed" and result.exit_code == 1
    assert result.detail.startswith(f"can't tell what {gone} already has: "), result.line()
    assert result.fix.startswith("git ls-remote ")
    assert run(world.work, "rev-parse", "HEAD").strip() == world.first
    assert world.remote_tip() is None


def empty_commits(work: Path, n: int) -> None:
    """`n` commits on `main` that change nothing, made at once by `git fast-import`."""
    head = run(work, "rev-parse", "HEAD").strip()
    script = []
    for i in range(n):
        message = f"step {i}\n"
        script.append(f"commit refs/heads/main\ncommitter Test <test@example.invalid> "
                      f"{1700000000 + i} +0000\ndata {len(message)}\n{message}"
                      + (f"from {head}\n" if i == 0 else "") + "\n")
    subprocess.run(["git", "-C", str(work), "fast-import", "--quiet"],
                   input="".join(script).encode(), check=True, capture_output=True)


@pytest.mark.slow
@pytest.mark.touches(*GLOBS)
def test_a_long_push_is_judged_in_parts(world, capsys):
    empty_commits(world.work, 230)

    result = push.push()

    assert result.status == "pushed", result.line()
    assert result.pushed == 231
    assert "checking 231 commits for origin" in capsys.readouterr().err
    assert world.remote_tip() == run(world.work, "rev-parse", "HEAD").strip()


@pytest.mark.slow
@pytest.mark.touches(*GLOBS)
@pytest.mark.parametrize("answer", [False, None])
def test_a_private_or_unknown_remote_keeps_credentials_only(world, monkeypatch, answer):
    push_sets("credentials")
    private_names("quillfeather")
    (world.loadout_dir / "global.md").write_text("Quillfeather notes.\n", encoding="utf-8")
    anonymous_read_answer(monkeypatch, answer=answer)

    result = push.push()

    assert result.status == "pushed", result.line()
    assert world.remote_has("loadout/global.md")


@pytest.mark.slow
@pytest.mark.touches(*GLOBS)
def test_an_older_repo_api_keeps_credentials_only(world, monkeypatch):
    push_sets("credentials")
    private_names("quillfeather")
    (world.loadout_dir / "global.md").write_text("Quillfeather notes.\n", encoding="utf-8")
    real_links = push.links

    def links():
        apis, missing, broken = real_links()
        repo = apis["repo"]

        class OlderRepo:
            def __getattr__(self, name):
                if name == "reads_anonymously":
                    raise AttributeError(name)
                return getattr(repo, name)

        return {**apis, "repo": OlderRepo()}, missing, broken

    monkeypatch.setattr(push, "links", links)

    result = push.push()

    assert result.status == "pushed", result.line()
    assert world.remote_has("loadout/global.md")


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
    assert row.state == "warn"
    assert row.detail.endswith("refused: not pushed: 1 hit in 1 commit (1 in file lines)")
    assert row.problem == "A scan stopped the last push from sending everything"
    assert row.fix_command is None
    assert row.fix_words.startswith("Rewrite the commits that hold them (git rebase -i "
                                    "--rebase-merges ")
    assert "push" in {r.name for r in doctor.rows()}


# -- what else a commit sends, and the cases around the scan --------------------------------

@pytest.mark.slow
@pytest.mark.touches(*GLOBS)
def test_a_private_name_in_an_author_or_committer_line_refuses(world):
    private_names("quillfeather")
    bad = commit_by_hand(world.work, "by another name", env={
        "GIT_AUTHOR_NAME": "Quillfeather Jones", "GIT_AUTHOR_EMAIL": "aj@example.invalid",
        "GIT_COMMITTER_NAME": "sample-user", "GIT_COMMITTER_EMAIL":
        "quillfeather@example.invalid"})
    result = push.push()
    assert result.status == "refused"
    assert [h.words().rsplit(" ", 1)[0] for h in result.hits] == [
        f"{bad[:12]} author", f"{bad[:12]} committer"]
    assert all(h.rule.startswith("private-names/") and h.path == "@author"
               for h in result.hits)
    assert "quillfeather" not in result.line().casefold()
    assert "--reset-author" in "\n".join(result.advice())
    assert world.remote_tip() is None


@pytest.mark.slow
@pytest.mark.touches(*GLOBS)
def test_a_credential_in_a_commit_message_refuses(world):
    secret = token(23)
    bad = commit_by_hand(world.work, f"a note\n\nkey {secret}")
    result = push.push()
    assert result.status == "refused"
    assert [h.words() for h in result.hits] == [
        f"{bad[:12]} message line 3 credentials/github-pat"]
    assert secret not in json.dumps(result.as_dict())
    assert world.remote_tip() is None


def test_the_extras_ask_for_the_repo_and_secrets_whose_calls_the_push_makes():
    import re
    import tomllib

    data = tomllib.loads((Path(__file__).parents[1] / "pyproject.toml").read_text(
        encoding="utf-8"))
    extras = data["project"]["optional-dependencies"]

    def floor(spec: str) -> tuple[int, ...]:
        return tuple(int(x) for x in re.search(r">=([0-9.]+)", spec).group(1).split("."))

    # repo 0.1.3 names git()'s stdin_data= and timeout_s= and offers interface 3's
    # read_added and reads_anonymously; secrets 0.1.1 reads an allowlist with git_dir=.
    assert floor(extras["repo"][0]) >= (0, 1, 3)
    assert floor(extras["secrets"][0]) >= (0, 1, 1)


@pytest.mark.slow
@pytest.mark.touches(*GLOBS)
def test_a_remote_that_moved_on_fails_saying_to_pull_first_as_the_row_does(world, tmp_path):
    assert push.push().status == "pushed"
    other = tmp_path / "other"
    run(tmp_path, "clone", "-q", str(world.remote), str(other))
    run(other, "commit", "-q", "--allow-empty", "-m", "elsewhere")
    run(other, "push", "-q", "origin", "main")
    (world.loadout_dir / "global.md").write_text("local edit\n", encoding="utf-8")
    result = push.push()
    assert result.status == "failed"
    advice = "\n".join(result.advice())
    assert "origin main has commits this clone lacks: merge or rebase onto them" in advice
    assert "pull origin main, then moxi loadout push" in advice
    state = api.push_state()
    assert (state.behind, state.ahead) == (1, 1)
    row = doctor.push_row(state)
    assert row.state == "warn"
    assert row.detail.startswith("origin main has 1 commit this clone lacks, and this "
                                 "clone 1 commit it lacks")
    from moxi.terminal import pasted_line

    assert row.problem == ("The remote has commits this clone lacks, so a push cannot "
                           "send")
    assert row.fix_words == ("Pull the commits the remote has, then push the loadout "
                             "folder")
    assert row.fix_command == pasted_line(
        ["git", "-C", os.fspath(settings.read().source), "pull", "origin", "main"])


@pytest.mark.slow
@pytest.mark.touches(*GLOBS)
def test_a_private_names_list_that_cant_be_read_fails_with_nothing_sent(world):
    from moxi import paths

    path = Path(paths.Layout("secrets").config_dir()) / "config.toml"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text('[private_names]\nwords = ["quillfeather", 2024]\n', encoding="utf-8")
    (world.loadout_dir / "global.md").write_text("changed\n", encoding="utf-8")
    result = push.push()
    assert result.status == "failed" and result.exit_code == 1
    assert result.line().startswith("failed: not pushed: the scan can't run: ")
    assert world.remote_tip() is None
    assert run(world.work, "rev-parse", "HEAD").strip() == world.first


@pytest.mark.slow
@pytest.mark.touches(*GLOBS)
def test_a_hit_the_public_allowlist_keeps_is_pushed(world):
    secret = token(31)
    (world.loadout_dir / "global.md").write_text(f"sample {secret}\n", encoding="utf-8")
    commit_by_hand(world.work, "a public sample")
    refused = push.push()
    assert refused.status == "refused"
    line = refused.advice()[-1].strip().replace("<why it is no secret>", "a public sample")
    (world.work / ".secrets-allow").write_text(line + "\n", encoding="utf-8")
    result = push.push()
    assert result.status == "pushed", result.line()
    assert not result.notes


@pytest.mark.slow
@pytest.mark.touches(*GLOBS)
def test_an_allowlist_that_cant_be_read_reads_as_empty_and_the_push_says_so(world):
    (world.work / ".git" / push.PRIVATE_ALLOW).write_text("not a line\n", encoding="utf-8")
    result = push.push()
    assert result.status == "pushed", result.line()
    assert len(result.notes) == 1
    assert result.notes[0].startswith("the allowlist reads as empty: ")
    assert result.advice()[0] == result.notes[0]
    assert push.last().notes == result.notes


@pytest.mark.slow
@pytest.mark.touches(*GLOBS)
def test_the_push_sends_the_checked_out_branch_alone_after_another_branch_failed(world):
    hook = world.remote / "hooks" / "pre-receive"
    hook.write_text("#!/bin/sh\necho refused by the test >&2\nexit 1\n", encoding="utf-8")
    hook.chmod(0o755)
    run(world.work, "checkout", "-q", "-b", "side")
    failed = push.push()
    assert failed.status == "failed" and failed.branch == "side"
    # A hit made on side after its failed push is never scanned by a push from main.
    (world.loadout_dir / "side.md").write_text(f"key {token(37)}\n", encoding="utf-8")
    commit_by_hand(world.work, "side, by hand")
    hook.unlink()
    run(world.work, "checkout", "-q", "main")
    result = push.push()
    assert result.status == "pushed", result.line()
    refs = run(world.remote, "for-each-ref", "--format=%(refname)").split()
    assert refs == ["refs/heads/main"]


@pytest.mark.slow
@pytest.mark.touches(*GLOBS)
def test_a_change_staged_between_the_passes_refuses_and_says_what_was_pushed(
        world, monkeypatch):
    real_links = push.links
    secret = token(41)

    def links():
        apis, missing, broken = real_links()
        repo = apis["repo"]

        class LateEdit:
            def __getattr__(self, name):
                return getattr(repo, name)

            def commit(self, spec, **kwargs):
                if spec.push is not None:
                    (world.loadout_dir / "late.md").write_text(f"key {secret}\n",
                                                               encoding="utf-8")
                return repo.commit(spec, **kwargs)

        return {**apis, "repo": LateEdit()}, missing, broken

    monkeypatch.setattr(push, "links", links)
    result = push.push()
    assert result.status == "refused" and result.pushed == 1
    assert result.line() == ("refused: pushed 1 commit to origin main; not committed: "
                             "staged loadout/late.md line 1 credentials/github-pat")
    assert world.remote_tip() == world.first
    assert not world.remote_has("loadout/late.md")


@pytest.mark.slow
@pytest.mark.touches(*GLOBS)
def test_the_push_row_gives_a_slow_first_start_of_git_most_of_its_time(world, monkeypatch):
    import time

    real = push._Git.__call__
    given: list[float] = []
    # git's first start takes half a second, as a cold one on Windows or a slow disk can.
    cold_s = 0.5

    def cold_start(self, *args, stdin_data=None, timeout_s=push.GIT_TIMEOUT_S):
        given.append(timeout_s)
        if len(given) == 1:
            if timeout_s <= cold_s:
                raise subprocess.TimeoutExpired(["git", *args], timeout_s)
            time.sleep(cold_s)
            timeout_s -= cold_s
        return real(self, *args, stdin_data=stdin_data, timeout_s=timeout_s)

    monkeypatch.setattr(push._Git, "__call__", cold_start)
    row = doctor._push()
    assert row.state == "ok", row.detail
    # The first call gets the time left, the deadline less the clock; where the clock
    # hasn't moved since the deadline was set, floating point can put that a hair over.
    assert len(given) == 2 and given[0] <= doctor.PUSH_GIT_SECONDS + 1e-6


# -- the first commit, and the names of the files a commit adds -----------------------------

def test_a_hit_in_a_commit_with_no_parent_says_to_rewrite_from_the_root():
    first, later = "0123456789abcdef0123", "fedcba9876543210fedc"
    result = push.Result("refused", "4 hits", (
        hit(first), hit(first, push.MESSAGE, 1), hit(first, push.PATH, 2),
        hit(first, push.AUTHOR, 1)), remote="origin", branch="main", at=0,
        roots=(first,))
    advice = "\n".join(result.advice())
    assert "~1" not in advice
    assert advice.count("git rebase -i --rebase-merges --root") == 3
    assert "--reset-author --allow-empty' --root)" in advice
    assert push.Result.from_dict(json.loads(json.dumps(result.as_dict()))) == result
    # A commit with a parent still starts from that parent.
    later_hit = push.Result("refused", "1 hit", (hit(later),), at=0, roots=(first,))
    assert f"git rebase -i --rebase-merges {later[:12]}~1" in "\n".join(later_hit.advice())


@pytest.mark.slow
@pytest.mark.touches(*GLOBS)
def test_a_name_in_the_first_commits_author_is_rewritten_by_the_advice_as_given(world):
    private_names("quillfeather")
    subprocess.run(["git", "-C", str(world.work), "commit", "-q", "--amend", "--no-edit",
                    "--reset-author"], check=True, capture_output=True,
                   env={**os.environ, "GIT_AUTHOR_NAME": "Quillfeather Jones"})
    root = run(world.work, "rev-parse", "HEAD").strip()
    commit_by_hand(world.work, "a later one")
    result = push.push()
    assert [h.words() for h in result.hits] == [
        f"{root[:12]} author private-names/private-name"]
    assert result.roots == (root,)
    advice = next(a for a in result.advice() if "author or committer" in a)
    command = advice[advice.index("(git rebase") + 1:advice.index("), then")]
    assert command.endswith(" --root")
    # Run as given, with an identity that may go out, the rewrite clears the hit.
    run(world.work, "config", "user.name", "sample-user")
    run(world.work, "config", "user.email", "sample@example.invalid")
    import shlex

    done = subprocess.run(["git", "-C", str(world.work), *shlex.split(command)[1:]],
                          capture_output=True, text=True)
    assert done.returncode == 0, done.stderr
    assert push.push().status == "pushed"
    assert "quillfeather" not in run(world.remote, "log", "--format=%an %cn", "main").casefold()


@pytest.mark.slow
@pytest.mark.touches(*GLOBS)
def test_a_private_name_in_the_path_of_a_file_a_commit_adds_refuses(world):
    private_names("quillfeather")
    skill = world.loadout_dir / "skills" / "quillfeather-notes"
    skill.mkdir(parents=True)
    (skill / "SKILL.md").write_text("plain text\n", encoding="utf-8")
    (world.loadout_dir / "a.md").write_text("plain\n", encoding="utf-8")
    bad = commit_by_hand(world.work, "a skill")
    # A later change to the file is no new path, and only the commit that adds it refuses.
    (skill / "SKILL.md").write_text("more text\n", encoding="utf-8")
    commit_by_hand(world.work, "an edit")
    result = push.push()
    assert result.status == "refused"
    assert [h.words() for h in result.hits] == [f"{bad[:12]} path 2 private-names/private-name"]
    assert "quillfeather" not in json.dumps(result.as_dict()).casefold()
    assert world.remote_tip() is None
    named = run(world.work, "show", "--diff-merges=first-parent", "--no-renames",
                "--diff-filter=A", "--name-only", "--format=", bad).split()
    assert named[1] == "loadout/skills/quillfeather-notes/SKILL.md"
    assert f"--format= {bad[:12]} lists" in "\n".join(result.advice())
    # The allowlist line the refusal prints keeps it.
    line = result.advice()[-1].strip()
    assert line.startswith("@path\tprivate-names/private-name\tsha256:")
    Path(result.allow_file).write_text(line.replace("<why it is no secret>", "a sample")
                                       + "\n", encoding="utf-8")
    assert push.push().status == "pushed"
    assert world.remote_has("loadout/skills/quillfeather-notes/SKILL.md")


@pytest.mark.slow
@pytest.mark.touches(*GLOBS)
def test_a_private_name_in_the_path_of_a_new_empty_file_refuses_before_its_commit(world):
    private_names("quillfeather")
    (world.loadout_dir / "quillfeather.md").write_text("", encoding="utf-8")
    result = push.push()
    assert result.status == "refused"
    assert [h.words() for h in result.hits] == ["staged path 1 private-names/private-name"]
    assert any("rename the file" in a for a in result.advice())
    assert run(world.work, "rev-parse", "HEAD").strip() == world.first
    assert world.remote_tip() is None


# -- rewrites that keep merges, and hits counted --------------------------------------------

def test_every_rewrite_the_advice_gives_keeps_the_merges():
    first = "0123456789abcdef0123"
    for roots in ((), (first,)):
        result = push.Result("refused", "5 hits", (
            hit(first), hit(first, push.MESSAGE, 1), hit(first, push.PATH, 2),
            hit(first, push.AUTHOR, 1), hit(None)), remote="origin", branch="main",
            allow_file="/r/.git/x", at=0, roots=roots)
        said = [*result.advice(), result.next_step()]
        rebases = [part for line in said for part in line.split("git rebase")[1:]]
        assert len(rebases) == 5
        assert all(part.startswith((" -i --rebase-merges ", " --rebase-merges "))
                   for part in rebases), rebases


@pytest.mark.slow
@pytest.mark.touches(*GLOBS)
def test_a_commit_rewritten_as_the_advice_says_keeps_the_merges_after_it(world, tmp_path):
    import shlex
    import sys

    secret = token(43)
    (world.loadout_dir / "global.md").write_text(f"key {secret}\n", encoding="utf-8")
    bad = commit_by_hand(world.work, "a hand commit")
    run(world.work, "checkout", "-q", "-b", "side")
    (world.loadout_dir / "side.md").write_text("side\n", encoding="utf-8")
    commit_by_hand(world.work, "side")
    run(world.work, "checkout", "-q", "main")
    (world.loadout_dir / "main.md").write_text("main\n", encoding="utf-8")
    commit_by_hand(world.work, "main")
    run(world.work, "merge", "-q", "--no-ff", "--no-edit", "side")
    result = push.push()
    assert [h.commit for h in result.hits] == [bad]
    advice = next(a for a in result.advice() if "stays in that commit" in a)
    command = advice[advice.index("(git rebase") + 1:advice.index(" and edit it")]
    # The todo list marks the commit that holds the hit for editing, as one would by hand.
    editor = tmp_path / "mark_edit.py"
    editor.write_text(
        "import sys\nfrom pathlib import Path\n"
        "todo = Path(sys.argv[1])\n"
        f"todo.write_text(todo.read_text().replace('pick {bad[:7]}', 'edit {bad[:7]}', 1))\n",
        encoding="utf-8")
    env = {**os.environ,
           "GIT_SEQUENCE_EDITOR": f'"{Path(sys.executable).as_posix()}" '
                                  f'"{editor.as_posix()}"'}
    done = subprocess.run(["git", "-C", str(world.work), *shlex.split(command)[1:]],
                          capture_output=True, text=True, env=env)
    assert done.returncode == 0, done.stderr
    (world.loadout_dir / "global.md").write_text("key in the vault\n", encoding="utf-8")
    run(world.work, "commit", "-q", "-a", "--amend", "--no-edit")
    done = subprocess.run(["git", "-C", str(world.work), "rebase", "--continue"],
                          capture_output=True, text=True, env={**os.environ,
                                                               "GIT_EDITOR": "true"})
    assert done.returncode == 0, done.stderr
    assert run(world.work, "rev-list", "--merges", "--count", "HEAD").strip() == "1"
    assert push.push().status == "pushed"
    assert run(world.remote, "rev-list", "--merges", "--count", "main").strip() == "1"
    assert secret not in run(world.remote, "log", "-p", "main")


def test_a_line_with_several_matches_is_named_once_with_their_count():
    c = "0123456789abcdef0123"
    result = push.Result("refused", "4 hits", (hit(c), hit(c), hit(c, line=4), hit(c)),
                         remote="origin", branch="main", at=0)
    assert result.line() == ("refused: not pushed: 0123456789ab skills/a/SKILL.md line 3 "
                             "credentials/github-pat (3 matches); 0123456789ab "
                             "skills/a/SKILL.md line 4 credentials/github-pat")
    # The record keeps each match.
    assert len(push.Result.from_dict(json.loads(json.dumps(result.as_dict()))).hits) == 4


@pytest.mark.slow
@pytest.mark.touches(*GLOBS)
def test_a_line_holding_a_private_name_twice_refuses_once_with_the_count(world):
    private_names("quillfeather")
    (world.loadout_dir / "global.md").write_text("Quillfeather and quillfeather\n",
                                                 encoding="utf-8")
    bad = commit_by_hand(world.work, "twice")
    result = push.push()
    assert len(result.hits) == 2
    assert result.line() == (f"refused: not pushed: {bad[:12]} loadout/global.md line 1 "
                             "private-names/private-name (2 matches)")


@pytest.mark.parametrize("hits, fix", [
    ((hit(None),), "fix or rename the staged files, or keep a hit that is no secret in "
                   "/r/.git/x, then moxi loadout push"),
    ((hit(), hit("fedcba9876543210fedc", push.MESSAGE, 2)),
     "rewrite the commits that hold them (git rebase -i --rebase-merges 0123456789ab~1), "
     "or keep a hit that is no secret in /r/.git/x, then moxi loadout push"),
    ((hit(None), hit()),
     "fix or rename the staged files, rewrite the commits that hold them (git rebase -i "
     "--rebase-merges 0123456789ab~1), or keep a hit that is no secret in /r/.git/x, "
     "then moxi loadout push"),
])
def test_the_push_row_after_a_refusal_counts_the_hits_and_says_what_clears_them(hits, fix):
    last = push.Result("refused", "", (*hits, *hits), remote="origin", branch="main",
                       allow_file="/r/.git/x", at=0)
    state = push.PushState(enabled=True, remote="origin", branch="main", last=last)
    row = doctor.push_row(state)
    assert row.state == "warn"
    assert "skills/a/SKILL.md" not in row.detail and "line 3" not in row.detail
    assert row.problem == "A scan stopped the last push from sending everything"
    assert row.fix_words.startswith(fix[:1].upper() + fix[1:])
    assert row.fix_command is None
    assert row.fix != "moxi loadout push"


def test_the_push_row_counts_the_hits_by_commit_and_kind():
    a, b = "0123456789abcdef0123", "fedcba9876543210fedc"
    hits = (hit(a), hit(a), hit(b), hit(b, push.MESSAGE, 9), hit(None, "x.md", 1),
            hit(None, push.PATH, 1), hit(a, push.AUTHOR, 2))
    last = push.Result("refused", "", hits, remote="origin", branch="main", at=0)
    assert last.summary() == ("refused: not pushed: 7 hits in 2 commits and staged (4 in "
                              "file lines, 1 in messages, 1 in file names, 1 in author or "
                              "committer lines)")
    state = push.PushState(enabled=True, remote="origin", branch="main", last=last)
    assert state.line().endswith(last.summary())
    # A failure keeps its own line and the push as its fix.
    failed = push.Result("failed", "can't read origin's tip: no", remote="origin",
                         branch="main", at=0)
    row = doctor.push_row(push.PushState(enabled=True, remote="origin", branch="main",
                                         last=failed))
    assert row.detail.endswith(failed.line())
    assert row.problem == "The last push of the loadout folder did not succeed"
    assert row.fix_words == "Try the push again"
    assert row.fix_command == "moxi loadout push"


def test_a_detached_checkout_is_not_offered_the_push():
    state = push.PushState(enabled=True, remote="origin", problem="HEAD is detached")
    row = doctor.push_row(state)
    assert row.problem == ("The loadout folder's git checkout has no branch, so a push "
                           "cannot send")
    assert row.fix_words == "Check out a branch, then try the push again"
    assert row.fix_command is None
    failed = push.Result("failed", "no", remote="origin", branch="main", at=0)
    row = doctor.push_row(push.PushState(enabled=True, remote="origin", last=failed,
                                         problem="HEAD is detached"))
    assert row.problem == ("The loadout folder's git checkout has no branch, and the "
                           "last push did not succeed")
    assert row.fix_command is None


def _refused_on_hits():
    last = push.Result("refused", "", (hit(),), remote="origin", branch="main", at=0)
    return last, last.next_step()


def test_a_refusal_on_hits_and_a_detached_checkout_name_both():
    last, step = _refused_on_hits()
    state = push.PushState(enabled=True, remote="origin", last=last,
                           problem="HEAD is detached")
    row = doctor.push_row(state)
    assert row.name == "push" and row.state == "warn"
    assert row.detail == state.line() and "HEAD is detached" in row.detail
    assert row.problem == ("The loadout folder's git checkout has no branch, and a "
                           "scan stopped the last push from sending")
    assert row.fix_words == f"Check out a branch, then {step}"
    assert row.fix_command is None
    assert len(row.problem) <= 100


def test_a_refusal_on_hits_when_git_could_not_answer_names_both():
    last, step = _refused_on_hits()
    problems = ("git did not answer in 0.9 s", "git couldn't run (not found)",
                "git can't count the commits ahead: git exited 1")
    for problem in problems:
        state = push.PushState(enabled=True, remote="origin", branch="main", last=last,
                               problem=problem)
        row = doctor.push_row(state)
        assert row.name == "push" and row.state == "warn"
        assert row.detail == state.line() and problem in row.detail
        assert row.problem == ("Loadout could not tell how this clone stands against "
                               "the remote, and a scan stopped the last push")
        assert row.fix_words == (f"Once loadout can tell how this clone stands, {step}")
        assert row.fix_command is None
        assert len(row.problem) <= 100


def test_a_refusal_on_hits_when_the_clone_is_behind_names_both(monkeypatch):
    from types import SimpleNamespace

    from moxi.terminal import pasted_line

    last, step = _refused_on_hits()
    monkeypatch.setattr(settings, "read",
                        lambda: SimpleNamespace(source="/home/ann smith/loadout"))
    state = push.PushState(enabled=True, remote="origin", branch="main", behind=1,
                           last=last)
    row = doctor.push_row(state)
    assert row.name == "push" and row.state == "warn"
    assert row.detail == state.line()
    assert row.problem == ("The remote has commits this clone lacks, so a push cannot "
                           "send, and a scan stopped the last push")
    assert row.fix_words == f"Pull the commits the remote has, then {step}"
    assert row.fix_command == pasted_line(
        ["git", "-C", "/home/ann smith/loadout", "pull", "origin", "main"])
    assert len(row.problem) <= 100
    fix = "git -C /home/ann smith/loadout pull origin main, then moxi loadout push"
    bare = push.PushState(enabled=True, behind=1, last=last, fix=fix)
    row = doctor.push_row(bare)
    assert row.fix_command is None
    assert row.problem == ("The remote has commits this clone lacks, so a push cannot "
                           "send, and a scan stopped the last push")
    assert row.fix_words == (f"Git -C /home/ann smith/loadout pull origin main, then "
                             f"{step}")


def test_a_push_git_problem_says_to_try_again():
    state = push.PushState(enabled=True, remote="origin", branch="main",
                           problem="git did not answer in 0.9 s")
    row = doctor.push_row(state)
    assert row.problem == ("Loadout could not tell how this clone stands against the "
                           "remote")
    assert row.fix_words == "Try the push again"
    assert row.fix_command == "moxi loadout push"
    refused = push.Result("refused", "no hits", remote="origin", branch="main", at=0)
    row = doctor.push_row(push.PushState(enabled=True, remote="origin", branch="main",
                                         last=refused))
    assert row.problem == "The last push of the loadout folder did not send"
    assert row.fix_command == "moxi loadout push"


def test_the_pull_command_keeps_a_path_with_a_space_and_one_with_backslashes(monkeypatch):
    from types import SimpleNamespace

    from moxi.terminal import pasted_line

    for path in (r"C:\Users\Ann Smith\loadout", "/home/ann smith/loadout"):
        monkeypatch.setattr(settings, "read", lambda path=path: SimpleNamespace(source=path))
        state = push.PushState(enabled=True, remote="origin", branch="main", behind=1,
                                fix=f"git -C {path} pull origin main, then moxi loadout push")
        row = doctor.push_row(state)
        words = ["git", "-C", path, "pull", "origin", "main"]
        assert row.fix_command == pasted_line(words)
        assert row.problem == ("The remote has commits this clone lacks, so a push "
                               "cannot send")
        for windows in (False, True):
            line = pasted_line(words, windows=windows)
            assert path in line
            assert "usersann" not in line.casefold()
