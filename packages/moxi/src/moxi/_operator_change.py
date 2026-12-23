"""The core's hold on a change of a setting a module keeps for the operator.

A module names such settings in its announcement's `CONFIG_FENCE`, or in a table hook's
`person_only` for a row of a table it keeps in a file of its own (`moxi.config`). `moxi
config set` (`--add` and `--remove` included), `unset` and `answer` ask `gate` before they
write. It works the change out once from the file as it is (`moxi.config.judged`), and:

- a change no fence names goes through, as before; `--request` with one is refused as a
  mistake (exit 2);
- the person's own run (`moxi.terminal.person()`), or the Settings page's write for a page
  signed in at their terminal (`page_person`), goes through at once;
- a fence that can't be loaded or raises refuses the change to anyone else, and asks
  nothing (exit 3): Moxi can't say what the change is;
- a change that can't be worked out because the file is held locked is refused to anyone
  else with the lock's own refusal (exit 75); any other refusal of the value or the file
  is left to the change, which refuses it;
- the Settings page's write for a page without the mark is refused, and asks nothing;
- anyone else's change is asked through the launcher's shared approval
  (`ask_approval`, interface 12), which the core reaches by name with
  `moxi.modules.load` here and nowhere else, so that a change no fence names loads
  nothing. The request holds the fence's words with the whole values before and after,
  a digest of the module, the key, both values and whether each was set, and the command
  that was run, values given as `--add=VALUE` so that `--request ID` can stand last.
  Nothing is written: exit 75 while the request waits at a door, else exit 3 with why.
- with `--request ID` the digest is worked out again from the file as it is and the yes
  used once (`use_approval`); the change is then written over the file that was judged
  (`base`). A file changed in between, or a value the module's own check refuses, gives
  the yes back (`free_approval`, `release`).

Without the launcher, with one too old, with words longer than the launcher takes
(`words_limit()`) or a value that begins with `-`, nothing is asked: the refusal gives the
operator's own command, quoted for this system's shell (`shown`).

These checks guide agents that follow their rules; they are not a security boundary.
"""

from __future__ import annotations

import re
import sys

#: The module the core asks through, the interface it needs, and the name the core's own
#: requests are kept under.
LAUNCHER = "launcher"
LAUNCHER_INTERFACE = 12
ASKER = "moxi"

#: What a refusal of a request's use says, by what stopped it.
_STOPPED = {
    "asked": "it waits for the operator's answer",
    "untold": "it waits for the operator's answer",
    "refused": "the operator said no",
    "expired": "it is no longer in time",
    "ended": "it was ended",
    "used": "its yes was used already",
    "unknown": "it is no request of moxi's",
    "other-digest": "it was for another change, or the value before it has moved since",
    "unchecked": "its yes was quoted without the person's message found",
}


class Gate:
    """What `gate` decided: `go` to write, over `base` when given; else `code` to exit
    with and `text`. `request` is the id whose yes this write used, and `fix` the command
    a `--json` answer gives."""

    __slots__ = ("go", "code", "text", "fix", "base", "request")

    def __init__(self, *, go: bool, code: int = 0, text: str = "", fix: str | None = None,
                 base: str | None = None, request: str | None = None):
        self.go = go
        self.code = code
        self.text = text
        self.fix = fix
        self.base = base
        self.request = request


def gate(module: str, key: str, op: str, value, *, argv: list[str],
         request: str | None, env=None, view=None) -> Gate:
    """Judge `moxi config` changing `module`'s `key` (`op` "set", "add", "remove" or
    "unset", `value` as typed) and decide whether it is written now (module doc). `argv`
    is the command that was run, without `--request`; `request` the id it gave."""
    from . import config
    from . import exit as codes
    from . import terminal
    from .units import _turn_on

    try:
        judged = config.judged(module, key, op, value, env=env)
    except config.FenceBroken as exc:
        if terminal.person(view=view) or _turn_on.page_person(view=view):
            return Gate(go=True)
        text = (f"{module}'s settings keep some changes for the operator, and Moxi can't "
                f"say whether this is one: {exc.problem}. So nothing has changed, and "
                "nothing was asked. Ask them to run, at their own terminal:\n"
                + shown(argv))
        return Gate(go=False, code=codes.REFUSED, text=text, fix=shown(argv))
    except config.ConfigError as exc:
        # A value or a file the change itself refuses: left to the change. A file held
        # locked can't be judged now, so anyone else's change isn't written now either.
        if exc.exit_code != codes.TEMPFAIL or terminal.person(view=view) \
                or _turn_on.page_person(view=view):
            return Gate(go=True)
        return Gate(go=False, code=exc.exit_code, text=str(exc), fix=exc.fix)
    if judged is None or judged.words is None:
        if request is not None:
            return Gate(go=False, code=codes.USAGE,
                        text=f"--request {request}: {module} keeps nothing of this change "
                             "for the operator, so it takes no request; run it without "
                             "--request")
        return Gate(go=True)
    if terminal.person(view=view) or _turn_on.page_person(view=view):
        return Gate(go=True)
    what = judged.words.rstrip(" ;:.")
    if _page_child(view):
        return _not_asked(what, argv, "the Settings page was signed in from a run that "
                                      "isn't the operator's own terminal")
    found = modules_load()
    if found.state != "present" or found.api is None:
        return _not_asked(what, argv, found.reason or "the launcher can't be loaded")
    api = found.api
    digest = digest_of(module, key, judged)
    if request is not None:
        return _use(api, module, key, request, digest, judged)
    words = _words(what, module, key, judged)
    try:
        limit = int(api.words_limit())
    except Exception as exc:  # noqa: BLE001 -- a launcher that can't say is no ask
        return _not_asked(what, argv, f"the launcher can't say how long a request may be "
                                      f"({_line(exc)})")
    if len(words) > limit:
        return _not_asked(what, argv, f"the request would be {len(words)} characters, and "
                                      f"the launcher takes {limit}")
    if any(word.startswith("-") for word in _values(argv)):
        return _not_asked(what, argv, "the value begins with -, so --request can't follow "
                                      "it on the command line")
    try:
        approval = api.ask_approval(ASKER, words, digest, list(argv))
    except Exception as exc:  # noqa: BLE001 -- the launcher's refusal, said as no ask
        return _not_asked(what, argv, f"the launcher refused the request ({_line(exc)})")
    return _asked(api, what, argv, approval)


def modules_load():
    """The launcher at the interface the core asks through, as `moxi.modules.load` finds
    it."""
    from . import modules

    return modules.load(LAUNCHER, interface=LAUNCHER_INTERFACE)


def release(request: str | None) -> str:
    """Give back the yes of `request` that a write used and couldn't make; the line that
    says so."""
    if request is None:
        return ""
    found = modules_load()
    try:
        freed = found.api.free_approval(ASKER, request)
    except Exception as exc:  # noqa: BLE001 -- the write is refused all the same
        return f"request {request} could not be given back ({_line(exc)}); ask again"
    if getattr(freed, "outcome", None) == "freed":
        return f"request {request} is unused again"
    return f"request {request} was not given back; ask again"


def digest_of(module: str, key: str, judged) -> str:
    """The digest of a judged change: a hash of the module, the key, both values and
    whether each was set."""
    import hashlib
    import json

    text = json.dumps({"module": module, "key": key, "before": judged.before,
                       "after": judged.after, "was_set": judged.was_set,
                       "is_set": judged.is_set}, sort_keys=True, default=str)
    return "moxi-config:" + hashlib.sha256(text.encode("utf-8")).hexdigest()


# -- the texts -------------------------------------------------------------------------------

def _words(what: str, module: str, key: str, judged) -> str:
    """The words the operator is asked: the fence's, the setting, and both whole values."""
    return (f"{what.rstrip(',')}.\nsetting: {module} {key}\n"
            f"before: {_value(judged.before, is_set=judged.was_set)}\n"
            f"after: {_value(judged.after, is_set=judged.is_set)}")


def _value(value, *, is_set: bool) -> str:
    import json

    if not is_set:
        return "not set (the default)"
    return json.dumps(value, ensure_ascii=False, default=str)


def _asked(api, what: str, argv: list[str], approval) -> Gate:
    """The text of a request that was made (exit 75), or of one no door took (exit 3)."""
    from . import exit as codes

    outcome = getattr(approval, "outcome", None)
    lines = [str(line) for line in getattr(approval, "lines", ()) or ()]
    rid = approval.id
    if outcome == "no-door" or not rid:
        reason = (lines[0].removeprefix("no-door: ") if lines
                  else "the launcher has no door to the operator")
        return _not_asked(what, argv, reason)
    after = [*argv, "--request", rid]
    text = [f"{what} needs the operator's approval. Nothing has changed. "
            + " ".join(lines)]
    if getattr(approval, "replies", False):
        text.append("They can answer there with a plain yes.")
    if _typed_yes_works(api):
        text.append(f"They can say yes to you here. Then run: moxi launcher answer {rid} "
                    'yes --said "THEIR WORDS"')
    text.append(_lines("Or they run it at their own terminal: ", argv))
    text.append(_lines("After a yes, run: ", after))
    return Gate(go=False, code=codes.TEMPFAIL, text="\n".join(text), fix=shown(after))


def _not_asked(what: str, argv: list[str], reason: str) -> Gate:
    """The refusal where nothing can ask the operator (exit 3)."""
    from . import exit as codes

    text = (f"{what} is for the operator, and nothing can ask them from here ({reason}). "
            "Ask them to run, at their own terminal:\n" + shown(argv))
    return Gate(go=False, code=codes.REFUSED, text=text, fix=shown(argv))


def _use(api, module: str, key: str, request: str, digest: str, judged) -> Gate:
    """Use the yes of `request` for this change, once; the gate that writes over the file
    that was judged, or the refusal (exit 3)."""
    from . import exit as codes

    try:
        used = api.use_approval(ASKER, request, digest)
    except Exception as exc:  # noqa: BLE001 -- a use that fails writes nothing
        return Gate(go=False, code=codes.REFUSED,
                    text=f"Request {request} could not be read ({_line(exc)}). Nothing "
                         "has changed.")
    if getattr(used, "outcome", None) == "used":
        return Gate(go=True, base=judged.base, request=request)
    stopped = getattr(used, "stopped", None) or getattr(used, "state", None) or "unknown"
    said = _STOPPED.get(stopped, stopped)
    return Gate(go=False, code=codes.REFUSED,
                text=f"Request {request} doesn't cover this change of {module} {key}: "
                     f"{said}. Nothing has changed. A yes covers one change, once; run "
                     "the command without --request to ask for this one.")


def _typed_yes_works(api) -> bool:
    """Whether a yes the operator types in this session, from here, can be found and they
    can type in it (the launcher's `typed_yes()`); a read that raises is a no."""
    try:
        typed = api.typed_yes()
    except Exception:  # noqa: BLE001 -- a read that raises is a no
        return False
    return bool(getattr(typed, "found", False) and getattr(typed, "window", False))


def _page_child(view) -> bool:
    """Whether this run is the Settings page's write: ui's own program or unit is the
    first the walk meets above it, with no agent above it."""
    from .terminal import _view, _walk
    from .units import _turn_on

    view = _view.default_view() if view is None else view
    try:
        if _walk.agent(view) is not None:
            return False
        return _walk.first_module(view) == _turn_on.PAGE_MODULE
    except Exception:  # noqa: BLE001 -- a walk that fails places no page
        return False


def _values(argv: list[str]) -> list[str]:
    """The plain value words of a shown `moxi config` command, those after the module and
    key: a `--add=` or `--remove=` item, which `--request` can follow whatever it holds, and
    `--by=` are not."""
    return [word for word in argv[5:]
            if not word.startswith(("--add=", "--remove=", "--by="))]


def _line(exc: BaseException) -> str:
    text = str(exc).strip().splitlines()
    return text[0] if text else type(exc).__name__


# -- a command shown to the person ----------------------------------------------------------

_PS_BARE = re.compile(r"[A-Za-z0-9_][A-Za-z0-9_.\-/\\]*")
#: The quotes PowerShell ends a single-quoted string at: the straight one and the curly
#: and low ones.
_PS_SINGLE = "'\u2018\u2019\u201a\u201b"


def shown(argv: list[str], *, windows: bool | None = None) -> str:
    """`argv` quoted for this system's shell: POSIX sh, or PowerShell on Windows. Windows
    PowerShell 5.1 passes some words to a program otherwise than PowerShell 7 does; where
    `argv` holds one, the line for 5.1 follows on a line of its own."""
    lines = shown_lines(argv, windows=windows)
    return "\n".join(lines)


def shown_lines(argv: list[str], *, windows: bool | None = None) -> list[str]:
    """`shown`'s lines: one, or on Windows with a word 5.1 would change
    (`_changed_by_5_1`), the line for PowerShell 7 and the line for Windows PowerShell
    5.1, each named."""
    import shlex

    windows = sys.platform == "win32" if windows is None else windows
    if not windows:
        return [shlex.join(argv)]
    seven = _powershell(argv, legacy=False)
    if not any(_changed_by_5_1(word) for word in argv):
        return [seven]
    return [f"in PowerShell 7: {seven}",
            f"in Windows PowerShell 5.1: {_powershell(argv, legacy=True)}"]


def _lines(lead: str, argv: list[str]) -> str:
    lines = shown_lines(argv)
    if len(lines) == 1:
        return lead + lines[0]
    return lead.rstrip() + "\n" + "\n".join(lines)


def _powershell(argv: list[str], *, legacy: bool) -> str:
    """`argv` as a PowerShell line. `legacy` writes a word Windows PowerShell 5.1 would
    change (`_changed_by_5_1`) as it has to stand on the program's command line, where 5.1
    puts it as it is (`_crt_quoted`)."""
    words = []
    for position, word in enumerate(argv):
        if position == 0 and _PS_BARE.fullmatch(word):
            words.append(word)
            continue
        if position and _PS_BARE.fullmatch(word) and not word.startswith("-"):
            words.append(word)
            continue
        if legacy and _changed_by_5_1(word):
            word = _crt_quoted(word)
        quoted = "".join(ch * 2 if ch in _PS_SINGLE else ch for ch in word)
        words.append(("& " if position == 0 else "") + f"'{quoted}'")
    return " ".join(words)


def _changed_by_5_1(word: str) -> bool:
    """Whether Windows PowerShell 5.1 passes `word` to a program as something else: it
    drops an empty word, escapes no double quote, and puts a word with whitespace in double
    quotes without doubling the backslashes that end it."""
    return (not word or '"' in word
            or (word.endswith("\\") and any(ch.isspace() for ch in word)))


def _crt_quoted(word: str) -> str:
    """`word` in double quotes, as a program's C runtime reads it back: each quote in it
    written as two, and the backslashes before a quote or at the end doubled.

    5.1 puts its own quotes around a word that holds whitespace after an even number of
    double quotes, escaped ones counted. Here every character of the word comes after an
    odd number, so 5.1 never does; with a quote written as `\\"` it would for some words."""
    return '"' + re.sub(r'(\\*)("|\Z)', lambda found: found[1] * 2 + found[2] * 2,
                        word) + '"'
