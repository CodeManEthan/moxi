"""The own-pane-keys guard: refuse a shell command that types into the session's own pane.

Keys an agent sends to the pane its own session runs in read as typed by the person at
that terminal. The guard reads a shell call's command text with turns' shell reader, as
the kill guard does (substitutions and text handed to another shell included), and looks
for the three forms that put keys or text into a pane:

- tmux's `send-keys` (`send`) and `paste-buffer` (`pasteb`), under any prefix tmux takes
  for them, in any command of a `\\;` sequence;
- WezTerm's `wezterm cli send-text`.

A form aimed at the session's own pane is refused with the reason; one aimed at another
pane runs. The session's own pane is the one its environment names: `TMUX_PANE` on the
server `TMUX` names, and `WEZTERM_PANE`. A session whose environment names no pane of a
kind has no own pane of that kind, and every command of that kind runs.

- tmux: the target is the form's `-t`, or tmux's default when it has none. tmux itself
  resolves it (`PaneView.tmux_pane`, one read that changes nothing), on the server the
  command names with `-L` or `-S`, else the session's own, with the session's `TMUX` and
  `TMUX_PANE`, so a relative target (`{last}`, `!`, a session's name) and the default
  (the active pane of the session's current window) read as they would when the command
  runs. A target tmux does not find, or a server that is not running, sends no keys, and
  the command runs.
- WezTerm: the target is `--pane-id`, or `WEZTERM_PANE` when the form has none, compared
  as a number.

A target or a socket fed at run time (a variable, a substitution) can't be checked and is
refused, as is a lookup that does not finish.

The guard is on in every session with no setting: its `sessions` function, `runs`, says
yes unless `ALLOWED_KEY`, false as shipped, reads true. A config that does not read
leaves it on. It is not carried into a Claude Code cloud session (`cloud_carried`).

It does not see a script file that makes the call, a tmux command run by tmux itself
(`run-shell`, `if-shell`, a key binding), another multiplexer, or a program that reaches
a pane some other way.

Tests replace `PaneView` with a table; the decision code starts no process itself.
"""

from __future__ import annotations

import os
import re
import subprocess
import sys
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace

from . import OWN_PANE_KEYS_COMMAND_WORDS
from .kill import SCRIPT_DEPTH, _args, _base, _command_words, _runtime_variable, _subs
from .shell import ShellWord, call_dialects, read_shell, shell_scripts

#: The guard's id in a table, and its name.
GUARD_ID = "turns.own-pane-keys"
NAME = "own-pane-keys"
#: turns' setting that turns the guard off when it reads true.
ALLOWED_KEY = "guards.own_pane_keys_allowed"
#: What the classifier found wrong with a form before any lookup.
RUNTIME_TARGET = "a pane target fed at run time, which can't be checked"
#: Why a lookup gave no answer.
LOOKUP_FAILED = "the guard could not check which pane the keys reach"

_LOOKUP_TIMEOUT_S = 1.5
#: tmux's commands that put keys or text into a pane, each with the shortest prefix tmux
#: takes for it and its alias.
_TMUX_FORMS = (("send-keys", 6, "send"), ("paste-buffer", 2, "pasteb"))
#: tmux's own options that take a value, before its command.
_TMUX_VALUED = "cfLST"
#: Each form's options that take a value.
_FORM_VALUED = {"send-keys": "cNt", "paste-buffer": "bst"}
#: WezTerm's options that take a value, before `cli` and between `cli` and its command.
_WEZTERM_VALUED = frozenset({"--config", "--config-file", "--class", "--unix-socket"})
_CMD_VARIABLE = re.compile(r"(?:%[^%]+%|![^!]+!)")
_PANE_FORMAT = "#{socket_path}\t#{pane_id}"
_TAIL = ("Keys typed into this pane read as the person's. To type into another pane, "
         "name it by itself, as tmux or WezTerm lists it.")


@dataclass(frozen=True)
class KeysAction:
    """One command that types into a pane, as its text gives it.

    `program` is `tmux` or `wezterm` and `verb` the form's full name. `target` is the pane
    target as written, "" when the form names none. `socket_kind` and `socket` are tmux's
    `-L` or `-S` and its value, "" for the default server. `refusal` is set when the
    target or the socket can't be read from the text.
    """

    program: str
    verb: str
    target: str = ""
    socket_kind: str = ""
    socket: str = ""
    refusal: str | None = None


class PaneLookupError(RuntimeError):
    """A pane lookup ran but did not produce a trustworthy answer."""


class PaneView:
    """Read-only multiplexer facts. Tests replace the lookup with table data."""

    def tmux_pane(self, socket_kind: str, socket: str, target: str,
                  env: Mapping[str, str]) -> tuple[str, str] | None:
        """The pane tmux resolves `target` to, as `(socket path, pane id)`, read by a
        tmux started with `env`; `target` "" is tmux's default. None when tmux is absent,
        its server is not running, or it finds no such pane.

        `display-message` alone answers for a target that does not exist with the pane it
        falls back to, so a `capture-pane` of one line goes first: it refuses such a
        target as `send-keys` and `paste-buffer` do, and ends the sequence there."""
        argv = ["tmux"]
        if socket_kind and socket:
            argv.extend((socket_kind, socket))
        aim = ("-t", target) if target else ()
        argv.extend(("capture-pane", "-p", "-S", "0", "-E", "0", *aim, ";",
                     "display-message", "-p", *aim, _PANE_FORMAT))
        try:
            ran = subprocess.run(
                argv, capture_output=True, text=True, timeout=_LOOKUP_TIMEOUT_S,
                check=False, env=dict(env),
            )
        except FileNotFoundError:
            return None
        except (OSError, subprocess.TimeoutExpired) as exc:
            raise PaneLookupError("the tmux lookup could not finish") from exc
        if ran.returncode:
            if _no_such_pane(ran.stderr):
                return None
            raise PaneLookupError("the tmux lookup could not finish")
        lines = ran.stdout.splitlines()
        socket_path, tab, pane_id = (lines[-1] if lines else "").partition("\t")
        if not tab or not pane_id.startswith("%"):
            raise PaneLookupError("the tmux lookup returned an unreadable pane")
        return socket_path, pane_id


def runs(env: Mapping[str, str]) -> bool:
    """The guard's `sessions` function: whether the guard runs in the session whose
    environment is `env`. True unless `ALLOWED_KEY` reads true; a config that does not
    read leaves the guard on."""
    from moxi import config as moxi_config

    from .. import config

    try:
        return not bool(config.load(env)[ALLOWED_KEY])
    except moxi_config.ConfigError:
        return True


def classify(text: object, *, dialect: str = "sh") -> tuple[KeysAction, ...]:
    """Every command in `text` that types into a pane, without reading live state.
    `dialect` is one of turns' shell-reader dialects."""
    out: list[KeysAction] = []
    _read(text, dialect, SCRIPT_DEPTH, out)
    return tuple(out)


def _read(text: object, dialect: str, depth: int, out: list[KeysAction]) -> None:
    shell = read_shell(text, dialect=dialect)
    scripts = shell_scripts(shell, dialect=dialect) if depth > 0 else ()
    for index, command in enumerate(shell.commands):
        words = _command_words(command, dialect)
        if words:
            for action in _command(words):
                if action not in out:
                    out.append(action)
        for sub in _subs(command):
            _read(sub, dialect, depth, out)
        for script in scripts:
            if script.command_index == index:
                _read(script.text, script.dialect, depth - 1, out)


def _command(words: Sequence[ShellWord]) -> list[KeysAction]:
    name = _base(words[0]).lower().removesuffix(".exe")
    if name not in OWN_PANE_KEYS_COMMAND_WORDS:
        return []
    if name == "tmux":
        return _tmux(_args(words[1:]))
    return _wezterm(_args(words[1:]))


def _runtime(word: ShellWord) -> bool:
    return word.is_sub or bool(word.subs) or _runtime_variable(word) \
        or _CMD_VARIABLE.search(word.text) is not None


# -- tmux --------------------------------------------------------------------------------

def _tmux(args: list[ShellWord]) -> list[KeysAction]:
    """The typing forms of one tmux command line: its own options, then each command of
    its `;` sequence."""
    at, options = _short_options(args, 0, _TMUX_VALUED)
    socket_kind, socket = "", None
    for letter, value in options:
        if letter in "LS":
            socket_kind, socket = f"-{letter}", value
    out: list[KeysAction] = []
    for segment in _tmux_sequence(args[at:]):
        verb = _tmux_form(segment[0].text) if segment else None
        if verb is None:
            continue
        if socket is not None and _runtime(socket):
            out.append(KeysAction("tmux", verb, refusal=RUNTIME_TARGET))
            continue
        _, form_options = _short_options(segment, 1, _FORM_VALUED[verb])
        target = next((value for letter, value in form_options if letter == "t"), None)
        if target is not None and _runtime(target):
            out.append(KeysAction("tmux", verb, refusal=RUNTIME_TARGET))
            continue
        out.append(KeysAction(
            "tmux", verb, target.text if target is not None else "",
            socket_kind if socket is not None else "",
            socket.text if socket is not None else "",
        ))
    return out


def _tmux_form(text: str) -> str | None:
    """The typing form `text` names as tmux reads a command's name, or None."""
    name = text.lower()
    for verb, shortest, alias in _TMUX_FORMS:
        if name == alias or len(name) >= shortest and verb.startswith(name):
            return verb
    return None


def _tmux_sequence(words: Sequence[ShellWord]) -> list[list[ShellWord]]:
    """`words` split into tmux's commands: at a word that is `;`, and after a word that
    ends with one, as tmux splits its arguments."""
    out: list[list[ShellWord]] = [[]]
    for word in words:
        text = word.text
        if text == ";":
            out.append([])
        elif text.endswith(";") and not text.endswith("\\;"):
            out[-1].append(replace(word, text=text[:-1]))
            out.append([])
        else:
            out[-1].append(word)
    return out


def _short_options(words: Sequence[ShellWord], start: int, valued: str,
                   ) -> tuple[int, list[tuple[str, ShellWord]]]:
    """The single-letter options from `words[start]` on, read as getopt reads them: where
    they end, and each option in `valued` with its value. An option whose value is
    missing gets an empty word."""
    found: list[tuple[str, ShellWord]] = []
    i = start
    while i < len(words):
        word = words[i]
        text = word.text
        if text == "--":
            return i + 1, found
        if len(text) < 2 or not text.startswith("-") or word.is_sub:
            break
        i += 1
        for at, letter in enumerate(text[1:], 1):
            if letter not in valued:
                continue
            if at + 1 < len(text):
                found.append((letter, replace(word, text=text[at + 1:])))
            elif i < len(words):
                found.append((letter, words[i]))
                i += 1
            else:
                found.append((letter, replace(word, text="")))
            break
    return i, found


# -- WezTerm -----------------------------------------------------------------------------

def _wezterm(args: list[ShellWord]) -> list[KeysAction]:
    """The `send-text` of one `wezterm cli` command line, if it is one."""
    at = _past_long_options(args, 0)
    if at >= len(args) or args[at].text.lower() != "cli":
        return []
    at = _past_long_options(args, at + 1)
    if at >= len(args) or args[at].text.lower() != "send-text":
        return []
    target: ShellWord | None = None
    rest = args[at + 1:]
    for i, word in enumerate(rest):
        if word.text == "--":
            break
        if word.text == "--pane-id":
            target = rest[i + 1] if i + 1 < len(rest) else replace(word, text="")
            break
        if word.text.startswith("--pane-id="):
            target = replace(word, text=word.text.removeprefix("--pane-id="))
            break
    if target is not None and _runtime(target):
        return [KeysAction("wezterm", "send-text", refusal=RUNTIME_TARGET)]
    return [KeysAction("wezterm", "send-text", target.text if target is not None else "")]


def _past_long_options(words: Sequence[ShellWord], start: int) -> int:
    i = start
    while i < len(words) and words[i].text.startswith("-"):
        i += 2 if words[i].text in _WEZTERM_VALUED else 1
    return i


# -- the guard's composed decision -------------------------------------------------------

def judge(call: object):
    """Judge one shell call with a live, read-only pane view."""
    from . import Deny

    reason = decide(call)
    return None if reason is None else Deny(reason)


def decide(call: object, *, view: PaneView | None = None,
           system: str | None = None) -> str | None:
    """Return the guard's refusal for `call`, or None. `view` is the injection seam for
    tests; `system` is `sys.platform`'s form, this machine's when None."""
    tool_input = getattr(call, "input", None)
    text = tool_input.get("command") if hasattr(tool_input, "get") else None
    if not isinstance(text, str):
        return None
    actions: list[KeysAction] = []
    for dialect in call_dialects(call, system or sys.platform):
        for action in classify(text, dialect=dialect):
            if action not in actions:
                actions.append(action)
    if not actions:
        return None
    env = getattr(call, "env", None)
    env = env if isinstance(env, Mapping) and env else os.environ
    for action in actions:
        if action.program == "tmux":
            reason = _tmux_refusal(action, env, view)
        else:
            reason = _wezterm_refusal(action, env)
        if reason is not None:
            return reason
    return None


def _tmux_refusal(action: KeysAction, env: Mapping[str, str],
                  view: PaneView | None) -> str | None:
    own_pane = env.get("TMUX_PANE", "")
    own_socket = env.get("TMUX", "").split(",", 1)[0]
    if not own_pane or not own_socket:
        return None
    if action.refusal is not None:
        return _refusal(f"`tmux {action.verb}` names {action.refusal}")
    try:
        found = (view or PaneView()).tmux_pane(
            action.socket_kind, action.socket, action.target, env)
    except PaneLookupError as exc:
        return _refusal(f"`tmux {action.verb}` was refused because {LOOKUP_FAILED}: {exc}")
    if found is None:
        return None
    socket_path, pane_id = found
    if pane_id != own_pane or not _same_file(socket_path, own_socket):
        return None
    return _refusal(f"`tmux {action.verb}` would type into this session's own pane "
                    f"({own_pane})")


def _wezterm_refusal(action: KeysAction, env: Mapping[str, str]) -> str | None:
    own_pane = env.get("WEZTERM_PANE", "").strip()
    if not own_pane:
        return None
    if action.refusal is not None:
        return _refusal(f"`wezterm cli {action.verb}` names {action.refusal}")
    target = action.target.strip() or own_pane
    if target != own_pane and not _same_number(target, own_pane):
        return None
    return _refusal(f"`wezterm cli {action.verb}` would type into this session's own "
                    f"pane ({own_pane})")


def _same_number(one: str, other: str) -> bool:
    try:
        return int(one) == int(other)
    except ValueError:
        return False


def _same_file(one: str, other: str) -> bool:
    if one == other:
        return True
    try:
        return os.path.samefile(one, other)
    except OSError:
        return False


def _no_such_pane(text: str) -> bool:
    lower = text.lower()
    return any(phrase in lower for phrase in (
        "can't find", "error connecting to", "failed to connect", "no current",
        "no marked target", "no mouse target", "no server running",
    ))


def _refusal(what: str) -> str:
    return f"Refused before it ran (turns own-pane-keys guard): {what}. {_TAIL}"


__all__ = [
    "ALLOWED_KEY",
    "GUARD_ID",
    "KeysAction",
    "LOOKUP_FAILED",
    "NAME",
    "PaneLookupError",
    "PaneView",
    "RUNTIME_TARGET",
    "classify",
    "decide",
    "judge",
    "runs",
]
