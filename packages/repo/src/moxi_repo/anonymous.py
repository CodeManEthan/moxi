"""Whether a remote can be read with no credentials, asked in its https form."""

from __future__ import annotations

import os
import re
import subprocess
import tempfile

#: How long asking a remote whether it reads anonymously may take.
READS_ANONYMOUSLY_TIMEOUT_S = 10.0

#: One answer per https form per process: the https form -> True, False or None.
_reads_cache: dict[str, bool | None] = {}

#: A scp-form remote: an optional user, the host, then the path after the colon.
_SCP_FORM = re.compile(r"^(?:[^@\s/]+@)?([A-Za-z0-9._-]+):(?![/\\])(.+)$")
#: Text that means a remote refused an anonymous read or was not found.
_ANONYMOUS_REFUSALS = ("repository not found", "could not read username",
                       "terminal prompts disabled", "authentication failed", "401", "403")


def _https_form(url: str) -> str | None:
    """`url` in its https form, or None when it names no remote host: a local path, a
    `file:` URL or text no form here reads. The userinfo and, for an ssh form, the port
    are dropped, since they are credentials or the ssh port, not the https one."""
    url = url.strip()
    if not url or any(ch.isspace() for ch in url):
        return None
    if "://" in url:
        scheme, rest = url.split("://", 1)
        if scheme.lower() not in ("http", "https", "ssh", "git"):
            return None
        authority, slash, path = rest.partition("/")
        if not slash or not path.strip("/"):
            return None
        host = authority.rsplit("@", 1)[-1]
        if scheme.lower() in ("ssh", "git"):
            host = host.split(":", 1)[0]
        if not host:
            return None
        return f"https://{host}/{path}"
    if url[:1] in ("/", "\\", "~", ".") or re.match(r"^[A-Za-z]:", url):
        return None
    found = _SCP_FORM.match(url)
    if not found:
        return None
    return f"https://{found.group(1)}/{found.group(2).lstrip('/')}"


def reads_anonymously(url: str) -> bool | None:
    """Whether the remote `url` names can be read with no credentials.

    The URL is turned into its https form and asked with `git ls-remote`, with no
    credentials and no user or system git config: the global and system config name
    files in an empty folder that is also the home, and terminal prompts are off. True
    when it reads, False when it is refused for want of credentials or not found, and
    None for anything else, a timeout included. A URL that names no remote host is
    None and asks nothing. One answer is kept per https form per process.
    """
    https = _https_form(url)
    if https is None:
        return None
    if https in _reads_cache:
        return _reads_cache[https]
    answer: bool | None = None
    try:
        with tempfile.TemporaryDirectory(prefix="moxi-repo-anonymous-") as empty:
            env = dict(os.environ)
            for name in ("GIT_CONFIG_COUNT", "GIT_CONFIG_PARAMETERS", "GIT_DIR",
                         "GIT_SSH", "GIT_SSH_COMMAND", "GIT_WORK_TREE"):
                env.pop(name, None)
            env.update({
                "GIT_CONFIG_GLOBAL": os.path.join(empty, "gitconfig"),
                "GIT_CONFIG_NOSYSTEM": "1",
                "GIT_CONFIG_SYSTEM": os.path.join(empty, "gitconfig-system"),
                "GIT_TERMINAL_PROMPT": "0",
                "HOME": empty,
                "USERPROFILE": empty,
                "XDG_CONFIG_HOME": os.path.join(empty, "xdg"),
            })
            env.pop("GIT_ASKPASS", None)
            env.pop("SSH_ASKPASS", None)
            done = subprocess.run(
                ["git", "-c", "credential.helper=", "-c", "core.askPass=",
                 "ls-remote", https],
                capture_output=True, timeout=READS_ANONYMOUSLY_TIMEOUT_S,
                stdin=subprocess.DEVNULL, env=env)
    except (OSError, subprocess.TimeoutExpired):
        answer = None
    else:
        if done.returncode == 0:
            answer = True
        else:
            said = (done.stderr or b"").decode("utf-8", "replace").lower()
            said += (done.stdout or b"").decode("utf-8", "replace").lower()
            answer = False if any(mark in said for mark in _ANONYMOUS_REFUSALS) else None
    _reads_cache[https] = answer
    return answer


__all__ = ["READS_ANONYMOUSLY_TIMEOUT_S", "reads_anonymously"]
