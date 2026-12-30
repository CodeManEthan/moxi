"""The operator's words a comms message carries, read for a ruling that points at it.

A ruling recorded with a `comms:<digits>` pointer takes its `said` from that message:
`of_message` asks comms (`operator_words`, comms' interface `INTERFACE`) for the words
the message carries and whether its sender may carry them, and gives them composed as
`said` (`compose`). comms decides who counts; rounds asks and copies.

A message whose words count gives `Heard.said`. One that carries none that count gives
`Heard.why`, comms' sentence for it, and `Heard.fix`, the cure for a ruling worded by its
recorder, chosen by the cause: a trusted sender is asked to send the words again in its
message tool's `words` field; a sender comms doesn't count is not, since a line of its
would not count either. A message rounds can't read at all (comms missing or too old,
its daemon offline, no such message) is a `Refused`, whatever the ruling.

**The cause** of a message's carrying no words that count is one of four, told apart
once by `case` from what comms answered: the operator's own lane (`OWN_LANE`), a sender
comms doesn't count (`NOT_COUNTED`), a counted name that was not a verified standing
identity when it sent (`NOT_STANDING`), and a counted sender that sent none
(`NO_WORDS`). A ruling's cure and a reply's are worded apart from it: `unmarked` gives a
reply that marks no question its cause and cure, the cure worded for the door the reply
came through (comms' `cures`: `cli`, `tool` or `connector`). Only the last two causes
ask for the operator's words, and only a known door's field is named.

Nothing here takes a lock: `ruling.rule` reads before it writes.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from . import pointers
from .errors import Refused, Unmet

#: The comms interface that offers `operator_words`.
INTERFACE = 8

#: Where a ruling's `said` came from, as its event's `said_from` says: copied from the
#: comms message its pointer names, or typed by whoever recorded it.
MESSAGE = "message"
TYPED = "typed"

#: comms' tier of the operator's own lane, and of a name the install owner provisioned.
_OPERATOR = "operator"
_STANDING = "standing"
_VERIFIED = "verified"

#: The other way to point at the operator's words, for a cure.
_MOMENT = "<session>@<UTC>"

#: Why a message carries no words that count, as `case` gives it: the operator's own
#: lane, a sender comms doesn't count, a counted name not standing when it sent, and a
#: counted sender that sent none.
OWN_LANE = "own-lane"
NOT_COUNTED = "not-counted"
NOT_STANDING = "not-standing"
NO_WORDS = "no-words"

#: The doors comms names in a reply's `cures`: command lines, comms' tools, the chat's.
_CLI = "cli"
_TOOL = "tool"
_CONNECTOR = "connector"


@dataclass(frozen=True)
class Heard:
    """What one comms message gives a ruling: `message`, its number; `said`, the
    operator's words composed for the ruling, or None when it carries none that count;
    `why`, comms' reason when it carries none; and `fix`, the cure for a ruling given
    with a sentence, which needs the words."""

    message: int
    said: str | None
    why: str | None = None
    fix: str | None = None


def compose(said, asked: str | None) -> str:
    """The `said` of a ruling from a message's quotes and the ask they answered:
    `Asked: "<asked>" Said: "<q1>" "<q2>"`, `Said: "<q1>" "<q2>"` with no ask, and one
    quote with no ask exactly as it is."""
    quotes = list(said)
    if asked is None and len(quotes) == 1:
        return quotes[0]
    words = "Said: " + " ".join(f'"{one}"' for one in quotes)
    return words if asked is None else f'Asked: "{asked}" {words}'


def comms_api() -> tuple[Any | None, str]:
    """comms' API at `INTERFACE`, with an empty reason; `(None, reason)` when comms is
    not installed or offers no such interface."""
    from moxi import modules

    if not modules.available("comms"):
        return None, "comms is not installed"
    found = modules.load("comms", interface=INTERFACE)
    if not found.ok:
        return None, found.reason or f"comms offers no interface {INTERFACE}"
    return found.api, ""


def of_message(record: str) -> Heard:
    """The operator's words the comms message `record` names, as a ruling keeps them.

    Raises `Refused` when the message can't be read: comms not installed or older than
    `INTERFACE`, its daemon offline or failing, its config unreadable, no such message,
    and words that come to more than `ruling.SAID_MAX_CHARS` characters."""
    from moxi.config import ConfigError

    from .ruling import SAID_MAX_CHARS

    number = pointers.number(record)
    api, missing = comms_api()
    cant = f"rounds can't read the operator's words from comms message {number}"
    if api is None:
        raise Refused([Unmet(f"{cant}: {missing}",
                             f"install comms, or update it to one that offers interface "
                             f"{INTERFACE}, then record the ruling again")])
    try:
        got = api.operator_words(number)
    except api.DaemonOffline as exc:
        raise Refused([Unmet(f"{cant}: {exc}",
                             "start comms' daemon, then record the ruling again")]) from exc
    except api.DaemonError as exc:
        raise Refused([Unmet(f"{cant}: {exc}",
                             "record the ruling again once comms answers")]) from exc
    except ConfigError as exc:
        raise Refused([Unmet(f"{cant}: comms' config can't be read ({exc})",
                             "moxi config comms check, fix what it names, then record "
                             "the ruling again")]) from exc
    if not got.found:
        raise Refused([Unmet(f"comms holds no message {number}",
                             "check the pointer; if comms' local.retain_days was set to "
                             "a positive number, an older message may have been trimmed")])
    if got.said is None:
        return Heard(message=number, said=None, why=got.why, fix=_cure(got))
    said = compose(got.said, got.asked)
    if len(said) > SAID_MAX_CHARS:
        raise Refused([Unmet(
            f"the operator's words in comms message {number} come to {len(said)} "
            f"characters, past the {SAID_MAX_CHARS} a ruling keeps",
            "have the operator say what they decided in a shorter message, and point "
            "the ruling at that one")])
    return Heard(message=number, said=said)


def case(got) -> str:
    """Why the message comms answered `got` for (`operator_words`) carries no words that
    count: `OWN_LANE`, the operator's own lane; `NOT_COUNTED`, a sender comms doesn't
    count; `NOT_STANDING`, a counted name not a verified standing identity when it sent;
    or `NO_WORDS`, a counted sender that sent none."""
    if got.tier == _OPERATOR and got.attribution == _VERIFIED:
        return OWN_LANE
    if got.author not in tuple(got.senders or ()):
        return NOT_COUNTED
    if got.attribution != _VERIFIED or got.tier != _STANDING:
        return NOT_STANDING
    return NO_WORDS


def _cure(got) -> str:
    """The cure for a ruling given with a sentence whose message carries no words that
    count, by its `case`."""
    author = got.author
    senders = tuple(got.senders or ())
    moment = (f"or point --record at the {_MOMENT} moment when the operator typed them to "
              "you directly and give them in --said")
    cause = case(got)
    if cause == OWN_LANE:
        return ("have the operator say it from the comms page's send box, whose messages "
                f"carry the operator's words, and point --record at that message, {moment}")
    if cause == NOT_COUNTED:
        relays = (f"a message of {' or '.join(senders)} that relays them" if senders
                  else "a message that relays them")
        return f"point --record at {relays}, {moment}"
    if cause == NOT_STANDING:
        return (f"{author} must be provisioned as a standing identity before a relay of "
                "theirs counts; then have it send the operator's words again in its "
                f"message tool's words field, and point --record at that message, {moment}")
    return (f"ask {author} to send the operator's words again in its message tool's words "
            "field, each quote exactly as heard and the question in asked, and point "
            f"--record at that message, {moment}")


@dataclass(frozen=True)
class Unmarked:
    """Why a reply marks no question, said once to its sender: `cause`, in words, and
    `cure`, what to do about it, each a sentence without its closing stop."""

    cause: str
    cure: str


def unmarked(got, *, cures: str | None) -> Unmarked:
    """Why the reply comms answered `got` for (`operator_words`) marks no question, by its
    `case`, and the cure worded for the door `cures` names: the words field for `tool`
    and `connector`, a message file for `cli`, and no field for any other value or
    None. Nobody whose words wouldn't count is told to send words."""
    author = got.author
    senders = tuple(got.senders or ())
    cause = case(got)
    if cause == OWN_LANE:
        return Unmarked(
            "it came from the operator's own lane with neither the person mark nor the "
            "operator's words",
            "Reply again from your own terminal, or more briefly from the comms page")
    if cause == NOT_COUNTED:
        names = f" ({' or '.join(senders)})" if senders else ""
        return Unmarked(
            f"{author} may not carry the operator's words",
            "Nothing to send: it stays open until the operator answers, or a name that "
            f"may carry their words does{names}")
    if cause == NOT_STANDING:
        return Unmarked(
            f"{author} may carry the operator's words but was not a verified standing "
            "identity when it sent",
            f"Have {author} provisioned as a standing identity, then reply again with the "
            "operator's words")
    field = {_CLI: ": in a message file (--message-file)",
             _TOOL: ": in the words field", _CONNECTOR: ": in the words field"}
    return Unmarked(
        f"{author} may carry the operator's words and sent none that count",
        f"Reply again with the operator's exact words{field.get(cures or '', '')}")


__all__ = ["INTERFACE", "MESSAGE", "NOT_COUNTED", "NOT_STANDING", "NO_WORDS", "OWN_LANE",
           "TYPED", "Heard", "Unmarked", "case", "compose", "comms_api", "of_message",
           "unmarked"]
