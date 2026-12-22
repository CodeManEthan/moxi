"""turns' `SETUP` and `TEARDOWN`: a step per harness, each in its own module.

`setup()` runs, in order:

1. Claude's step (`claude_setup.setup`): the placed plugin copy, its `endpoint.json`
   and the user-scope plugins.
2. Codex's step (`codex_user.place`): turns' guards hook and its trust in the user's
   Codex config, so every Codex run on the machine is judged. Setup then runs the written
   command through that shell and fails the step when the ping does not answer. The step
   also brings the terminal-shell line there in line with the removal guard
   (`codex_user.follow_guard`).
3. OpenCode's step (`opencode_plugin.place`): turns' guards plugin and its settings file
   in the user's OpenCode plugin folder, so every OpenCode run on the machine is judged.
4. Pi's step (`pi_setup.place`): turns' extension and its settings file in Pi's global
   extensions folder, so every Pi run on the machine loads turns' guards.
5. Grok's step (`grok_user.place`): turns' hook file and the script it runs in Grok's
   hooks folder, so every Grok run on the machine is judged. Setup then runs the script as
   Grok would and fails the step when it doesn't end with 0. It runs where Grok is
   installed or a file of turns' is there already, and makes no Grok folder.

Each step is skipped, with one line, when its harness isn't installed here (Claude Code's
when `claude` isn't on PATH, Codex's when `codex_user.installed` says no, OpenCode's when
`opencode_plugin.installed` says no, Pi's when `pi_setup.installed` says no, Grok's when
`grok_user.installed` says no and no file of turns' is there, or Grok's folder isn't there
yet), and writes nothing then: run `moxi install turns` again once that harness is
installed. Each step runs whatever the one before it did, and
`setup()` returns 1 when any failed.

`on_install` is turns' `moxi.installs` listener: after turns' own install questions it
brings that line in line again, since the answer may have turned the guard on or off.

`teardown()` takes the cloud hook and its seal out of Claude Code's user settings
(`claude_cloud.disable`), turns' hook and its terminal-shell line out of the user's Codex config, its
plugin out of the user's OpenCode plugin folder, its extension out of Pi's extensions folder
and its hook file, script and record out of Grok's hooks folder and turns' state, whether
or not that harness is still installed, then runs
Claude's teardown, which removes the marketplace and every placement of turns'. A step
that fails stops the uninstall.
"""

from __future__ import annotations

import sys

from . import claude_setup, codex_user, grok_user, opencode_plugin, pi_setup


#: The terminal-shell lines setup printed, so the listener of the same install says none of
#: them twice.
_said: set[str] = set()


def setup() -> int:
    """turns' `SETUP`. Safe to repeat. Prints what it did; returns 0, or 1 when a step
    failed."""
    failed = claude_setup.setup() != 0
    failed = _codex_step() or failed
    failed = _opencode_step() or failed
    failed = _pi_step() or failed
    failed = _grok_step() or failed
    return 1 if failed else 0


def _codex_step() -> bool:
    """Codex's step; True when it failed."""
    failed = _hook_step()
    _said.clear()
    try:
        lines = codex_user.follow_guard()
    except (codex_user.CodexConfigError, OSError, LookupError) as exc:
        if not codex_user.installed():
            return failed
        print(f"turns: cannot bring the Codex config in line with the removal guard: {exc}. "
              "Fix that and run moxi install turns again", file=sys.stderr)
        return True
    for line in lines:
        print(f"turns: {line}")
        _said.add(line)
    return failed


def on_install(module: str, found=None) -> None:
    """Bring the user's Codex config in line with the removal guard once turns' install
    questions are answered. Does nothing for another module's install. Raises
    `CodexConfigError` or `OSError` when it can't, which fails the install with the
    reason; with no Codex installed it says and fails nothing then, as setup does."""
    if module != "turns":
        return
    try:
        lines = codex_user.follow_guard()
    except LookupError:
        return          # no home folder: setup has said so
    except (codex_user.CodexConfigError, OSError):
        if not codex_user.installed():
            return
        raise
    for line in lines:
        if line not in _said:
            print(f"turns: {line}")


def on_uninstall(module: str) -> None:
    """Nothing to do: `teardown` takes the line out."""


def _hook_step() -> bool:
    """The guards hook in the user's Codex config; True when it failed."""
    if not codex_user.installed():
        print(f"turns: {codex_user.SKIPPED}")
        return False
    try:
        print(f"turns: {codex_user.place()}")
    except (codex_user.CodexConfigError, OSError, LookupError) as exc:
        print(f"turns: cannot place the Codex guards hook: {exc}. Codex runs every call "
              "unguarded until it is placed; fix that and run moxi install turns again",
              file=sys.stderr)
        return True
    ok, said = codex_user.run_check()
    if not ok:
        print(f"turns: the Codex guards hook is written but doesn't run: {said}. Codex "
              "runs every call the hook names unguarded until it does; fix that and run "
              "moxi install turns again", file=sys.stderr)
        return True
    print(f"turns: {said}")
    return False


def _opencode_step() -> bool:
    """OpenCode's step; True when it failed."""
    if not opencode_plugin.installed():
        print(f"turns: {opencode_plugin.SKIPPED}")
        return False
    try:
        print(f"turns: {opencode_plugin.place()}")
    except (OSError, LookupError) as exc:
        print(f"turns: cannot place the OpenCode guards plugin: {exc}. OpenCode runs every "
              "call unguarded until it is placed; fix that and run moxi install turns again",
              file=sys.stderr)
        return True
    return False


def _pi_step() -> bool:
    """Pi's step; True when it failed."""
    if not pi_setup.installed():
        print(f"turns: {pi_setup.SKIPPED}")
        return False
    try:
        print(f"turns: {pi_setup.place()}")
    except (OSError, LookupError, claude_setup.SetupError) as exc:
        print(f"turns: cannot place the Pi extension: {exc}. Until it is placed, a Pi run "
              "you start by hand runs unguarded (a Moxi launch still loads the extension "
              "with -e); fix that and run moxi install turns again", file=sys.stderr)
        return True
    return False


def _grok_step() -> bool:
    """Grok's step; True when it failed."""
    if not grok_user.installed() and not grok_user.placed_any():
        print(f"turns: {grok_user.SKIPPED}")
        return False
    try:
        base = grok_user.grok_dir()
        if not base.is_dir():
            print(f"turns: no Grok guards hook placed: Grok's folder {base} isn't there "
                  "yet, so Grok runs every call unguarded. Run grok once, then moxi install "
                  "turns again to place it.")
            return False
        print(f"turns: {grok_user.place()}")
    except (grok_user.GrokHookError, OSError, LookupError) as exc:
        print(f"turns: cannot place the Grok guards hook: {exc}. Grok runs every call "
              "unguarded until it is placed; fix that and run moxi install turns again",
              file=sys.stderr)
        return True
    ok, said = grok_user.run_check()
    if not ok:
        print(f"turns: the Grok guards hook is written but doesn't run: {said}. Fix that "
              "and run moxi install turns again", file=sys.stderr)
        return True
    print(f"turns: {said}")
    return False


def teardown() -> int:
    """turns' `TEARDOWN`. Returns 0, or 1 when a step failed, which stops the uninstall."""
    from . import claude_cloud

    try:
        for line in claude_cloud.disable():
            print(f"turns: {line}")
    except claude_cloud.CloudHookError as exc:
        print(f"turns: cannot remove the cloud hook: {exc}. Fix that and uninstall again, "
              "or uninstall without it: moxi uninstall turns --skip-teardown",
              file=sys.stderr)
        return 1
    try:
        for line in (*codex_user.remove(), *codex_user.take_switches()):
            print(f"turns: {line}")
    except (codex_user.CodexConfigError, OSError, LookupError) as exc:
        print(f"turns: cannot take turns out of the Codex config: {exc}. Fix that and uninstall "
              "again, or uninstall without it: moxi uninstall turns --skip-teardown",
              file=sys.stderr)
        return 1
    try:
        for line in opencode_plugin.remove():
            print(f"turns: {line}")
    except OSError as exc:
        print(f"turns: cannot remove the OpenCode guards plugin: {exc}. Fix that and "
              "uninstall again, or uninstall without it: moxi uninstall turns --skip-teardown",
              file=sys.stderr)
        return 1
    try:
        for line in pi_setup.remove():
            print(f"turns: {line}")
    except OSError as exc:
        print(f"turns: cannot remove the Pi extension: {exc}. Fix that and uninstall again, "
              "or uninstall without it: moxi uninstall turns --skip-teardown",
              file=sys.stderr)
        return 1
    try:
        for line in grok_user.remove():
            print(f"turns: {line}")
    except OSError as exc:
        print(f"turns: cannot remove the Grok guards hook: {exc}. Fix that and uninstall "
              "again, or uninstall without it: moxi uninstall turns --skip-teardown, then "
              f"delete {_grok_hook_file()}", file=sys.stderr)
        return 1
    return claude_setup.teardown()


def _grok_hook_file() -> str:
    """The Grok hook file to delete by hand, or where it is when its folder can't be
    found."""
    try:
        return str(grok_user.hook_path())
    except LookupError:
        return f"{grok_user.HOOK_FILE} in Grok's hooks folder"


__all__ = ["on_install", "on_uninstall", "setup", "teardown"]
