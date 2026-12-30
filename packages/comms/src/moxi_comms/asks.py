"""Questions a send asks: the seam a module that keeps questions plugs into.

comms records no question itself. A module that keeps them declares one entry point in
the group `moxi.comms.asks`, and comms never imports it:

    [project.entry-points."moxi.comms.asks"]
    some = "some_package.asks:PROVIDER"

The target is an object (a module will do) with three functions, each taking and
answering plain dicts, so the two sides share no types. Keys a side doesn't know are
left alone, so either side may add one.

**`prepare(request)`**, before anything is posted, once per send that names questions
(`--ask`, `--asks`) or that the gate has to decide (below). `request`:

* `sender`: the sender's qualified comms name;
* `ask`: the new questions, each one sentence (`--ask`), in order;
* `asks`: refs of questions already recorded (`--asks`), as typed;
* `on`: where the questions go (`--on`), or None;
* `folder`: the sender's own working folder, an absolute path, or None: the process's
  on the command line and `api.send`, the folder the sender's session registered from on
  comms' tools;
* `see`: present only on a send with `--see`: references for every new question it
  asks, each a pointer, in order;
* `to`: every recipient the send resolved, each a qualified comms name, in order. A
  provider that doesn't read it sends as before.

It answers:

* `refusal`: None, or the text a refused send says. Nothing is posted.
* `uses_rounds`: whether a target was found that keeps questions. False: nothing is
  recorded, the gate passes, and each `ask` sentence is posted as a plain `Question:`
  line.
* `block`: text comms adds after the sender's own, "" for none.
* `notes`: lines the send's output carries.
* `plan`: anything; handed back to `record` as it is.
* `see`: true once it has read the request's `see`. A send with `--see` whose answer,
  with `uses_rounds`, doesn't say so is refused with nothing posted, so a provider that
  doesn't know the key never drops the references unseen.

**`record(plan, message_id)`**, after the post, on a send whose `prepare` asked
something (`ask` or `asks`) and found a target. It answers `lines` (what the send's
output says, such as the id each new question was recorded as), and `failed`: None, or
why nothing (or not everything) was recorded, with `commands`, the commands that record
it by hand. A failure leaves the message sent: its output says `NOT recorded`, the
reason and each command, and the send exits 1. `lines` has one line for each question
recorded or marked as put, and nothing else: while it has any, the provider holds the
message's ask and counts it as those questions, so comms marks the message as kept by the
provider's entry name (`kept_asks.py`) and counts it no more itself.

**`replied(reply)`**, after a reply posts whose sender is a person or that carries a
words line (the operator's quotes, `words.py`), whoever sent it; an agent's reply with
neither is not handed over. Whether the words count as the operator's is the provider's
to ask (`api.operator_words`). `reply`: `reply_id`, `referent_id` (the message it
answers), `by` (the sender's qualified comms name) and `cures`, which says what
the sender has to act with: `cli` (command lines and flags; the comms page's send hands
this one too), `tool` (comms' tools and their parameters) or `connector` (the chat's
tools, which run no command), so the provider can word what it answers for that sender.
It answers `lines`, `failed` and `commands` as `record` does. Every line is in the
answer the sender gets: printed at the terminal, among the send's notes in comms'
tools and the chat's, and on the comms page after the words of the delivery
(`SendResult.reply_notes`). A failure says `not marked` with the reason. The terminal
and comms' tools then list each command. The chat and the comms page follow the reason
with "What was not marked is still open." A failure leaves the reply posted.

**`completed(call)`**, optional, after each completed call of one of the connector's four
tools, in a thread of the connector's process, while the answer goes out. `call`:
`identity` (the name the call acted for), `tool`, `request` (the call's id in the chat's
activity, `api.chat_activity`), `start`, `end` (Unix seconds) and `seq` (the record's
number for the end). Its answer is ignored; an exception is logged, and the call's answer
is as it was. A provider without it is never called, and nothing else changes.

An exception from `prepare` refuses a send that names questions, and lets a send the
gate only had to decide post with a NOTE. An exception from `record` or `replied` is
said as a failure.

**The gate.** A message to a person other than the chat (the user's own name, voice's
`speech` binding of it, any binding of another person kind), whose sender typed posture
`once`, `open` or `optional` and named no question, is refused while a provider answers
and the target it finds keeps questions. The chat (`[connector] identity` and any
binding of the `connector` kind) is never gated, nor is a reply with no typed posture,
nor any send of a person's own.

**The setting.** `[asks] person_answers`: `require` (the default) runs the gate and the
two hand-offs; `off` runs none of them, and `--ask` is refused as it is with no
provider.

One provider is used. Two or more in the group, or one that doesn't load, is as none:
logged once, and sends work as they do without one.
"""

from __future__ import annotations

import logging
import threading

log = logging.getLogger("comms.asks")

#: The entry-point group a module plugs its provider into.
GROUP = "moxi.comms.asks"

#: `[asks] person_answers`' values.
REQUIRE, OFF = "require", "off"

#: The postures that say the sender wants an answer.
WANTS_ANSWER = ("once", "open", "optional")

#: What a send with `--ask` is refused with when nothing records questions.
NO_PROVIDER = "no module records questions"

#: The note a send carries when no target keeps questions.
NO_TARGET_NOTE = ("No project here keeps questions in rounds, so nothing was recorded. "
                  "To record them, pass --on with a round or a project that has a rounds "
                  "folder.")
NO_TARGET_NOTE_TOOL = ("No project here keeps questions in rounds, so nothing was "
                       "recorded. To record them, set on to a round or a project that has "
                       "a rounds folder.")

#: The line that teaches the options, in the command line's words and in the tools'.
TAUGHT = ("A message that wants the user's answer names its questions with --ask "
          "\"<sentence>\" or --asks <ref>; they're kept in rounds.")
TAUGHT_TOOL = ("A message that wants the user's answer names its questions in ask (each "
               "a sentence) or asks (refs); they're kept in rounds.")

_lock = threading.Lock()
_found: list = []           # [(entry name, provider) or None], once read


def _entries():
    """The group's entries, each a `moxi.modules.Extension`. Never raises."""
    from moxi import modules

    return modules.extensions(GROUP)


def _load():
    from moxi import modules

    entries = _entries()
    if not entries:
        return None
    if len(entries) > 1:
        log.warning("%d modules answer %s (%s); comms uses none of them", len(entries),
                    GROUP, ", ".join(sorted(e.name for e in entries)))
        return None
    (entry,) = entries
    try:
        target = entry.load()
    except Exception as exc:  # noqa: BLE001
        cause = exc.__cause__ if isinstance(exc, modules.ExtensionError) else exc
        log.warning("%s's provider %s doesn't load: %s: %s", GROUP, entry.name,
                    type(cause).__name__, cause)
        return None
    missing = [f for f in ("prepare", "record", "replied")
               if not callable(getattr(target, f, None))]
    if missing:
        log.warning("%s's provider %s has no %s; comms uses none", GROUP, entry.name,
                    ", ".join(missing))
        return None
    return entry.name, target


def _loaded():
    with _lock:
        if not _found:
            _found.append(_load())
        return _found[0]


def provider():
    """The one provider the group holds, or None. Read once per process."""
    found = _loaded()
    return None if found is None else found[1]


def provider_name() -> str | None:
    """The entry name of the one provider the group holds, or None."""
    found = _loaded()
    return None if found is None else found[0]


def forget() -> None:
    """Read the group again at the next `provider()`."""
    with _lock:
        _found.clear()


def setting(env=None) -> str:
    """`[asks] person_answers`, read at this use."""
    from . import config

    return config.load(env=env).asks.person_answers


def active(env=None):
    """The provider, while one answers and the setting is `require`; else None."""
    found = provider()
    if found is None:
        return None
    return found if setting(env) == REQUIRE else None


def taught(env=None) -> bool:
    """Whether the taught line is shown: a provider answers and the setting asks for it.
    A config that doesn't load reads no."""
    try:
        return active(env) is not None
    except Exception:  # noqa: BLE001 - a broken config teaches nothing
        return False


def completed(call, env=None) -> None:
    """Hand the active provider's optional `completed` one completed call of the
    connector's tools, a dict (above). Never raises: a provider without it is skipped, and
    a failure, its config's included, is logged."""
    try:
        found = active(env)
        hook = getattr(found, "completed", None)
        if callable(hook):
            hook(dict(call))
    except Exception:  # noqa: BLE001 - a provider's failure changes no answer
        log.exception("the asks provider's completed failed")


def _texts(value) -> list:
    if not isinstance(value, (list, tuple)):
        return []
    return [str(v) for v in value if isinstance(v, str)]


def outcome(answer) -> tuple[list, str | None, list]:
    """`(lines, failed, commands)` from a `record` or `replied` answer, read leniently."""
    if not isinstance(answer, dict):
        return [], "the provider answered nothing comms can read", []
    failed = answer.get("failed")
    return (_texts(answer.get("lines")), None if failed is None else str(failed),
            _texts(answer.get("commands")))


def reads_see(answer) -> bool:
    """Whether a `prepare` answer says it read the request's `see`."""
    return isinstance(answer, dict) and answer.get("see") is True


def prepared(answer) -> tuple[str | None, bool, str, list, object]:
    """`(refusal, uses_rounds, block, notes, plan)` from a `prepare` answer, read
    leniently: an answer that isn't a dict refuses."""
    if not isinstance(answer, dict):
        return "the provider answered nothing comms can read", False, "", [], None
    refusal = answer.get("refusal")
    block = answer.get("block")
    return (None if refusal is None else str(refusal), bool(answer.get("uses_rounds")),
            block if isinstance(block, str) else "", _texts(answer.get("notes")),
            answer.get("plan"))
