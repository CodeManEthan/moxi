"""GitHub repo names: the `owner/name` form a repo is named by, and the `owner/name` a
git remote names.

    is_repo(value)                          True for a GitHub `owner/name`
    repo_of_remote(url, *, resolve_alias)   the `owner/name` a remote names, or None

A remote names a GitHub repo when it is one of these forms, with or without `.git` at
the end:

- `https://github.com/<owner>/<name>` (a user name in it is allowed);
- `ssh://[user@]github.com[:port]/<owner>/<name>`;
- `[user@]github.com:<owner>/<name>`, the short SSH form;
- either SSH form with `ssh.github.com`, GitHub's SSH host on port 443, for `github.com`;
- either SSH form with a host alias from your SSH config, when `ssh -G <alias>` says its
  `hostname` is `github.com` or `ssh.github.com` (with `resolve_alias`). Without `ssh`
  on PATH, or when it doesn't answer within 3 seconds, the alias names none;
- in a cloud session, the local git proxy's form,
  `http://<user>@127.0.0.1:<port>/git/<owner>/<name>` (or `localhost`).

Any other remote names no GitHub repo.
"""

from __future__ import annotations

import re
import shutil
import subprocess
from urllib.parse import urlsplit

#: How a repo value is written, for refusals.
FORM = "owner/name"
#: GitHub's host.
HOST = "github.com"
#: The hosts an SSH remote reaches GitHub by: its own, and its SSH host on port 443.
_SSH_HOSTS = (HOST, "ssh.github.com")

_OWNER = r"[A-Za-z0-9](?:[A-Za-z0-9-]{0,38})"
_NAME = r"[A-Za-z0-9._-]{1,100}"
_REPO = re.compile(rf"({_OWNER})/({_NAME})")
_SCP = re.compile(r"(?:[^@/:\s]+@)?([^@/:\s]+):(?!/)(.+)")
_PROXY_HOSTS = ("127.0.0.1", "localhost")
#: How long `ssh -G` may take to name an alias's host, in seconds.
_ALIAS_TIMEOUT_S = 3.0


def is_repo(value: object) -> bool:
    """True when `value` is a GitHub `owner/name`."""
    return isinstance(value, str) and _repo(value) is not None


def _repo(path: str) -> str | None:
    path = path.strip("/")
    if path.endswith(".git"):
        path = path[:-4]
    found = _REPO.fullmatch(path)
    if found is None or found.group(2) in (".", ".."):
        return None
    return path


def repo_of_remote(url: str, *, resolve_alias: bool = False) -> str | None:
    """The `owner/name` remote `url` names (see the module's docs), or None."""
    url = url.strip()
    if "://" in url:
        try:
            parts = urlsplit(url)
            host = (parts.hostname or "").lower()
        except ValueError:
            return None
        if parts.scheme in ("http", "https") and host in _PROXY_HOSTS:
            path = parts.path
            return _repo(path[len("/git/"):]) if path.startswith("/git/") else None
        if parts.scheme == "https" and host == HOST:
            return _repo(parts.path)
        if parts.scheme in ("ssh", "git+ssh"):
            if host in _SSH_HOSTS or (resolve_alias and _alias_is_github(host)):
                return _repo(parts.path)
        return None
    found = _SCP.fullmatch(url)
    if found is None:
        return None
    host = found.group(1).lower()
    if host in _SSH_HOSTS or (resolve_alias and _alias_is_github(host)):
        return _repo(found.group(2))
    return None


def _alias_is_github(host: str) -> bool:
    """True when `ssh -G host` says the alias's hostname is one of GitHub's SSH hosts."""
    if not host or host.startswith("-") or shutil.which("ssh") is None:
        return False
    from . import proc

    try:
        done = proc.run(["ssh", "-G", host], timeout_s=_ALIAS_TIMEOUT_S)
    except (OSError, subprocess.TimeoutExpired):
        return False
    if done.returncode != 0:
        return False
    for line in done.stdout.decode("utf-8", "replace").splitlines():
        key, _, value = line.partition(" ")
        if key.lower() == "hostname":
            return value.strip().lower() in _SSH_HOSTS
    return False


__all__ = ["FORM", "HOST", "is_repo", "repo_of_remote"]
