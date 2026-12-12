"""The `sets` setting: every judge reads it, and the push gate's public-remote check."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

from moxi_notes import filter as notes_filter
from moxi_notes import gates, judge, settings

from gate_kit import (allow_line, notes_repo, private_names, sh, snapshot, token, tree,
                      write)
from notes_kit import configure, git_env

pytestmark = pytest.mark.skipif(sys.platform == "win32",
                                reason="git hooks through POSIX sh; the Windows run is owed")

GATE, PUSH = "notes/secret-gate", "notes/push-gate"


@pytest.fixture(autouse=True)
def _git(tmp_path, monkeypatch):
    git_env(tmp_path, monkeypatch)


def test_check_text_refuses_a_bad_set_name():
    with pytest.raises(Exception) as caught:
        settings.check_text('sets = ["no-such-set"]\n')
    assert "no-such-set" in str(caught.value)


def test_judge_with_credentials_only_passes_a_private_name_and_refuses_a_credential():
    from moxi_secrets import Allowlist

    private_names("quillon")
    allow = Allowlist()
    assert judge.scan("met Quillon today\n", "people.md", allow,
                      sets=("credentials",)) == []
    found = judge.scan("key = " + token() + "\n", "plan.md", allow,
                       sets=("credentials",))
    assert [f.rule for f in found] == ["credentials/github-pat"]
    assert judge.scan_names("Quillon <q@example.invalid>", allow,
                            sets=("credentials",)) == []


def test_the_clean_filter_redacts_only_the_configured_sets():
    from moxi_secrets import Allowlist

    private_names("quillon")
    state = notes_filter.State(allow=Allowlist(), cap=10 * judge.MIB,
                               sets=("credentials",))
    status, out = notes_filter.clean(
        ("met Quillon\nkey = " + token() + "\n").encode(), "plan.md", state)
    assert status == "success" and out is not None
    text = out.decode()
    assert "Quillon" in text and token() not in text


def test_a_snapshot_with_credentials_only_commits_a_private_name(tmp_path):
    root = notes_repo()
    configure(sets=["credentials"])
    private_names("quillon")
    write(root, "people.md", "met Quillon today\n")
    write(root, "plan.md", "key = " + token() + "\n")
    result = snapshot(root)
    assert result.status == "committed"
    assert "people.md" in tree(root) and "plan.md" not in tree(root)


def test_a_hand_commit_with_credentials_only_commits_a_private_name():
    root = notes_repo(GATE)
    configure(sets=["credentials"])
    private_names("quillon")
    write(root, "people.md", "met Quillon today\n")
    sh(root, "add", "people.md")
    done = sh(root, "commit", "-q", "-m", "hand", check=False)
    assert done.returncode == 0, done.stderr
    assert "people.md" in tree(root)


@pytest.fixture
def pushing(tmp_path) -> tuple[Path, Path]:
    root = notes_repo(PUSH)
    remote = tmp_path / "remote.git"
    sh(tmp_path, "init", "-q", "--bare", str(remote))
    sh(root, "remote", "add", "origin", str(remote))
    sh(root, "push", "-q", "origin", "main")
    return root, remote


def _add(root: Path, name: str, text: str, *, env: dict | None = None) -> None:
    write(root, name, text)
    sh(root, "add", name)
    sh(root, "commit", "-q", "-m", name, env=env)


def test_a_push_with_credentials_only_passes_a_private_name(pushing):
    root, _ = pushing
    configure(sets=["credentials"])
    private_names("quillon")
    _add(root, "people.md", "met Quillon today\n", env={"GIT_AUTHOR_NAME": "Quillon"})
    done = sh(root, "push", "-q", "origin", "main", check=False)
    assert done.returncode == 0, done.stderr


def test_a_push_with_credentials_only_still_refuses_a_credential(pushing):
    root, _ = pushing
    configure(sets=["credentials"])
    _add(root, "plan.md", "key = " + token() + "\n")
    done = sh(root, "push", "-q", "origin", "main", check=False)
    assert done.returncode != 0 and "credentials/github-pat" in done.stderr


def _push_context(root: Path, remote: Path, url: str):
    from moxi_repo.api import HookContext

    head = sh(root, "rev-parse", "HEAD").stdout.strip()
    old = sh(remote, "rev-parse", "main").stdout.strip()
    line = f"refs/heads/main {head} refs/heads/main {old}\n".encode("ascii")
    return HookContext("pre-push", args=("origin", url), stdin=line)


def test_the_push_gate_checks_private_names_on_a_public_remote(pushing, monkeypatch):
    root, remote = pushing
    configure(sets=["credentials"])
    private_names("quillon")
    _add(root, "people.md", "met Quillon today\n")
    monkeypatch.chdir(root)
    monkeypatch.setattr("moxi_repo.api.reads_anonymously", lambda url: True)
    out = gates.pre_push(_push_context(root, remote, "https://host.example/o/r.git"))
    assert out.kind == "refuse", out
    assert any("private-names/private-name" in line for line in out.lines)
    assert any("the remote reads without credentials, so private names are checked "
               "here whatever sets says" in line for line in out.lines)


def test_a_public_remote_ignores_private_allowances_for_private_names(
        pushing, monkeypatch):
    root, remote = pushing
    configure(sets=["credentials"])
    private_names("quillon")
    private = root / ".git" / judge.PRIVATE
    private.write_text(
        allow_line("*", "private-names/private-name", "text:quillon")
        + allow_line("@author", "private-names/private-name", "text:quillon"),
        encoding="utf-8")
    _add(root, "people.md", "met Quillon today\n", env={"GIT_AUTHOR_NAME": "Quillon"})
    monkeypatch.chdir(root)
    monkeypatch.setattr("moxi_repo.api.reads_anonymously", lambda url: True)
    out = gates.pre_push(_push_context(root, remote, "https://host.example/o/r.git"))
    assert out.kind == "refuse", out
    assert any("people.md" in line and "private-names/private-name" in line
               for line in out.lines)
    assert any("author of" in line and "private-names/private-name" in line
               for line in out.lines)


@pytest.mark.parametrize("answer", [False, None])
def test_the_push_gate_keeps_the_setting_on_a_private_or_unknown_remote(
        pushing, monkeypatch, answer):
    root, remote = pushing
    configure(sets=["credentials"])
    private_names("quillon")
    _add(root, "people.md", "met Quillon today\n")
    monkeypatch.chdir(root)
    monkeypatch.setattr("moxi_repo.api.reads_anonymously", lambda url: answer)
    out = gates.pre_push(_push_context(root, remote, "https://host.example/o/r.git"))
    assert out.kind == "ok", out
