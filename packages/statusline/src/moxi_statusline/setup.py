"""Set up Claude Code's status line, change it with `moxi statusline use`, or put it back.

On a first install, setup adds Moxi's line where Claude Code has no line. Over a line
of your own, it asks before running it for a preview and asks again before switching.
It leaves your line in place if you keep it or either question goes unanswered. Once
setup has finished here or an answer is saved, use `moxi statusline use` to switch.
An existing Moxi line keeps pointing to the render in this environment.

`moxi statusline use` asks again at a terminal, even if an answer is saved. With
nobody there it can set Moxi's line over an empty setting and prints both offers over
a line of your own.

Teardown puts back the line Moxi's replaced, or removes Moxi's line if there is no
saved line. If you use your own line, it tells you which render calls stop working.
"""

from __future__ import annotations

import json
import sys
from collections.abc import Callable, Mapping

from moxi import exit as codes
from moxi import choices, files, harnessfile, modules, paths

from . import switch

MODULE = "statusline"
#: Who the config's history names for a write made by setup.
BY = "moxi install"
#: Who it names for a write made by the verb.
BY_USE = "moxi statusline use"
QUESTION = "Use Moxi's status line in Claude Code? [Y/n] "
#: Setup's line once an answer is recorded.
KEPT = ("Claude Code's status line is left as it is; moxi statusline use switches to "
        "Moxi's.")
#: Setup's line when an update leaves the setting empty.
NOT_NOW = "Claude Code has no status line; moxi statusline use sets Moxi's."
#: How many answers that are neither yes nor no are asked again.
TRIES = 3
#: Asked before the user's own line is run with test input.
_PREVIEW = ("Moxi can run your status line once with test input to see what it "
            "shows. Your script may store what it is given.")
PREVIEW_QUESTION = f"{_PREVIEW} Run it once?"
DETECT_QUESTION = f"{_PREVIEW} Run it? [Y/n] "
ANSWERS = ("switch", "keep", "no")

Say = Callable[[str], object]
Ask = Callable[[str], str]


# -- the record of answers ---------------------------------------------------------------

def asked_path(env: Mapping[str, str] | None = None) -> str:
    """The `asked` store: setup's recorded answer."""
    return str(paths.Layout(MODULE).state_dir(env) / "asked.json")


def recorded(env: Mapping[str, str] | None = None) -> dict | None:
    """The recorded answer, `{"answer": ..., "at": ...}`, or None when none is recorded
    (or the record can't be read, which asks again)."""
    try:
        with open(asked_path(env), "rb") as fh:
            data = json.loads(fh.read())
    except (OSError, ValueError):
        return None
    if isinstance(data, dict) and data.get("answer") in ANSWERS:
        return data
    return None


def record(answer: str, env: Mapping[str, str] | None = None) -> None:
    """Record `answer` (`switch`, `keep` or `no`) with the time."""
    from .clock import stamp

    if answer not in ANSWERS:
        raise ValueError(f"an answer is one of {', '.join(ANSWERS)}, not {answer!r}")
    path = asked_path(env)
    files.private_dir(paths.Layout(MODULE).state_dir(env))
    files.atomic_write(path, json.dumps({"answer": answer, "at": stamp()}) + "\n",
                       mode=0o600)


# -- asking -----------------------------------------------------------------------------

def keyboard(ask: Ask | None = None) -> bool:
    """Whether someone can answer: an `ask` was given, or stdin is a terminal."""
    if ask is not None:
        return True
    stdin = sys.stdin
    return stdin is not None and stdin.isatty()


def _answer(question: str, answers: tuple[str, ...], ask: Ask | None, say: Say,
            *, default: str | None = None) -> str | None:
    """Read one of `answers` from the terminal, with up to three tries."""
    ask = input if ask is None else ask
    prompt = question
    expected = "yes nor no" if default is not None else "1 nor 2"
    for _ in range(TRIES):
        try:
            text = ask(prompt).strip().lower()
        except EOFError:
            say("")
            return None
        if text in answers:
            return text
        if not text and default is not None:
            return default
        prompt = f"{text!r} is neither {expected}; {question}"
    return None


def yes_no(question: str, ask: Ask | None = None, say: Say = print) -> bool | None:
    """The yes/no question in `moxi statusline use`, with yes on Enter."""
    answer = _answer(question, ("y", "yes", "n", "no"), ask, say, default="yes")
    return None if answer is None else answer in ("y", "yes")


def default_show() -> list[str]:
    """The config's default items."""
    from .settings import schema

    return list(schema().keys["show"].default)


# -- the steps --------------------------------------------------------------------------

def _tell(act: switch.Act, say: Say) -> None:
    for line in act.lines:
        say(line)


def _switch(show, *, by: str, say: Say, env, doc: harnessfile.Doc) -> int:
    act = switch.switch(show, by=by, env=env, doc=doc)
    _tell(act, say)
    if act.ok or act.kind == "config":
        # The line switched; only its items failed. The answer stands.
        record("switch", env)
    return act.code


def _use_no_line(doc: harnessfile.Doc, *, ask: Ask | None, say: Say, env) -> int:
    """Offer Moxi's line and keep any saved layout. Without a terminal, switch."""
    if keyboard(ask):
        answer = yes_no(QUESTION, ask, say)
        if answer is None:
            say(NOT_NOW)
            return codes.OK
        if not answer:
            record("no", env)
            say(f"{switch.LEFT}.")
            return codes.OK
    return _switch(None, by=BY_USE, say=say, env=env, doc=doc)


def choose(ask: Ask | None = None, say: Say = print) -> str | None:
    """Read the answer to the offers' "Which? [1/2]" in `moxi statusline use`."""
    from .offers import CHOICE

    return _answer(CHOICE, ("1", "2"), ask, say)


def offer(doc: harnessfile.Doc, current, *, by: str, ask: Ask | None = None,
          say: Say = print, env: Mapping[str, str] | None = None) -> int:
    """Ask about previewing and replacing Claude Code's own status line."""
    from . import detect, offers, pieces

    command = switch.command_of(current)
    installing = by == BY
    if not installing and not keyboard(ask):
        try:
            found = pieces.pieces()
        except FileNotFoundError:
            found = None
        for line in offers.unattended(command, found):
            say(line)
        return codes.OK
    runs = f" ({command})" if command else ""
    say(f"Claude Code's status line is your own{runs}.")
    found_now = detect.nothing()
    if command is not None:
        answer = (choices.ask_own(MODULE, PREVIEW_QUESTION, suggest=True) if installing
                  else yes_no(DETECT_QUESTION, ask, say))
        if answer is None:
            say(KEPT if installing else f"{switch.LEFT}.")
            return codes.OK
        if answer:
            found_now = detect.detect(command, env=env)
    segments = _segments()
    default = default_show()
    for line in offers.summary(found_now, segments, default):
        say(line)
    if installing:
        answer = choices.ask_own(MODULE, offers.switch_question(found_now, segments, default),
                                 suggest=False)
        if answer is None:
            say(KEPT)
            return codes.OK
    else:
        for line in offers.choices(found_now, segments, default):
            say(line)
        picked = choose(ask, say)
        if picked is None:
            say(f"{switch.LEFT}.")
            return codes.OK
        answer = picked == "1"
    if not answer:
        return _keep_line(segments, say=say, env=env)
    show, _, needs_usage = offers.preset(found_now, segments, default)
    code = _switch(default if show is None else show, by=by, say=say, env=env, doc=doc)
    if code == codes.OK and needs_usage:
        say(offers.INSTALL_USAGE)
    return code


def _keep_line(segments, *, say: Say, env) -> int:
    """Record a choice to keep your line and show how to add Moxi's pieces."""
    from . import pieces

    record("keep", env)
    say(f"{switch.LEFT}.")
    try:
        listed = pieces.pieces(segments)
    except FileNotFoundError as exc:
        say(f"{exc}; moxi statusline pieces prints the commands once it is installed")
        return codes.OK
    for line in pieces.lines(listed, pieces.measured(listed)):
        say(line)
    return codes.OK


def _segments() -> list[str]:
    """The installed modules with a segment."""
    from .compile import present_segments

    return present_segments()


def setup(*, say: Say = print, env: Mapping[str, str] | None = None) -> int:
    """Add Moxi's line or ask about the line already set on a first install."""
    try:
        doc = switch.read(env)
    except harnessfile.Refused as exc:
        say(str(exc))
        say(f"{switch.LEFT}.")
        return codes.ERROR
    if doc.raw is None and not doc.path.parent.is_dir():
        return codes.OK
    current = doc.data.get(switch.KEY)
    if switch.is_moxis(current):
        act = switch.switch(None, by=BY, env=env, doc=doc)
        _tell(act, say)
        return codes.OK if act.ok else codes.ERROR
    if recorded(env) is not None:
        say(KEPT)
        return codes.OK
    if modules.setup_ran(MODULE):
        say(NOT_NOW if current is None else KEPT)
        return codes.OK
    if current is None:
        act = switch.switch(None, by=BY, env=env, doc=doc)
        _tell(act, say)
        return codes.OK if act.ok else codes.ERROR
    code = offer(doc, current, by=BY, say=say, env=env)
    return codes.OK if code == codes.OK else codes.ERROR


def use(*, say: Say = print, ask: Ask | None = None,
        env: Mapping[str, str] | None = None) -> int:
    """`moxi statusline use`. See the module's docs. Returns the exit code."""
    try:
        doc = switch.read(env)
    except harnessfile.Refused as exc:
        say(str(exc))
        say(f"{switch.LEFT}.")
        return codes.REFUSED
    current = doc.data.get(switch.KEY)
    if switch.is_moxis(current):
        act = switch.switch(None, by=BY_USE, env=env, doc=doc)
        _tell(act, say)
        return act.code
    if current is None:
        return _use_no_line(doc, ask=ask, say=say, env=env)
    return offer(doc, current, by=BY_USE, ask=ask, say=say, env=env)


def teardown(*, say: Say = print, env: Mapping[str, str] | None = None) -> int:
    """The announcement's `TEARDOWN`. See the module's docs. A file it can't read stops
    the uninstall, so Claude Code's line is never left running a removed command."""
    try:
        doc = switch.read(env)
    except harnessfile.Refused as exc:
        say(str(exc))
        say("So statusline can't tell whether Claude Code's status line is Moxi's, and "
            "the uninstall stops here; fix the file, or uninstall with --skip-teardown")
        return codes.ERROR
    current = doc.data.get(switch.KEY)
    if not switch.is_moxis(current):
        if current is None:
            say("Claude Code has no status line, so there is nothing to put back")
        else:
            command = switch.command_of(current)
            runs = f" ({command})" if command else ""
            say(f"Claude Code's status line is your own{runs}, left as it is; any "
                f"{switch.SCRIPT} --only pieces it calls stop working once statusline "
                f"is uninstalled")
        return codes.OK
    try:
        kept = switch.saved(env)
    except switch.SavedError as exc:
        say(f"{exc}; the old bytes of {switch.settings_path(env)} are kept in "
            f"{switch.backups_dir(env)}")
        kept = None
    act = switch.restore(env=env) if kept is not None else switch.remove(env=env)
    _tell(act, say)
    return codes.OK if act.ok else codes.ERROR


__all__ = ["setup", "use", "teardown", "offer", "choose", "keyboard", "yes_no", "recorded",
           "record", "asked_path", "default_show", "QUESTION", "DETECT_QUESTION", "KEPT",
           "NOT_NOW"]
