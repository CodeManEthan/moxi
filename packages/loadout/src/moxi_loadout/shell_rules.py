"""Match portable permission rules using turns' shell reader."""

from __future__ import annotations

import re
from importlib import import_module


def reader():
    """The public shell API, loaded only for permission rules."""
    try:
        turns = import_module("moxi_turns")
        return turns.read_shell, turns.command_word_index, turns.shell_scripts
    except (ImportError, AttributeError):
        return None


def _command_name(word: str, dialect: str) -> str:
    name = word.replace("\\", "/").rsplit("/", 1)[-1]
    if dialect != "sh":
        name = name.casefold()
    return name.removesuffix(".exe")


def _mentions(text: str, first: str, dialect: str) -> bool:
    """Look for a whole executable word in text that cannot be parsed."""
    words = re.split(r"""[\s"'|;&(){}<>`=]+""", text)
    return any(_command_name(word, dialect) == first for word in words)


def _opaque(word, args: tuple[str, ...], dialect: str) -> bool:
    name = _command_name(word.text, dialect)
    if word.subs or (word.quote != "single" and (
        "$" in word.text or dialect == "cmd" and "%" in word.text
    )):
        return True
    if name in ("eval", "iex", "invoke-expression"):
        return True
    return name in ("powershell", "pwsh") and any(
        arg.casefold() in ("-e", "-ec", "-enc", "-encodedcommand") for arg in args
    )


def _commands(text: str, dialect: str, api):
    read_shell, command_word_index, shell_scripts = api
    pending = [(text, dialect)]
    while pending:
        source, language = pending.pop()
        shell = read_shell(source, dialect=language)
        if any(mark.kind == "unclosed" for mark in shell.marks):
            yield language, (), source
        for command in shell.commands:
            words = command.words
            index = command_word_index(command, dialect=language)
            if index is not None:
                word = words[index]
                args = tuple(part.text for part in words[index + 1:])
                if _opaque(word, args, language):
                    yield language, (), " ".join((word.text, *args))
                else:
                    yield language, (_command_name(word.text, language), *args), ""
            for word in words:
                pending.extend((sub, language) for sub in word.subs)
            for redirect in command.redirects:
                pending.extend((sub, language) for sub in redirect.subs)
                if redirect.target is not None:
                    pending.extend((sub, language) for sub in redirect.target.subs)
        pending.extend((script.text, script.dialect)
                       for script in shell_scripts(shell, dialect=language))


def decision(text: str, dialect: str, rules: dict, *, typed: bool):
    """The strongest matching limit, its item and prefix, and whether the match was opaque."""
    api = None if typed else reader()
    candidates = list(_commands(text, dialect, api)) if api else [(dialect, (), text)]
    for action in ("deny", "ask"):
        for name, limits in rules.items():
            for prefix in limits.get(action, ()):
                for language, words, unread in candidates:
                    first = _command_name(prefix[0], language)
                    wanted = (first, *prefix[1:])
                    if words[:len(wanted)] == wanted:
                        return action, name, prefix, False
                    if unread and _mentions(unread, first, language):
                        return action, name, prefix, True
    return None
