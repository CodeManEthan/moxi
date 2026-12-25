"""Identity = (name, scope).

A scope is `global` unless the launch names a project scope, which it does only to keep
apart two agents of one name in different projects. A bare name is the global identity,
typed or read back from the record. The project key (git-root basename of the
cwd, overridable by `MOXI_COMMS_PROJECT` / `--project`) is the session's project, not
its scope.
"""

from __future__ import annotations

from .constants import PROJECT_ENV

import os
import re
from pathlib import Path

GLOBAL = "global"
AUTO_NAME_RE = re.compile(r"^agent-\d+$")
NAME_RE = re.compile(r"^[A-Za-z0-9._-]+$")
#: The operator's identity, a name the daemon keeps for the operator.
OPERATOR_NAME = "operator"
#: The seconds git gets to name the project's folder.
PROJECT_READ_S = 5.0
#: The word a bind gives to ask the daemon for an `agent-N` name; it names no one.
AUTO_WORD = "auto"


def project_key(cwd: str | Path | None = None, env=None) -> str | None:
    """git-root basename of cwd; MOXI_COMMS_PROJECT wins; `global` when git names no
    work tree there; None when git gave no answer, so the project isn't known. A session
    launched then carries no `MOXI_COMMS_PROJECT`, and what runs in it asks git again.

    The core's call closes git's stdin: a caller's own stdin can be a pipe one of its
    threads reads (the page server's lifeline), and on Windows a child that shares it
    never comes back."""
    env = env if env is not None else os.environ
    if override := env.get(PROJECT_ENV):
        return override
    from moxi import git

    start = Path(cwd) if cwd is not None else Path.cwd()
    answer = git.run(start, "rev-parse", "--show-toplevel", timeout_s=PROJECT_READ_S,
                     grace_s=0)
    if not answer.answered:
        return None
    top = answer.shown.strip() if answer.ok else ""
    return Path(top).name if top else GLOBAL


def qualify(name: str, scope: str) -> str:
    """Qualified form. Global identities render bare (`agent-7`, `herald`)."""
    return name if scope == GLOBAL else f"{name}@{scope}"


def split_tag(tag: str) -> tuple[str, str | None]:
    """`main@proj-b` -> ('main', 'proj-b'); `main` -> ('main', None), the global main."""
    name, sep, scope = tag.partition("@")
    return (name, scope if sep else None)


def is_auto_name(name: str) -> bool:
    return AUTO_NAME_RE.match(name) is not None


def identity_of(tag: str) -> str:
    """The one identity a tag names, as `qualify` spells it. There is no point of view:
    the tag alone decides. `x@S` (S not global) is x@S; `x` and `x@global` are the global x, spelled `x`;
    `agent-N`, however spelled, is the ephemeral `agent-N`. Nothing else is consulted:
    not the sender's scope, the author's, the reader's, a claim's or the working
    directory's."""
    name, scope = split_tag(tag)
    if is_auto_name(name):
        return name
    return qualify(name, scope or GLOBAL)


def tag_matches(tag: str, identity: str) -> bool:
    """Does `tag` name `identity` (qualified)? True only when the identity the tag names
    by the one rule (`identity_of`) is `identity`: a bare tag never matches `x@S`, and
    `x@S` never matches the global x. The daemon matches its sent index with it, and the
    verbs match the record with it, with no daemon call."""
    return identity_of(tag) == identity


def tag_matches_address(tag: str, identity: str, *, operator: bool) -> bool:
    """Does `tag` name `identity`, including the operator address rule?

    An operator name is also addressed by a tag naming `operator`. Other identities
    keep the exact `tag_matches` rule.
    """
    return tag_matches(tag, identity) or (operator and identity_of(tag) == OPERATOR_NAME)
