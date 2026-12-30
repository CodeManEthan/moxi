"""A named Grok or Muse launch in its own terminal or a slot.

Such a launch runs behind comms' terminal wrapper (`moxi comms terminal`), which binds
the name and starts turns' terminal host, which starts the tool. The host refuses what it
can't take only after the bind, so the launcher refuses the same cases itself before
anything starts (`refuse`), in the host's words:

1. **System.** Muse on Windows; then either tool on a system it hasn't been tried on
   (`SEEN_ON`).
2. **Sandbox.** A Grok launch with `sandbox_profile` set.
3. **comms and turns.** A comms without the terminal wrapper (`TERMINAL_WRAPPER` in its
   API), or none; a turns without the terminal host's interface (`TURNS_INTERFACE`).
4. **Version.** The tool's `--version`, run as the launch runs it (the catalog's
   `command`), older than `MIN_VERSIONS`, or one that can't be read.

Where the harness's `acp` mode links comms, so the launcher takes a name there, each of
the tool's own refusals adds `or start it with --target acp`.

An unnamed launch, and a named one on another target, meet none of this: the plain
composer refuses those rows as before (`compose.plain.not_carried`).
"""

from __future__ import annotations

import re
import subprocess
import sys
from collections.abc import Callable, Mapping
from typing import Any

from . import catalog

#: The harnesses whose named launch runs in its own terminal behind comms' wrapper.
HARNESSES = ("grok", "muse")
#: The launch targets such a launch runs on.
TARGETS = ("slot", "terminal")
#: The turns interface that offers the terminal host.
TURNS_INTERFACE = 12
#: The oldest version of each tool whose terminal takes agents' messages.
MIN_VERSIONS = {"grok": (1, 0, 92), "muse": (1, 5, 1)}
#: The systems, by `sys.platform`, a named session of each tool was tried on.
SEEN_ON = {"grok": ("linux",), "muse": ("linux",)}
SYSTEM_NAMES = {"darwin": "macOS", "linux": "Linux", "win32": "Windows"}
TITLES = {"grok": "Grok", "muse": "Muse"}
#: How long the tool's `--version` may take, in seconds.
VERSION_WAIT_S = 10.0

OLD = ("{title} {version} can't take agents' messages in its terminal: {least} or newer "
       "is needed. Update {title}, or leave the name out")
NO_VERSION = ("{title}'s version can't be read ({why}), so Moxi can't tell whether its "
              "terminal takes agents' messages: {least} or newer is needed. Update "
              "{title}, or leave the name out")
SANDBOX = ("Grok takes no messages in its terminal with a sandbox profile on. Leave "
           "sandbox_profile out, or leave the name out")
SYSTEM = ("A named {title} session in its own terminal hasn't been tried on {system}, so "
          "Moxi doesn't start one there. Leave the name out")
WINDOWS = ("Muse has no session messages on Windows, so a named Muse session can't run "
           "in its own terminal there. Leave the name out")
NO_WRAPPER = ("a named {title} launch in its own terminal needs comms' terminal wrapper "
              "(moxi comms terminal), which {which}")
NO_TURNS = ("a named {title} launch in its own terminal needs turns' terminal host "
            "(turns' interface {interface}), which this turns doesn't offer ({why})")


class Untried(catalog.Refused):
    """A named launch on a system the tool's terminal wasn't tried on."""

    code = "untried-system"


class SandboxOn(catalog.Refused):
    """A named Grok launch with a sandbox profile."""

    code = "sandbox-on"


class TooOld(catalog.Refused):
    """A tool, comms or turns too old for a named launch in its own terminal."""

    code = "too-old"


def runs_named(harness: object, values: Mapping[str, object]) -> bool:
    """Whether a launch of `harness` with `values` runs behind comms' terminal wrapper: a
    harness of `HARNESSES` with an identity, on a target of `TARGETS`."""
    return (harness in HARNESSES and catalog.is_set(values.get("identity"))
            and str(values.get("target") or "terminal") in TARGETS)


def _words(harness: str, text: str) -> str:
    """`text` as a sentence, with `or start it with --target acp` where the harness's
    `acp` mode links comms."""
    links = catalog.linked(harness, "acp")
    if links is not None and "comms" in links:
        return f"{text}, or start it with --target acp."
    return f"{text}."


def version_of(text: str) -> tuple[int, ...] | None:
    """The first `N.N.N` in `text`, or None."""
    match = re.search(r"(\d+)\.(\d+)\.(\d+)", text)
    return None if match is None else tuple(int(part) for part in match.groups())


def run_version(argv: list[str], env: Mapping[str, str]) -> tuple[int, str]:
    """Run `argv` and give its exit status and output."""
    from moxi import proc

    done = proc.run(argv, timeout_s=VERSION_WAIT_S, env=dict(env))
    out = done.stdout if isinstance(done.stdout, str) else \
        (done.stdout or b"").decode("utf-8", "replace")
    return done.returncode, out or ""


def turns_reason() -> str | None:
    """Why turns doesn't offer the terminal host's interface, or None when it does."""
    from moxi import modules

    if not modules.available("turns"):
        return "turns is not installed"
    found = modules.load("turns", interface=TURNS_INTERFACE)
    return None if found.ok else str(found.reason)


def refuse(harness: str, values: Mapping[str, object], env: Mapping[str, str], *,
           comms: Any, has_comms: bool, platform: str | None = None,
           turns: Callable[[], str | None] | None = None,
           run: Callable[[list[str], Mapping[str, str]], tuple[int, str]] | None = None
           ) -> None:
    """Raise the refusal of a named `harness` launch in its own terminal (the module's
    list, in its order), or return when there is none. `comms` is comms' API, None
    without one; `has_comms` says whether the launch links comms. `platform`, `turns`
    and `run` default to `sys.platform`, `turns_reason` and `run_version`. Only the
    version check starts a process: the catalog's `command` with `--version`, in
    `env`."""
    platform = sys.platform if platform is None else platform
    turns = turns_reason if turns is None else turns
    run = run_version if run is None else run
    title = TITLES[harness]
    if harness == "muse" and platform == "win32":
        raise Untried("identity", _words(harness, WINDOWS), "leave the identity out")
    if platform not in SEEN_ON[harness]:
        raise Untried("identity", _words(harness, SYSTEM.format(
            title=title, system=SYSTEM_NAMES.get(platform, platform))),
            "leave the identity out")
    if harness == "grok" and catalog.is_set(values.get("sandbox_profile")):
        raise SandboxOn("sandbox_profile", _words(harness, SANDBOX),
                        "leave sandbox_profile out, or leave the identity out")
    if not has_comms or comms is None:
        raise TooOld("identity", NO_WRAPPER.format(title=title,
                                                   which="needs moxi-comms installed"),
                     "install moxi-comms, or leave the identity out")
    if not getattr(comms, "TERMINAL_WRAPPER", False):
        raise TooOld("identity", NO_WRAPPER.format(title=title,
                                                   which="this comms does not offer"),
                     "update moxi-comms, or leave the identity out")
    why = turns()
    if why is not None:
        raise TooOld("identity", NO_TURNS.format(title=title, interface=TURNS_INTERFACE,
                                                 why=why),
                     "update moxi-turns, or leave the identity out")
    least = ".".join(map(str, MIN_VERSIONS[harness]))
    command = str(catalog.load(harness).command)
    try:
        status, out = run([command, "--version"], env)
    except (OSError, subprocess.SubprocessError) as exc:
        raise TooOld("identity", _words(harness, NO_VERSION.format(
            title=title, least=least, why=f"`{command} --version` didn't run: {exc}")),
            f"update {title}, or leave the identity out") from None
    version = version_of(out) if status == 0 else None
    if version is None:
        said = " ".join(out.split())[:200] or "nothing"
        raise TooOld("identity", _words(harness, NO_VERSION.format(
            title=title, least=least,
            why=f"`{command} --version` ended {status} and said {said}")),
            f"update {title}, or leave the identity out")
    if version < MIN_VERSIONS[harness]:
        raise TooOld("identity", _words(harness, OLD.format(
            title=title, version=".".join(map(str, version)), least=least)),
            f"update {title}, or leave the identity out")


__all__ = [
    # keep-sorted start
    "HARNESSES",
    "MIN_VERSIONS",
    "SEEN_ON",
    "SandboxOn",
    "TARGETS",
    "TURNS_INTERFACE",
    "TooOld",
    "Untried",
    "refuse",
    "run_version",
    "runs_named",
    "turns_reason",
    "version_of",
    # keep-sorted end
]
