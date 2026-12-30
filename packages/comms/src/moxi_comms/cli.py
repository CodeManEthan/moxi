"""`moxi comms` -- the canonical agent-facing surface: four verbs that ACT, three that read.

    moxi comms send <name[,name...]> "text"   --posture none|optional|once|open
                                         [--cap N | --no-cap] [--standing]
                                         [--reply-to ID] [--audience NAME] [--held]
                                         [--steer] [--expires DURATION|never]
                                         [--new] [--new-name] [--check]
                                         [--ask SENTENCE]... [--asks REF,...]
                                         [--on ROUND|PROJECT]
    moxi comms reply <message-id> "text"      [--posture none|optional|once|open]
                                         [--cap N | --no-cap] [--standing]
                                         [--audience NAME] [--held] [--steer]
                                         [--expires DURATION|never] [--check]
                                         [--ask SENTENCE]... [--asks REF,...]
                                         [--on ROUND|PROJECT]
    moxi comms send|reply ... --message-file FILE   (the file in place of "text")
    moxi comms remove <message-id>            [--json]
    moxi comms agents                         [--seats | --json]
    moxi comms history <identity>             [--limit N]
    moxi comms help [<term>]
    moxi comms whois <name>
    moxi comms explain <identity> [<message-id>]
    moxi comms notices [--json | --resolve MESSAGE-ID RECIPIENT --as NAME]
    moxi comms unseen [--json | --send-again|--let-go MESSAGE-ID RECIPIENT --as NAME]
    moxi comms cache [<name> | <session-id>] ...   (the policy's cache callers only)
    moxi comms doctor
    moxi comms migrate [--dry-run]
    moxi comms exit-session <name> [--scope S | --global] [--wait-s 30]

The fence the verbs keep: nothing agent-facing reaches the provisioner credential, and
the verbs that ACT stay four (`send`, `reply`, `agents`, `history`).

`help` is local, read-only and static: no daemon round-trip, no credential, no network.
It prints from a table compiled into the package, so it works with comms entirely
offline -- it teaches READING, not liveness, the same posture as the start injection.

`whois` is a reader on the same terms: it reads at most one holder-authored card file and
touches nothing else -- strictly less than `help`, which at least reads a compiled-in
table. A card is written with an ordinary file write and never with a comms verb, which is
exactly how the card surface avoids becoming a fifth ACTING verb.

`explain` is a diagnostic for whoever is at the terminal when an agent has gone quiet:
it asks the daemon every live fact behind one identity's delivery, the cursor among
them, and it acts on nothing. It touches no credential. It differs from the other two
readers in reaching the daemon at all, so it is the first reading verb that can be told
"comms offline" -- and when it is, it prints the cursor anyway, read from comms' store,
because the cursor is the one durable fact.

`cache` reads any agent's prompt-cache state. It answers only a caller the config file's
`[policy] cache_callers` names (the operator by default), found the way `send` finds a
sender -- a fence for agents that follow the rules, not a lock. It posts nothing and
changes nothing.

`doctor` reads what this box's comms is and where it lives. It prints the device and
comms' five directories under Moxi's roots (`moxi.paths`), the config file, the backend
and where it came from, the secrets chain, the adapter binaries
on PATH and whether the daemon answers. It writes nothing, posts nothing, and exits 0
unless the daemon is configured (a config file or `MOXI_COMMS_BACKEND`) and down.

`exit-session` ends a headless session (`moxi comms codex --headless`) by its name: it
finds the live claim file that holds the name and asks that adapter's claim socket to
`end` the session, then waits for the name to be released. It refuses a name nobody
holds and a session with a person in it. It posts nothing and reaches no credential.

Send boundary, enforced here:
  * an unbound EPHEMERAL name is an honest error at the verb -- a retired agent-N is
    nobody and the number is never reused;
  * a CHOSEN name accepts, deferring when unbound, with an explicit notice -- declared
    latency, never a silent success. A `moxi comms send` to an identity the binding history
    has never seen bound (a bare name is the global identity; `x@S` is x@S), with no
    standing row, is refused unless the sender passes `--new-name`;
  * an UNDECLARED STANDING name is an honest error too -- but nothing in a bare name
    distinguishes it from a chosen one, so the sender declares the expectation with
    `--standing` and the verb checks it against the directory. Without the flag,
    behaviour is unchanged: no row means chosen, which means accept and defer. The
    declaration is verb-level only; it never appears in the machine line or the record.
  * `reply` obeys the same rules, applied to the target it derives from the referent's
    author, and writes the referent's id into the machine line as `re:<message_id>` --
    the record's own correlation, because a post carries no reply field.
  * `--audience` on either verb writes `[audience:<name>]` on line zero. A reply
    carries the ask's audience: the verb copies it when the replier passes none, accepts
    one where the ask had none, and REFUSES a different one -- a message for someone
    else is a new send, not a reply. `send --reply-to` is a reply with the referent
    explicit and gets the same table.
  * every new `moxi comms send` (no `--reply-to`) states `--posture`: `none` writes
    `[no reply]`, `optional` writes `[reply-optional]` (a reply only if the recipient has
    something to add; nothing is owed), `once` writes `[reply-once]`, and `open` writes
    `[open]`, which makes the message the root of an open thread with limits. Without it
    the send is refused, exit 2, posting nothing. A reply needs none: it takes its
    posture from what it answers. A reply to a verified `[no reply]` is refused. A reply
    to `[reply-once]` or `[reply-optional]` goes out `[no reply]`, closing the exchange,
    unless it asks back with `--posture once`; `--posture open` there is refused. A
    reply in an open thread is open. Any other reply is open, with no explicit token.
  * open threads: a thread is derived from the record at each reply, by walking `re:`
    up to its root. Only a verified root carrying `[open]` makes one. A reply in it is
    refused once the thread has had its cap of verified replies (`--cap N` or `--no-cap`
    from its opener, on the send or a later reply of the opener's in it, else
    `[threads] reply_cap`, default 8), once its newest message has been readable by the
    replier for an hour (the daemon's `readable` query says when it was handed over),
    or after a `--posture none` reply in it. An answer to a verified `[reply-once]` in it
    that someone else wrote still posts. The verb writes `[1 reply left]` and
    `[last reply]` on the replies that leave one and that close it. A read that fails
    or may be cut short lets the reply through with a NOTE.
  * the exempt sender: the operator (any lane whose sender is `operator`). No posture
    refusal applies: the operator's new send with no `--posture` is open, with no
    `[open]`, and a posture passed is written as passed. The `--cap` refusals still apply.
  * the single-reply refusal: a plain `moxi comms send` whose
    recipients include someone holding a verified, unexpired `[reply-once]` ask to this
    sender, still unanswered in the record, posts nothing and names the cure --
    `moxi comms reply <id>`, or `--new` for a message on another subject. The daemon only
    nominates candidate asks; the verb decides on its own read of the record, and every
    read that fails lets the send through with a NOTE. This refusal never applies to the
    exempt sender; the cold-cache hold below holds the operator's message like anyone's.
  * questions (`asks.py`): `--ask SENTENCE` (any number), `--asks REF,...` and `--on
    ROUND|PROJECT` name the questions a message puts to the user, which the module that
    answers `moxi.comms.asks` checks before the post and records after it. Without such
    a module, or with `[asks] person_answers = "off"`, `--ask` and `--asks` are refused.
    While one answers, a send or reply to a person other than the chat whose typed
    `--posture` is once, open or optional and that names no question is refused, where
    its target keeps questions; elsewhere it posts with a line saying so. A reply with
    no `--posture`, and every send of a person's own, is never checked. A person's
    reply is handed to the module after it posts.
Resolution is tier/route resolution, never a liveness check: nothing about delivery
timing is inferred from it.

The cold-cache hold is a separate step after resolution. THE RULE: a message reaches a
bound agent live only when comms has read its cache as warm, or as fresh (nothing cached
to lose). The verdict is the daemon's own read, carried in its `session` answer for each
bound recipient, so it is the read the daemon delivers by. A recipient whose cache reads
cold, on any adapter, is HELD: the message is posted as an ordinary one, exit 0, and
waits for that session's next start, /clear, compaction or turn (an `agent-N` has only
its current session, and its held mail ends with its binding). The `sent` line comes
first, one `held:` line per held recipient with when its cache went cold, and the last
line says when each held recipient reads it. A recipient whose session a usage limit has
stopped (its read is `unknown`, code `limit-blocked`) is held the same way, and its
`held:` line says since when.
Recipients that pass get the message now. An agent comms has no clock for, a model with
no lifetime row included, reads `no-cache` and gets its mail at once, and the send
reports it `unchecked` with a line saying why, since it may wake a cold session. A read
comms cannot make refuses the whole post -- nothing posted, exit 75 (`TEMPFAIL`, outcome
`cache-unread`) -- and the refusal opens with "Nothing was sent:" and each refused
recipient's reason, and closes with "Nothing was sent.": a bound recipient whose read is
`unknown` for another reason (no session id yet, a transcript comms cannot read), a
failed `session` query, a name that unbound while comms checked it, and, with `[cache] required = true`, a read
that finds the cache module missing. There is no size exception and no sender exemption: the operator's
lane and every reserved name are held like any agent. There is no
override. On every exit path the outcome line is last and every NOTE comes before it,
so the last line tells the truth. The verb's check decides what it says; the daemon
checks again at every delivery, and that check is the enforcement.

`--held` writes `[held]` on line zero. The daemon holds the message until the
recipient's next turn, or until its session starts, is cleared or is compacted; nothing
wakes it for this message alone. It holds a warm recipient too. It reads the recipients'
caches like any send and is accepted for every recipient; to the operator it is ignored,
with a NOTE.

`--steer` asks the daemon, in the same `session` read, whether each bound recipient's
session would take this sender's message mid-turn, by what its adapter told. A recipient
it answers no for gets a NOTE that the message waits until the turn ends; the message is
posted all the same, exit 0. Where the adapter told nothing, nothing is said.

Length is the verb's business too. The record seam declares `max_content_length`, the
one cap on one message; the verb checks it before any credential is resolved, and a
message over it is refused with nothing posted. Comms does not split a message.
"""

from __future__ import annotations

import argparse
import dataclasses
import json
import logging
import os
import sqlite3
import sys
import textwrap
import time

from moxi import exit as moxi_exit, times

from . import (api, archive, attribution, cache, cards, checks, claimfile, claimhold, config,
               directory, glossary, history_page, machine_line, policy, sending)
from .client import DaemonClient, DaemonError, DaemonOffline, DaemonTimeout, VersionMismatch
from .constants import BACKEND_ENV
from .store import books
from .record import RecordError
from .provision import NAMES
from .roster_view import render_agents
from .scoping import identity_of, is_auto_name, project_key
from .sender import MalformedStamp, OperatorRefused, operator_from_env, sender_from_env
# The send path lives in `sending`, the library under this verb and under
# `moxi_comms.api.send`. These names stay readable as `cli.<name>`: callers and rigs
# read the verb's words and `_bodies` here. Every verb exits with `moxi.exit`'s codes.
from .sending import (  # noqa: F401
    ASK_CHECK_NO_ANSWER, CLOSED_BY_CAP, CLOSED_BY_IDLE, CLOSED_BY_NONE, HELD_IGNORED_OPERATOR,
    HELD_NOTE, HELD_NOTE_SESSION_ONLY, NO_REPLY_REFUSED, NOT_BOUND_NOTE, ONCE_ASK,
    ONCE_NOT_OPEN, ONE_LEFT_SENT, OPERATOR, POSTURE_REQUIRED, THREAD_NOTE_MISSING,
    TIER_EPHEMERAL, TIER_STANDING, WOULD_SEND, Context, SendPlan,
    _ago, _bodies, _claim_sender, _cure_flags, _hold_text,
    _open_asks, _refusal_reason, _refused_tag, _reply_checks,
    _reply_targets, _say_notes, _say_would_send, _send, _send_checks, _send_resolved,
    _tag_matches, open_for, send_only_refusal)

log = logging.getLogger("comms.cli")

#: What the command is called when typed: the umbrella's `moxi` and the module's name.
#: `moxi` passes it in as `prog`; the bare `comms` is an opt-in shortcut that runs it.
PROG = "moxi comms"


# --------------------------------------------------------------------------- verbs

def _offline(e: DaemonOffline) -> int:
    """A verb's exit when it could not ask the daemon: `TEMPFAIL` for a daemon that
    didn't answer, and `ERROR` for one whose wire this comms doesn't speak, which trying
    again won't cure until one side is restarted or updated."""
    return moxi_exit.ERROR if isinstance(e, VersionMismatch) else moxi_exit.TEMPFAIL


def cmd_send(args, ctx: Context) -> int:
    """`moxi comms send`: the library's send, rendered. It decides nothing of its own.
    With `--as NAME`, a program's send under the send-only name NAME
    (`cmd_send_under`). On the operator's lane the send runs the person test, and a
    test that holds marks the message (`sending.PERSON_TEST`). With `--message-file`,
    the text and the operator's words come from the file (`_take_message_file`), which
    goes once it is sent (`_remove_message_file`)."""
    tags = [t.strip() for t in args.to.split(",") if t.strip()]
    if getattr(args, "as_name", None) is not None:
        if getattr(args, "message_file", None) is not None:
            ctx.say("--as doesn't take --message-file: a send-only name carries no "
                    "operator's words. Give the text on the command line; nothing was "
                    "sent")
            return moxi_exit.USAGE
        return cmd_send_under(args, ctx, tags)
    taken = _take_message_file(args, ctx)
    if isinstance(taken, int):
        return taken
    args.person = sending.PERSON_TEST
    result = sending.run(ctx, args, tags=tags)
    _remove_message_file(args, ctx, result, taken)
    return _render(ctx, result) if taken is None else _render_words(ctx, result, taken)


#: The send flags `--as` refuses, by their `args` field: each shapes a reply, an ask or
#: a recipient check, and nobody replies to a send-only name.
_NOT_WITH_AS = (("reply_to", "--reply-to"), ("standing", "--standing"),
                ("audience", "--audience"), ("held", "--held"), ("cap", "--cap"),
                ("no_cap", "--no-cap"), ("new", "--new"), ("new_name", "--new-name"),
                ("ask", "--ask"), ("asks", "--asks"), ("see", "--see"), ("on", "--on"))


def cmd_send_under(args, ctx: Context, tags) -> int:
    """`moxi comms send --as NAME TO TEXT`: a send under NAME, a send-only name a program
    registered with `moxi comms send-only add`, with no claim socket: its token is read
    through this process's credential chain, as `api.send_under` does. The posture is
    always `none`; `--expires`, `--steer` and `--check` combine with it, and every
    other send flag is a usage error."""
    for field_name, flag in _NOT_WITH_AS:
        if getattr(args, field_name, None):
            ctx.say(f"--as doesn't take {flag}: nobody replies to a send-only name; "
                    "nothing was sent")
            return moxi_exit.USAGE
    if args.posture not in (None, machine_line.POSTURE_NONE):
        ctx.say(f"--as sends with posture none, not {args.posture}: nobody replies to a "
                "send-only name; nothing was sent")
        return moxi_exit.USAGE
    if not tags:
        ctx.say("send needs at least one recipient; nothing was sent")
        return moxi_exit.USAGE
    if args.expires is not None:
        try:
            sending.expiry_seconds(args.expires)
        except ValueError as exc:
            ctx.say(f"{exc}; nothing was sent")
            return moxi_exit.USAGE
    args.posture = machine_line.POSTURE_NONE
    return _render(ctx, sending.run_reserved(ctx, args, module=None, name=args.as_name,
                                             tags=tags))


def cmd_reply(args, ctx: Context) -> int:
    """`moxi comms reply`: the library's reply, rendered, with the person test on the
    operator's lane as `cmd_send` runs it, and `--message-file` as `cmd_send` takes it."""
    taken = _take_message_file(args, ctx)
    if isinstance(taken, int):
        return taken
    args.person = sending.PERSON_TEST
    result = sending.run(ctx, args)
    _remove_message_file(args, ctx, result, taken)
    return _render(ctx, result) if taken is None else _render_words(ctx, result, taken)


def cmd_remove(args, ctx: Context) -> int:
    """`moxi comms remove`: withdraw one of your messages from every recipient that
    hasn't had it yet. One line per recipient; exit `OK` when it was withdrawn from
    anyone, `REFUSED` when from no one, `TEMPFAIL` with the daemon down."""
    result = sending.delete(ctx, args.message_id)
    if getattr(args, "json", False):
        ctx.say(json.dumps(result.to_dict(), sort_keys=True))
        return result.exit_code
    for line in result.lines():
        ctx.say(line)
    return result.exit_code


def _render(ctx: Context, result: sending.SendResult) -> int:
    """Print what a send said, line by line, and answer its exit code."""
    for line in result.lines():
        ctx.say(line)
    return result.exit_code


def _render_words(ctx: Context, result: sending.SendResult, taken) -> int:
    """`_render` for a send from a message file (`taken`): when it carries words, they
    follow, as the record holds them, read back by the message's id, right after its
    `sent` line; or, for `--check`, the words that would go, after everything else."""
    lines = result.lines()
    if not taken.said:
        return _render(ctx, result)
    if result.outcome == sending.OUTCOME_WOULD_SEND:
        for line in lines:
            ctx.say(line)
        for line in _words_lines(taken.said, taken.asked):
            _say_exact(ctx, line)
        return result.exit_code
    sent = f"sent {result.message_id} "
    after = next((at + 1 for at, line in enumerate(lines) if line.startswith(sent)),
                 len(lines)) if result.posted else len(lines)
    for line in lines[:after]:
        ctx.say(line)
    if result.posted:
        for line in _read_back(ctx, result.message_id):
            _say_exact(ctx, line)
    for line in lines[after:]:
        ctx.say(line)
    return result.exit_code


def _take_message_file(args, ctx: Context):
    """Read `--message-file` into `args` (`text`, `words`, `asked`): the file it read
    (`message_file.MessageFile`), None when the command gives no file, or the exit code
    once a refusal is said. Text on the command line and the file both, or neither, is
    a usage refusal. No refusal quotes the file."""
    import functools

    from . import message_dir, message_file

    path = getattr(args, "message_file", None)
    verb = getattr(args, "verb", None) or "send"
    if path is None:
        if getattr(args, "text", None) is None:
            ctx.say(f"{verb} needs the message: give its text, or --message-file "
                    "FILE; nothing was sent")
            return moxi_exit.USAGE
        return None
    if getattr(args, "text", None) is not None:
        ctx.say(f"{verb} takes its text or --message-file, not both: the file holds "
                "the text. Leave the text off the command line; nothing was sent")
        return moxi_exit.USAGE
    try:
        taken = message_file.read(path, new_file=functools.partial(
            message_dir.new_message_file, ctx.env,
            encoding=message_dir.output_encoding(ctx.out), sweep=False))
    except message_file.FileRefused as exc:
        log.info("message file refused: %s", exc.code)
        ctx.say(f"--message-file {path}: {exc} Nothing was sent.")
        return moxi_exit.USAGE
    args.text = taken.text if taken.text is not None else ""
    args.words = None if taken.said is None else list(taken.said)
    args.asked = taken.asked
    return taken


#: What a send says of its message file once it is posted: gone, or still there.
MESSAGE_FILE_REMOVED = ("the message file was sent and is removed; write a new one for "
                        "another message")
MESSAGE_FILE_LEFT = ("NOTE: the message was sent, but its message file could not be removed "
                     "({why})")


def _remove_message_file(args, ctx: Context, result: sending.SendResult, taken) -> None:
    """Remove the message file `taken` was read from once its message is posted, where it
    lies in the folder comms names for such files (`message_dir.remove_sent`), and say so
    in one line; a removal that fails is a NOTE. The lines come before the send's own, so
    its last line stays last. Nothing after `--check`, a refusal or an outcome comms can't
    tell, and nothing for a file anywhere else."""
    if taken is None or not result.posted:
        return
    from . import message_dir

    gone = message_dir.remove_sent(args.message_file, taken.identity, ctx.env)
    if gone is True:
        ctx.say(MESSAGE_FILE_REMOVED)
    elif gone:
        log.info("message file of msg %s not removed: %s", result.message_id, gone)
        ctx.say(MESSAGE_FILE_LEFT.format(why=gone))


#: What a send from a message file says when the record doesn't give its words back.
WORDS_UNREAD = ("the words could not be read back from the record ({why}); msg {id} "
                "holds what was sent")


def _read_back(ctx: Context, message_id) -> list[str]:
    """The words message `message_id` carries, as the record holds them: `said:` per
    quote, then `asked:`; or the one line that says they could not be read back."""
    from . import words

    try:
        message = ctx.record.get_message(message_id)
    except RecordError as exc:
        log.info("words of msg %s not read back: %s", message_id, type(exc).__name__)
        return [WORDS_UNREAD.format(why="the record could not be read", id=message_id)]
    carried = None if message is None else words.parse(message.content)
    if carried is None:
        why = ("no such message" if message is None else "it ends in no words line")
        return [WORDS_UNREAD.format(why=why, id=message_id)]
    return _words_lines(carried.said, carried.asked)


def _words_lines(said, asked) -> list[str]:
    return ([f"said: {quote}" for quote in said]
            + ([f"asked: {asked}"] if asked is not None else []))


def _say_exact(ctx: Context, line: str) -> None:
    """Say one line of the operator's words so a terminal shows it exactly: as it is
    when the output's encoding writes every character of it, else with the words as a
    JSON string, every character outside ASCII as an escape. Never a `?`, never an
    error."""
    encoding = getattr(ctx.out, "encoding", None) or "utf-8"
    try:
        line.encode(encoding)
    except (UnicodeEncodeError, LookupError):
        label, _, said = line.partition(": ")
        line = f"{label}: {json.dumps(said, ensure_ascii=True)}"
    ctx.say(line)


def cmd_agents(args, ctx: Context) -> int:
    """`moxi comms agents`: who can be messaged.

    The text forms, with and without `--seats`, render the daemon's `agents` answer
    through `roster_view.render_agents`.
    `--seats` adds the mail waiting for each name, which no API function carries.

    `--json` prints `api.roster_rows()`, the rows comms' page shows, as one object:
    `ok` true with `rows`, or `ok` false with `error` (`offline`, `timeout` or
    `failed`) and `detail`. Its exits are `owner --json`'s."""
    if getattr(args, "json", False):
        return _agents_json(ctx)
    try:
        client = ctx.daemon()
    except DaemonOffline as exc:
        ctx.say(f"{exc}\nNothing is addressable while the daemon is down.")
        return _offline(exc)
    try:
        info = client.call("agents")
    finally:
        client.close()
    ctx.say(render_agents(info, seats=getattr(args, "seats", False), now=ctx.clock()))
    # A session that takes mail into its terminal itself: why its mail waits, in its
    # session's words, while some does (queued, or pushed and not taken).
    waiting = info.get("waiting") or {}
    for b in info.get("bindings") or ():
        reason = b.get("unsent_reason")
        if reason and (b.get("qualified") in waiting or b.get("handed")):
            ctx.say(f"unsent: {b['qualified']}: its session's words: {reason}")
    return moxi_exit.OK


def _deadline(ctx: Context) -> float:
    return api.READ_DEADLINE if ctx.deadline is None else ctx.deadline


def _agents_json(ctx: Context) -> int:
    def fail(code: int, error: str, detail: str) -> int:
        ctx.say(json.dumps({"ok": False, "error": error, "detail": detail}))
        return code

    try:
        rows = api.roster_rows(timeout_s=_deadline(ctx))
    except DaemonOffline as exc:
        return fail(_offline(exc), "offline", str(exc))
    except DaemonTimeout as exc:
        return fail(moxi_exit.ERROR, "timeout", str(exc))
    except DaemonError as exc:
        return fail(moxi_exit.ERROR, "failed", str(exc))
    ctx.say(json.dumps({"ok": True, "rows": [dataclasses.asdict(row) for row in rows]}))
    return moxi_exit.OK


def cmd_history(args, ctx: Context) -> int:
    # Spelled once by the one rule: `x@global` reads as `x`.
    identity = identity_of(args.identity)
    window = None
    if is_auto_name(identity):
        # agent-N history is time-scoped to the binding, never the concatenation of
        # every process that ever held the name.
        try:
            client = ctx.daemon()
            try:
                window = client.call("binding_window", {"name": identity})["window"]
            finally:
                client.close()
        except (DaemonOffline, DaemonError):
            ctx.say("comms offline: agent-N history is time-scoped to its binding and "
                    "the daemon holds that window. Showing nothing rather than guessing.")
            return moxi_exit.TEMPFAIL
        if window is None:
            ctx.say(f"{identity}: no binding this daemon has seen. agent-N names are "
                    "never reused, so there is no history to show.")
            return moxi_exit.OK
    with ctx.db() as db:
        room = directory.room_by_name(db, NAMES)
        # The newest messages from or to the name; an older comms' record
        # (`[archive] record`) reads as the start of this one. A reply shows the
        # audience it inherited from a referent the page spans; a referent older than
        # the page is not fetched.
        page = history_page.read(db, ctx.record, room["room_id"] if room else None,
                                 identity, args.limit, window=window)
        rows, effective, from_archive = page.rows, page.effective, page.from_archive
        # The store's drop rows are comms.db's; an archive message has none.
        dropped = _history_dropped(db, [m.id for m, *_ in rows if not from_archive(m)])
    if not rows:
        ctx.say(f"no {NAMES} history for {identity}.")
    for m, ml, author, direction in rows:
        # `re:` is read back out of the machine line -- the record says what it is a
        # reply to, and nothing else is consulted for it.
        # the operator's audit surface, so both words are always spelled out -- the
        # frame line's silent defaults are for a reader mid-turn, not for a review of
        # the record, where "no mark" and "not rendered" must not be confusable.
        ctx.say(f"{m.id}  {times.near(m.timestamp, show_seconds=True)}  {direction:<4} {author.qualified} "
                f"({author.tier}, {attribution.rendered(author.attribution)})"
                f"  -> {', '.join(ml.recipients)}"
                + (f" re:{ml.reply_to}" if ml.reply_to else "")
                + _history_audience(ml, effective)
                + _history_marks(ml)
                + _history_gone(m, {} if from_archive(m)
                                else dropped.get(str(m.id), {})))
        for line in ml.text.splitlines():
            ctx.say(f"      {line}")
    if window is not None:
        ctx.say(f"(time-scoped to the {identity} binding: {window[0]} .. "
                f"{window[1] if window[1] is not None else 'now'})")
    return moxi_exit.OK


def _history_marks(ml) -> str:
    """The posture token, when present, spelled as on line zero: `[no reply]`,
    `[reply-once]` or `[open]`."""
    bits = []
    if ml.open_mark:
        bits.append(machine_line.OPEN_TOKEN)
    elif ml.posture != machine_line.POSTURE_OPEN:
        bits.append(machine_line.POSTURE_TOKENS[ml.posture])
    return "".join(f" {bit}" for bit in bits)


def _history_dropped(db, ids) -> dict:
    """Which of the page's messages left a recipient's queue undelivered, and why: the
    store's `dropped` rows. An older store without them reads as none."""
    try:
        return books.dropped_by_message(db, ids)
    except sqlite3.Error:
        return {}


def _history_gone(m, dropped: dict) -> str:
    """`[withdrawn]` for a message its author deleted (the record keeps it, marked),
    `[expired for <names>]` for the recipients it expired before reaching, and
    `[dropped for <names>: reserved]` for those it waited for until a module reserved
    their name."""
    bits = []
    if getattr(m, "withdrawn_at", None) or books.WITHDRAWN in dropped.values():
        bits.append("[withdrawn]")
    expired = [name for name, why in dropped.items() if why == books.EXPIRED]
    if expired:
        bits.append(f"[expired for {', '.join(expired)}]")
    reserved = [name for name, why in dropped.items() if why == books.RESERVED]
    if reserved:
        bits.append(f"[dropped for {', '.join(reserved)}: reserved]")
    return "".join(f" {bit}" for bit in bits)


def _history_audience(ml, effective: dict) -> str:
    """The audience bit of one history row, spelled out: the audience line zero carries,
    or the one it inherited from a referent in the same page, said as inherited. Nothing
    when neither is known -- history does not claim what it did not read."""
    if ml.audience:
        return f" audience: {ml.audience}"
    inherited = effective.get(ml.reply_to) if ml.reply_to else None
    return f" audience: {inherited} (inherited)" if inherited else ""


def cmd_help(args, ctx: Context) -> int:
    """The vocabulary lookup. Reads `glossary.TERMS` and nothing else.

    Note what this function does NOT touch: `ctx.daemon()`, `ctx.record`, `ctx.db()`.
    That is the whole point -- an agent that met `(unverified)` in a frame needs the
    word explained, and whether the daemon is up has no bearing on what the word means.
    Every other verb has a reason to be offline-fragile; this one must never acquire
    one, and `test_help.py` pins it by running the verb with a socket path that does
    not exist.
    """
    term = getattr(args, "term", None)
    if term is None:
        ctx.say(glossary.render_terms())
        return moxi_exit.OK
    entry = glossary.lookup(term)
    if entry is None:
        # USAGE, not a failure code: the verb worked, the word it was given does not
        # exist.
        ctx.say(glossary.render_unknown(term))
        return moxi_exit.USAGE
    ctx.say(glossary.render_entry(entry))
    return moxi_exit.OK


def cmd_whois(args, ctx: Context) -> int:
    """The card lookup. Reads `cards` and nothing else.

    Same posture as `cmd_help`, and for a sharper reason: an agent runs this at the
    moment it is about to message someone, which is also the moment the context is worth
    spending -- and whether the daemon is up has no bearing on who someone is. So this
    function touches `ctx.daemon()`, `ctx.record` and `ctx.db()` exactly as much as
    `cmd_help` does, which is not at all, and `EXIT_OFFLINE` is unreachable from here.

    Absence answers moxi_exit.OK, deliberately diverging from `help`'s exit-2 miss: a glossary
    miss is a typo against a closed table, while a missing card is the DEFAULT
    state of the world for most identities and a permanent one for parked holders.
    moxi_exit.REFUSED is kept for a request comms will not answer at all (a malformed name, an
    ephemeral); moxi_exit.ERROR for a card that is there and cannot be read.
    """
    result = cards.answer(args.name, claimhold.claim_overlay(ctx.env))
    ctx.say(result.text)
    return {cards.OK: moxi_exit.OK, cards.MISS: moxi_exit.OK,
            cards.REFUSED: moxi_exit.REFUSED, cards.UNREADABLE: moxi_exit.ERROR}[result.status]


def cmd_explain(args, ctx: Context) -> int:
    """Why one message did or did not land, in live facts.

    Five questions decide whether mail landed, each with one place its ground truth
    lives, and the daemon's classifier turns those into four cases. This verb asks the
    daemon the whole table at once and prints the answer, plus the named reason the
    cursor is where it is.

    A READING verb. It posts nothing, advances nothing, and records nothing: asking does
    not change a single fact it reports, and comms keeps no receipts ledger for it to
    write to. What it does touch, and `help` and `whois` do not, is the daemon, and with
    the daemon down comms' store, read-only. It reaches no credential, no network and no
    provisioner secret.

    With the daemon down it still prints the cursor, which is the one durable fact,
    and says plainly that the rest is unknowable rather than showing a blank where a
    binding would be. Asked about one message, it also reads from the store whether
    that message was dropped for this name, withdrawn, expired or reserved, which is
    durable too.
    """
    identity = args.identity
    try:
        client = ctx.daemon()
    except DaemonOffline as exc:
        ctx.say(str(exc))
        ctx.say("\n".join(_wrap(
            "The binding, the adapter kind and the last delivery are daemon memory, so "
            "with the daemon down there is nothing to read them out of. The cursor is in "
            "comms' store and survives, so here is that much.", 76)))
        ctx.say("")
        qualified = identity_of(identity)
        older = None if args.message_id is None else archive.explained(
            books.read_archive_skipped(), args.message_id, qualified)
        if older is not None:
            for line in _older_explain(qualified, args.message_id, older):
                ctx.say(line)
        elif args.message_id is not None:
            dropped = books.read_dropped(qualified, args.message_id)
            hands = books.read_hands(name=qualified, message_id=args.message_id)
            if hands:
                from .daemon import CASE_REASONS, CASE_UNSEEN
                from .unseen import view as unseen_view

                ctx.say(f"{qualified}   {CASE_UNSEEN}   message {args.message_id}")
                ctx.say("")
                ctx.say("\n".join(_wrap(CASE_REASONS[CASE_UNSEEN], 74, "  ")))
                ctx.say("")
                for line in _field("sent", _hand_fact(unseen_view(hands[-1]))):
                    ctx.say(line)
            elif dropped is not None:
                from .daemon import CASE_REASONS

                ctx.say(f"{qualified}   {dropped}   message {args.message_id}")
                ctx.say("")
                ctx.say("\n".join(_wrap(CASE_REASONS[dropped], 74, "  ")))
                ctx.say("")
        ctx.say(_render_cursor(books.explain_cursor(books.read_cursor(qualified))))
        return _offline(exc)
    try:
        try:
            qualified = client.call("resolve", {"name": identity})["qualified"]
        except DaemonError as exc:
            # The daemon refuses a retired identity (an agent-N whose binding ended, or
            # an `x@S` retired in the directory) by name, and that refusal is already the
            # whole answer to "why did my message not land". Print it as it came.
            ctx.say(_refused_tag(identity, exc))
            return moxi_exit.REFUSED
        info = client.call("explain", {"identity": qualified,
                                       "message_id": args.message_id})
    finally:
        client.close()
    ctx.say(_render_explain(info))
    for line in _wrapper_status(qualified, ctx.env):
        ctx.say(line)
    return moxi_exit.OK


def cmd_owner(args, ctx: Context) -> int:
    """Which comms identity owns one session id now, and whom it awaits.

    A READING verb, for a program that nudges idle sessions, which asks it whether a
    session it may nudge is a director with an ask out. It prints `api.owner()`: one
    `owner` query to the daemon, which answers from `session_owner` and computes
    `awaiting` exactly as the Stop hook's `owed` query does. A claim file it can't read
    leaves only the directors empty, which the verb doesn't print. It posts nothing,
    writes nothing, reaches no credential, and changes no hold, pend, delivery or ask.

    Exit `OK` is an answer, with or without an owner: a session no live binding holds is
    an answer (`owner` null), not a failure. Every other exit is a read that failed:
    `USAGE` an empty session id, refused before the daemon is asked; `TEMPFAIL` the
    daemon is down or closed the connection; `ERROR` the daemon speaks a comms wire
    version this comms doesn't, timed out, or answered an error. With `--json` each of
    these prints one JSON object on stdout, `ok` true with the answer or false with
    `error` and `detail`.
    """
    sid = args.session_id.strip()

    def fail(code: int, error: str, detail: str) -> int:
        if args.json:
            ctx.say(json.dumps({"ok": False, "session_id": sid, "error": error,
                                "detail": detail}))
        else:
            ctx.say(f"{sid or '(empty)'}: {detail}")
        return code

    if not sid:
        return fail(moxi_exit.USAGE, "refused", "a session id is required")
    try:
        got = api.owner(sid, timeout_s=_deadline(ctx))
    except DaemonOffline as exc:
        return fail(_offline(exc), "offline", str(exc))
    except DaemonTimeout as exc:
        return fail(moxi_exit.ERROR, "timeout", str(exc))
    except DaemonError as exc:
        return fail(moxi_exit.ERROR, "failed", str(exc))
    out = {"ok": True, "session_id": got.session_id, "owner": got.identity,
           "adapter": got.adapter, "awaiting": list(got.awaiting)}
    if args.json:
        ctx.say(json.dumps(out))
    elif out["owner"] is None:
        ctx.say(f"{sid}: no live binding owns this session.")
    else:
        waits = ", ".join(out["awaiting"]) or "nobody"
        ctx.say(f"{sid}: owned by {out['owner']} ({out['adapter']}); awaiting {waits}.")
    return moxi_exit.OK


#: How many of a wrapper's newest status lines `moxi comms explain` prints.
WRAPPER_STATUS_SHOWN = 5


def _wrapper_status(qualified: str, env) -> list:
    """The newest lines of an `opencode` wrapper's status line for this name: what it
    said while its window covered its own terminal. Read from the session file the
    wrapper writes; nothing when there is none."""
    from .adapters import opencode_record, opencode_roster
    from .config import ConfigError

    path = opencode_roster.session_path(qualified)
    try:
        agent = opencode_roster.load(env=env).agents.get(qualified)
        if agent is not None:
            path = agent.session_file
    except ConfigError:
        pass
    lines = opencode_record.status_lines(path)[-WRAPPER_STATUS_SHOWN:]
    if not lines:
        return []
    return ["", "moxi-comms-opencode status (newest last):"] + [
        f"  {times.near(row.get('at'), show_seconds=True) if row.get('at') else '?'}  {row.get('text', '')}" for row in lines
        if isinstance(row, dict)]


#: Who `moxi comms cache` answers: the config file's `[policy] cache_callers`, the
#: operator by default. Exit 2.
CACHE_REFUSED = "moxi comms cache answers {callers} only; nothing was read."


def _cache_refused(ctx: Context) -> str:
    callers = policy.for_env(ctx.env).cache_callers
    names = " and ".join(("the operator" if c == OPERATOR else c) for c in callers)
    return CACHE_REFUSED.format(callers=names)


def _cache_caller(ctx: Context) -> str | None:
    """The caller's name if it may run `moxi comms cache`, else None. It resolves names in no
    scope: a name is read by the one rule.

    Identified exactly as `send` identifies a sender: the operator's terminal is
    `MOXI_COMMS_OPERATOR` with no claim beside it, and any other caller is a claim whose
    qualified name is one of `[policy] cache_callers` (a global identity's
    process carries `MOXI_COMMS_NAME` and `MOXI_COMMS_GLOBAL=1`). Both stamps at once, a
    malformed stamp, or no identity: refused.
    """
    env = claimhold.claim_overlay(ctx.env)
    project = project_key(env=env)
    try:
        operator_id = operator_from_env(env)
    except OperatorRefused:
        return None
    if operator_id is not None:
        return OPERATOR
    try:
        sender = sender_from_env(env, project)
    except MalformedStamp:
        return None
    if sender is not None and sender.qualified in policy.for_env(ctx.env).cache_callers:
        return sender.qualified
    return None


def cmd_cache(args, ctx: Context) -> int:
    """Whether each agent's prompt cache has expired.

    A READING verb. The kind and age of a name are the daemon's own read, from its
    `session` answer: the read the daemon delivers by, so what the operator hears and
    what a sender is told cannot disagree. A raw session id is read here, through
    comms' cache seam (`cache.clock_state`), with no evidence. A caller the policy does
    not name reads nothing.
    """
    caller = _cache_caller(ctx)
    if caller is None:
        ctx.say(_cache_refused(ctx))
        return moxi_exit.REFUSED
    try:
        client = ctx.daemon()
    except DaemonOffline as exc:
        ctx.say(f"{exc}\nWhich session sits behind a name is daemon memory; with the daemon "
                "down, only a raw session id can be read.")
        ids = [a for a in args.targets if cache.SESSION_ID_RE.match(a)]
        if not ids:
            return _offline(exc)
        for i in ids:
            ctx.say(cache.spoken_line(cache.kind_of(cache.target_for_session_id(i))))
        return _offline(exc)
    targets = []
    refused = False         # a name resolution refused (retired): exit 3
    try:
        wanted = list(args.targets)
        if not wanted:
            wanted = [b["qualified"] for b in client.call("agents").get("bindings", [])]
            if not wanted:
                ctx.say("no live bindings; there is no agent to read.")
                return moxi_exit.OK
        for arg in wanted:
            if cache.SESSION_ID_RE.match(arg):
                targets.append(cache.target_for_session_id(arg))
                continue
            try:
                qualified = client.call("resolve", {"name": arg})["qualified"]
            except DaemonError as exc:
                targets.append(cache.target_for_name(arg, error=str(exc)))
                refused = True
                continue
            targets.append(cache.session_target(client, qualified))
    finally:
        client.close()
    for target in targets:
        ctx.say(cache.spoken_line(cache.kind_of(target)))
    return moxi_exit.REFUSED if refused else moxi_exit.OK



# --------------------------------------------------------------------------- doctor

#: The adapter binaries `moxi comms doctor` looks for.
DOCTOR_BINARIES = ("claude", "codex", "opencode")
#: The doctor's Windows notes under `codex` describe how the agent sends and when its shell runs.
CODEX_WINDOWS_SANDBOX = (
    "On Windows, agents send with comms' tools. The unelevated sandbox blocks shell writes "
    "to comms' named pipe. Keep comms' [mcp] enabled for replies.",
    "With no Windows sandbox selected, Codex runs workspace-write sessions read-only and blocks "
    "shell commands. See [windows] sandbox in Codex's config.toml "
    '("unelevated" or "elevated") at https://learn.chatgpt.com/docs/windows/windows-sandbox',
)
#: How long one `<binary> --version` may take before doctor says so and moves on.
DOCTOR_VERSION_TIMEOUT = 5.0


def _binary_version(path: str) -> str:
    import subprocess

    try:
        proc = subprocess.run([path, "--version"], capture_output=True, text=True,
                              timeout=DOCTOR_VERSION_TIMEOUT, stdin=subprocess.DEVNULL,
                              env=dict(os.environ))
    except (OSError, subprocess.SubprocessError) as exc:
        return f"version not read ({exc})"
    first = (proc.stdout or proc.stderr or "").strip().splitlines()
    return first[0] if first else f"version not read (exit {proc.returncode})"


def _device_label() -> str:
    """This box's device label for comms, read without writing the device id."""
    from moxi import paths as moxi_paths

    from .paths import LAYOUT

    where = moxi_paths.core().state_dir() / moxi_paths.DEVICE_ID
    try:
        label = LAYOUT.device(create=False)
    except OSError as exc:
        return f"ERROR: {where} cannot be read ({exc.strerror or exc})"
    return f"none set yet (no id in {where})" if label is None else label


#: The directories `moxi comms doctor` prints: comms' own under each of Moxi's roots.
DOCTOR_DIRS = ("data", "state", "cache", "config", "runtime")


#: The fix `moxi comms doctor` gives a policy director whose name holds no standing row.
NOT_PROVISIONED = ("{name} is not provisioned, so it directs nobody; provision it with "
                   "`moxi-comms-provision --standing {name}`, or check the spelling")


def policy_rows(names, *, env=None) -> list:
    """`moxi comms doctor`'s lines for `[policy] directors` (`names`, qualified): the
    names, each marked by whether it holds a standing row now, then a warning with the
    fix for each that doesn't. A policy director directs only once provisioned."""
    from .directory import provisioned

    if not names:
        return [("directors", "policy: none ([policy] directors is empty)")]
    held = provisioned(names, env=env)
    if held is None:
        return [("directors", f"policy: {', '.join(names)} (comms.db can't be read, so "
                              "whether each is provisioned is unknown)")]
    marked = [name if name in held else f"{name} (not provisioned)" for name in names]
    return [("directors", f"policy: {', '.join(marked)}"),
            *(("", "warning: " + NOT_PROVISIONED.format(name=name))
              for name in names if name not in held)]


def cmd_doctor(args, ctx: Context) -> int:
    """What this box's comms is and where it lives. Read-only."""
    import shutil

    from moxi import paths as moxi_paths

    from . import record as gw, secrets
    from .paths import LAYOUT, daemon_socket

    def row(label: str, value: str) -> None:
        ctx.say(f"{label:<10}  {value}")

    # Where this process keeps comms' files: its five directories under Moxi's roots
    # (`moxi.paths`), as this process resolves them.
    row("device", _device_label())
    for name in DOCTOR_DIRS:
        row(f"  {name.upper()}", str(getattr(LAYOUT, f"{name}_dir")()))

    configured = bool(ctx.env.get(BACKEND_ENV))
    try:
        cfg = config.load(env=ctx.env)
        configured = configured or cfg.source != "defaults"
        row("config", cfg.source if cfg.source != "defaults"
            else f"none ({config.config_path(ctx.env)} does not exist)")
        choice = gw.backend_choice(None, env=ctx.env)
        row("backend", f"{choice.name} ({choice.describe()})")
        chain = secrets.from_config(cfg, env=ctx.env)
        row("credentials", chain.describe_steps()
            + ("" if tuple(cfg.credentials.chain) != tuple(secrets.default_chain())
               else " (the default)"))
        required = cfg.cache.required
        owner_row = checks.queue_owner_rows(ctx.env)[0]
        row("queue owner", owner_row.detail)
        for label, line in policy_rows(cfg.policy.directors, env=ctx.env):
            row(label, line)
    except (config.ConfigError, RecordError) as exc:
        row("config", f"ERROR: {exc}")
        required = False

    # The cache module, which the cold-send hold reads through (an optional module).
    found = cache.module()
    row("cache", cache.describe_module(found))
    refusal = cache.required_refusal(required=required, found=found)
    if refusal:
        row("", "[cache] required is true, so the daemon refuses to start")

    # Other programs, found on PATH the way their users find them. comms' own entry
    # points are never looked up there (`moxi.paths.script` names them).
    for name in DOCTOR_BINARIES:
        path = moxi_paths.which(name, {**os.environ, **ctx.env})
        row(name, f"{path}, {_binary_version(path)}" if path else "not on PATH")
        if name == "codex":
            from .adapters.codex_wrapper import _host_refusal

            reason = _host_refusal(ctx.env)
            if reason is not None:
                row("", "moxi comms codex is refused here, as turns' Codex host can't "
                    f"start: {reason}")
            if sys.platform == "win32":
                for note in CODEX_WINDOWS_SANDBOX:
                    row("", note)

    socket_path = ctx.socket_path or daemon_socket()
    try:
        # The hello is the whole question: the daemon answers, and speaks this wire.
        DaemonClient(socket_path, timeout=2.0).connect().close()
        daemon_up, detail = True, f"answers at {socket_path}"
    except (DaemonOffline, DaemonError, OSError) as exc:
        daemon_up, detail = False, f"not answering at {socket_path} ({exc})"
    row("daemon", detail)
    if daemon_up:
        for line in _waiting_rows(socket_path):
            row("waiting", line)
    for line in _store_rows(ctx.env):
        row("store", line)
    # A session whose adapter is gone while it runs: its mail has stopped.
    from .checks import adapter_rows

    for gone in adapter_rows(env=ctx.env):
        row("adapter", f"{gone.name.removeprefix('adapter: ')}: {gone.detail}; "
                       f"{gone.fix}")
    # turns' own rows (its config, the listeners registered with it, the live endpoints,
    # its Claude plugins) are turns' to declare; `moxi doctor` runs them. comms keeps the
    # bound sessions that have no endpoint, above.
    if configured and not daemon_up:
        return moxi_exit.TEMPFAIL
    return moxi_exit.OK


def cmd_migrate(args, ctx: Context) -> int:
    """Move comms 0.2's files into comms.db now, through the store's one opener, or with
    `--dry-run` say what that would do and write nothing."""
    from moxi import exit as moxi_exit
    from moxi.files import LockTimeout
    from moxi.store import StoreError

    from .store import StoreRefused, open_write, upgrade_0_2, zero_two_files

    try:
        if args.dry_run:
            lines = upgrade_0_2.dry_run(env=ctx.env)
        elif not zero_two_files(ctx.env):
            lines = upgrade_0_2.dry_run(env=ctx.env)
        else:
            lines = []
            open_write(env=ctx.env, report=lines.extend).close()
    except StoreRefused as exc:
        ctx.say(f"refused: {exc}")
        return exc.exit_code
    except LockTimeout as exc:
        ctx.say(f"another comms process holds the store's lock ({exc}); nothing was "
                "moved. Try again in a moment")
        return moxi_exit.TEMPFAIL
    except StoreError as exc:
        ctx.say(f"refused: {exc}")
        return getattr(exc, "exit_code", moxi_exit.ERROR)
    for line in lines:
        ctx.say(line)
    return moxi_exit.OK


def cmd_notices(args, ctx: Context) -> int:
    """List unresolved expiry obligations, or explicitly resolve one without deleting it."""
    from moxi.files import LockTimeout
    from moxi.store import StoreError

    from . import expiry_notices, pagereads
    from .store import StoreRefused

    resolving = args.resolve is not None
    if resolving != (args.as_name is not None):
        ctx.say("--resolve and --as go together")
        return moxi_exit.USAGE
    try:
        if resolving:
            message_id, recipient = args.resolve
            if not pagereads.is_message_id(message_id) or not recipient or not args.as_name:
                ctx.say("--resolve needs a numeric MESSAGE-ID, a RECIPIENT and --as NAME")
                return moxi_exit.USAGE
            if not expiry_notices.resolve(message_id, recipient, by=args.as_name,
                                          env=ctx.env):
                ctx.say(f"no unresolved expiry notice for message {message_id} to {recipient}")
                return moxi_exit.REFUSED
            ctx.say(f"resolved expiry notice for message {message_id} to {recipient} "
                    f"as {args.as_name}")
            return moxi_exit.OK
        notices = expiry_notices.rows(env=ctx.env)
    except (sqlite3.Error, LockTimeout, StoreError, StoreRefused) as exc:
        ctx.say(f"expiry notices can't be read: {exc}")
        return moxi_exit.ERROR
    if args.json:
        ctx.say(json.dumps({"notices": notices}, sort_keys=True))
    elif not notices:
        ctx.say("No unresolved expiry notices.")
    else:
        for notice in notices:
            owner = notice["owner"] or "no queue owner"
            detail = f"; {notice['reason']}" if notice["reason"] else ""
            ctx.say(f"{times.moment(notice['expired_at'])}  {notice['state']:<9}  message "
                    f"{notice['message_id']} to {notice['expired_recipient']}  "
                    f"owner {owner}{detail}")
    return moxi_exit.OK


def cmd_unseen(args, ctx: Context) -> int:
    """`moxi comms unseen`: the messages sent into a terminal that hasn't shown them,
    read from comms' store, so it works with the daemon down; or one choice for one of
    them: `--send-again` puts it back in its recipient's row and sends it again,
    `--let-go` ends it there so the messages behind it move. The choice is the daemon's:
    with the daemon down nothing changes. The first choice, or a sighting before it,
    wins.

    Exits: `OK`; `USAGE`; `REFUSED` when the message was never sent into that
    recipient's terminal; `TEMPFAIL` with the daemon down; `ERROR` when the store
    can't be read."""
    from . import pagereads, unseen

    chosen = args.send_again or args.let_go
    if (chosen is not None) != (args.as_name is not None):
        ctx.say("--send-again or --let-go goes with --as")
        return moxi_exit.USAGE
    if chosen is None:
        try:
            hands = unseen.rows(env=ctx.env)
        except sqlite3.Error as exc:
            ctx.say(f"the messages sent into terminals can't be read: {exc}")
            return moxi_exit.ERROR
        if args.json:
            ctx.say(json.dumps({"unseen": hands}, sort_keys=True))
        elif not hands:
            ctx.say("No message sent into a terminal is waiting to show there.")
        else:
            for hand in hands:
                ctx.say(f"{times.moment(hand['sent_at'])}  message {hand['message_id']} to "
                        f"{hand['recipient']}  ({hand['adapter']})"
                        f"{unseen.told_words(hand)}")
        return moxi_exit.OK
    message_id, recipient = chosen
    if not pagereads.is_message_id(message_id) or not recipient or not args.as_name.strip():
        ctx.say("--send-again and --let-go need a numeric MESSAGE-ID, a RECIPIENT and "
                "--as NAME")
        return moxi_exit.USAGE
    choice = unseen.SEND_AGAIN if args.send_again else unseen.LET_GO
    qualified = identity_of(recipient)
    try:
        client = ctx.daemon()
    except DaemonOffline as exc:
        ctx.say(f"{exc}\nNothing was changed: the daemon makes this choice.")
        return _offline(exc)
    try:
        answer = client.call("unseen", {"message_id": message_id, "recipient": qualified,
                                        "choice": choice, "by": args.as_name.strip()})
    except DaemonError as exc:
        ctx.say(f"{exc}. Nothing was changed.")
        return moxi_exit.REFUSED if exc.refused else moxi_exit.ERROR
    finally:
        client.close()
    ctx.say(_unseen_answer(answer, choice))
    return moxi_exit.OK


def _unseen_answer(answer: dict, choice: str) -> str:
    """What `moxi comms unseen` says of the daemon's answer to one choice."""
    from . import unseen

    mid, q = answer["message_id"], answer["recipient"]
    state, by = answer["state"], answer.get("ended_by")
    at = times.moment(answer["ended_at"]) if answer.get("ended_at") else "just now"
    if answer["chosen"]:
        if answer.get("dropped"):
            return (f"Message {mid} to {q} came back from its terminal "
                    f"{answer['dropped']}: it was dropped, not sent again.")
        if choice == unseen.SEND_AGAIN:
            return (f"Message {mid} to {q} is sent again: it goes into the terminal as "
                    "soon as its session takes it. If it was only late, it shows twice.")
        return (f"Message {mid} to {q} is let go: it won't be sent again, and the "
                "messages behind it move.")
    if state == books.SEEN:
        return f"It was seen at {at}. Nothing was changed."
    if state in (books.REFUSED, books.NEVER_HAD_IT):
        return (f"It came back from the terminal at {at} ({state}) and waits in its row "
                "again. Nothing was changed.")
    if state == books.OPEN:
        return "It is still open. Nothing was changed."
    who = f" by {by}" if by else ""
    return f"It was already {state}{who} at {at}. Nothing was changed."


def cmd_send_only(args, ctx: Context) -> int:
    """`moxi comms send-only add|renew|remove NAME`: a program's send-only name, written
    straight to comms.db and the credential chain under the reserved names' lock, so each
    works while the daemon is down.

    Exits: `OK`; `REFUSED` for a refusal, with nothing written, and when this process
    can't read back the token of the name it registered or renewed (the name stays
    registered: the lines say which step shadows it, or to renew from the environment
    that sends under it); `TEMPFAIL` when another process holds the lock; `ERROR` when a
    store or chain write fails."""
    from moxi.files import LockTimeout
    from moxi.store import StoreError

    from . import reserved, secrets

    verbs = {"add": lambda: reserved.register(args.name, take=args.take, env=ctx.env),
             "renew": lambda: reserved.renew_program(args.name, env=ctx.env),
             "remove": lambda: reserved.remove_program(args.name, env=ctx.env)}
    try:
        result = verbs[args.action]()
    except reserved.Refused as exc:
        ctx.say(f"{exc}; nothing was changed")
        return moxi_exit.REFUSED
    except LockTimeout as exc:
        ctx.say(f"another comms process holds the reserved names' lock ({exc}); nothing "
                "was changed. Try again in a moment")
        return moxi_exit.TEMPFAIL
    except (StoreError, secrets.SecretError, config.ConfigError) as exc:
        ctx.say(f"refused: {exc}")
        return getattr(exc, "exit_code", moxi_exit.ERROR)
    for line in result.lines:
        ctx.say(line)
    if result.failed:
        return moxi_exit.ERROR
    return moxi_exit.REFUSED if result.unreadable else moxi_exit.OK


def _wake_key(ctx: Context) -> str:
    """The wake key: from a no-echo prompt on a terminal, else one line of stdin."""
    import getpass

    if sys.stdin.isatty():
        return getpass.getpass("wake key (not shown): ")
    return sys.stdin.readline().rstrip("\r\n")


def _wake_gate(ctx: Context, verb: str) -> str | None:
    """The gate of `wake set` and `wake remove` on this process: the shell check, then
    the walk of its ancestry against every live session (`connector.gate`)."""
    from types import SimpleNamespace

    from moxi import proc as moxi_proc

    from . import gate

    words = f"moxi comms wake {verb}"
    refused = gate.shell(ctx.env, verb=words)
    if refused is not None:
        return refused
    me = os.getpid()
    return gate.peer(SimpleNamespace(pid=me, proc=moxi_proc.identity(me)),
                     refusal=gate.PEER_REFUSED_FOR.format(by="comms", verb=words),
                     what=f"wake {verb}")


def cmd_wake(args, ctx: Context) -> int:
    """`moxi comms wake set|list|remove`: the wake route of each connector name
    (`wakes`). `set` and `remove` run only outside every agent session's process tree."""
    from . import secrets, wakes

    try:
        cfg = config.load(env=ctx.env)
    except config.ConfigError as exc:
        ctx.say(f"comms' config can't be read: {exc}")
        return moxi_exit.ERROR
    names = cfg.connector.name_set
    if args.action == "list":
        return _wake_list(args, ctx, cfg, names)
    identity = args.identity
    if identity not in names:
        ctx.say(f"{identity} isn't a name comms' connector acts for (" +
                ", ".join(names) + "); nothing was changed")
        return moxi_exit.USAGE
    if args.action == "set":
        why = wakes.check_url(args.webhook)
        if why is not None:
            ctx.say(f"{why}: a webhook is https:// with a DNS host, no user name, "
                    "password or fragment; nothing was changed")
            return moxi_exit.USAGE
    refused = _wake_gate(ctx, args.action)
    if refused is not None:
        ctx.say(refused)
        return moxi_exit.REFUSED
    try:
        chain = secrets.from_config(cfg, env=ctx.env)
        if args.action == "set":
            key = _wake_key(ctx)
            why = wakes.check_key(key)
            if why is not None:
                ctx.say(f"{why}; nothing was changed")
                return moxi_exit.USAGE
            step = wakes.set_route(identity, args.webhook, key, chain=chain, env=ctx.env)
            ctx.say(f"{identity} rings by webhook to {wakes.host_of(args.webhook)}; its "
                    f"key is in the {step} step of the credential chain")
            return moxi_exit.OK
        had, steps = wakes.remove_route(identity, chain=chain, env=ctx.env)
    except wakes.Unreadable as exc:
        ctx.say(str(exc))
        return moxi_exit.ERROR
    except secrets.SecretError as exc:
        ctx.say(f"the credential chain refused: {exc}")
        return moxi_exit.ERROR
    if not had and not steps:
        ctx.say(f"{identity} has no wake route; nothing was changed")
        return moxi_exit.OK
    ctx.say(f"{identity}'s wake route is removed" + (
        f"; its key was taken out of the {', '.join(steps)} step(s)" if steps else
        "; no chain step held its key"))
    return moxi_exit.OK


def _wake_list(args, ctx: Context, cfg, names) -> int:
    """Each wake route, and each key with no route: identity, route, host, whether the
    chain holds a key and whether it matches the URL, whether it is stale, the last
    attempt. Reads the chain; never shows a key or a full URL."""
    from . import chat_address, secrets, wakes

    found = wakes.read(ctx.env)
    if found.state == wakes.UNREADABLE:
        ctx.say(found.why())
        return moxi_exit.ERROR
    try:
        chain = secrets.from_config(cfg, env=ctx.env)
    except secrets.SecretError as exc:
        ctx.say(f"the credential chain can't be read: {exc}")
        return moxi_exit.ERROR
    rows = []
    for name in names:
        entry = found.entries.get(name)
        try:
            value = chain.get(wakes.secret_id(name), owner=wakes.owner())["value"]
            key_state = "held"
        except secrets.SecretNotFound:
            value, key_state = None, "none"
        except secrets.SecretError as exc:
            value, key_state = None, f"unknown ({exc})"
        if entry is None and value is None:
            continue
        doc = chat_address.read(name=name, names=names, env=ctx.env) or {}
        rows.append({
            "identity": name,
            "route": entry["route"] if entry else None,
            "host": wakes.host_of(entry["url"]) if entry else None,
            "key": key_state,
            "matches": (bool(entry and value and wakes.key_for(value, entry["url"]))
                        if value is not None else None),
            "stale": wakes.stale_text(name, entry) if entry else None,
            "last_attempt": doc.get("webhook_last"),
        })
    if args.json:
        ctx.say(json.dumps({"routes": rows}, indent=2))
        return moxi_exit.OK
    if not rows:
        ctx.say("no wake routes: every name rings by the claude route")
        return moxi_exit.OK
    for row in rows:
        bits = [row["identity"], row["route"] or "no route (a key with no entry)"]
        if row["host"]:
            bits.append(row["host"])
        bits.append(f"key {row['key']}" + ("" if row["matches"] is None else
                                           ", matches" if row["matches"] else
                                           ", doesn't match"))
        if row["stale"]:
            bits.append(row["stale"])
        last = row["last_attempt"]
        if isinstance(last, dict):
            from .ring import parse_stamp

            bits.append(f"last attempt {last.get('seq')} at "
                        f"{times.moment(parse_stamp(last.get('at')) or 0)}: "
                        f"{last.get('cls')}")
        ctx.say(" · ".join(bits))
    return moxi_exit.OK


def cmd_reserved(args, ctx: Context) -> int:
    """`moxi comms reserved renew NAME`: a fresh token for a reserved name, minted into
    the first writable step of this process's credential chain, its hash committed. The
    one repair for a token a context can't read; nothing else ever replaces one. With
    `--word`, NAME is a word one module declares for scoped senders, and its token is
    renewed the same way."""
    from moxi.files import LockTimeout
    from moxi.store import StoreError

    from . import reserved, secrets

    try:
        if args.word:
            result = reserved.renew_word(args.name, env=ctx.env)
        else:
            result = reserved.renew(args.name, env=ctx.env)
    except KeyError:
        ctx.say(f"no one module declares the word {args.name} for scoped senders; nothing "
                "was changed" if args.word else
                f"{args.name} isn't reserved for a module; nothing was changed")
        return moxi_exit.REFUSED
    except reserved.Refused as exc:
        ctx.say(f"{exc}; nothing was changed")
        return moxi_exit.REFUSED
    except LockTimeout as exc:
        ctx.say(f"another comms process holds the reserved names' lock ({exc}); nothing "
                "was changed. Try again in a moment")
        return moxi_exit.TEMPFAIL
    except (StoreError, secrets.SecretError, config.ConfigError) as exc:
        ctx.say(f"refused: {exc}")
        return getattr(exc, "exit_code", moxi_exit.ERROR)
    for line in result.lines:
        ctx.say(line)
    return moxi_exit.OK if not result.failed else moxi_exit.ERROR


def _store_rows(env) -> list[str]:
    """The store's doctor rows: the move of comms 0.2's files and what it left."""
    from .store import upgrade_0_2

    try:
        found = upgrade_0_2.doctor_rows(env)
    except Exception as exc:                                     # noqa: BLE001
        return [f"NOT OK  could not be checked: {type(exc).__name__}: {exc}"]
    return [f"{'ok' if r.state == 'ok' else 'NOT OK'}  {r.detail}"
            + (f" (fix: {r.fix})" if r.fix else "") for r in found]


def _waiting_rows(socket_path) -> list[str]:
    """One line per bound session that has no turns endpoint, with how long it has had
    none, or one line saying there is none. A session that never finds one (turns'
    Claude plugin not loaded) waits here until it ends."""
    try:
        client = DaemonClient(socket_path, timeout=2.0).connect()
        try:
            bindings = client.call("agents").get("bindings") or []
        finally:
            client.close()
    except (DaemonOffline, DaemonError, OSError) as exc:
        return [f"could not be read ({exc})"]
    now = time.time()
    lines = []
    for b in bindings:
        if b.get("endpoint") is not False:
            continue
        since = b.get("endpoint_since")
        age = (cache.spoken_span(now - since) if isinstance(since, (int, float))
               else "a while")
        lines.append(f"{b.get('qualified')}: bound, no turns endpoint for {age}; its "
                     "mail waits in its adapter")
    return lines or ["none (every bound session that reports one has its endpoint)"]


def _field(label: str, first: str, *rest: str) -> list[str]:
    """One labelled field, continuation lines aligned under the first."""
    pad = " " * 17
    return [f"  {label:<15}{first}"] + [f"{pad}{line}" for line in rest]


def _wrap(text: str, width: int = 60, indent: str = "") -> list[str]:
    """Wrapped to a terminal, and never returning nothing where a line was expected."""
    return [f"{indent}{line}" for line in textwrap.wrap(text, width)] or [indent]


def _render_cursor(cursor: dict) -> str:
    """The cursor block on its own, so the offline path can print it alone."""
    lines = []
    if cursor["cursor"] is None:
        lines += _field("cursor", "none yet")
    else:
        written = times.moment(cursor["updated_at"]) if cursor["updated_at"] else "no time kept"
        lines += _field("cursor", f"{cursor['cursor']}, moved {written}")
    if cursor["reason"]:
        lines += _field("reason", cursor["reason"], *_wrap(cursor["sentence"]))
    return "\n".join(lines)


def _render_explain(info: dict) -> str:
    """The whole page: the verdict and what it means, then the facts under it, then the
    text the agent was actually shown.

    The verdict leads because it is the question the person came with. The facts are
    under it because the verdict is the one line they might not believe, and every fact
    it was made from is on the page. The injected text goes last because it is the only
    part with no fixed length.
    """
    from .daemon import CASE_REASONS

    d = info["delivery"]
    about = "" if d is None else f"   message {d['message_id']}"
    if info.get("archive") is not None:
        return "\n".join(_older_explain(info["identity"], d["message_id"],
                                        info["archive"])
                         + _render_facts(info))
    lines = [f"{info['identity']}   "
             f"{info['case'] or 'no delivery to classify'}{about}", ""]
    if info["case"]:
        # the classifier's four cases, or the waiting one, whose sentence is the named reason
        # the cursor has not reached it
        reason = CASE_REASONS.get(info["case"]) or books.REASONS.get(info["case"], "")
        lines += _wrap(reason, 74, "  ") + [""]
    if info["case_error"]:
        lines += _wrap(f"comms could not classify this message: "
                       f"{info['case_error']}. The cursor's own reason, below, is what "
                       "there is to go on.", 74, "  ") + [""]
    return "\n".join(lines + _render_facts(info))


def _older_explain(identity: str, message_id, older: dict) -> list[str]:
    """The head of `explain` for a message from an older comms' record
    (`archive.explained`): what that record's queue and the name's cursor file there say
    of it for `identity`, and that the rest of its delivery is not read."""
    queued, cursor = older.get("queued"), older.get("cursor")
    if queued is None:
        held = "That record can't be read now, so nothing of its delivery is known."
    elif queued:
        held = (f"That comms still held it in {identity}'s queue when it stopped, so "
                "it had not reached that name then, and comms.db does not deliver it.")
    else:
        held = f"That comms was not holding it in {identity}'s queue when it stopped."
    text = ("This message is from the older comms' record, read in place. " + held
            + _older_cursor(identity, cursor)
            + " The rest of its delivery (the hand-over, the injection) was that "
            "daemon's memory, which is gone. The facts below are comms.db's, about this "
            "name, not about this message.")
    return ([f"{identity}   from the older comms' record   message {message_id}", ""]
            + _wrap(text, 74, "  ") + [""])


def _older_cursor(identity: str, cursor: dict | None) -> str:
    """The older cursor file's sentence for `_older_explain`, led by a space."""
    if cursor is None:
        return ""
    reason, at = cursor["reason"], cursor.get("updated_at")
    when = f", written {at}" if at else ""
    if reason == archive.ALREADY_PAST:
        return (f" Its cursor file for {identity} stands at {cursor['position']}{when}: "
                "at or past this message, so a turn of that name completed with it.")
    if reason == archive.BEHIND:
        return (f" Its cursor file for {identity} stands at {cursor['position']}{when}: "
                "short of this message, so no turn of that name completed with it.")
    if reason == archive.NO_CURSOR:
        return f" It kept no cursor file for {identity}."
    if reason == archive.NOT_AN_ID:
        return (f" Its cursor file for {identity} holds {cursor['position']!r}, which is "
                "not a message id, so nothing can be compared with it.")
    return f" Its cursor file for {identity} can't be read as a cursor."


def _render_facts(info: dict) -> list[str]:
    """`explain`'s facts under the verdict: the binding, the delivery, the injection,
    the activity, the queue and the cursor, then the text the identity was shown."""
    d = info["delivery"]
    lines = []
    b = info["binding"]
    if b is None:
        lines += _field("binding", "none. nothing holds this name right now",
                        "mail sent to it waits in the record until something binds")
    else:
        lines += _field("binding", f"{b['tier']}, adapter {b['adapter']}, "
                                   f"bound {_ago(b['bound_for'])}")

    if d is None or info.get("archive") is not None:
        lines += _field("delivered", "nothing this daemon still knows about",
                        "a binding drops what it was handed when it ends, and the",
                        "daily trim drops a hand-over older than an hour")
    else:
        when = "age unknown" if d["delivered_for"] is None else _ago(d["delivered_for"])
        of = ("" if d["asked_for"] or info["deliveries"] < 2
              else f" (the newest of {info['deliveries']})")
        lines += _field("delivered", f"{when}{of}")

    through = info["injected_through"]
    unknown = bool(info.get("injected_unknown"))
    if through is None:
        lines += _field("injected", "nothing reported"
                        + ("" if b is None else " under this binding"))
    elif unknown:
        size = ("" if info["digest"] is None
                else f", {len(info['digest'])} characters handed in")
        lines += _field("injected", f"through {through}{size}",
                        "its hand-in failed before any turn took it: it isn't known",
                        "whether the text went in; its mail waits to go in again")
    else:
        size = ("" if info["digest"] is None
                else f", {len(info['digest'])} characters shown")
        lines += _field("injected", f"through {through}{size}")

    if info["activity_for"] is None:
        lines += _field("activity", "none reported")
    else:
        stale = "" if b is not None else ", under a binding that has since ended"
        lines += _field("activity", f"{_ago(info['activity_for'])}{stale}")
    waiting = info.get("waiting") or []
    lines += _field("waiting", "none" if not waiting
                    else f"{len(waiting)} in the queue for its next release point: "
                         f"{', '.join(waiting[:5])}")
    hand = None if d is None else d.get("hand")
    if hand is not None:
        lines += _field("sent", _hand_fact(hand))
    if d is not None and d.get("unsent_reason"):
        lines += _field("unsent", f"its session's words: {d['unsent_reason']}")
    lines += _render_cursor(info["cursor"]).splitlines()

    if info["digest"] and unknown:
        lines += ["", "  the text handed in, verbatim, which may never have been shown:"]
        lines += _digest_lines(info["digest"])
    elif info["digest"]:
        lines += ["", "  the text this identity was shown, verbatim:"]
        lines += _digest_lines(info["digest"])
    return lines


def _hand_fact(hand: dict) -> str:
    """`explain`'s line for the newest time the message was sent into a terminal."""
    from .unseen import told_words

    sent = f"into its {hand['adapter']} terminal {times.moment(hand['sent_at'])}"
    if hand["state"] == books.OPEN:
        session = ("" if hand.get("launch_bound") is None
                   else "; its launch is bound" if hand["launch_bound"]
                   else "; its launch isn't bound")
        return f"{sent}, not shown there yet{session}{told_words(hand)}"
    by = f" by {hand['ended_by']}" if hand.get("ended_by") else ""
    return f"{sent}, ended {hand['state']}{by} {times.moment(hand['ended_at'])}"


def _digest_lines(digest: str, max_lines: int = 14, max_chars: int = 900) -> list[str]:
    """The injected text, indented, cut where it gets long and never cut quietly.

    The daemon hands this back verbatim so the explainer can show the input and not only the
    verdict. A catch-up digest can be fifty messages long, which is not a page anyone
    reads at 3am, so it is cut, and the cut says exactly how much was left out and where
    the rest lives.
    """
    body = digest[:max_chars]
    kept = body.splitlines()[:max_lines]
    shown = sum(len(line) + 1 for line in kept)
    lines = [f"    | {line}" for line in kept]
    if shown < len(digest):
        lines.append(f"    | [{len(digest) - shown} more characters, cut here. The "
                     "record has all of it: moxi comms history <name>]")
    return lines


# --------------------------------------------------------------------------- parser

#: The help both verbs share for `--cap` and `--no-cap`.
CAP_HELP = ("on an open thread you opened: close it after N replies. On the send, or on "
            "any reply of yours in the thread")
NO_CAP_HELP = ("on an open thread you opened: no reply limit (it still closes after an "
               "hour with no message). On the send, or on any reply of yours in the thread")

STEER_HELP = ("go into the recipient's running turn where its harness can take it "
              "there, instead of waiting for the turn to end. A recipient whose cache is "
              "cold still gets it at its next release point. The recipient's setup "
              "decides who may, and the send says when this one can't. Not with --held")
EXPIRES_HELP = ("drop the message undelivered if it still waits after this long: a whole "
                "number with s, m, h or d (30m, 6h, 3d), or never. The default is the "
                "config's [delivery] expiry (24h). The sender is not told")

ASK_HELP = ("a question this message puts to the user, as one sentence; give it once per "
            "question. It is recorded where the message's questions go (--on, else this "
            "folder's project) as the message is sent, and added after your text, so "
            "don't write it again in the text")
ASKS_HELP = ("questions already recorded that this message puts to the user: "
             "<round>:Q<n> or <project>:P<n>, comma-separated; each must still be open")
ON_HELP = ("where this message's questions go: a round or a project. Default: the "
           "project of the folder you send from")
SEE_HELP = ("a reference for the questions this message asks with --ask: a pointer to a "
            "file, design section, message or session that bears on them, such as "
            "file:design.md#<anchor>, comms:<id> or <session>@<UTC time>; give it once "
            "for each. It is recorded with each new question. A question already "
            "recorded gains one with moxi rounds ask <round> Q<n> --see PTR")

#: The heading `--ask`, `--asks`, `--see` and `--on` are listed under in `--help`.
QUESTIONS_TITLE = "questions for the user"


def _question_options(parser) -> None:
    """`--ask`, `--asks`, `--see` and `--on` on `parser`, under a heading of their own. The line
    that teaches them (`asks.TAUGHT`) goes under the heading when the help is printed,
    and only while a module answers `moxi.comms.asks`, so building the parser reads
    no entry point."""
    group = parser.add_argument_group(QUESTIONS_TITLE)
    group.add_argument("--ask", action="append", metavar="SENTENCE", help=ASK_HELP)
    group.add_argument("--asks", action="append", metavar="REF,...", help=ASKS_HELP)
    group.add_argument("--see", action="append", metavar="PTR", help=SEE_HELP)
    group.add_argument("--on", metavar="ROUND|PROJECT", help=ON_HELP)
    plain = parser.format_help

    def format_help() -> str:
        from . import asks

        group.description = asks.TAUGHT if asks.taught() else None
        return plain()

    parser.format_help = format_help


CHECK_HELP = ("run every check this send makes before posting and then stop: posts, nudges "
              "and records nothing. Prints \"would send N message(s) to NAMES\", any "
              "held: lines and every NOTE the post would print, exit 0; or the send's own "
              "refusal, with its exit code")
TEXT_HELP = ("the message, in your own words; left out with --message-file. It never "
             "carries the operator's words: what the operator said goes in the said field "
             "of a message file (--message-file), or in the words field of the session's "
             "comms send or reply tool")
MESSAGE_FILE_HELP = ("take the text, and the operator's exact words, from FILE, never from "
                     "the command line: UTF-8 JSON with mark, which must be the mark the "
                     "example below holds, character for character, then text, said (the "
                     "operator's quotes, exactly as heard) and asked (the question they "
                     "answered). Write it whole, as one literal piece of text, with your "
                     "own file tool or, in bash or zsh, a here-document whose end word is "
                     "quoted, to the new file the example below names. A relative path is "
                     "read from the working folder. Don't put it together "
                     "from pieces: then the mark can be exact and a word changed. After "
                     "the post the words are printed back as the record holds them. Not "
                     "with the text on the command line")


def _message_file_epilog(verb: str, new) -> str:
    """The example the help of `send` and `reply` ends with: a message file, the new file
    `new` (`message_dir.new_message_file`) to write it to, how a shell writes one, and
    what becomes of it."""
    from . import message_file

    target = "NAME --posture none" if verb == "send" else "ID"
    more = ("For a second recipient, name\nboth in one send or write a new file."
            if verb == "send" else "For another reply, write\na new file.")
    if new.outside:
        where, after = "to this new file in the message-file folder", (
            "Each message gets its own file, and each file is sent once: this help names a\n"
            f"new one each time, and comms removes it after the send. {more}\n"
            "comms removes no file that lies anywhere else.\n")
    else:
        where, after = "to a new file in the working folder, such as", (
            "Each message gets its own file: this help names a new one each time. comms\n"
            "removes no file from the working folder: delete yours after the send.\n")
    return ("a message file (--message-file), written whole as one literal piece of\n"
            f"text, {where}:\n\n  {new.path}\n\nIt holds:\n\n"
            + textwrap.indent(message_file.example(), "  ")
            + "\n\nin bash or zsh, with the here-document's end word quoted (at the left\n"
            "margin, so that a copy of it ends where it should):\n\n"
            f"cat > {new.quoted} <<'EOF'\n"
            + message_file.example()
            + f"\nEOF\nmoxi comms {verb} {target} --message-file {new.quoted}\n\n{after}")


class _ExampleHelpFormatter(argparse.HelpFormatter):
    """The default help, with a text that holds line breaks (the message file's example
    at the end) kept as it is written."""

    def _fill_text(self, text, width, indent):
        if "\n" in text:
            return "".join(indent + line for line in text.splitlines(keepends=True))
        return super()._fill_text(text, width, indent)


def _steer_options(parser) -> None:
    """`--steer`, and `--interrupt`, which means the same and is left out of the help.
    Both set `interrupt`, the typed wish to steer (`sending._send_checks`)."""
    parser.add_argument("--steer", dest="interrupt", action="store_true", help=STEER_HELP)
    parser.add_argument("--interrupt", dest="interrupt", action="store_true",
                        help=argparse.SUPPRESS)


#: A shortened flag that begins two flags of `send` and `reply`, which argparse would
#: refuse as ambiguous, and the one flag it is read as.
_SHORT_FLAGS = {"--st": "--standing"}


def _keep_short_flags(parser) -> None:
    """Read each shortened flag of `_SHORT_FLAGS` as its flag in `parser`'s arguments, up
    to a `--`: `--st` begins both `--standing` and `--steer`, and is `--standing`."""
    known = parser.parse_known_args

    def parse_known_args(args=None, namespace=None):
        if args is not None:
            args = list(args)
            for at, item in enumerate(args):
                if item == "--":
                    break
                if item in _SHORT_FLAGS:
                    args[at] = _SHORT_FLAGS[item]
        return known(args, namespace)

    parser.parse_known_args = parse_known_args


def _flag_as_term(parser) -> None:
    """Read `help`'s one word as the term when it is written as a flag (`--steer`): the
    glossary names flags among its words. The parser reads `-h`, `--help` and its
    abbreviations as help flags."""
    known = parser.parse_known_args

    def parse_known_args(args=None, namespace=None):
        if (args is not None and len(args) == 1 and args[0].startswith("--")
                and not "--help".startswith(args[0])):
            args = ["--", args[0]]
        return known(args, namespace)

    parser.parse_known_args = parse_known_args


def _exact_help(parser, verb: str) -> None:
    """End `parser`'s help with the message file's example (`_message_file_epilog`), whose
    new file is named when the help is asked for, never when the parser is built, and
    print it so the example's mark is exact on any terminal: as it is
    when the output's encoding writes every character, else with the example's
    characters outside ASCII as JSON escapes, which a message file reads as the same
    mark (and any other such character of the help as a backslash escape)."""
    from . import message_dir, message_file

    plain = parser.format_help

    def format_help(encoding: str | None = None) -> str:
        parser.epilog = _message_file_epilog(
            verb, message_dir.new_message_file(encoding=encoding))
        return plain()

    def print_help(file=None) -> None:
        file = file if file is not None else sys.stdout
        encoding = message_dir.output_encoding(file)
        text = format_help(encoding)
        try:
            text.encode(encoding)
        except (UnicodeEncodeError, LookupError):
            for lead in ("  ", ""):
                text = text.replace(
                    textwrap.indent(message_file.example(), lead),
                    textwrap.indent(message_file.example(ascii_only=True), lead))
            try:
                text.encode(encoding)
            except (UnicodeEncodeError, LookupError):
                text = text.encode("ascii", "backslashreplace").decode("ascii")
        file.write(text)

    parser.format_help = format_help
    parser.print_help = print_help


def _text_after_flags(parser) -> None:
    """Let `parser`'s optional `text` come after a flag, as it could while it was required.

    argparse fills an optional positional with nothing in the first run of positionals it
    reads, so in `send NAME --check "hello"` the text would be left over as an unknown
    argument. When the text is still unset, the first leftover that isn't a flag (or the
    one after a `--`) is the text; every other leftover is refused as before.
    """
    known = parser.parse_known_args

    def parse_known_args(args=None, namespace=None):
        namespace, extras = known(args, namespace)
        if getattr(namespace, "text", None) is None and extras:
            rest = list(extras)
            for at, item in enumerate(rest):
                if item == "--" and at + 1 < len(rest):
                    namespace.text = rest[at + 1]
                    del rest[at:at + 2]
                    break
                if item == "-" or not item.startswith("-"):
                    namespace.text = item
                    del rest[at]
                    break
            extras[:] = rest
        return namespace, extras

    parser.parse_known_args = parse_known_args


def build_parser(prog: str = PROG) -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(prog=prog, description="agent-to-agent comms")
    ap.add_argument("--backend", choices=("mock",),
                    help="which backend to talk to: mock (default: "
                         "MOXI_COMMS_BACKEND, then the config file, then local)")
    sub = ap.add_subparsers(dest="verb", required=True)

    # `acp`, `claude`, `codex`, `opencode`, `pi` and `terminal` are the wrappers
    # (`adapters/acp_wrapper.py`, `adapters/session.py`, `adapters/codex_wrapper.py`,
    # `adapters/opencode_wrapper.py`, `adapters/pi_wrapper.py`, and `acp_wrapper.py` again
    # for `terminal`), each with a parser of its own;
    # `main` hands it every argument after the verb. Listed here so `--help` names them.
    sub.add_parser("acp", add_help=False,
                   help="start an ACP session with a comms identity, through turns' "
                        "ACP host (`acp --help` for its options). The options of "
                        "`moxi comms` itself, such as --backend, do not apply to it")
    sub.add_parser("claude", add_help=False,
                   help="start a Claude Code session with a comms identity "
                        "(`claude --help` for its options). The options of "
                        "`moxi comms` itself, such as --backend, do not apply to it")
    sub.add_parser("codex", add_help=False,
                   help="start a Codex session with a comms identity, through turns' "
                        "Codex host (`codex --help` for its options). The options of "
                        "`moxi comms` itself, such as --backend, do not apply to it")
    sub.add_parser("pi", add_help=False,
                   help="start a Pi session with a comms identity "
                        "(`pi --help` for its options). The options of "
                        "`moxi comms` itself, such as --backend, do not apply "
                        "to it")
    sub.add_parser("opencode", add_help=False,
                   help="start an OpenCode session with a comms identity, through "
                        "turns' OpenCode host (`opencode --help` for its options). The "
                        "options of `moxi comms` itself, such as --backend, do not apply "
                        "to it")
    sub.add_parser("terminal", add_help=False,
                   help="start a tool in this terminal with a comms identity, through "
                        "turns' terminal host, its own command line after -- "
                        "(`terminal --help` for its options). The options of `moxi "
                        "comms` itself, such as --backend, do not apply to it")

    s = sub.add_parser("send", help="message an identity by name",
                       formatter_class=_ExampleHelpFormatter)
    s.add_argument("to", help="name, or a comma-separated list (one post, one thread)")
    s.add_argument("text", nargs="?", help=TEXT_HELP)
    s.add_argument("--message-file", dest="message_file", metavar="FILE",
                   help=MESSAGE_FILE_HELP)
    s.add_argument("--reply-to", dest="reply_to",
                   help="correlate with this message id (rides the machine line as "
                        "re:<id>; digits only)")
    s.add_argument("--standing", action="store_true",
                   help="declare that every recipient is a STANDING identity; refuse "
                        "(sending nothing) if any of them has no standing row")
    s.add_argument("--audience", metavar="NAME",
                   help="who the answer is for (rides the machine line as "
                        "[audience:NAME]; `operator` is the usual one)")
    s.add_argument("--held", action="store_true",
                   help="hold the message until the recipient's next turn, or until its "
                        "session starts, is cleared or is compacted; nothing wakes it for "
                        "this message")
    _steer_options(s)
    s.add_argument("--expires", metavar="DURATION", help=EXPIRES_HELP)
    s.add_argument("--posture", choices=machine_line.POSTURES,
                   help="required on a new message: what you want back. none: no reply "
                        "(a reply to it is refused). optional: a reply is welcome but not "
                        "expected; answer only if you have something worth adding. once: "
                        "a single answer. open: a back-and-forth that closes after a set "
                        "number of replies or an hour with no message (moxi comms help "
                        "posture)")
    s.add_argument("--cap", metavar="N", help=CAP_HELP)
    s.add_argument("--no-cap", dest="no_cap", action="store_true", help=NO_CAP_HELP)
    s.add_argument("--new", action="store_true",
                   help="this message is not the reply to a single-reply ask you hold "
                        "open; send it as a new message")
    s.add_argument("--new-name", dest="new_name", action="store_true",
                   help="the recipient has not started yet: send to a name comms has never "
                        "seen bound, and the message waits for its first session. Without "
                        "it such a send is refused")
    _question_options(s)
    s.add_argument("--check", action="store_true", help=CHECK_HELP)
    s.add_argument("--as", dest="as_name", metavar="NAME",
                   help="send under NAME, a send-only name registered with `moxi comms "
                        "send-only add`, from outside every session; the posture is "
                        "none, and only --expires, --steer and --check go with it")
    s.set_defaults(func=cmd_send)
    _exact_help(s, "send")
    _text_after_flags(s)
    _keep_short_flags(s)

    r = sub.add_parser("reply", help="answer a message",
                       formatter_class=_ExampleHelpFormatter)
    r.add_argument("message_id")
    r.add_argument("text", nargs="?", help=TEXT_HELP)
    r.add_argument("--message-file", dest="message_file", metavar="FILE",
                   help=MESSAGE_FILE_HELP)
    r.add_argument("--standing", action="store_true",
                   help="declare that every recipient is a STANDING identity (the "
                        "message's author, or for your own message its recipients); "
                        "refuse (sending nothing) if any has no standing row")
    r.add_argument("--audience", metavar="NAME",
                   help="who the answer is for. The reply already carries the audience "
                        "of the message it answers; this adds one where it had none, "
                        "and a different one is refused")
    r.add_argument("--held", action="store_true",
                   help="hold the message until the recipient's next turn, or until its "
                        "session starts, is cleared or is compacted; nothing wakes it for "
                        "this message")
    _steer_options(r)
    r.add_argument("--expires", metavar="DURATION", help=EXPIRES_HELP)
    r.add_argument("--posture", choices=machine_line.POSTURES,
                   help="leave it out: a reply takes its posture from the message it "
                        "answers. once asks something back; none closes an open thread")
    r.add_argument("--cap", metavar="N", help=CAP_HELP)
    r.add_argument("--no-cap", dest="no_cap", action="store_true", help=NO_CAP_HELP)
    _question_options(r)
    r.add_argument("--check", action="store_true", help=CHECK_HELP)
    r.set_defaults(func=cmd_reply, reply_to=None)
    _exact_help(r, "reply")
    _text_after_flags(r)
    _keep_short_flags(r)

    dl = sub.add_parser("remove", help="withdraw a message you sent from every recipient "
                                       "that hasn't had it yet")
    dl.add_argument("message_id")
    dl.add_argument("--json", action="store_true",
                    help="print the outcome and each recipient's state as one JSON object")
    dl.set_defaults(func=cmd_remove)

    a = sub.add_parser("agents", help="who you can message")
    shown = a.add_mutually_exclusive_group()
    shown.add_argument("--seats", action="store_true",
                       help="operator view: also show the mail waiting for each name")
    shown.add_argument("--json", action="store_true",
                       help="one JSON object on stdout: ok and rows, one per address, "
                            "live names first; or ok false with error and detail")
    a.set_defaults(func=cmd_agents)

    h = sub.add_parser("history", help="an identity's record, with honest attribution")
    h.add_argument("identity")
    h.add_argument("--limit", type=int, default=200)
    h.set_defaults(func=cmd_history)

    g = sub.add_parser("help", help="explain a comms word (tiers, marks, catch-up)")
    g.add_argument("term", nargs="?",
                   help="the word, as you saw it — marks resolve with or without "
                        "their punctuation ((unverified), [no reply], re:)")
    g.set_defaults(func=cmd_help)
    _flag_as_term(g)

    w = sub.add_parser("whois", help="read the card an identity wrote about itself")
    w.add_argument("name",
                   help="a comms identity — `name`, or `name@scope`. A bare name is "
                        "the global identity.")
    w.set_defaults(func=cmd_whois)

    x = sub.add_parser("explain",
                       help="why one message to an identity did or did not land")
    x.add_argument("identity",
                   help="a comms identity — `name`, or `name@scope`")
    x.add_argument("message_id", nargs="?",
                   help="which message to explain. The default is the newest delivery "
                        "the daemon can still see for that identity.")
    x.set_defaults(func=cmd_explain)

    # No help=: argparse prints a subcommand's row only when it has one, and the braces
    # below leave it out (a query for a program that nudges sessions, not a verb an
    # agent reads about).
    o = sub.add_parser("owner")
    o.add_argument("session_id", metavar="session-id",
                   help="a session id, as the session's harness names it")
    o.add_argument("--json", action="store_true",
                   help="one JSON object on stdout: ok, session_id, owner, adapter, "
                        "awaiting; or ok false with error and detail")
    o.set_defaults(func=cmd_owner)

    c = sub.add_parser("cache",
                       help="an agent's prompt-cache state (the policy's cache "
                            "callers only)")
    c.add_argument("targets", nargs="*", metavar="name-or-session-id",
                   help="a comms name (a bare name is the global identity) or "
                        "a Claude session id. With none, every bound name.")
    c.set_defaults(func=cmd_cache)

    d = sub.add_parser("doctor",
                       help="this box's comms: directories, config, backend, "
                            "daemon (read-only)")
    d.set_defaults(func=cmd_doctor)

    m = sub.add_parser("migrate",
                       help="move comms 0.2's files into comms.db now (the daemon's start "
                            "does it too)")
    m.add_argument("--dry-run", dest="dry_run", action="store_true",
                   help="say what would move, and write nothing")
    m.set_defaults(func=cmd_migrate)

    n = sub.add_parser("notices", help="expired message copies that still need handling")
    notice_action = n.add_mutually_exclusive_group()
    notice_action.add_argument(
        "--json", action="store_true",
        help="print one JSON object with the unresolved notices newest first")
    notice_action.add_argument(
        "--resolve", nargs=2, metavar=("MESSAGE-ID", "RECIPIENT"),
        help="mark one obligation resolved without deleting its history")
    n.add_argument("--as", dest="as_name", metavar="NAME",
                   help="the person or agent resolving the obligation (required with "
                        "--resolve)")
    n.set_defaults(func=cmd_notices)

    un = sub.add_parser("unseen", help="messages sent into a terminal that hasn't shown "
                                       "them, and the choice for one")
    unseen_action = un.add_mutually_exclusive_group()
    unseen_action.add_argument(
        "--json", action="store_true",
        help="print one JSON object with the open ones, oldest first")
    unseen_action.add_argument(
        "--send-again", dest="send_again", nargs=2, metavar=("MESSAGE-ID", "RECIPIENT"),
        help="put it back in the recipient's row and send it again (if it is only late, "
             "it shows twice)")
    unseen_action.add_argument(
        "--let-go", dest="let_go", nargs=2, metavar=("MESSAGE-ID", "RECIPIENT"),
        help="end it there, so the messages behind it move")
    un.add_argument("--as", dest="as_name", metavar="NAME",
                    help="the person or agent choosing (required with a choice)")
    un.set_defaults(func=cmd_unseen)

    rs = sub.add_parser("reserved", help="the send-only names modules reserve")
    rs_sub = rs.add_subparsers(dest="action", required=True)
    rn = rs_sub.add_parser("renew", help="mint a fresh token for a reserved name into "
                                         "this process's credential chain")
    rn.add_argument("name")
    rn.add_argument("--word", action="store_true",
                    help="NAME is a word a module declares for scoped senders: renew the "
                         "module's token for it")
    rs.set_defaults(func=cmd_reserved)

    so = sub.add_parser("send-only", help="the send-only names programs register: nobody "
                                          "mails them, and only the program sends under "
                                          "them (moxi comms send --as NAME)")
    so_sub = so.add_subparsers(dest="action", required=True)
    sa = so_sub.add_parser("add", help="register NAME, its token in this process's "
                                       "credential chain; again, it changes nothing")
    sa.add_argument("name")
    sa.add_argument("--take", action="store_true",
                    help="register a name a session held before, or one with mail "
                         "waiting, dropping that mail")
    sr = so_sub.add_parser("renew", help="replace NAME's token; run it where the program "
                                         "sends from")
    sr.add_argument("name")
    sx = so_sub.add_parser("remove", help="free NAME: it is an ordinary name again")
    sx.add_argument("name")
    so.set_defaults(func=cmd_send_only)

    wk = sub.add_parser("wake", help="the wake route each connector name rings by")
    wk_sub = wk.add_subparsers(dest="action", required=True)
    wks = wk_sub.add_parser("set", help="ring IDENTITY by a webhook: the key is read "
                                        "from a prompt, or one line of stdin")
    wks.add_argument("identity")
    wks.add_argument("--webhook", required=True, metavar="URL",
                     help="the https:// URL the ring posts to")
    wkl = wk_sub.add_parser("list", help="each wake route, its host, key and last attempt")
    wkl.add_argument("--json", action="store_true", help="one JSON object: routes")
    wkr = wk_sub.add_parser("remove", help="take IDENTITY's wake route and its key away")
    wkr.add_argument("identity")
    wk.set_defaults(func=cmd_wake)

    wh = sub.add_parser("whoami", help="whether a send from here would go out, and as whom")
    wh.set_defaults(func=cmd_whoami)

    st = sub.add_parser("status", help="one session's mail: what is queued for its name, "
                                       "the replies it owes and its adapter's last "
                                       "refusal")
    st.add_argument("--session", metavar="ID",
                    help="the session whose claim file records this launch or harness "
                         "session id (default: this process's own session)")
    st.add_argument("--json", action="store_true",
                    help="one JSON object: name, state, kind, queued, owed, last_refusal, "
                         "adapter_gone, daemon_running")
    st.set_defaults(func=cmd_status)

    ex = sub.add_parser("exit-session", help="end a headless session by its name")
    ex.add_argument("name", help="the session's comms name, bare; the scope goes in "
                                 "--scope or --global (the global identity by default)")
    where = ex.add_mutually_exclusive_group()
    where.add_argument("--scope", metavar="S", help="the name's scope")
    where.add_argument("--global", dest="global_", action="store_true",
                       help="the global identity (the default)")
    ex.add_argument("--wait-s", dest="wait_s", type=float, default=30.0, metavar="S",
                    help="how long to wait for the name to be released, in seconds "
                         "(default 30)")
    ex.set_defaults(func=cmd_exit_session)
    sub.metavar = ("{" + ",".join(verb for verb in sub.choices if verb not in UNLISTED_VERBS)
                   + "}")
    return ap


def cmd_whoami(args, ctx: Context) -> int:
    """Whether a send from this process would go out, and as whom, by the check a send
    makes (`claimhold.whoami`): this session's claim, its state and credential, or the
    operator's lane and its credential (`sending.operator_token`). Sends nothing."""
    def credential():
        return sending.operator_token(ctx)[1]

    return claimhold.whoami(ctx.env, say=ctx.say, credential=credential)


def cmd_status(args, ctx: Context) -> int:
    """One session's mail (`mail_status.run`): this process's own session, or the one
    `--session` names. Exit `REFUSED` when no adapter is known for it, else `OK`."""
    from . import mail_status

    return mail_status.run(ctx, session=args.session, as_json=args.json)


#: How often `exit-session` reads the claim files while it waits for the name to go.
EXIT_SESSION_POLL_S = 0.2


def _holding(qualified: str, env) -> dict | None:
    """The live claim record that holds `qualified`, or None. When two hold it (a second
    launch of the name is still binding, `offline` until refused), the `bound` one."""
    held = [record for _key, record in claimfile.all_records(env)
            if claimfile.held_identity(record) == qualified and claimfile.is_live(record)]
    bound = [record for record in held if record.get("state") == claimfile.BOUND]
    return (bound or held or [None])[0]


def cmd_exit_session(args, ctx: Context) -> int:
    """End a headless session by its name: ask its adapter's claim socket to `end` it,
    then wait up to `--wait-s` for the name to leave the claim files.

    Refused, exit `REFUSED`, when no live claim holds the name, or when the claim that
    holds it is not a headless session's (a session with a person is exited where it
    runs). Exit `OK` once the name has gone, `ERROR` when the socket did not answer or
    the wait ran out. It posts nothing and reaches no credential."""
    from .scoping import GLOBAL, NAME_RE, qualify

    if "@" in args.name:
        ctx.say(f"{args.name}: give the bare name; the scope goes in --scope or --global")
        return moxi_exit.USAGE
    if not NAME_RE.match(args.name) or (args.scope is not None
                                        and not NAME_RE.match(args.scope)):
        ctx.say(f"{args.name}{'@' + args.scope if args.scope else ''} is not a comms name")
        return moxi_exit.USAGE
    if args.wait_s < 0:
        ctx.say("--wait-s is a number of seconds, 0 or more")
        return moxi_exit.USAGE
    who = qualify(args.name, args.scope or GLOBAL)
    record = _holding(who, ctx.env)
    if record is None:
        ctx.say(f"{who} is not held")
        return moxi_exit.REFUSED
    if (record.get("claim") or {}).get("headless") is not True:
        ctx.say(f"{who} is not a headless session; exit it where it runs")
        return moxi_exit.REFUSED
    try:
        answer = claimhold.call(record.get("socket") or "", "end")
    except (claimhold.ClaimUnreachable, claimhold.AdapterMismatch) as exc:
        ctx.say(f"{who}: its adapter did not answer: {exc}")
        return moxi_exit.ERROR
    if not answer.get("ok"):
        if answer.get("not_headless"):
            ctx.say(f"{who} is not a headless session; exit it where it runs")
            return moxi_exit.REFUSED
        ctx.say(f"{who}: its adapter refused to end it: {answer.get('error') or answer}")
        return moxi_exit.ERROR
    deadline = time.monotonic() + args.wait_s
    while _holding(who, ctx.env) is not None:
        if time.monotonic() >= deadline:
            ctx.say(f"{who} is ending but still held after {args.wait_s:g}s; its adapter's "
                    "log says why")
            return moxi_exit.ERROR
        time.sleep(EXIT_SESSION_POLL_S)
    ctx.say(f"{who} has ended")
    return moxi_exit.OK


#: Verbs that parse and run but no help list names: `moxi comms --help` leaves them out of
#: its braces and its rows. `owner` is a query for a program that nudges sessions.
UNLISTED_VERBS = ("owner",)


def main(argv=None, ctx: Context | None = None, *, prog: str = PROG) -> int:
    """`moxi comms <verb>`: the umbrella calls this in process as `main(argv,
    prog="moxi comms")`, so the usage and help lines name the command as typed."""
    argv = list(argv if argv is not None else sys.argv[1:])
    if argv[:1] == ["acp"]:
        from .adapters import acp_wrapper
        return acp_wrapper.main(argv[1:], prog=f"{prog} acp")
    if argv[:1] == ["claude"]:
        from .adapters import session
        return session.main(argv[1:], prog=f"{prog} claude")
    if argv[:1] == ["codex"]:
        from .adapters import codex_wrapper
        return codex_wrapper.main(argv[1:], prog=f"{prog} codex")
    if argv[:1] == ["opencode"]:
        from .adapters import opencode_wrapper
        return opencode_wrapper.main(argv[1:], prog=f"{prog} opencode")
    if argv[:1] == ["pi"]:
        from .adapters import pi_wrapper
        return pi_wrapper.main(argv[1:], prog=f"{prog} pi")
    if argv[:1] == ["terminal"]:
        from .adapters import acp_wrapper
        return acp_wrapper.terminal_main(argv[1:], prog=f"{prog} terminal")
    args = build_parser(prog).parse_args(argv)
    ctx = ctx or Context(backend=getattr(args, "backend", None))
    try:
        return args.func(args, ctx)
    except config.ConfigError as exc:
        # A config file that does not load refuses the verb, naming the key and the fix.
        ctx.say(str(exc))
        return moxi_exit.REFUSED



if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
