"""`reads_anonymously`: the https form it asks, the clean git it asks with, and how it
reads the answer."""

from __future__ import annotations

import os
import subprocess

import pytest

from moxi_repo import anonymous, api


@pytest.fixture(autouse=True)
def _clear_cache():
    anonymous._reads_cache.clear()
    yield
    anonymous._reads_cache.clear()


class FakeGit:
    def __init__(self, *, returncode: int = 0, stderr: bytes = b""):
        self.returncode = returncode
        self.stderr = stderr
        self.calls: list[tuple] = []

    def __call__(self, argv, **kw):
        self.calls.append((argv, kw))
        return subprocess.CompletedProcess(argv, self.returncode, b"", self.stderr)


def stub_git(monkeypatch, fake: FakeGit) -> None:
    monkeypatch.setattr(anonymous.subprocess, "run", fake)


@pytest.mark.parametrize("url,expected", [
    ("git@host.example:o/r.git", "https://host.example/o/r.git"),
    ("ssh://git@host.example:22/o/r", "https://host.example/o/r"),
    ("https://" + "user" + ":" + "tok" + "@host.example/o/r",
     "https://host.example/o/r"),
    ("http://host.example/o/r", "https://host.example/o/r"),
])
def test_it_asks_the_https_form(monkeypatch, url, expected):
    fake = FakeGit()
    stub_git(monkeypatch, fake)
    assert api.reads_anonymously(url) is True
    argv, kw = fake.calls[0]
    assert argv[-2:] == ["ls-remote", expected]
    assert kw["timeout"] == anonymous.READS_ANONYMOUSLY_TIMEOUT_S


@pytest.mark.parametrize("url", ["/home/you/repo", "~/repo", "./repo", "repo",
                                 "file:///home/you/repo", "C:\\repo"])
def test_a_local_path_asks_nothing(monkeypatch, url):
    fake = FakeGit()
    stub_git(monkeypatch, fake)
    assert api.reads_anonymously(url) is None
    assert fake.calls == []


@pytest.mark.parametrize("stderr", [
    b"fatal: could not read Username for 'https://host.example': terminal prompts disabled",
    b"remote: Repository not found.",
    b"The requested URL returned error: 401",
    b"The requested URL returned error: 403",
])
def test_a_refusal_or_not_found_is_false(monkeypatch, stderr):
    stub_git(monkeypatch, FakeGit(returncode=128, stderr=stderr))
    assert api.reads_anonymously("https://host.example/o/r") is False


@pytest.mark.parametrize("stderr", [b"Could not resolve host: host.example",
                                    b"fatal: unable to connect"])
def test_an_unknown_answer_is_none(monkeypatch, stderr):
    stub_git(monkeypatch, FakeGit(returncode=128, stderr=stderr))
    assert api.reads_anonymously("https://host.example/o/r") is None


def test_a_timeout_is_none(monkeypatch):
    def hang(argv, **kw):
        raise subprocess.TimeoutExpired(argv, kw["timeout"])

    monkeypatch.setattr(anonymous.subprocess, "run", hang)
    assert api.reads_anonymously("https://host.example/o/r") is None


def test_one_answer_per_url_per_process(monkeypatch):
    fake = FakeGit()
    stub_git(monkeypatch, fake)
    assert api.reads_anonymously("git@host.example:o/r.git") is True
    assert api.reads_anonymously("https://host.example/o/r.git") is True
    assert len(fake.calls) == 1


def test_it_asks_with_no_credentials_and_no_user_or_system_config(monkeypatch):
    fake = FakeGit()
    stub_git(monkeypatch, fake)
    monkeypatch.setenv("GIT_ASKPASS", "/bin/true")
    assert api.reads_anonymously("https://host.example/o/r") is True
    argv, kw = fake.calls[0]
    env = kw["env"]
    empty = env["HOME"]
    assert env["GIT_TERMINAL_PROMPT"] == "0"
    assert env["GIT_CONFIG_NOSYSTEM"] == "1"
    assert env["GIT_CONFIG_GLOBAL"] == os.path.join(empty, "gitconfig")
    assert env["GIT_CONFIG_SYSTEM"] == os.path.join(empty, "gitconfig-system")
    assert "GIT_ASKPASS" not in env and "SSH_ASKPASS" not in env
    assert argv[:5] == ["git", "-c", "credential.helper=", "-c", "core.askPass="]
