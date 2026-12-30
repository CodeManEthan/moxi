"""Check whether a background GitHub CLI command needs a locked desktop keyring."""

from __future__ import annotations

import os
from collections.abc import Iterator, Mapping, Sequence
from contextlib import contextmanager
from contextvars import ContextVar
from functools import cached_property
from pathlib import Path
from urllib.parse import urlsplit

import yaml

from moxi import terminal
from moxi import git as core_git

LOCKED = "the desktop keyring is locked"
UNLOCK = "Unlock the desktop keyring to resume GitHub CI."

GH_CONFIG_DIR_ENV = "GH_CONFIG_DIR"
GH_HOST_ENV = "GH_HOST"
GH_REPO_ENV = "GH_REPO"
GH_TOKEN_ENV = "GH_TOKEN"
GITHUB_TOKEN_ENV = "GITHUB_TOKEN"
GH_ENTERPRISE_TOKEN_ENV = "GH_ENTERPRISE_TOKEN"
GITHUB_ENTERPRISE_TOKEN_ENV = "GITHUB_ENTERPRISE_TOKEN"
_GITHUB = "github.com"


class _Probe:
    @cached_property
    def locked(self) -> bool | None:
        return terminal.desktop_keyring_locked(timeout_s=2.0)


_probe: ContextVar[_Probe | None] = ContextVar("gh_keyring_probe", default=None)


@contextmanager
def group() -> Iterator[None]:
    """Share one lazy probe across a pass or a group of related commands."""
    if _probe.get() is not None:
        yield
        return
    token = _probe.set(_Probe())
    try:
        yield
    finally:
        _probe.reset(token)


def _hosts(env: Mapping[str, str], cwd: str | Path | None) -> dict:
    configured = env.get(GH_CONFIG_DIR_ENV)
    xdg = env.get("XDG_CONFIG_HOME")
    if configured:
        config_dir = Path(configured)
    elif xdg:
        config_dir = Path(xdg) / "gh"
    elif os.name == "nt" and env.get("APPDATA"):
        config_dir = Path(env["APPDATA"]) / "GitHub CLI"
    else:
        home_key = "USERPROFILE" if os.name == "nt" else "HOME"
        config_dir = Path(env.get(home_key) or "") / ".config" / "gh"
    if not config_dir.is_absolute() and cwd is not None:
        config_dir = Path(cwd) / config_dir
    try:
        found = yaml.load((config_dir / "hosts.yml").read_text(encoding="utf-8"),
                          Loader=yaml.BaseLoader)
    except (OSError, UnicodeError, yaml.YAMLError):
        return {}
    return found if isinstance(found, dict) else {}


def _option(argv: Sequence[str], *names: str) -> str:
    for index, word in enumerate(argv):
        key, sep, value = word.partition("=")
        if key in names:
            return value if sep else argv[index + 1] if index + 1 < len(argv) else ""
    return ""


def _token_on_disk(entry: object) -> bool:
    return isinstance(entry, dict) and isinstance(entry.get("oauth_token"), str) and bool(
        entry["oauth_token"].strip())


def _all_users_on_disk(entry: object) -> bool:
    if not _token_on_disk(entry):
        return False
    users = entry.get("users", {})
    return isinstance(users, dict) and all(_token_on_disk(user) for user in users.values())


def _has_env_token(host: str, env: Mapping[str, str]) -> bool:
    if host in (_GITHUB, "github.localhost") or host.endswith(
            (".github.com", ".ghe.com", ".github.localhost")):
        return bool(env.get(GH_TOKEN_ENV) or env.get(GITHUB_TOKEN_ENV))
    return bool(env.get(GH_ENTERPRISE_TOKEN_ENV) or env.get(GITHUB_ENTERPRISE_TOKEN_ENV))


def _url_host(url: str) -> str:
    if "://" in url:
        try:
            return (urlsplit(url).hostname or "").lower()
        except ValueError:
            return ""
    host, sep, _path = url.partition(":")
    return host.rsplit("@", 1)[-1].lower() if sep else ""


def _remote_hosts(cwd, env: Mapping[str, str]) -> set[str]:
    # A local Git read narrows the choice only when the configured hosts disagree.
    read = core_git.run(cwd, "remote", "-v", env=env, timeout_s=2.0)
    if not read.ok:
        return set()
    hosts = {_url_host(parts[1]) for line in read.text.splitlines()
             if len(parts := line.split()) == 3 and parts[2] == "(fetch)"}
    if "ssh.github.com" in hosts:
        hosts.add(_GITHUB)
    return hosts


def _needs_keyring(argv: Sequence[str], env: Mapping[str, str], cwd) -> bool:
    hosts = _hosts(env, cwd)
    hostname = _option(argv, "--hostname")
    if list(argv[1:3]) == ["auth", "status"]:
        # Auth status can enumerate stored accounts even with an environment token;
        # with --active it reads each host's active account alone.
        on_disk = (_token_on_disk if any(word in ("--active", "-a") for word in argv[3:])
                   else _all_users_on_disk)
        if hostname:
            return not on_disk(hosts.get(hostname))
        return not hosts or not all(on_disk(entry) for entry in hosts.values())

    default_host = env.get(GH_HOST_ENV) or (next(iter(hosts)) if len(hosts) == 1 else _GITHUB)
    repo = _option(argv, "--repo", "-R") or env.get(GH_REPO_ENV, "")
    host = hostname
    if not host and argv[1:2] and argv[1] == "api":
        host = default_host
    if not host and repo:
        host = (_url_host(repo) if "://" in repo else
                repo.split("/", 1)[0] if repo.count("/") == 2 else default_host)
    host = host or env.get(GH_HOST_ENV)
    if host:
        candidates = (host.lower(),)
    else:
        # Repo commands without an override can choose any authenticated remote host.
        candidates = (*hosts, _GITHUB) if _has_env_token(_GITHUB, env) else tuple(hosts)
        candidates = candidates or (_GITHUB,)
    needs = {one for one in candidates
             if not (_has_env_token(one, env) or _token_on_disk(hosts.get(one)))}
    if 0 < len(needs) < len(set(candidates)):
        matching = _remote_hosts(cwd, env).intersection(candidates)
        if matching:
            return bool(matching & needs)
    return bool(needs)


def locked(argv: Sequence[str], *, env: Mapping[str, str], cwd=None) -> bool:
    """True when this argv could touch the keyring and the probe confirms it is locked."""
    if Path(argv[0]).name.lower() not in ("gh", "gh.exe"):
        return False
    if not _needs_keyring(argv, env, cwd):
        return False
    probe = _probe.get()
    if probe is None:
        probe = _Probe()
    return probe.locked is True
