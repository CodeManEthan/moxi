"""Read shell text for process kills without consulting the process table.

``classify`` walks turns' shell reader output, including substitutions and text handed
to another shell.  It returns the literal pids, process groups, and pattern queries a
process checker can resolve.  It also identifies commands that must be refused from
their shape alone and targets whose value will not exist until the command runs.

The classifier does not send a signal, inspect a process, or decide whether a resolved
process belongs to the caller.
"""

from __future__ import annotations

import platform
import re
import sys
from collections.abc import Iterable, Iterator, Sequence
from dataclasses import dataclass, replace
from urllib.parse import urlsplit

from . import KILL_COMMAND_WORDS
from .shell import ShellCommand, ShellWord, command_word_index, read_shell, shell_scripts

SESSION_ENDING = "session-ending verb"
RUNTIME_PID = "a pid fed at run time, which can't be checked"
GIT_BASH_PID = "a Git Bash pid on Windows"
RUNTIME_STOP = "a stop target fed at run time, which can't be checked"

WINDOWS = "win32"
SCRIPT_DEPTH = 3

_PID = re.compile(r"[0-9]+")
_GROUP = re.compile(r"-[0-9]+")
_VARIABLE = re.compile(r"\$(?:[A-Za-z_][A-Za-z0-9_]*|\{[A-Za-z_][A-Za-z0-9_]*\})")
_CMD_VARIABLE = re.compile(r"(?:%[^%]+%|![^!]+!)")
_ASSIGNMENT = re.compile(
    r"([A-Za-z_][A-Za-z0-9_]*)(?:\[[^]]*\])?(\+?=)(.*)",
    re.DOTALL,
)
#: Reserved words that open and close a compound command; `case` and `esac` are counted
#: apart, since a `case` pattern ends with an unmatched `)`.
_SH_OPENERS = frozenset({"{", "for", "if", "select", "until", "while"})
_SH_CLOSERS = frozenset({"}", "done", "fi"})
#: Builtins that run text as code, or name a callback that runs later.
_SH_CODE_RUNNERS = frozenset(""".
    alias autoload bind compgen complete emulate enable eval fc mapfile readarray
    sched source trap zle zmodload""".split())
#: Builtins whose `-n` or `-i` option makes a later assignment write elsewhere.
_SH_DECLARES = frozenset({"declare", "export", "local", "readonly", "typeset"})
#: Shell builtins (bash, zsh, ksh), any of which might write a variable it is named.
_SH_BUILTINS = frozenset(""". : [
    alias autoload bg bind break builtin caller cd command compgen complete compopt
    continue declare dirs disown echo emulate enable eval exec exit export false fc fg
    float getln getopts hash help history integer jobs kill let local logout mapfile
    nameref popd print printf pushd pwd read readarray readonly return sched set setopt
    shift shopt source suspend test times trap true type typeset ulimit umask unalias
    unset unsetopt vared wait whence zformat zle zmodload zparseopts zregexparse zstyle
    """.split())
#: The builtins above whose arguments never name a variable they write; `printf` and
#: `print` lose this with `-v`, and `wait` with `-p`.
_SH_QUIET_BUILTINS = frozenset(""": [
    bg break cd continue disown echo exit false fg jobs kill logout popd print printf
    pushd pwd return shift test times true type umask wait""".split())
#: `[[` operators that read their operands as arithmetic.
_TEST_ARITHMETIC = frozenset({"-eq", "-ge", "-gt", "-le", "-lt", "-ne"})
_PLAIN_ASSIGNMENT = re.compile(r"[A-Za-z_][A-Za-z0-9_]*=.*", re.DOTALL)
_PLAIN_VALUE = re.compile(r"[0-9]*|\$!|\$\$|\$\(\([^\0]*\)\)", re.DOTALL)
_NAME_TOKEN = re.compile(r"(?<![A-Za-z0-9_])[A-Za-z_][A-Za-z0-9_]*")
_POSITIONAL = re.compile(r"\$\{?[0-9@*]")
_JOB = re.compile(r"%[0-9]+")
_USER_SERVICE = re.compile(r"user@[^/]+\.service", re.IGNORECASE)
_DOMAIN = re.compile(r"gui/[0-9]+/?", re.IGNORECASE)

_TASKKILL = frozenset({"taskkill", "taskkill.exe"})
_PS_KILL = frozenset({"kill", "spps", "stop-process"})
_PS_SWITCH_PARAMS = frozenset({
    "confirm",
    "debug",
    "force",
    "passthru",
    "verbose",
    "whatif",
})
_PS_VALUE_PARAMS = frozenset({
    "erroraction",
    "errorvariable",
    "informationaction",
    "informationvariable",
    "outbuffer",
    "outvariable",
    "pipelinevariable",
    "progressaction",
    "warningaction",
    "warningvariable",
})
_LOGIN_VERBS = frozenset({
    "halt",
    "logoff",
    "poweroff",
    "reboot",
    "restart-computer",
    "shutdown",
    "stop-computer",
})
_SPECIAL_UNITS = frozenset({
    "default.target",
    "exit.target",
    "graphical-session.target",
})
_SYSTEMD_STOP_VERBS = frozenset({
    "kill",
    "reload-or-restart",
    "restart",
    "stop",
    "try-reload-or-restart",
    "try-restart",
})
_TMUX_STOP_VERBS = frozenset({
    "kill-pane",
    "kill-server",
    "kill-session",
    "kill-window",
    "respawn-pane",
    "respawn-window",
})
_LOOPBACK_NAMES = frozenset({
    "ip6-localhost",
    "localhost",
    "localhost.localdomain",
})


@dataclass(frozen=True)
class KillTarget:
    """One target found in shell text.

    ``kind`` is ``pid``, ``group``, or the command family whose ``args`` a process
    checker resolves, such as ``pkill``, ``pgrep``, ``taskkill-name`` or
    ``stop-process-name``.  A group value of zero means the caller's process group.
    """

    kind: str
    value: int | str | None = None
    args: tuple[str, ...] = ()


@dataclass(frozen=True)
class KillAction:
    """One kill-family command and what the classifier knows about it.

    ``refusal`` is set only when the command is unsafe from its text alone.  Otherwise
    the process checker resolves and checks ``targets``.
    """

    verb: str
    targets: tuple[KillTarget, ...] = ()
    refusal: str | None = None


def classify(text: object, *, dialect: str = "sh", system: str | None = None,
             local_names: Iterable[str] = ()) -> tuple[KillAction, ...]:
    """Classify every kill in ``text`` without reading live process state.

    ``dialect`` is one of turns' shell-reader dialects.  ``system`` uses
    ``sys.platform`` names.  ``local_names`` adds names that an ``ssh`` destination
    may use for this machine; loopback and the machine's own host names are included.
    """
    own_names = {name.lower().rstrip(".") for name in local_names if name}
    for name in (platform.node(), platform.node().split(".", 1)[0]):
        if name:
            own_names.add(name.lower().rstrip("."))
    out: list[KillAction] = []
    _read(text, dialect, SCRIPT_DEPTH, system or sys.platform, own_names,
          out)
    return tuple(out)


def _read(text: object, dialect: str, depth: int, system: str,
          local_names: set[str], out: list[KillAction]) -> None:
    shell = read_shell(text, dialect=dialect)
    scripts = shell_scripts(shell, dialect=dialect) if depth > 0 else ()
    own_vars: set[str] = set()
    own_writes = _own_child_writes(shell.commands) if dialect == "sh" else {}
    for index, command in enumerate(shell.commands):
        before = shell.commands[index - 1] if index and \
            shell.commands[index - 1].ended_by == "|" else None
        own_vars.update(own_writes.get(index, ()))
        words = _command_words(command, dialect)
        if words:
            out.extend(_command(words, dialect, before, system, own_vars, local_names))
        for sub in _subs(command):
            _read(sub, dialect, depth, system, local_names, out)
        for script in scripts:
            if script.command_index == index:
                _read(script.text, script.dialect, depth - 1, system, local_names, out)


def _subs(command: ShellCommand) -> Iterator[str]:
    """Yield substitutions in words, redirects, and unquoted heredoc bodies."""
    for word in command.words:
        yield from word.subs
    for redirect in command.redirects:
        yield from redirect.subs
        if redirect.target is not None:
            yield from redirect.target.subs


def _command_words(command: ShellCommand, dialect: str) -> list[ShellWord]:
    """Return words from the command word on, or none when the command runs nothing."""
    at = command_word_index(command, dialect=dialect)
    return [] if at is None else list(command.words[at:])


def _args(words: Sequence[ShellWord]) -> list[ShellWord]:
    """Return argument words after applying the shell reader's split fields."""
    out: list[ShellWord] = []
    for word in words:
        if word.fields:
            out.extend(replace(word, text=text, subs=(), is_sub=False, fields=())
                       for text in word.fields)
        else:
            out.append(word)
    return out


def _base(word: ShellWord) -> str:
    return "" if word.is_sub else word.text.replace("\\", "/").rsplit("/", 1)[-1]


def _texts(words: Sequence[ShellWord]) -> tuple[str, ...]:
    return tuple(word.text for word in words)


def _has_runtime_word(words: Sequence[ShellWord]) -> bool:
    return any(word.is_sub or _runtime_variable(word) for word in words)


def _runtime_variable(word: ShellWord) -> bool:
    return word.quote != "single" and _VARIABLE.search(word.text) is not None


def _command(words: list[ShellWord], dialect: str, before: ShellCommand | None,
             system: str, own_vars: set[str], local_names: set[str]) -> list[KillAction]:
    if not words:
        return []
    name = _base(words[0]).lower()
    if system == WINDOWS and name.endswith(".exe"):
        name = name[:-4]
    if name not in KILL_COMMAND_WORDS and not name.endswith((".kill\0", ".kill")):
        return []
    args = _args(words[1:])
    if dialect == "powershell":
        return _powershell(words[0], name, args, before)
    if dialect == "cmd":
        if name in _TASKKILL:
            return [_taskkill(args)]
        if name == "wmic" and _wmic_ends_process(args):
            if any(word.is_sub or _CMD_VARIABLE.search(word.text) for word in args):
                return [KillAction(name, refusal=RUNTIME_PID)]
            return [KillAction(name, (KillTarget("wmic", args=_texts(args)),))]
        ending = _always_refused(name, args)
        return [ending] if ending is not None else []
    if name == "kill":
        return [_kill(args, own_vars, git_bash=system == WINDOWS)]
    if name == "pkill":
        if _has_runtime_word(args):
            return [KillAction(name, refusal=RUNTIME_PID)]
        return [KillAction(name, (KillTarget("pkill", args=_texts(args)),))]
    if name == "killall":
        if any(word.text in ("-l", "--list") for word in args):
            return []
        if _has_runtime_word(args):
            return [KillAction(name, refusal=RUNTIME_PID)]
        return [KillAction(name, (KillTarget("killall", args=_texts(args)),))]
    if name in _TASKKILL:
        return [_taskkill(args)]
    if name == "fuser" and any("k" in word.text.lstrip("-") for word in args
                                if word.text.startswith("-")):
        return [KillAction(name, refusal=RUNTIME_PID)]
    if name == "xargs":
        return _xargs(args, before)
    if name == "find":
        return _find(args)
    if name == "ssh":
        return _ssh(args, system, local_names)
    ending = _always_refused(name, args)
    if ending is not None:
        return [ending]
    stop = _stop_action(name, args)
    return [stop] if stop is not None else []


def _own_child_writes(commands: Sequence[ShellCommand]) -> dict[int, frozenset[str]]:
    """The variables each command leaves holding this shell's last background pid.

    Trust is placed, never assumed: a variable is trusted from a ``name=$!`` command
    standing alone at the top level (no reserved word before it, outside every compound
    command, function body and subshell, not in a pipeline, a background job or after
    ``&&`` or ``||``), and only when nothing else in the call can write it. Any other
    appearance of the name drops that trust, except a plain ``$name`` or ``${name}``
    read, or an argument of a command that writes no shell variable outside any
    ``${...}``, ``$((...))`` or ``$[...]``. A construct that can write a variable the text
    doesn't name (``eval``, ``source``, a nameref, a command word fed at run time, a
    computed name given to a writing builtin, arithmetic over a value the call can't
    vouch for) drops trust in every variable.
    """
    placed: dict[int, frozenset[str]] = {}
    seen: set[str] = set()
    unknown_values: set[str] = set()
    arithmetic: set[str] = set()
    depth = case_depth = 0
    previous = ""
    for index, command in enumerate(commands):
        texts = [word.text for word in command.words]
        at = command_word_index(command, dialect="sh")
        lead = texts if at is None else texts[:at]
        if (depth == 0 and case_depth == 0 and at is None and texts
                and previous in ("", ";", "\n", "&")
                and command.ended_by not in ("|", "&", "(")
                and all(_PLAIN_ASSIGNMENT.fullmatch(text) for text in texts)):
            assignments = [text.partition("=") for text in texts]
            placed[index] = frozenset(
                name for name, _, value in assignments
                if value == "$!" and sum(
                    other_name == name for other_name, _, _ in assignments
                ) == 1
            )
        for text in lead:
            if text == "case":
                case_depth += 1
            elif text == "esac":
                case_depth = max(case_depth - 1, 0)
            elif text in _SH_OPENERS:
                depth += 1
            elif text in _SH_CLOSERS:
                depth = max(depth - 1, 0)
        if case_depth == 0 and command.ended_by in ("(", ")"):
            depth = max(depth + (1 if command.ended_by == "(" else -1), 0)
        previous = command.ended_by
        if _writes_unnamed(command, at):
            return {}
        seen.update(_attached_option_writes(command, at))
        safe_from = _safe_arguments_from(command, at)
        whole_arithmetic = (
            any(text.startswith("((") for text in lead)
            or (at is not None and _base(command.words[at]) == "let")
            or ("[[" in lead and any(text in _TEST_ARITHMETIC for text in texts)))
        pieces = list(enumerate(texts))
        pieces += [(-1, redirect.target.text) for redirect in command.redirects
                   if redirect.target is not None]
        pieces += [(-1, redirect.body) for redirect in command.redirects if redirect.body]
        for k, text in pieces:
            spans = _expansion_spans(text)
            for start, end in spans:
                inner = text[start:end]
                computed = inner.startswith(("$((", "$[")) or "[" in inner
                if "\0" in inner or (computed and _POSITIONAL.search(inner)) or (
                        inner.startswith("${!") and "=" in inner):
                    return {}
                arithmetic.update(_NAME_TOKEN.findall(inner))
            if whole_arithmetic and k >= 0:
                if "\0" in text or _POSITIONAL.search(text):
                    return {}
                arithmetic.update(_NAME_TOKEN.findall(text))
            assignment = _ASSIGNMENT.fullmatch(text) if k >= 0 else None
            for start, name in _bare(text):
                inside = any(s <= start < e for s, e in spans)
                if k >= 0 and start == 0 and name in placed.get(index, ()):
                    continue
                if not inside and k >= 0 and safe_from is not None and k >= safe_from:
                    continue
                if k == -1 and not inside:
                    continue
                seen.add(name)
                if whole_arithmetic or inside:
                    continue
                if assignment is not None and start == 0 and \
                        _PLAIN_VALUE.fullmatch(assignment.group(3)):
                    continue
                unknown_values.add(name)
    if arithmetic & unknown_values:
        return {}
    return {index: names - seen for index, names in placed.items()}


def _attached_option_writes(command: ShellCommand, at: int | None) -> frozenset[str]:
    """Variable names attached to a writing builtin's option."""
    if at is None:
        return frozenset()
    name = _base(command.words[at])
    written: set[str] = set()
    for word in command.words[at + 1:]:
        text = word.text
        attached = ""
        if name in ("printf", "print") and text.startswith("-v"):
            attached = text[2:]
        elif name == "wait" and text.startswith("-"):
            before, found, after = text[1:].partition("p")
            if found and not set(before) - {"f", "n"}:
                attached = after
        if _NAME_TOKEN.fullmatch(attached):
            written.add(attached)
    return frozenset(written)


def _writes_unnamed(command: ShellCommand, at: int | None) -> bool:
    """Whether the command can write a variable its text doesn't name."""
    if at is None:
        return False
    word = command.words[at]
    if word.is_sub or any(c in word.text for c in "$`\0"):
        return True
    name = _base(word)
    if name in _SH_CODE_RUNNERS:
        return True
    args = [w.text for w in command.words[at + 1:]]
    if name in _SH_DECLARES and any(
            arg[:1] in "-+" and ("n" in arg or "i" in arg) for arg in args):
        return True
    if _safe_arguments_from(command, at) is not None:
        return False
    return any(w.is_sub or any(c in w.text.split("=", 1)[0] for c in "$`\0")
               for w in command.words[at + 1:])


def _safe_arguments_from(command: ShellCommand, at: int | None) -> int | None:
    """The index of the first argument that can't name a variable the command writes,
    or None when the command is a shell builtin that may write one."""
    if at is None:
        return None
    name = _base(command.words[at])
    options = [w.text for w in command.words[at + 1:] if w.text.startswith("-")]
    if name in ("printf", "print") and any("v" in option for option in options):
        return None
    if name == "wait" and any("p" in option for option in options):
        return None
    if name in _SH_QUIET_BUILTINS or name not in _SH_BUILTINS:
        return at + 1
    return None


def _expansion_spans(text: str) -> list[tuple[int, int]]:
    """Every ``${...}``, ``$((...))`` and ``$[...]`` in a word, nested ones too, as
    (start, end) offsets."""
    spans: list[tuple[int, int]] = []
    for i in range(len(text) - 1):
        if text[i] != "$" or text[i + 1] not in "{[(":
            continue
        if text[i + 1] == "(" and text[i + 2:i + 3] != "(":
            continue
        opener = text[i + 1]
        closer = {"{": "}", "[": "]", "(": ")"}[opener]
        level = 0
        end = len(text)
        for j in range(i + 1, len(text)):
            if text[j] == opener:
                level += 1
            elif text[j] == closer:
                level -= 1
                if level == 0:
                    end = j + 1
                    break
        spans.append((i, end))
    return spans


def _bare(text: str) -> Iterator[tuple[int, str]]:
    """Each name in the text that isn't a plain ``$name`` or ``${name}`` read."""
    for match in _NAME_TOKEN.finditer(text):
        start, end = match.span()
        if text[start - 1:start] == "$":
            continue
        if text[max(start - 2, 0):start] == "${" and text[end:end + 1] == "}":
            continue
        if text[max(start - 3, 0):start] == "${#" and text[end:end + 1] == "}":
            continue
        yield start, match.group()


def _kill(args: list[ShellWord], own_vars: set[str], *, git_bash: bool) -> KillAction:
    signal_seen = False
    options = True
    targets: list[KillTarget] = []
    i = 0
    while i < len(args):
        word = args[i]
        i += 1
        text = word.text
        if options and text == "--":
            options = False
            continue
        if options and text in ("-l", "-L", "--list", "--table"):
            return KillAction("kill")
        if options and (text in ("-s", "-n", "--signal") or
                        text.startswith("--signal=")):
            value = text.partition("=")[2]
            if not value and i < len(args):
                value = args[i].text
                i += 1
            if _null_signal(value):
                return KillAction("kill")
            signal_seen = True
            continue
        if options and text.startswith("-") and len(text) > 1 and not signal_seen \
                and text != "-1":
            if _null_signal(text[1:]):
                return KillAction("kill")
            signal_seen = True
            continue
        if text == "-1":
            return KillAction("kill", refusal=SESSION_ENDING)
        target = _kill_target(word, own_vars)
        if target is None:
            continue
        if target.kind == "runtime":
            return KillAction("kill", refusal=RUNTIME_PID)
        targets.append(target)
    if git_bash and any(target.kind in ("pid", "group") for target in targets):
        return KillAction("kill", refusal=GIT_BASH_PID)
    return KillAction("kill", tuple(targets))


def _kill_target(word: ShellWord, own_vars: set[str]) -> KillTarget | None:
    text = word.text
    if word.is_sub:
        query = _query(word)
        return query if query is not None else KillTarget("runtime")
    if _PID.fullmatch(text):
        value = int(text)
        return KillTarget("group", 0) if value == 0 else KillTarget("pid", value)
    if _GROUP.fullmatch(text):
        return KillTarget("group", int(text[1:]))
    if text == "$!" or _JOB.fullmatch(text):
        return None
    variable = _variable_name(text)
    if variable is not None and variable in own_vars:
        return None
    return KillTarget("runtime")


def _variable_name(text: str) -> str | None:
    if _VARIABLE.fullmatch(text) is None:
        return None
    return text[2:-1] if text.startswith("${") else text[1:]


def _query(word: ShellWord) -> KillTarget | None:
    if len(word.subs) != 1:
        return None
    commands = [command for command in read_shell(word.subs[0]).commands if command.words]
    if len(commands) != 1:
        return None
    words = _command_words(commands[0], "sh")
    if not words:
        return None
    name = _base(words[0]).lower()
    if name not in ("pgrep", "pidof"):
        return None
    args = _args(words[1:])
    if _has_runtime_word(args):
        return KillTarget("runtime")
    return KillTarget(name, args=_texts(args))


def _null_signal(value: str) -> bool:
    return value.upper().removeprefix("SIG") in ("0", "NULL")


def _past_xargs(words: list[ShellWord]) -> list[ShellWord]:
    valued = frozenset({
        "--arg-file",
        "--delimiter",
        "--max-args",
        "--max-lines",
        "--max-procs",
        "--replace",
        "-E",
        "-I",
        "-L",
        "-P",
        "-a",
        "-d",
        "-n",
        "-s",
    })
    i = 0
    while i < len(words) and words[i].text.startswith("-"):
        i += 2 if words[i].text in valued else 1
    return words[i:]


def _xargs(args: list[ShellWord], before: ShellCommand | None) -> list[KillAction]:
    rest = _past_xargs(args)
    if not rest or _base(rest[0]).lower() != "kill":
        return []
    if before is None:
        return [KillAction("kill", refusal=RUNTIME_PID)]
    words = _command_words(before, "sh")
    if not words or _base(words[0]).lower() not in ("pgrep", "pidof"):
        return [KillAction("kill", refusal=RUNTIME_PID)]
    name = _base(words[0]).lower()
    query_args = _args(words[1:])
    if _has_runtime_word(query_args):
        return [KillAction("kill", refusal=RUNTIME_PID)]
    return [KillAction("kill", (KillTarget(name, args=_texts(query_args)),))]


def _find(args: list[ShellWord]) -> list[KillAction]:
    for i, word in enumerate(args):
        if word.text in ("-exec", "-execdir") and i + 1 < len(args) \
                and _base(args[i + 1]).lower() == "kill":
            return [KillAction("kill", refusal=RUNTIME_PID)]
    return []


def _taskkill(args: list[ShellWord]) -> KillAction:
    targets: list[KillTarget] = []
    i = 0
    while i < len(args):
        word = args[i]
        i += 1
        text = word.text
        if word.is_sub or text[:1] not in ("/", "-"):
            continue
        switch = (text[2:] if text.startswith("//") else text[1:]).lower()
        if switch not in ("fi", "im", "pid"):
            continue
        if i >= len(args) or args[i].is_sub or _runtime_variable(args[i]):
            return KillAction("taskkill", refusal=RUNTIME_PID)
        value = args[i].text
        i += 1
        if switch == "pid":
            values = value.split(",")
            if not values or any(_PID.fullmatch(item) is None for item in values):
                return KillAction("taskkill", refusal=RUNTIME_PID)
            targets.extend(KillTarget("pid", int(item)) for item in values)
        else:
            targets.append(KillTarget(f"taskkill-{switch}", value,
                                      _texts(args)))
    return KillAction("taskkill", tuple(targets))


def _powershell(command_word: ShellWord, name: str, args: list[ShellWord],
                before: ShellCommand | None) -> list[KillAction]:
    if name in _TASKKILL:
        return [_taskkill(args)]
    if name in _LOGIN_VERBS:
        return [KillAction(name, refusal=SESSION_ENDING)]
    if name in _PS_KILL:
        return [_stop_process(args, before)]
    if name.endswith(".kill\0") or name.endswith(".kill"):
        query = _dot_kill_query(command_word)
        return [KillAction(".kill", (query,))] if query is not None else [
            KillAction(".kill", refusal=RUNTIME_PID)]
    if name == "wmic" and _wmic_ends_process(args):
        if _has_runtime_word(args):
            return [KillAction(name, refusal=RUNTIME_PID)]
        return [KillAction(name, (KillTarget("wmic", args=_texts(args)),))]
    if name in ("invoke-cimmethod", "remove-ciminstance"):
        cim_args = args
        if before is not None:
            piped = _command_words(before, "powershell")
            if piped and _base(piped[0]).lower() == "get-ciminstance":
                cim_args = [*_args(piped[1:]), *args]
        if _cim_ends_process(name, cim_args):
            if _has_runtime_word(cim_args):
                return [KillAction(name, refusal=RUNTIME_PID)]
            return [KillAction(name, (KillTarget(
                "win32-process", args=_texts(cim_args)),))]
    ending = _always_refused(name, args)
    return [ending] if ending is not None else []


def _stop_process(args: list[ShellWord], before: ShellCommand | None) -> KillAction:
    if _whatif(args):
        return KillAction("stop-process")
    if before is not None:
        piped = _command_words(before, "powershell")
        if piped and _base(piped[0]).lower() == "get-process":
            query_args = _args(piped[1:])
            if _has_runtime_word(query_args):
                return KillAction("stop-process", refusal=RUNTIME_PID)
            return KillAction("stop-process", (KillTarget(
                "get-process", args=_texts(query_args)),))
        return KillAction("stop-process", refusal=RUNTIME_PID)
    targets: list[KillTarget] = []
    wanted = "id"
    i = 0
    while i < len(args):
        word = args[i]
        i += 1
        text = word.text
        if word.is_sub:
            return KillAction("stop-process", refusal=RUNTIME_PID)
        if text.startswith("-") and len(text) > 1 and not text[1:].isdigit():
            param, colon, value = text[1:].partition(":")
            key = param.lower()
            if "id".startswith(key):
                wanted = "id"
            elif "name".startswith(key) or "processname".startswith(key):
                wanted = "name"
            elif "inputobject".startswith(key):
                wanted = "runtime"
            elif any(param.startswith(key) for param in _PS_SWITCH_PARAMS):
                wanted = "id"
                continue
            elif any(param.startswith(key) for param in _PS_VALUE_PARAMS):
                wanted = "id" if colon else "ignore"
                continue
            else:
                wanted = "ignore"
            if not value:
                continue
            text = value
        if _runtime_variable(word):
            if wanted in ("id", "name", "runtime"):
                return KillAction("stop-process", refusal=RUNTIME_PID)
            wanted = "id"
            continue
        values = [value for value in text.split(",") if value]
        if wanted == "id":
            if any(_PID.fullmatch(value) is None for value in values):
                return KillAction("stop-process", refusal=RUNTIME_PID)
            targets.extend(KillTarget("pid", int(value)) for value in values)
        elif wanted == "name":
            targets.extend(KillTarget("stop-process-name", value, _texts(args))
                           for value in values)
        elif wanted == "runtime":
            return KillAction("stop-process", refusal=RUNTIME_PID)
        wanted = wanted if text.endswith(",") else "id"
    return KillAction("stop-process", tuple(targets))


def _whatif(args: Sequence[ShellWord]) -> bool:
    for word in args:
        text = word.text.lower()
        if text in ("-whatif", "-wh"):
            return True
        if text.startswith(("-whatif:", "-wh:")):
            return text.partition(":")[2] != "$false"
    return False


def _dot_kill_query(word: ShellWord) -> KillTarget | None:
    for sub in word.subs:
        commands = [command for command in read_shell(sub, dialect="powershell").commands
                    if command.words]
        if len(commands) != 1:
            continue
        words = _command_words(commands[0], "powershell")
        if not words or _base(words[0]).lower() != "get-process":
            continue
        args = _args(words[1:])
        if _has_runtime_word(args):
            return None
        return KillTarget("get-process", args=_texts(args))
    return None


def _wmic_ends_process(args: list[ShellWord]) -> bool:
    text = " ".join(word.text.lower() for word in args)
    return text.startswith("process ") and (text.endswith(" delete") or
                                              " call terminate" in text)


def _cim_ends_process(name: str, args: list[ShellWord]) -> bool:
    text = " ".join(word.text.lower() for word in args)
    if "win32_process" not in text:
        return False
    return name == "remove-ciminstance" or "terminate" in text


def _always_refused(name: str, args: list[ShellWord]) -> KillAction | None:
    text = [word.text.lower() for word in args]
    if name in _LOGIN_VERBS:
        return KillAction(name, refusal=SESSION_ENDING)
    if name == "systemctl":
        user = "--user" in text
        words = [word for word in text if word not in ("--user", "--no-block")]
        verb = next((word for word in words if not word.startswith("-")), "")
        at = words.index(verb) if verb else len(words)
        targets = words[at + 1:]
        if verb in ("poweroff", "reboot", "halt") or (
                user and verb in ("exit", "isolate")):
            return KillAction(name, refusal=SESSION_ENDING)
        if verb in ("stop", "kill", "restart") and any(
                target in _SPECIAL_UNITS or _USER_SERVICE.fullmatch(target)
                for target in targets):
            return KillAction(name, refusal=SESSION_ENDING)
    if name == "loginctl" and text:
        verb = next((word for word in text if not word.startswith("-")), "")
        if verb in ("poweroff", "reboot") or verb.startswith(("terminate-", "kill-")):
            return KillAction(name, refusal=SESSION_ENDING)
    if name == "launchctl" and text:
        target = next((word for word in text[1:] if not word.startswith("-")), "")
        if text[0] == "reboot" or (text[0] == "bootout" and
                                   _DOMAIN.fullmatch(target)):
            return KillAction(name, refusal=SESSION_ENDING)
    if name == "osascript" and _osascript_ends_login(text):
        return KillAction(name, refusal=SESSION_ENDING)
    if name == "tmux" and _tmux_kills_default_server(text):
        return KillAction(name, refusal=SESSION_ENDING)
    return None


def _stop_action(name: str, args: list[ShellWord]) -> KillAction | None:
    if name == "systemctl":
        return _systemd_stop(args)
    if name == "tmux":
        return _tmux_stop(args)
    if name == "screen":
        return _screen_stop(args)
    if name == "launchctl":
        return _launchd_stop(args)
    return None


def _systemd_stop(args: list[ShellWord]) -> KillAction | None:
    texts = [word.text.lower() for word in args]
    if "--user" not in texts:
        return None
    verb_at = next((at for at, text in enumerate(texts)
                    if text in _SYSTEMD_STOP_VERBS or text in ("disable", "mask")), None)
    if verb_at is None:
        return None
    verb = texts[verb_at]
    if verb in ("disable", "mask") and "--now" not in texts:
        return None
    targets = _systemd_targets(args[verb_at + 1:])
    if targets is None:
        return KillAction("systemctl", refusal=RUNTIME_STOP)
    return KillAction("systemctl", tuple(
        KillTarget("stop-systemd", target, (verb,)) for target in targets
    ))


def _systemd_targets(args: list[ShellWord]) -> tuple[str, ...] | None:
    valued = frozenset({
        "--job-mode", "--kill-whom", "--message", "--property", "--signal", "--type",
        "-p", "-s", "-t",
    })
    targets: list[str] = []
    i = 0
    while i < len(args):
        word = args[i]
        text = word.text
        i += 1
        key = text.partition("=")[0]
        if key in valued:
            if "=" not in text:
                i += 1
            continue
        if text.startswith("-"):
            continue
        if word.is_sub or _runtime_variable(word):
            return None
        targets.append(text)
    return tuple(targets)


def _tmux_stop(args: list[ShellWord]) -> KillAction | None:
    verb_at = next((at for at, word in enumerate(args)
                    if word.text.lower() in _TMUX_STOP_VERBS), None)
    if verb_at is None:
        return None
    verb = args[verb_at].text.lower()
    prefix = args[:verb_at]
    suffix = args[verb_at + 1:]
    socket = _option_value(prefix, ("-L", "-S"))
    if socket is False or isinstance(socket, ShellWord) and (
            socket.is_sub or _runtime_variable(socket)):
        return KillAction("tmux", refusal=RUNTIME_STOP)
    target = _option_value(suffix, ("-t",))
    if target is False or isinstance(target, ShellWord) and (
            target.is_sub or _runtime_variable(target)):
        return KillAction("tmux", refusal=RUNTIME_STOP)
    if verb.startswith("respawn-") and "-k" not in (word.text for word in suffix):
        return None
    socket_text = socket.text if isinstance(socket, ShellWord) else ""
    socket_kind = next((word.text[:2] for word in prefix
                        if word.text[:2] in ("-L", "-S")), "")
    target_text = target.text if isinstance(target, ShellWord) else ""
    all_others = "-a" in (word.text for word in suffix)
    return KillAction("tmux", (KillTarget(
        "stop-tmux", target_text,
        (verb, socket_kind, socket_text, "all" if all_others else "one"),
    ),))


def _screen_stop(args: list[ShellWord]) -> KillAction | None:
    x_at = next((at for at, word in enumerate(args) if word.text == "-X"), None)
    if x_at is None or x_at + 1 >= len(args):
        return None
    verb = args[x_at + 1].text.lower()
    if verb not in ("kill", "quit"):
        return None
    target = _option_value(args, ("-S",))
    if target is False or isinstance(target, ShellWord) and (
            target.is_sub or _runtime_variable(target)):
        return KillAction("screen", refusal=RUNTIME_STOP)
    return KillAction("screen", (KillTarget(
        "stop-screen", target.text if isinstance(target, ShellWord) else "", (verb,),
    ),))


def _launchd_stop(args: list[ShellWord]) -> KillAction | None:
    if not args:
        return None
    verb_at = next((at for at, word in enumerate(args) if not word.text.startswith("-")), None)
    if verb_at is None:
        return None
    verb = args[verb_at].text.lower()
    if verb not in ("bootout", "kickstart", "kill", "remove", "stop", "unload"):
        return None
    if verb == "kickstart" and "-k" not in (word.text for word in args[verb_at + 1:]):
        return None
    rest = [word for word in args[verb_at + 1:] if not word.text.startswith("-")]
    if verb == "kill" and len(rest) > 1:
        rest = rest[1:]
    if not rest:
        return KillAction("launchctl")
    if any(word.is_sub or _runtime_variable(word) for word in rest):
        return KillAction("launchctl", refusal=RUNTIME_STOP)
    return KillAction("launchctl", tuple(
        KillTarget("stop-launchd", word.text, (verb,)) for word in rest
    ))


def _option_value(
    words: Sequence[ShellWord],
    names: tuple[str, ...],
) -> ShellWord | bool | None:
    for at, word in enumerate(words):
        for name in names:
            if word.text == name:
                return words[at + 1] if at + 1 < len(words) else False
            if word.text.startswith(name) and len(word.text) > len(name):
                return replace(word, text=word.text[len(name):])
    return None


def _osascript_ends_login(args: list[str]) -> bool:
    text = " ".join(args)
    return any(phrase in text for phrase in ("log out", "restart", "shut down"))


def _tmux_kills_default_server(args: list[str]) -> bool:
    own_socket = any(word in ("-l", "-s") or
                     (len(word) > 2 and word[:2] in ("-l", "-s"))
                     for word in args)
    return "kill-server" in args and not own_socket


def _ssh(args: list[ShellWord], system: str,
         local_names: set[str]) -> list[KillAction]:
    host_at = _ssh_host_index(args)
    if host_at is None or not _is_local_host(args[host_at].text, local_names):
        return []
    command = " ".join(word.text for word in args[host_at + 1:])
    if not command:
        return []
    out: list[KillAction] = []
    _read(command, "sh", SCRIPT_DEPTH - 1, system, local_names, out)
    return out


def _ssh_host_index(args: list[ShellWord]) -> int | None:
    valued = frozenset({
        "-B", "-D", "-E", "-F", "-I", "-J", "-L", "-O", "-P", "-Q", "-R",
        "-S", "-W", "-b", "-c", "-e", "-i", "-l", "-m", "-o", "-p", "-w",
    })
    i = 0
    while i < len(args):
        text = args[i].text
        if text == "--":
            return i + 1 if i + 1 < len(args) else None
        if not text.startswith("-"):
            return i
        i += 2 if text in valued else 1
    return None


def _is_local_host(value: str, local_names: set[str]) -> bool:
    host = value
    if value.lower().startswith("ssh://"):
        host = urlsplit(value).hostname or ""
    else:
        host = value.rsplit("@", 1)[-1]
    host = host.strip("[]").lower().rstrip(".")
    if host in _LOOPBACK_NAMES or host.endswith(".localhost") or host in local_names:
        return True
    return host == "::1" or host.startswith("127.")


# -- the guard's composed decision -------------------------------------------------------

_STOP_KINDS = frozenset({"stop-launchd", "stop-screen", "stop-systemd", "stop-tmux"})
_PATTERN_KINDS = frozenset({
    "get-process",
    "killall",
    "pgrep",
    "pidof",
    "pkill",
    "stop-process-name",
    "taskkill-fi",
    "taskkill-im",
    "win32-process",
    "wmic",
})
_TAIL = "If you can't tell whether a process is yours, leave it and report it."
_NEVER_PARENT = "Never a parent pid, and never a process of the login or of another session."
_ONLY_OWN = "Kill only a process you started: by its number after reading it again, or by `$!` in the same command."
_NARROW_PATTERN = "Narrow the pattern, or kill by number."
_PRINT_PID = "Print the pid, then kill it by number in the next command."
_WINDOWS_PID = "Use taskkill /PID or Stop-Process -Id with the Windows pid."
_OWN_STOPS = "Stop only your own units and slots; leave this one and report it."
_RETRY_STOP = "Try it again; if it is refused again, leave it and report it."
_NAME_STOP = "Name the unit, session or job by itself. In a loop, name each one in turn."


def judge(call: object):
    """Judge one shell call with a live, read-only process and stop view."""
    from . import Deny

    reason = decide(call)
    return None if reason is None else Deny(reason)


def decide(
    call: object,
    *,
    processes: object | None = None,
    stops: object | None = None,
    system: str | None = None,
) -> str | None:
    """Return the guard's refusal for ``call``, or None.

    ``processes`` and ``stops`` are injection seams for tests.  The default readers are
    read-only and freeze their process view before resolving any target.
    """
    tool_input = getattr(call, "input", None)
    text = tool_input.get("command") if hasattr(tool_input, "get") else None
    if not isinstance(text, str):
        return None
    found_system = system or sys.platform
    actions: list[KillAction] = []
    for dialect in _dialects(call, found_system):
        for action in classify(text, dialect=dialect, system=found_system):
            if action not in actions:
                actions.append(action)
    for action in actions:
        if action.refusal is not None:
            return _action_refusal(action)
    actionable = [action for action in actions if action.targets]
    if not actionable:
        return None
    if processes is None:
        from .kill_process import ProcessChecker

        processes = ProcessChecker.live(
            session_id=getattr(call, "session_id", None),
            env=getattr(call, "env", None),
            system=found_system,
        )
    if stops is None:
        from .kill_stop import StopChecker

        stops = StopChecker(processes)
    for action in actionable:
        if _is_stop(action):
            decision = stops.check(action)
            if decision.refused:
                return _stop_refusal(decision)
        else:
            decision = processes.check(action)
            if decision.refused:
                return _process_refusal(decision)
    return None


def _dialects(call: object, system: str) -> tuple[str, ...]:
    harness = str(getattr(call, "harness", ""))
    tool = str(getattr(call, "tool", ""))
    if tool.lower() == "powershell":
        return ("powershell",)
    if system != WINDOWS:
        return ("sh",)
    if harness == "codex":
        return ("powershell",)
    if harness == "opencode":
        return ("powershell", "cmd")
    return ("sh",)


def _is_stop(action: KillAction) -> bool:
    return any(target.kind in _STOP_KINDS for target in action.targets)


def _action_refusal(action: KillAction) -> str:
    if action.refusal == SESSION_ENDING:
        return _refusal(f"`{action.verb}` is a session-ending verb", _NEVER_PARENT)
    if action.refusal == GIT_BASH_PID:
        return _refusal(f"`{action.verb}` uses a Git Bash pid on Windows", _WINDOWS_PID)
    if action.refusal == RUNTIME_STOP:
        return _refusal(
            f"`{action.verb}` has a stop target fed at run time, which can't be checked",
            _NAME_STOP,
        )
    return _refusal(
        f"`{action.verb}` uses a pid fed at run time, which can't be checked",
        _PRINT_PID,
    )


def _process_refusal(decision: object) -> str:
    from .kill_process import FOREIGN, LOOKUP_FAILED, NO_ROOT, PROTECTED, UNRESOLVED

    action = decision.action
    if decision.refusal == NO_ROOT:
        return _refusal(f"`{action.verb}` was refused because the session couldn't be identified",
                        _PRINT_PID)
    if decision.refusal == UNRESOLVED:
        return _refusal(f"`{action.verb}` uses a process query that couldn't be checked",
                        _PRINT_PID)
    if decision.refusal and decision.refusal.startswith(LOOKUP_FAILED):
        detail = decision.refusal.removeprefix(f"{LOOKUP_FAILED}: ")
        return _refusal(f"`{action.verb}` was refused because {detail}", _RETRY_STOP)
    process = next(item for item in decision.processes if item.refused)
    name = process.name or "process"
    what = f"`{action.verb}` would end pid {process.pid} ({name}), which"
    patterned = any(target.kind in _PATTERN_KINDS for target in action.targets)
    if process.state == FOREIGN:
        why = f"is not this session's ({name})"
        fix = _NARROW_PATTERN if patterned else _ONLY_OWN
    elif process.state == PROTECTED:
        why = _protected_why(process.reason, name)
        fix = _NARROW_PATTERN if patterned else _NEVER_PARENT
    else:  # A process decision can refuse only foreign or protected states.
        why, fix = "can't be checked", _PRINT_PID
    return _refusal(f"{what} {why}", fix)


def _protected_why(reason: str, name: str) -> str:
    if reason in ("pid 1", "the user manager"):
        return "is the session manager"
    if reason.startswith("this session's "):
        return f"is this session's own {reason.removeprefix('this session\'s ')}"
    if reason.startswith("another session's "):
        return "is another session's harness"
    if reason == "another session's marker":
        return "is another session's harness"
    return f"ends the login ({name})"


def _stop_refusal(decision: object) -> str:
    from .kill_stop import LOOKUP_FAILED

    action = decision.action
    if decision.refusal and decision.refusal.startswith(LOOKUP_FAILED):
        detail = decision.refusal.removeprefix(f"{LOOKUP_FAILED}: ")
        return _refusal(
            f"`{action.verb}` was refused because {detail}",
            _RETRY_STOP,
        )
    if decision.refusal == RUNTIME_STOP:
        return _action_refusal(action)
    target = next((target for target in action.targets if target.kind in _STOP_KINDS), None)
    kind = {
        "stop-launchd": "job",
        "stop-screen": "slot",
        "stop-systemd": "unit",
        "stop-tmux": "slot",
    }.get(getattr(target, "kind", ""), "target")
    value = getattr(target, "value", "") or "the default"
    reaches = "another agent's session" if any(
        item.reason.startswith("another session's ") for item in decision.processes
    ) else "the login"
    return _refusal(
        f"`{action.verb}` would stop {kind} {value}, which reaches {reaches}",
        _OWN_STOPS,
    )


def _refusal(what: str, fix: str) -> str:
    return f"Refused before it ran (turns kill guard): {what}. {fix} {_TAIL}"


__all__ = [
    "GIT_BASH_PID",
    "KILL_COMMAND_WORDS",
    "KillAction",
    "KillTarget",
    "RUNTIME_PID",
    "RUNTIME_STOP",
    "SESSION_ENDING",
    "classify",
    "decide",
    "judge",
]
