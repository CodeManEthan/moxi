"""turns' guards in a Claude Code cloud session: what the plain check
(`moxi-turns-ping --guards-only --harness claude`) needs beside the guards themselves.

**The environment.** The check starts with an environment of its own: `HOME`, `PATH` and
the variables that say where Moxi's and Claude's folders are, as they were when the hook
was placed (`FOLDER_ENV`). It reads turns' config by that. Its guards see the session's
environment (`judge_env`), with only the folders kept as placed, so a guard sees what it
sees at home, and no variable of the session points the check at another config.

**The seal.** `sealed` says whether the guards loaded now are the ones the cloud setup
script wrote down. The check allows a call only while it holds."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass

#: Set to `true` by Claude Code in a cloud session.
REMOTE_ENV = "CLAUDE_CODE_REMOTE"
#: The variables that say where the home, Moxi's and Claude's folders are.
FOLDER_ENV = ("CLAUDE_CONFIG_DIR", "HOME", "MOXI_HOME", "XDG_CACHE_HOME",
              "XDG_CONFIG_HOME", "XDG_DATA_HOME", "XDG_RUNTIME_DIR", "XDG_STATE_HOME")


def is_remote(env: Mapping[str, str]) -> bool:
    """Whether `env` is a Claude Code cloud session's."""
    return env.get(REMOTE_ENV) == "true"


def names_folder(name: str) -> bool:
    """Whether the variable `name` moves a folder the check reads: one of `FOLDER_ENV`,
    or one module's own (`MOXI_<MODULE>_CONFIG_HOME` and its like)."""
    from moxi.paths import LOCATORS

    return name in FOLDER_ENV or (name.startswith("MOXI_")
                                  and name.endswith(tuple(f"_{s}" for s in LOCATORS)))


def judge_env(session: Mapping[str, str], placed: Mapping[str, str]) -> dict[str, str]:
    """The environment the guards see: the session's, its folders as `placed` has them."""
    return {**{k: v for k, v in session.items() if not names_folder(k)},
            **{k: v for k, v in placed.items() if k in FOLDER_ENV}}


@dataclass(frozen=True)
class Sealed:
    """Whether the guards that are loaded are the ones written down, and why not."""

    ok: bool
    why: str = ""


def sealed(runner, *, env: Mapping[str, str]) -> Sealed:
    """Whether the guards `runner` loaded match the seal in `env`'s folders."""
    return Sealed(ok=False, why="there is no seal")


__all__ = [
    "FOLDER_ENV",
    "REMOTE_ENV",
    "Sealed",
    "is_remote",
    "judge_env",
    "names_folder",
    "sealed",
]
