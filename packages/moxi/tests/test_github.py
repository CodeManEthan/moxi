"""`moxi.github`: a repo's `owner/name`, and the one a git remote names, its SSH aliases
included."""

from __future__ import annotations

import os
import shutil
import subprocess

import pytest

from moxi import github, proc


@pytest.mark.parametrize(("url", "repo"), [
    ("https://github.com/acme/api.git", "acme/api"),
    ("https://user@github.com/acme/api", "acme/api"),
    ("https://GitHub.com/acme/api/", "acme/api"),
    ("git@github.com:acme/api.git", "acme/api"),
    ("github.com:acme/api", "acme/api"),
    ("ssh://git@github.com:22/acme/api", "acme/api"),
    ("ssh://github.com/acme/api.git", "acme/api"),
    ("git+ssh://git@github.com/acme/api", "acme/api"),
    ("  git@github.com:acme/api.git\n", "acme/api"),
    ("http://local_proxy@127.0.0.1:41917/git/acme/api", "acme/api"),
    ("http://local_proxy@localhost:41917/git/acme/api.git", "acme/api"),
    ("ssh://git@ssh.github.com:443/acme/api.git", "acme/api"),
    ("ssh://git@SSH.GitHub.com/acme/api", "acme/api"),
    ("git+ssh://git@ssh.github.com:443/acme/api", "acme/api"),
    ("git@ssh.github.com:acme/api.git", "acme/api"),
    ("https://gitlab.com/acme/api", None),
    ("git@gitlab.com:acme/api", None),
    ("/srv/git/api", None),
    ("https://github.com/acme", None),
    ("https://github.com/acme/api/tree", None),
    ("https://ssh.github.com/acme/api", None),
    ("http://github.com/acme/api", None),
    ("http://local_proxy@127.0.0.1:41917/acme/api", None),
    ("http://local_proxy@127.0.0.1:41917/git/acme/..", None),
    ("ssh://git@[::1/acme/api", None),
    ("work-gh:acme/api.git", None),
    ("", None),
])
def test_a_remote_names_its_github_repo(url, repo):
    assert github.repo_of_remote(url) == repo


@pytest.mark.parametrize(("value", "ok"), [
    ("acme/api", True),
    ("acme/api.git", True),
    ("Acme-1/my.repo_2", True),
    ("acme", False),
    ("acme/api/more", False),
    ("-acme/api", False),
    ("acme/..", False),
    ("", False),
    (None, False),
    (42, False),
])
def test_a_repo_is_owner_slash_name(value, ok):
    assert github.is_repo(value) is ok


def test_its_names():
    assert (github.FORM, github.HOST) == ("owner/name", "github.com")
    assert github.__all__ == ["FORM", "HOST", "is_repo", "repo_of_remote"]


class FakeSsh:
    """`ssh` on PATH whose `ssh -G HOST` names the alias's hostname as `hosts` says."""

    def __init__(self, monkeypatch, hosts, *, code=0, raises=None):
        self.hosts, self.code, self.raises = hosts, code, raises
        self.calls = []
        monkeypatch.setattr(shutil, "which",
                            lambda name, *a, **kw: "/bin/ssh" if name == "ssh" else None)
        monkeypatch.setattr(proc, "run", self.run)

    def run(self, argv, *, timeout_s, **kw):
        self.calls.append((list(argv), timeout_s))
        if self.raises is not None:
            raise self.raises
        alias = argv[-1]
        text = f"user git\nhostname {self.hosts.get(alias, alias)}\nport 22\n"
        return subprocess.CompletedProcess(argv, self.code, text.encode(), b"")


@pytest.mark.parametrize(("url", "hostname", "repo"), [
    ("work-gh:acme/api.git", "github.com", "acme/api"),
    ("git@work-gh:acme/api.git", "GitHub.com", "acme/api"),
    ("ssh://git@work-gh/acme/api", "github.com", "acme/api"),
    ("ssh://git@work-gh:2222/acme/api", "github.com", "acme/api"),
    ("work-gh:acme/api.git", "ssh.github.com", "acme/api"),
    ("ssh://git@work-gh:443/acme/api.git", "ssh.github.com", "acme/api"),
    ("work-gh:acme/api.git", "gitlab.com", None),
    ("ssh://git@work-gh/acme/api", "git.example.invalid", None),
])
def test_an_alias_names_the_repo_where_ssh_says_its_host_is_githubs(
        monkeypatch, url, hostname, repo):
    ssh = FakeSsh(monkeypatch, {"work-gh": hostname})
    assert github.repo_of_remote(url, resolve_alias=True) == repo
    assert ssh.calls == [(["ssh", "-G", "work-gh"], 3.0)]


def test_an_alias_is_not_asked_of_ssh_unless_asked_for(monkeypatch):
    ssh = FakeSsh(monkeypatch, {"work-gh": "github.com"})
    assert github.repo_of_remote("work-gh:acme/api.git") is None
    assert github.repo_of_remote("ssh://git@work-gh/acme/api") is None
    assert ssh.calls == []


def test_a_known_host_or_an_https_remote_never_asks_ssh(monkeypatch):
    ssh = FakeSsh(monkeypatch, {})
    for url in ("git@github.com:acme/api.git", "ssh://git@ssh.github.com:443/acme/api",
                "https://github.com/acme/api", "https://work-gh/acme/api"):
        github.repo_of_remote(url, resolve_alias=True)
    assert ssh.calls == []


@pytest.mark.parametrize("url", ["-oProxyCommand=x:acme/api", "ssh://-oProxyCommand=x/a/b"])
def test_a_host_that_reads_as_a_flag_is_never_given_to_ssh(monkeypatch, url):
    ssh = FakeSsh(monkeypatch, {})
    assert github.repo_of_remote(url, resolve_alias=True) is None
    assert ssh.calls == []


def test_without_ssh_an_alias_names_none(monkeypatch):
    monkeypatch.setattr(shutil, "which", lambda name, *a, **kw: None)

    def never(*a, **kw):
        raise AssertionError("ssh was run")

    monkeypatch.setattr(proc, "run", never)
    assert github.repo_of_remote("work-gh:acme/api.git", resolve_alias=True) is None
    assert github.repo_of_remote("git@github.com:acme/api.git",
                                 resolve_alias=True) == "acme/api"


@pytest.mark.parametrize("fault", [
    {"raises": subprocess.TimeoutExpired(["ssh"], 3.0)},
    {"raises": OSError("no such program")},
    {"code": 255},
])
def test_an_ssh_that_fails_or_does_not_answer_names_none(monkeypatch, fault):
    ssh = FakeSsh(monkeypatch, {"work-gh": "github.com"}, **fault)
    assert github.repo_of_remote("work-gh:acme/api.git", resolve_alias=True) is None
    assert [timeout_s for _, timeout_s in ssh.calls] == [3.0]


def test_an_ssh_answer_with_no_hostname_names_none(monkeypatch):
    monkeypatch.setattr(shutil, "which", lambda name, *a, **kw: "/bin/ssh")
    monkeypatch.setattr(proc, "run", lambda argv, **kw: subprocess.CompletedProcess(
        argv, 0, b"user git\nport 22\n", b""))
    assert github.repo_of_remote("work-gh:acme/api.git", resolve_alias=True) is None


@pytest.mark.skipif(os.name == "nt", reason="the stand-in ssh is a shell script")
def test_a_real_process_named_ssh_on_path_is_what_is_asked(tmp_path, monkeypatch):
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    fake = bin_dir / "ssh"
    fake.write_text('#!/bin/sh\n[ "$1" = -G ] || exit 2\n'
                    'case "$2" in gh443) h=ssh.github.com ;; *) h="$2" ;; esac\n'
                    'printf "user git\\nhostname %s\\nport 443\\n" "$h"\n')
    fake.chmod(0o755)
    monkeypatch.setenv("PATH", f"{bin_dir}{os.pathsep}{os.environ.get('PATH', '')}")
    assert github.repo_of_remote("gh443:acme/api.git", resolve_alias=True) == "acme/api"
    assert github.repo_of_remote("ssh://git@gh443/acme/api",
                                 resolve_alias=True) == "acme/api"
    assert github.repo_of_remote("elsewhere:acme/api.git", resolve_alias=True) is None


@pytest.mark.skipif(shutil.which("ssh") is None, reason="no ssh on this machine")
def test_the_systems_own_ssh_is_read_as_it_answers(tmp_path, monkeypatch):
    # `ssh -G` of a name with no Host entry gives that name as its hostname, on every
    # system's OpenSSH, Windows' own included. An empty config file (`-F`) stands in for
    # the person's own, which could name another host for any of these.
    empty = tmp_path / "ssh_config"
    empty.write_text("")
    real = proc.run
    asked = []

    def run(argv, **kw):
        asked.append(list(argv))
        return real([argv[0], "-F", str(empty), *argv[1:]], **kw)

    monkeypatch.setattr(proc, "run", run)
    assert github._alias_is_github("ssh.github.com") is True
    assert github._alias_is_github("github.com") is True
    assert github._alias_is_github("no-such-alias.example.invalid") is False
    assert asked == [["ssh", "-G", host] for host in (
        "ssh.github.com", "github.com", "no-such-alias.example.invalid")]
