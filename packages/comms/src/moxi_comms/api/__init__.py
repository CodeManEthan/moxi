"""comms' interfaces 2 through 16: the module other code reaches (`moxi_comms.api`).
Interface 3 is interface 2 plus scoped senders and rings, and interface 4 is interface 3
plus granted senders and the teller (all below). Interfaces 5 through 7 add the queue
owner route, alert heads-ups and the operator tell. Interface 8 adds the linked-chat
read and `operator_words`, and interface 9 adds `replies_to`. Interface 10 is interface
9 plus the terminal wrapper: `TERMINAL_WRAPPER`. Interface 11 is interface 9 plus the
person mark: `attributed`'s `person` and `keeps_person_mark()`. Interface 12 is
interfaces 10 and 11 together plus the ACP wrapper's host options: `ACP_WRAPPER_FLAGS`.
Interface 13 is interface 12 plus a send-only name's message that takes replies:
`replies_until` on `send_as`, `send_under` and `tell`, `end_replies()`,
`keeps_marked_replies()` and `replies_to`'s `person`. Interface 14 is interface 13 plus
what a send that asks to steer is told: `Recipient.steers`, and `steered_by`, `lead` and
`takes_steer` on `Agent` and `RosterRow`.
Interface 15 is interface 14 plus `steer=` on every call that takes `interrupt=`.
Interface 16 is interface 15 plus the chat's activity, `chat_activity()`, and where a
process stands, `session_place()`.
A module for which comms is optional loads the interface it needs to tell an older
comms without it.

Everything named here is public and pinned by comms' own tests; anything else in
`moxi_comms` is private. A Moxi module reaches only this module (the contract check
refuses the rest); `moxi_comms.adapter` is the other public surface, for adapters built
outside comms. The names of `moxi_comms.session_names` are written there and are the same
objects here; comms offers that module to memory in the extension group
`moxi.memory.session_names`, so asking for the caller's name needn't load this one.

**Sending.** There is one send path, and `moxi comms send` renders what it returns.

* `send(sender, to, text, *, posture, ...)` sends one message and returns a
  `SendResult`. `check(...)`, with the same arguments, runs every check and posts
  nothing (`moxi comms send --check`). Both take `ask`, `asks`, `see` and `on`, the
  questions the message puts to the user and their references (`moxi comms send --ask`,
  `--asks`, `--see`, `--on`).
* `send_as(module, name, to, text, *, expires, steer)` sends under a send-only name
  reserved for `module`, from that module's own code, outside every session. Given a
  name a program registered, it is refused `not-reserved`.
* `send_under(name, to, text, *, expires, steer)` sends under a send-only name a
  program registered (`moxi comms send-only add`), outside every session, as `moxi
  comms send --as` does. Refused `not-registered` for a name no program registered,
  `module-reserved` for a module's, and `credential` when the token can't be read.
* `Sender`: who sends. `Sender.session()` (this process's stamps and its session's claim
  socket), `Sender.socket(path)`, `Sender.claim(server)` (a `ClaimServer` this process
  holds) or `Sender.operator(user_id)` (the operator's lane).
* `SendResult`: `outcome` (one of `OUTCOMES`), `exit_code` (the verb's number for it),
  `message_id`, `recipients` (one `Recipient` per resolved name, its `delivery` one of
  `DELIVERIES`), `refusal` (a `Refusal`, `code` and `text`, when nothing was posted),
  `notes`, and `lines()`, the verb's text. Branch on the data, never on the text.
* A send with `steer=True` (interface 15; `interrupt=True` is its older spelling, and
  either one true is true) asks to steer each recipient. Where it can't
  (the recipient's setting doesn't let this sender in, or its session takes no message
  mid-turn), a NOTE says so and that `Recipient.steers` is False; where the daemon says
  it can and the message is delivered now, `steers` is True, which is no receipt: the
  recipient's adapter decides when the message comes. Every other `steers` is None, on
  every send that doesn't ask to steer too (interface 14).
* `send`, `check`, `send_as`, `send_under`, `send_scoped` and `delete` each close the
  record they opened before they return, so no connection to it outlives the call.

**Scoped senders (interface 3).** A scoped sender is a send-only name comms forms from one
parent comms name and a word a module declares (an entry point in the group
`moxi.comms.scoped_senders`, named by the word, its target a one-line description in plain
stdlib data): for the parent `builder@acme` and the word `digest`, `builder-digest@acme`.
Only the declaring module's code sends under it, from a process outside every session, to
its parent alone; nobody mails it, no session binds it, no program registers it, and no
roster lists it.

* `send_scoped(module, parent, to, text, *, word, expires, steer)` sends under
  `module`'s scoped sender for `parent`, to `to`, which must name the parent alone. The
  posture is always `[no reply]`. A refusal is the result's `outcome` and `refusal`:
  `scoped-undeclared` (the module declares no such word), `scoped-conflict` (the word is
  declared by two modules, or something already holds the name), `scoped-unreadable`
  (comms' store can't be read), `scoped-recipient` (`to` names anyone but the parent),
  `name-reserved` (sent from inside a session), `credential` (the token can't be read
  or doesn't match: `moxi comms reserved renew --word WORD`, from this environment;
  the miss is recorded for `moxi doctor`) or `protocol-mismatch` (a running daemon
  older than scoped senders). It raises `ValueError` for a parent that is not a comms
  name, and when `word` is None and the module declares more than one word.
* `scoped_sender(name)` reads a sender name back: a `ScopedSender` (`qualified`,
  `module`, `word`, `parent`) while it is an active scoped sender, else None. A name of
  the form that a session or a program holds, or whose word no module declares now (or
  two do), reads back as None.
* `scoped_state(module, parent, *, word=None)` says whether `module`'s scoped sender for
  `parent` can send now: a `ScopedState` (`module`, `parent`, `word`, `qualified`,
  `can_send`, `reason`, one of `SCOPED_REASONS` when it can't, and `why` in words).
* Both reads open comms' store read-only and never ask the daemon, so a listener can ask
  at each prompt.

**Granted senders (interface 4).** A granted sender is a name comms forms for one launch,
the way it forms a scoped sender's name, which sends to one recipient. It is not a
scoped sender: no module declares its word, and it is not a send-only name in `reserved`.

* `grant_sender(recipient, word, launch, *, unclaimed_s)` records the grant and returns
  its id. For the recipient `builder@acme` and the word `subconscious` the name is
  `builder-subconscious@acme`. `unclaimed_s` is how long, in seconds, the grant may stay
  unclaimed. The id is not a credential. Raises `ValueError` for a recipient that is not
  a comms name, a word that is not one, a launch that names nothing, or a bound that is
  not a duration of zero or more. Raises `GrantConflict` (`grant-conflict`) when a live
  session holds the name, the name is a send-only name, a module declares `word` as a
  scoped word, or an unrevoked grant holds the name. `holders` names which, and the
  message names them. Nothing is written on a refusal. While the grant is unrevoked, no
  session binds the name, no program registers it and nobody mails it.
* `claim(grant_id)` answers the grant's first claim only. It returns a `Claim`
  (`grant_id`, `credential`, `name`, `recipient`). The credential is minted for that
  claim and handed back once; comms stores only its hash, and `repr` leaves the
  credential out. A second claim, an unknown id, a revoked grant, or a grant still
  unclaimed past `unclaimed_s` raises `GrantRefused` (`grant-refused`). The late one
  is revoked, which frees the name. Raises `ValueError` when `grant_id` is not a
  string.
* `deliver(claim, invocation, text)` posts one message from the granted sender to
  its recipient and returns a `Delivery` (`outcome`, `reason`, `message_id`). The
  message carries `[no reply]` and is handed to the recipient at once; `invocation`
  goes with that hand-in as `report`, and is not part of the message text. The
  outcome is posted when the daemon accepted it, a refusal when nothing was posted
  (a revoked grant, a wrong credential, a claim aimed at anyone but the recipient,
  or the daemon's own refusal), or unknown when the post left this process and no
  answer came back, in which case it may have been posted. Raises `ValueError` when
  `claim` is not a `Claim`, or `invocation` or `text` is not a string, or
  `invocation` is empty. The group `moxi.turns.report_routes` carries this post:
  its `session` entry is `moxi_comms.grants:ROUTE`, whose `claim(grant)` answers one
  string and whose `deliver(claim, invocation, text)` answers None when posted, else
  the reason, a post with no answer included.
* `revoke_grant(grant_id)` revokes that grant and frees its name. An unknown id, an
  empty string, and a grant already revoked do nothing; an empty string does not
  open the store. Raises `ValueError` when `grant_id` is not a string. The daemon's
  start, the reconcile of send-only names, and the doctor revoke a grant on their
  own when its claiming process is gone, its launch has ended, or it stayed
  unclaimed past the bound it was given. A launch the launcher does not list is
  left as it is.
* `delivered_messages(text)` reads a text a session was handed (a delivered digest, with
  whatever its harness put around it) back into the messages comms framed in it: one
  `DeliveredMessage` (`message_id`, and `start` and `end`, where it runs in the text,
  frame line to closing line) per message, in order. It reads the text alone, never the
  store or the daemon, and a body's text names no message.

**Ringing the chat.** The connector's `startup` tool records the session id a chat in
the Claude apps gives it as the connector identity's chat address, and comms rings that
chat with a verified agent's mail (one `claude -p --cloud` run that starts a turn there).

* `chat_link(identity=None)` reads whether the connector can reach that identity's chat
  now. By default it reads `[connector] identity`. Its `ChatLink` gives the identity,
  whether the connector holds it, whether an address is recorded, the address's wake
  state and one `linked` answer. It contains no session id, rings nothing and writes
  nothing.
* `ring_chat(*, by, what, identity=None)` rings that chat with one line of the calling
  module's own fixed words: `[comms] notice from Moxi's <by> module, not typed by the
  user: <what>`. `by` is the module's name; `what` is at most 120 characters on one line,
  with no data in it, and anything longer or holding a line break raises `ValueError`.
  It shares the address, `[connector] ring_chat`, the gap of one ring a minute and the
  backoff with the link's rings, and changes no message's state. It runs `claude` in
  the caller's process and waits for it (about a second, at most 30 s), so a caller runs
  it off its hot path. `identity` is the connector name whose chat to ring, by
  default `[connector] identity`; each name in `[connector] identities` rings from its
  own address file, and a name comms' connector doesn't act for answers `off`, saying
  so, with no file opened. It never imports the connector, and raises only for
  a bad `by` or `what`.
* `Ringing`, what it answers: `state` (one of `RINGING_STATES`) is `rung`; `too-soon`,
  with `wait_s`, the seconds until the gap or the backoff allows a ring or an open ring
  comes of age; `off`, with `why` (ringing is off, or no address is recorded, or it is
  stale); or `failed`, with `why` (no `claude` command, one that couldn't start, a ring
  refused or of unknown outcome, its reason redacted, or left out while secrets can't
  redact it; a ring found closed just before `claude` would run, so it never ran; or
  comms' config or the ring state that couldn't be read or written).

**Telling the operator.** `tell_operator(module, name, key, text, ring_line, *, ring)`
joins the teller and the ring (`moxi_comms.api.operator`): `text` told once per `key`
under `module`'s send-only `name` to the connector identity, with no heads-up, then, only
when that copy is new and `ring` is true, one `ring_chat(by=module, what=ring_line)`. A
`too-soon` of at most `OPERATOR_RING_WAIT_MAX_S` (65 s) is waited out and rung once more;
`off` and `failed` are returned, not tried again. It returns an `OperatorTell`: the copy's
state (`copy_state`, a `TOLD_STATES` value, `already-told`, or `none`), the ring's answer
(`ring_state`, a `RINGING_STATES` value or `not-rung`), the record, the `Ringing` and
`why`. With no connector identity nothing is sent and the ring reads `off`.

**Telling (interface 4).** The teller sends a module's message under the send-only name
reserved for that module, from that module's own code outside every session, once per key
the caller gives. Each try is recorded before its send and its outcome after, in one
JSON-lines file per module in comms' state directory (`STATE/comms/told/<module>.jsonl`),
so a send goes at most once per try. A send comms couldn't take because it couldn't be
reached (`offline`, `cache-unread`: `RETRIED`) is tried again until `bound_s` after the
key's first line. A sender exception recorded as `error` is retried under the same key;
every other refusal and comms' `unknown` end the send.

* `tell(module, name, key, to, text, *, to_live_agents, to_directors, to_queue_owner, split, expires,
  steer, bound_s, hold_s, retry_reserved, keep_days, fields, why_nobody, dry_run)`
  tells `key` once and returns its `Told`; a key already recorded (and kept) sends
  nothing and returns its record with `already_told`. `key` is a tuple of one or more
  non-empty strings (a bare string is one segment), at most 512 characters together. The
  recipients are the configured queue owner (`to_queue_owner`), `to`, then every live agent holding a session (`to_live_agents`), then
  `policy_directors()` (`to_directors`), each once as comms qualifies a name, read at the
  first try that can read them and kept. The owner is sent alone with no expiry; the
  remaining recipients share one send unless `split` sends each alone. `hold_s` keeps the
  call trying (waits of 2 s, doubling, up to 60 s), and a hold equal to `bound_s` ends
  what is left before it returns. `retry_reserved` also tries again after
  `name-reserved`. `keep_days` is how long the key is remembered after its last line.
  `fields` is the caller's JSON object, kept on the record. `held` (interface 16) sends
  `[held]` mail, tried only from a process outside every session (`session_place`), and
  `recheck` runs before the call's tries as `retry_told`'s does, before every try of a
  held key. `dry_run` takes no lock and
  writes nothing to the record: it resolves the recipients and runs comms' own check of
  each send (as `moxi comms send --check`), in state `would-send`. Raises `ValueError`
  for an argument it refuses and, before anything is written, `OSError` when the record
  can't be written and `moxi.files.LockTimeout` when another process holds it past 10
  s; once the key is recorded it raises nothing, and what comms said is in the record.
* `check_tell_steering(name, routes, *, timeout_s)` reads which live recipients each
  route's notice cannot steer. Callers check for the function before using it with an
  older comms. It asks the daemon once and does not post or write a record.
* `retry_told(module, *, prefix, recheck, hold_s)` tries again every send of `module`
  still owed a try, and ends those past their bound; `prefix`, a tuple of whole
  segments, selects the keys whose leading segments equal it. `recheck(told, fields)`
  runs before a key's try with the record's lock free (it may call `tell`): it returns
  why the message is no longer owed (the send ends `unsent`), None, or `Fresh(text)`, the
  text the send now goes with, which its try keeps (interface 16), and may change
  `fields`, which the try records. Returns the `Told` of each key it wrote to.
* `told_records(module, *, key, prefix)` reads the record, newest key last; it writes
  nothing and asks no daemon.
* `Told`, `Send`, `Try`: the record (`state` one of `TOLD_STATES`, a send's one of
  `SEND_STATES`; `Told.lines()` is its words). `TELL_BOUND_S`, `TELL_KEEP_DAYS`,
  `SENDING_S` (how long a try with no outcome reads `sending` before `unknown`).
* `moxi doctor` shows one `told: <module>` row per module with a record.

**The operator's words (interface 8).** A message may end in a words line
(`moxi_comms.words`): the operator's exact words, and the question they answered.

* `operator_words(message_id)` reads one message and says whether it carries words that
  count as the operator's: an `OperatorWords`. `found` is False when the record holds no
  such message. `author`, `attribution` and `timestamp` are `attributed`'s, and so is
  `tier`, except that a session's is the tier its name was bound at when the message was
  sent: `unknown` when the binding history holds no binding of it then, and `standing`
  only when every binding that covers that second is. `said` (the quotes) and `asked` are
  set when the words count; otherwise both are None and `why` says why, with the cure.
  `senders` is whose messages may carry them: the connector's names (`[connector]
  identity`, then `identities`), then `[words] from`.
* Words count from a verified message of one of `senders` sent while it was bound as a
  standing identity, and from the operator's own verified message.
* What that doesn't prove: the line is text in the message, and comms sees only who sent
  it. Any process of the operator's user that can read the operator's credential can post
  an operator message with such a line, and a session launched under a standing name of
  `senders` while nobody holds it counts as that name. A reader that keeps the words
  keeps the message id beside them, so their source can be looked up.

**The replies to one message (interface 9).**

* `replies_to(identity, reply_to, author)` reads the replies `author` sent to `identity`
  whose `re:` is message `reply_to`, oldest first, at most eight, each with its author
  as the daemon attributes it (`name`, `tier`, `attribution`), its text and its id. It
  is the daemon's `replies_to` read: it changes no delivery or ask state, finds only the
  last day's mail, and reads nothing addressed only to other names. A caller that counts
  a reply as someone's answer checks its `attribution` and keeps its `message_id`.

**The chat's activity (interface 16).**

* `chat_activity(ids=())` reads the connector's record of its chats (`ChatActivity`): the
  time of the read and its last sequence number, the names a chat app acts as
  (`identities`), the calls of its four tools in flight (`live`), each identity's latest
  completed call, its completed call that started last (`last_started`, which differs
  when an older call ended later) and its latest receipt, and the receipts of the
  message ids asked for. A
  receipt (`ChatReceipt`) says a message's text was handed to the chat, by a tool's answer
  that was written or a ring that carried it and was accepted (`RECEIPT_BY`); a message
  cleared, only counted by a ring, pushed or in a digest still open has none. A call whose
  process ended in it reads as ended when it started. It writes nothing and asks no
  daemon.
* `session_place()` says where this process stands: inside a live session
  (`SESSION_INSIDE`), where comms can't tell (`SESSION_UNPLACED`), or None outside every
  session, where a send under a send-only name goes.

**The other surfaces.**

* `ClaimServer`, for a binding held by a module's own process.
* Reads: `attributed(message_id)`, `session(identity)`, `session_of(identity)`,
  `roster()` (a `Roster`: `bound`, `standing`, and `waiting`, one `Waiting` per name
  with mail queued), `owner(session_id)`, `roster_rows()` (one `RosterRow` per address: the
  roster joined with each live name's session, its cache (a `CacheFact`), whom it
  awaits and, for the connector's binding, comms' words for it in `via`). A send-only
  entry of either carries `holder`: `module`, `program`, or None for a name an older
  comms kept,
  `identity_state(name, scope=None)`,
  `caller_identity(env=None)`, `record_dir()`, `daemon_socket()`.
* Names: `GLOBAL`, `qualify`, `split_tag`, `NAME_RE`.
* Directors: `policy_directors()`, the names the box's `[policy] directors` sets that
  hold a standing row now, qualified (empty when comms' config or its directory can't be
  read), and `effective(declared, *, own, use_policy)`, the one merge of a launch's own
  directors with the box's policy directors, for an adapter kind built outside comms
  (it loads the box's comms config; a comms caller may pass its own second): it returns
  the whole list and the part only the policy gave, which the adapter's holder writes
  into its claim as `directors` and `policy_directors`.
  `Agent`, `Owner` and `RosterRow` carry both lists, read from the claim files.
* `CODEX_RESUME`: True when the Codex wrapper, `moxi comms codex --name N`, takes
  `--resume THREAD_ID`; a comms without it has no resume.
* `CODEX_INSTRUCTIONS_FILE`: True when the Codex wrapper, `moxi comms codex --name N`,
  takes `--instructions-file F` and joins F's text after its own in the thread's
  developer instructions; a comms without it takes no file from its caller.
* `TERMINAL_WRAPPER` (interface 10): True when `moxi comms terminal` takes `--harness`,
  `--name`, scope and director flags and the tool's command line after `--`, and starts
  the tool in the person's own terminal through turns' terminal host. Which tools that
  host knows is turns' to say. A comms without it has no terminal wrapper.
* `ACP_WRAPPER_FLAGS` (interface 12): a frozenset of the options `moxi comms acp` hands
  to turns' ACP host as given, without judging them: `--add-dir`, `--agent-arg`,
  `--effort`, `--keep-stricter`, `--mode`, `--model`, `--needs-guards`, `--off-posture`
  and `--resume`. Not in it are comms' own options (`--name`, `--scope`, `--global`,
  `--project`, `--director`, `--no-policy-directors`, `--dry-run`) and `--harness`,
  `--cwd` and `--instructions-file`, which every such wrapper takes and reads itself.
  The wrapper checks only that the profile has the mode asked for; the host refuses the
  rest in its own words. This wrapper ends the launch with exit 75
  (`moxi.exit.TEMPFAIL`) when the name isn't bound in its wait, and never starts the
  harness without it. A launcher can't count on a comms without it.
* `WRAPPERS`: a frozenset of harness names, `{"codex", "opencode"}`: the harnesses
  whose comms wrapper takes `--name`, scope and director flags, and turns' host flags.
  A launcher treats a comms without it as offering only the Codex wrapper.
* `COMMS_TOOLS_WRAPPERS`: a frozenset of wrapper names, the word after `moxi comms`:
  `{"acp", "claude", "codex", "opencode", "pi"}`, the wrappers that take `--comms-tools`,
  which gives the agent comms' six message tools although its shell can send. Without
  the flag such a wrapper gives them only to an agent whose shell can't be shown to send
  with `moxi comms send` and a words file. A roster launch refuses the flag. A comms
  without the set gives the tools to every launch its daemon serves them to.
* `STEERED_BY_WRAPPERS`: a frozenset of wrapper names, the word after `moxi comms`,
  not harness names: `{"acp", "claude", "codex", "opencode", "pi", "terminal"}`, the
  wrappers that take `--steered-by`, who may steer the session in the middle of its
  turn, and `--lead`. `acp` and `terminal` run many harnesses; on `terminal` the
  setting is kept and stamped, and no message goes into a running turn. `STEERED_BY`
  holds the values: `anyone`, `director`, `nobody`. A comms without them takes neither
  flag, and there every sender steers. New launches default to `director`.
  `STEERED_BY_ENV` and `LEAD_ENV` name the stamps the wrappers set.
* `ENDS_ON_BIND_TIMEOUT`: a frozenset of harness names, `{"claude", "codex",
  "opencode", "pi"}`: the
  harnesses whose comms wrapper ends the launch with exit 75 (`moxi.exit.TEMPFAIL`) when
  its bind isn't answered in the wrapper's wait, and never starts the harness without
  the name. A comms without it has wrappers that start the harness anyway.
* `HEADLESS`: a frozenset of harness names, `{"claude", "codex", "opencode", "pi"}`: the
  harnesses whose
  comms wrapper takes `--headless`, `--exit WHEN` and `--brief`/`--brief-file`, a session
  with no window that holds its name and ends by its exit rule. A comms without it has
  no headless launch; a comms whose set lacks a harness has none for that harness.
* `parse_exit(values, *, harness)`: the one parser of a headless launch's exit rule (the
  `--exit` values, in order); raises `ValueError` with the wrapper's words for a value
  the wrapper would refuse, and for a harness `HEADLESS` doesn't name. Its `cold_gap` says whether the rule warns that mail sent
  once the cache is cold waits for the name's next holder.
* `message_file_dir(env)`: the folder the session with this environment writes the files
  of `--message-file` in, or None for its working folder (`MESSAGE_FILE_DIR_ENV` stamps
  that). It makes nothing, so the folder may not be there yet. A comms without this name
  has only the working folder.
* `leaves_start_text_out(env)`: whether the session with this launch environment goes
  without comms' start text: its launch named comms under turns' `START_TEXT_OFF_ENV`.
  comms then gives it no layer one, at a start or in a wrapper's instructions file, and
  tells it no joins and leaves; messages arrive as in any session. A comms without this
  name gives its text all the same where its own wrapper writes it.
* `BIND_WAIT`: the longest a wrapper the launcher starts waits for its bind, in seconds,
  read from the wrappers' own waits, the ACP and terminal wrapper's included.
* `DaemonError`, `DaemonOffline`: what a read raises when the daemon refuses or is down.
* `moxi_comms.api.tokens`: the token store the box's own consumers read.
"""

from __future__ import annotations

import math
import os
import sqlite3
import time
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from types import SimpleNamespace

from moxi import modules as _modules

from .. import cache as _cache
from .. import chat_activity as _chat_activity
from .. import chat_address as _chat_address
from .. import checks as _checks
from .. import delivered as _delivered
from .. import claimfile as _claimfile
from .. import config as _config
from .. import constants as _constants
from .. import directors as _directors
from .. import directory as _directory
from .. import kinds as _kinds
from .. import machine_line as _machine_line
from .. import name_holders as _name_holders
from .. import paths as _paths
from .. import ring as _ring
from .. import reserved as _reserved_mod
from .. import grants as _grants
from .. import scoped as _scoped
from .. import sending as _sending
from .. import teller as _teller
from .. import wire as _wire
from .. import words as _words
from .. import words_rights as _words_rights
from ..adapters.headless import HEADLESS, parse_exit
from ..claimhold import ClaimServer
from ..client import DaemonClient as _DaemonClient
from ..constants import (BACKEND_ENV, CLAIM_SOCKET_ENV, COMMAND_ENV, COMMS_TOOLS_WRAPPERS,
                         DIRECTORS_ENV,
                         GLOBAL_ENV, LEAD_ENV, MESSAGE_FILE_DIR_ENV, MOCK_BACKEND_ENV, NAME_ENV, OPERATOR_ENV,
                         POLICY_DIRECTORS_ENV, PROJECT_ENV, SCOPE_ENV, SECRET_PREFIX_ENV, SHELL_REACH_ENV,
                         SHIM_SOCKET_ENV, STEERED_BY, STEERED_BY_ENV, STEERED_BY_WRAPPERS,
                         TOKEN_ENV, TOKEN_STORE_ENV, URL_ENV)
from ..context import leaves_start_text_out
from ..message_dir import message_file_dir
from ..record import MAX_CONTENT_LENGTH
from ..scoping import GLOBAL, NAME_RE, is_auto_name, qualify, split_tag
from ..ring import RINGING_STATES, Ringing
from ..session_names import (READ_DEADLINE, DaemonError, DaemonOffline, caller_identity,
                             session, session_of)
from .operator import RING_WAIT_MAX_S as OPERATOR_RING_WAIT_MAX_S
from .operator import OperatorTell, tell_operator
from ..sending import (DELIVERIES, EXIT_CODES, OUTCOMES, DeleteResult, Recipient, Refusal,
                       Sender, SendResult)

#: The newest interface this module is (it offers 2 through 16).
INTERFACE = 16

#: The Codex wrapper takes `--resume THREAD_ID` (with `--name`) and reports a resume.
CODEX_RESUME = True

#: The Codex wrapper takes `--instructions-file F` (with `--name`): the caller's text,
#: after layer one in the thread's developer instructions.
CODEX_INSTRUCTIONS_FILE = True

#: `moxi comms terminal` takes `--harness`, `--name`, scope and director flags and the
#: tool's command line after `--` (interface 10).
TERMINAL_WRAPPER = True

#: The options `moxi comms acp` hands to turns' ACP host as given (interface 12).
ACP_WRAPPER_FLAGS = _constants.ACP_WRAPPER_FLAGS

#: The harnesses whose wrapper takes `--name`, scope and director flags, and turns'
#: host flags.
WRAPPERS = frozenset({
    "codex",
    "opencode",
})

#: The harnesses whose comms wrapper ends the launch, exit 75, when its bind isn't
#: answered in its wait: none starts its harness under a name it doesn't hold.
ENDS_ON_BIND_TIMEOUT = frozenset({
    "claude",
    "codex",
    "opencode",
    "pi",
})

#: The longest the hosted wrappers wait for their bind, in seconds.
BIND_WAIT = max(
    _constants.ACP_READY_WAIT_S,
    _constants.CLAUDE_READY_WAIT_S,
    _constants.CODEX_READY_WAIT_S,
    _constants.OPENCODE_READY_WAIT_S,
)

#: What `posture` may be: a new send states one; a reply may leave it None.
POSTURES = (_machine_line.POSTURE_NONE, _machine_line.POSTURE_OPTIONAL,
            _machine_line.POSTURE_ONCE, _machine_line.POSTURE_OPEN)


# --------------------------------------------------------------------------- sending

def send(sender: Sender, to, text: str, *, posture, reply_to=None, new: bool = False,
         audience=None, held: bool = False, cap=None, no_cap: bool = False,
         timeout_s: float = 30.0, standing: bool = False,
         new_name: bool = False, steer: bool = False, interrupt: bool = False,
         expires=None, ask=(), asks=(), see=(), on=None, words=None,
         asked=None) -> SendResult:
    """Send `text` to `to` as `sender`, with every check `moxi comms send` makes.

    `to` is a name, a comma-separated list of names, or a sequence of names. With `to`
    None and `reply_to` a message id, this is `moxi comms reply`: the message goes to that
    message's author (or, for your own message, to its recipients). With both, it is
    `send --reply-to`. `posture` is `none`, `optional`, `once` or `open`, or None (a
    reply, or the operator). `cap` is a whole number of replies. `standing` and
    `new_name` are the verb's `--standing` and `--new-name`. `steer` is `--steer`
    (`interrupt`, its older spelling, means the same; either one true asks to steer).
    `expires` is `--expires`: a duration (`30m`, `6h`, `3d`), `never`, a
    whole number of seconds, or None for the config's default. `ask` (sentences), `asks`
    (refs of recorded questions), `see` (references for the new questions, each a
    pointer) and `on` (a round or a project) are `--ask`, `--asks`, `--see` and `--on`:
    the questions this message puts to the user, recorded by the module that answers
    `moxi.comms.asks`; with `on` None they go to the project of this process's working
    folder. Refused `ask-shape` for `see` with no `ask`, `asks-off` when no module
    records questions, `asks-refused` when it refuses them or doesn't read `see`, and
    `asks-required` for a message to a person that wants an
    answer (`posture` once, open or optional) and names none, where its target keeps
    questions. A post whose questions weren't recorded is `sent` with `exit_code` 1. `timeout_s` is seconds,
    passed to every daemon call, to the claim socket and to the record's busy timeout.

    `words` (a list of quotes) and `asked` (a string) are the operator's own words and
    the question they answered, which go on the message's last line
    (`moxi_comms.words`), after `text` and its questions: each quote exactly as the
    operator said it, nobody's reading of it. Leave both None when there is nothing the
    operator said to carry. Words that can't go on the line, `asked` without `words`
    among them, are refused `words-shape`; a `text` that ends in a words line of its own
    is refused `words-line`. Whether the words count is `operator_words`' call, not the
    sender's.

    The result says whether it posted (`message_id`), and a post either commits or does
    not. Raises only on arguments the verb's parser would refuse (`ValueError`,
    `TypeError`)."""
    return _run(sender, to, text, posture=posture, reply_to=reply_to, new=new,
                audience=audience, held=held, cap=cap, no_cap=no_cap, deadline=timeout_s,
                standing=standing, new_name=new_name, interrupt=interrupt or steer,
                expires=expires, ask=ask, asks=asks, see=see, on=on, words=words,
                asked=asked, check=False)


def check(sender: Sender, to, text: str, *, posture, reply_to=None, new: bool = False,
          audience=None, held: bool = False, cap=None, no_cap: bool = False,
          timeout_s: float = 30.0, standing: bool = False,
          new_name: bool = False, steer: bool = False, interrupt: bool = False,
          expires=None, ask=(), asks=(), see=(), on=None, words=None,
          asked=None) -> SendResult:
    """`send`'s every check, stopping before the post: outcome `would-send`, with the
    recipients and notes the post would have, or the refusal the send would give.
    Posts, nudges and records nothing. `steer` as for `send` (`interrupt` its older
    spelling): it asks whether each recipient can be steered, and changes nothing else."""
    return _run(sender, to, text, posture=posture, reply_to=reply_to, new=new,
                audience=audience, held=held, cap=cap, no_cap=no_cap, deadline=timeout_s,
                standing=standing, new_name=new_name, interrupt=interrupt or steer,
                expires=expires, ask=ask, asks=asks, see=see, on=on, words=words,
                asked=asked, check=True)


def _page_send(sender: Sender, to, text: str, *, person: bool, posture, reply_to=None,
               held: bool = False, new_name: bool = False, timeout_s: float = 30.0,
               words=None, steer: bool = False) -> SendResult:
    """`send` for comms' page server alone, whose acts read the page's own person mark
    (`person`, ui's mark on the request) and pass it with the operator's send. Every other
    caller of `send` sends no mark. `steer` is the box's Steer, as for `send`."""
    return _run(sender, to, text, posture=posture, reply_to=reply_to, new=False,
                audience=None, held=held, cap=None, no_cap=False, deadline=timeout_s,
                standing=False, new_name=new_name, interrupt=steer is True, expires=None,
                ask=(), asks=(), see=(), on=None, words=words, asked=None, check=False,
                person=person is True)


def _run(sender, to, text, *, posture, reply_to, new, audience, held, cap, no_cap,
         deadline, standing, new_name, interrupt, expires, ask, asks, see, on, words,
         asked, check, person: bool = False) -> SendResult:
    if not isinstance(sender, Sender):
        raise TypeError(f"sender must be an api.Sender, not {type(sender).__name__}")
    if expires is not None:
        _sending.expiry_seconds(expires)          # a bad duration raises ValueError
    if posture is not None and posture not in POSTURES:
        raise ValueError(f"posture must be one of {', '.join(POSTURES)} or None, "
                         f"not {posture!r}")
    args = SimpleNamespace(text=str(text), posture=posture, cap=cap, no_cap=bool(no_cap),
                           audience=audience, new=bool(new), held=bool(held),
                           standing=bool(standing), new_name=bool(new_name),
                           interrupt=bool(interrupt), expires=expires,
                           ask=_texts(ask, "ask"), asks=_texts(asks, "asks"),
                           see=_texts(see, "see"),
                           on=None if on is None else str(on),
                           words=words, asked=asked,
                           check=check, reply_to=None, message_id=None,
                           person=person is True)
    tags = None
    if to is None:
        if reply_to is None:
            raise ValueError("send needs `to`, or `reply_to` alone for a reply to a "
                             "message's author")
        args.message_id = str(reply_to)
    else:
        names = to.split(",") if isinstance(to, str) else [str(t) for t in to]
        tags = [t.strip() for t in names if t.strip()]
        if not tags:
            raise ValueError("send needs `to` to name at least one recipient")
        args.reply_to = None if reply_to is None else str(reply_to)
    ctx = _sending.Context(env=sender.sender_env(os.environ), deadline=deadline)
    try:
        return _sending.run(ctx, args, tags=tags)
    finally:
        ctx.close()


def _texts(value, name: str) -> list:
    """`ask`, `asks` or `see` as a list of strings: one string, or a sequence of them."""
    if value is None:
        return []
    if isinstance(value, str):
        return [value]
    try:
        items = list(value)
    except TypeError:
        raise TypeError(f"{name} takes a string or a sequence of strings") from None
    if not all(isinstance(v, str) for v in items):
        raise TypeError(f"{name} takes a string or a sequence of strings")
    return items


def send_as(module: str, name: str, to, text: str, *, expires=None,
            steer: bool = False, interrupt: bool = False,
            replies_until: float | None = None, timeout_s: float = 30.0,
            held: bool = False) -> SendResult:
    """Send `text` to `to` under `name`, a send-only name reserved for `module`, as that
    module's own code: its token is read through this process's credential chain and
    presented to the daemon, which refuses a sender inside a live session. The posture is
    `[no reply]`, since nobody can mail a reserved name. With `replies_until` (interface
    13), a Unix time later than now, the message is `[reply-optional]` and takes replies
    until then: a reply to it from the operator's own lane, or from a name it was sent
    to, is kept with it, delivered to nobody and read by `replies_to`, until then or
    until `end_replies`; every other reply is refused. A daemon that keeps no such marks
    refuses the send `protocol-mismatch` (`keeps_marked_replies`). The result's
    `replies_until` says the mark was kept; None on a send that posted means that it
    couldn't be, and that the message takes no replies. A refusal is the
    result's `outcome` and `refusal` (`credential` when the token can't be read: run
    `moxi doctor`; `not-reserved` for a name a program registered), as for `send`; it
    raises only for arguments `send` would refuse. `steer` asks to steer, as for `send`;
    `interrupt` is its older spelling. `held` (interface 16) sends `[held]` mail, as
    `moxi comms send --held` does: it waits for each recipient's next turn and never
    steers, so with `steer` it is refused `interrupt-with-held`."""
    return _send_only("send_as", str(module), name, to, text, expires=expires,
                      interrupt=interrupt or steer, replies_until=replies_until,
                      timeout_s=timeout_s, held=held)


def send_under(name: str, to, text: str, *, expires=None, steer: bool = False,
               interrupt: bool = False, replies_until: float | None = None,
               timeout_s: float = 30.0) -> SendResult:
    """Send `text` to `to` under `name`, a send-only name a program registered with
    `moxi comms send-only add`: its token is read through this process's credential
    chain and presented to the daemon, which refuses a sender inside a live session (so
    does this call, before it reads the token). The posture is `[no reply]`, or, with
    `replies_until`, as for `send_as`. A refusal is the result's `outcome` and `refusal`: `not-registered` for a name no
    program registered, `module-reserved` for a module's name (`send_as` sends under
    those), `credential` when the token can't be read (`moxi comms send-only renew
    NAME`, from this environment); it raises only for arguments `send` would refuse.
    `steer` asks to steer, as for `send`; `interrupt` is its older spelling."""
    return _send_only("send_under", None, name, to, text, expires=expires,
                      interrupt=interrupt or steer, replies_until=replies_until,
                      timeout_s=timeout_s)


def _send_only(verb: str, module, name, to, text, *, expires, interrupt: bool,
               timeout_s: float, replies_until: float | None = None,
               check: bool = False, held: bool = False) -> SendResult:
    """`send_as` (with `module`) and `send_under` (without): one send under a send-only
    name, with no reply unless `replies_until` marks it, `[held]` with `held`. With
    `check`, every check and no post (`moxi comms send --check`), as the teller's dry run
    runs it."""
    args, tags = _no_reply(verb, to, text, expires=expires, interrupt=interrupt,
                           replies_until=replies_until)
    args.check = bool(check)
    args.held = bool(held)
    ctx = _sending.Context(env=dict(os.environ), deadline=timeout_s)
    try:
        return _sending.run_reserved(ctx, args, module=module, name=str(name), tags=tags)
    finally:
        ctx.close()


def _no_reply(verb: str, to, text, *, expires, interrupt: bool,
              replies_until: float | None = None):
    """The verb's fields and the recipients of one send with no reply, or, with
    `replies_until`, of one that takes replies until then."""
    if expires is not None:
        _sending.expiry_seconds(expires)          # a bad duration raises ValueError
    if replies_until is not None and (
            isinstance(replies_until, bool) or not isinstance(replies_until, (int, float))
            or not math.isfinite(replies_until)):
        raise ValueError(f"{verb}: replies_until is a Unix time, not {replies_until!r}")
    names = to.split(",") if isinstance(to, str) else [str(t) for t in to]
    tags = [t.strip() for t in names if t.strip()]
    if not tags:
        raise ValueError(f"{verb} needs `to` to name at least one recipient")
    posture = (_machine_line.POSTURE_NONE if replies_until is None
               else _machine_line.POSTURE_OPTIONAL)
    args = SimpleNamespace(text=str(text), posture=posture, cap=None,
                           no_cap=False, audience=None, new=False, held=False,
                           standing=False, new_name=False, interrupt=bool(interrupt),
                           expires=expires, check=False, reply_to=None, message_id=None,
                           replies_until=(None if replies_until is None
                                          else float(replies_until)))
    return args, tags


def end_replies(module: str | None, name: str, message_id, *,
                timeout_s: float = 30.0) -> bool:
    """Take the mark off `message_id`, a message sent under the send-only name `name`
    (reserved for `module`, or with `module` None one a program registered) marked as
    taking replies, before its `replies_until`: a reply to it is refused from then on, as
    any reply to a send-only name. The name's token is read through this process's
    credential chain. True when the mark was on and is now off; False when it had none,
    had run out or was off already. Raises `DaemonOffline`, or `DaemonError` (the token
    refused among them, and a daemon that keeps no such marks)."""
    from .. import reserved as _reserved
    from .. import secrets as _secrets

    holder = _reserved.MODULE_HOLDER if module else _reserved.PROGRAM_HOLDER
    sid, holder_of = _reserved.credential(str(name), module, holder)
    try:
        token = _secrets.from_config().get(sid, owner=holder_of)["value"]
    except _secrets.SecretError as exc:
        raise DaemonError(f"comms holds no readable token for {name}: {exc}") from None
    client = _daemon(timeout_s)
    try:
        if _MARKS_CAPABILITY not in client.capabilities:
            raise DaemonError("comms' daemon keeps no replies to a send-only name, so it "
                              f"is older than this comms. Restart it ({_checks.restart()}).")
        return client.end_replies(str(name), token, message_id)
    finally:
        client.close()


#: The daemon capability that keeps a send-only name's message that takes replies.
_MARKS_CAPABILITY = _sending.REPLY_MARKS_CAPABILITY


def keeps_marked_replies(*, timeout_s: float = READ_DEADLINE) -> bool:
    """Whether the running daemon keeps a reply to a send-only name's message that takes
    replies (`send_as`'s `replies_until`). False for an older daemon, a running one
    started from an older comms than the one installed included, until it restarts.
    Raises `DaemonOffline`."""
    client = _daemon(timeout_s)
    try:
        return _MARKS_CAPABILITY in client.capabilities
    finally:
        client.close()


# --------------------------------------------------------------------------- telling

#: How long after a key's first line a send comms couldn't take is tried again, seconds.
TELL_BOUND_S = _teller.TELL_BOUND_S
#: How long a key is remembered after its last line, in days.
TELL_KEEP_DAYS = _teller.TELL_KEEP_DAYS
#: How long a try with no outcome reads `sending` before it reads `unknown`, seconds.
SENDING_S = _teller.SENDING_S
#: What a told key came to (`Told.state`).
TOLD_STATES = _teller.TOLD_STATES
#: What one send came to (`Send.state`).
SEND_STATES = _teller.SEND_STATES
#: comms' outcomes the teller tries again after: nothing was posted.
RETRIED = _teller.RETRIED

Told = _teller.Told
Fresh = _teller.Fresh
Send = _teller.Send
Try = _teller.Try


def tell(module: str, name: str, key, to, text: str, *, to_live_agents: bool = False,
         to_directors: bool = False, to_queue_owner: bool = False,
         split: bool = False, expires=None, steer: bool = False,
         interrupt: bool = False, bound_s: float = TELL_BOUND_S, hold_s: float = 0.0,
         retry_reserved: bool = False, keep_days: float = TELL_KEEP_DAYS, fields=None,
         why_nobody: str = "", heads_up: str | None = None, dry_run: bool = False,
         replies_until: float | None = None, held: bool = False, recheck=None) -> Told:
    """Send `text` under `name`, the send-only name reserved for `module`, once per
    `key`, as that module's own code outside every session (`send_as`), and return the
    key's record.

    `to` is a name, a comma-separated string or a sequence of names (may be empty with
    `to_live_agents`, `to_directors` or `to_queue_owner`). The queue owner gets a
    non-expiring send of its own; `split` gives each remaining name its own send.
    `expires` and `steer` go to every try (`interrupt` is the older spelling of `steer`;
    either one true asks to steer, and the record keeps it as `interrupt`). `offline`, `cache-unread` and a sender
    exception recorded as `error` are tried again until `bound_s` after the key's first
    line, `name-reserved` too with `retry_reserved`. If a locked or unresponsive keyring
    blocks the first try, that send's bound starts on the first try that can read the
    keyring. A keyring refusal returns to the caller for a later retry. `hold_s` (at most
    `bound_s`) is how long this call keeps trying other retryable failures.
    `keep_days` (at least 1, and at least `bound_s`) is how long the key is remembered
    after its last line. `fields` is a JSON object kept on the record; `why_nobody` the
    words recorded when no recipient resolves. `dry_run` writes nothing to the record
    and sends nothing: comms' check of each send, in state `would-send`.
    `replies_until` (interface 13) marks each send but the queue owner's as taking
    replies until then (`send_as`); a try after it is refused, and nothing is sent. A
    send's `replies_until` is None when its message takes none.

    `heads_up` (interface 6) is the alert's subject, one line with no counts or
    commands in it. With it, each name in `to` whose delivery reads `held-cold`,
    `unbound` or `waiting` gets one heads-up sent to
    `[policy] heads_up_to`, else the queue owner, under `key` plus `("heads-up",
    <name>)`: one line naming that recipient, `module`, the subject, the time it was
    sent and why comms holds it, never `text`. None goes while
    neither name is set, to the recipient itself, or to a name this tell already sent
    to. A send posted by a later `retry_told` gets its heads-up there.

    `held` (interface 16) sends each try as `[held]` mail (`send_as`'s `held`), which
    waits for its recipient's next turn; with `steer` it raises `ValueError`. Before every
    try of a held key, this call's and each later `retry_told`'s, comms asks where the
    process stands (`session_place`): inside a live session, or where it can't tell, it
    tries nothing and the send stays owed for a `retry_told` from outside. `recheck`
    (interface 16) runs before this call's tries as `retry_told`'s does, and for a held
    key before every try, the first included. A recheck may answer `Fresh(text)`: the
    send goes with that text, which its try keeps, and `Told.text` is the newest.

    Raises `ValueError` for an argument it refuses, and, before the key is recorded,
    `OSError` when the record can't be written or `moxi.files.LockTimeout` when another
    process holds it; nothing is then written or sent. Once the key is recorded it
    raises nothing: what comms said is in the returned record."""
    return _teller.tell(module, name, key, to, text, to_live_agents=to_live_agents,
                        to_directors=to_directors, to_queue_owner=to_queue_owner,
                        split=split, expires=expires,
                        interrupt=interrupt or steer, bound_s=bound_s, hold_s=hold_s,
                        retry_reserved=retry_reserved, keep_days=keep_days,
                        fields=fields, why_nobody=why_nobody, heads_up=heads_up,
                        dry_run=dry_run, replies_until=replies_until, held=held,
                        recheck=recheck)


def queue_owner() -> str:
    """The configured queue notice owner, qualified, or an empty string."""
    return _config.load().policy.queue_owner


def check_tell_steering(name: str, routes, *, timeout_s: float = READ_DEADLINE
                        ) -> tuple[tuple[str, ...], ...]:
    """Read which live recipients each route's notice cannot steer under `name`.

    Each route is a mapping of `tell`'s `to` (a sequence of names), `to_live_agents`,
    `to_directors` and `to_queue_owner`. Omitted fields default to empty or false.
    The result gives the names with a definite no for each route, in route order.
    An empty result means comms could name no denial. `timeout_s` bounds each step
    of the connection and the one daemon request. Nothing is posted or recorded.
    """
    client = _DaemonClient(_paths.daemon_socket(make=False), timeout=timeout_s,
                           retry_busy=False)
    try:
        client.connect()
        answer = client.call("steering", {"sender": name})
    except (DaemonOffline, DaemonError):
        return ()
    finally:
        client.close()
    steers = answer.get("steers") or {}
    barred = {recipient for recipient, verdict in steers.items() if verdict is False}
    return _teller.barred_routes(routes, barred) if barred else ()


def retry_told(module: str, *, prefix=None, recheck=None, hold_s: float = 0.0
               ) -> tuple[Told, ...]:
    """Try again every send of `module` still owed a try, and end those past their
    bound: with `prefix` (whole leading segments), only the keys it selects.
    `recheck(told, fields)` runs before a key's try with the record's lock free and may
    call `tell`: it returns why the message is no longer owed (the send ends `unsent`
    with that reason), None to try it, or `Fresh(text)` to try it with new text (interface
    16; a held key's recheck runs before every try), and may change `fields`, which the
    try records.
    `hold_s` keeps trying that long. Then it sends each heads-up the keys it selects owe
    (`tell`'s `heads_up`); a heads-up's own key is tried with no `recheck` and left out
    of what it returns. Returns the record of each key it wrote to; raises
    `OSError` or `moxi.files.LockTimeout` when the record fails it."""
    return _teller.retry_told(module, prefix=prefix, recheck=recheck, hold_s=hold_s)


def told_records(module: str, *, key=None, prefix=None) -> tuple[Told, ...]:
    """`module`'s told keys still kept, newest key last: one whole `key`, the keys
    `prefix` selects, or all. Writes nothing and asks no daemon; raises `OSError` when
    the record can't be read."""
    return _teller.told_records(module, key=key, prefix=prefix)


# --------------------------------------------------------------------------- scoped senders

#: Why a scoped sender can't send (`ScopedState.reason`): `undeclared`, the module
#: declares no such word; `conflict`, two modules declare the word, or something holds
#: the name; `unreadable`, comms' store can't be read.
SCOPED_REASONS = _scoped.REASONS

#: Whether a module's scoped sender for a parent can send now (`scoped_state`).
ScopedState = _scoped.State


@dataclass(frozen=True)
class ScopedSender:
    """An active scoped sender: its name, the module that declares its word, the word,
    and the parent it reaches, each qualified as comms writes it."""

    qualified: str
    module: str
    word: str
    parent: str


def send_scoped(module: str, parent: str, to, text: str, *, word: str | None = None,
                expires=None, steer: bool = False, interrupt: bool = False,
                timeout_s: float = 30.0) -> SendResult:
    """Send `text` under `module`'s scoped sender for `parent` (of `word`, or of the one
    word `module` declares), as that module's own code, to `to`, which must name the
    parent alone. comms forms the name; its token is read through this process's
    credential chain and presented to the daemon, which refuses a sender inside a live
    session. The posture is always `[no reply]`, and the message is delivered as any
    message is (`steer`, with its older spelling `interrupt`, and `expires` as for
    `send`).

    A refusal is the result's `outcome` and `refusal`, posted nothing:
    `scoped-undeclared`, `scoped-conflict`, `scoped-unreadable`, `scoped-recipient`,
    `name-reserved`, `credential` (recorded for `moxi doctor`) or `protocol-mismatch`.
    Raises `ValueError` for a parent that is not a comms name, for a word that is not
    one, when `word` is None and `module` declares more than one word, and for arguments
    `send` would refuse."""
    args, tags = _no_reply("send_scoped", to, text, expires=expires,
                           interrupt=interrupt or steer)
    ctx = _sending.Context(env=dict(os.environ), deadline=timeout_s)
    try:
        return _sending.run_scoped(ctx, args, module=str(module), parent=str(parent),
                                   word=word, tags=tags)
    finally:
        ctx.close()


def scoped_sender(name: str) -> ScopedSender | None:
    """The active scoped sender `name` is, or None: a name that isn't of a declared
    word's form, whose word two modules declare, that a session or a program holds, or
    that can't be read (comms' store missing or unreadable). `name` is a sender name as
    a delivery's `senders` carry it (`builder-digest@acme`; bare for the global scope).
    Reads comms' store, never the daemon."""
    import sqlite3

    from ..store import StoreRefused
    from ..store.open import open_read

    if not isinstance(name, str) or name.endswith("@"):
        return None
    parts = _scoped.split(name)
    if parts is None:
        return None
    parent, word = parts
    qualified = _scoped.form(parent, word)
    try:
        conn = open_read()
    except (StoreRefused, sqlite3.Error, OSError):
        return None
    try:
        found = _scoped.sender_of(conn, qualified)
    except sqlite3.Error:
        return None
    finally:
        conn.close()
    if found is None:
        return None
    module, word, parent = found
    return ScopedSender(qualified=qualified, module=module, word=word, parent=parent)


def scoped_state(module: str, parent: str, *, word: str | None = None) -> ScopedState:
    """Whether `module`'s scoped sender for `parent` (of `word`, or of the one word
    `module` declares) can send now, without a send and without the daemon: a
    `ScopedState` whose `can_send` is True, or whose `reason` (one of `SCOPED_REASONS`)
    and `why` say why not. Raises `ValueError` for a parent that is not a comms name,
    for a word that is not one, and when `word` is None and `module` declares more than
    one word."""
    return _sending._scoped_state(str(module), str(parent), word, dict(os.environ))


GrantError = _grants.GrantError
GrantConflict = _grants.GrantConflict
GrantRefused = _grants.GrantRefused
GRANT_CONFLICT = _grants.GRANT_CONFLICT
GRANT_REFUSED = _grants.GRANT_REFUSED
Claim = _grants.Claim
Delivery = _grants.Delivery


def grant_sender(recipient: str, word: str, launch: str, *, unclaimed_s: float) -> str:
    """Grant `recipient` a sender of `word` for the launch `launch`, and return the
    grant's id.

    The name is formed as a scoped sender's name is: `builder@acme` and `subconscious`
    give `builder-subconscious@acme`. `unclaimed_s` is how long, in seconds, the grant
    may stay unclaimed. The id is not a credential. Raises `ValueError` when
    `recipient` is not a comms name, `word` is not a word, `launch` names nothing, or
    `unclaimed_s` is not a duration of zero or more. Raises `GrantConflict` when a live
    session holds the name, the name is a send-only name, a module declares `word` as a
    scoped word, or an unrevoked grant holds the name.
    """
    return _grants.grant_sender(recipient, word, launch, unclaimed_s=unclaimed_s)


def claim(grant_id: str) -> Claim:
    """Claim the grant `grant_id` and return its credential, once.

    A second claim, an unknown id, a revoked grant, or a grant still unclaimed past
    the bound it was given raises `GrantRefused` and returns nothing. The late grant
    is revoked. Raises `ValueError` when `grant_id` is not a string. The credential
    is not stored and is left out of the result's `repr`.
    """
    return _grants.claim(grant_id)


def deliver(claim: Claim, invocation: str, text: str) -> Delivery:
    """Post one message from `claim` to its recipient.

    Returns a `Delivery`. The outcome is posted, a refusal, or unknown when the
    post may have landed and no answer came back. The message carries `[no reply]`
    and the invocation id goes with the hand-in, not in the text. Raises `ValueError`
    for a `claim` this function did not hand out, or an `invocation` or `text` that
    is not a string, or an empty `invocation`.
    """
    return _grants.deliver(claim, invocation, text)


def revoke_grant(grant_id: str) -> None:
    """Revoke the grant `grant_id` and free its name.

    An unknown id, an empty string, and a grant already revoked do nothing. An empty
    string does not open the store. Raises `ValueError` when `grant_id` is not a
    string. The daemon's start, the reconcile of send-only names, and the doctor
    revoke a grant whose claiming process is gone, whose launch has ended, or which
    stayed unclaimed past the bound it was given.
    """
    return _grants.revoke_grant(grant_id)


def delete(sender: Sender, message_id, *, timeout_s: float = 30.0) -> DeleteResult:
    """Withdraw `message_id`, which `sender` sent, from every recipient that hasn't had
    it in a digest (`moxi comms remove`). The `DeleteResult` names who it was withdrawn
    from, who had it already and whose copy expired first."""
    if not isinstance(sender, Sender):
        raise TypeError(f"sender must be an api.Sender, not {type(sender).__name__}")
    ctx = _sending.Context(env=sender.sender_env(os.environ), deadline=timeout_s)
    try:
        return _sending.delete(ctx, message_id)
    finally:
        ctx.close()


# --------------------------------------------------------------------------- reads

def _daemon(deadline: float):
    """A connection to the daemon once it has answered with this comms' protocol."""
    return _sending.Context(deadline=deadline).daemon()


#: The daemon capability that offers the `replies_to` read (`wire.CAPABILITIES`).
_REPLIES_CAPABILITY = "connector"


def attributed(message_id, *, timeout_s: float = READ_DEADLINE) -> dict | None:
    """One message with its author as the daemon attributes it, or None when the record
    holds no such id: `message_id`, `room`, `author` (`name`, `tier`, `attribution`),
    `recipients`, `resolved`, `text`, `timestamp`, and (interface 11) `person`, True only
    for a message on the operator's lane whose sender said the person test held there.
    A daemon that keeps no mark gives None, which is no mark. Raises `DaemonOffline` or
    `DaemonError`."""
    client = _daemon(timeout_s)
    try:
        return client.attributed_message(message_id)
    finally:
        client.close()


#: The daemon capability that keeps the person mark (`wire.CAPABILITIES`).
_PERSON_CAPABILITY = "person-mark"


def keeps_person_mark(*, timeout_s: float = READ_DEADLINE) -> bool:
    """Whether the running daemon keeps the person mark: the terminal's `send` and
    `reply` on the operator's lane, and the comms page's send, mark a message whose
    sender's person test held, and `attributed` gives the mark. False for an older
    daemon. The mark is as strong as the operator's credential and no stronger: any
    program of the same user that reads the credential can set it. Raises
    `DaemonOffline`."""
    client = _daemon(timeout_s)
    try:
        return _PERSON_CAPABILITY in client.capabilities
    finally:
        client.close()


def replies_to(identity: str, reply_to, author: str, *,
               timeout_s: float = READ_DEADLINE) -> tuple[dict, ...]:
    """The replies to message `reply_to` that `author` sent to `identity`: those above
    its id whose `re:` is it, oldest first, at most the daemon's `REPLY_QUERY_LIMIT` (8).
    Each is a dict of `message_id`, `author` (`name`, `tier`, `attribution`), `posture`,
    `open_mark`, `reply_to`, `text` (line zero removed), `timestamp` and (interface 13)
    `person`, True only for a reply on the operator's lane whose sender said the person
    test held there; an older daemon gives none. `identity` and `author` are qualified
    names. When `identity` is a send-only name, only the replies its message's mark kept
    are returned (`send_as`'s `replies_until`), from the operator's own lane or from a
    name the message was sent to, each sent before the mark ended.

    The daemon's `replies_to` read, which changes nothing: it finds only mail of its sent
    index, the last day's, and reads nothing addressed only to other names. Raises
    `DaemonOffline`, or `DaemonError` for a malformed ask and for a daemon too old to
    offer the read."""
    client = _daemon(timeout_s)
    try:
        if _REPLIES_CAPABILITY not in client.capabilities:
            raise DaemonError("comms' daemon doesn't offer the replies read, so it is "
                              "older than this comms. Restart it "
                              f"({_checks.restart()}) and ask again.")
        got = client.call("replies_to", {"identity": str(identity),
                                         "reply_to": str(reply_to),
                                         "author": str(author)})
    finally:
        client.close()
    return tuple(got.get("messages") or ())


@dataclass(frozen=True)
class OperatorWords:
    """The operator's words one message carries, or why it carries none that count.

    `said` (the quotes, as sent) and `asked` (the question they answered, or None) are
    set only when the words count; `said` is None otherwise, and `why` says why in a
    sentence or two, with the cure. `senders` is whose messages may carry them. `tier` is
    the author's when the message was sent, `unknown` when comms holds no record of the
    binding it was sent under."""

    found: bool
    senders: tuple = ()
    author: str | None = None
    tier: str | None = None
    attribution: str | None = None
    timestamp: str | None = None
    said: tuple | None = None
    asked: str | None = None
    why: str | None = None


def operator_words(message_id, *, timeout_s: float = READ_DEADLINE) -> OperatorWords:
    """The operator's words message `message_id` carries on its words line, when its
    sender may carry them: one of the connector's names (`[connector] identity` and
    `identities`) or a name in `[words] from`, verified and bound as a standing identity
    when it sent the message, or the operator.

    comms can't tell who wrote the line, only who sent the message. A process that reads
    the operator's credential, which any process of the same user can, can post an
    operator message with a words line of its own; and a session launched under a
    standing name while nobody holds it sends as that name. Keep the message id beside
    the words.

    Raises `DaemonOffline` or `DaemonError` (the binding history that can't be read among
    them), and `moxi.config.ConfigError` when comms' config can't be read."""
    cfg = _config.load()
    senders = tuple(dict.fromkeys((*cfg.connector.names, *cfg.words.senders)))
    message = attributed(message_id, timeout_s=timeout_s)
    if message is None:
        return OperatorWords(found=False, senders=senders, why=(
            f"comms holds no message {message_id}: check the id. If local.retain_days "
            "was set to a positive number, an older message may have been trimmed."))
    author = message["author"]
    name, attribution = author["name"], author["attribution"]
    tier = _words_rights.sent_tier(author, message["timestamp"])
    words = _words.parse(message["text"])
    why = _words_rights.refusal(name, tier, attribution, message["text"], words, senders)
    return OperatorWords(
        found=True, senders=senders, author=name, tier=tier, attribution=attribution,
        timestamp=message["timestamp"], said=None if why else words.said,
        asked=None if why else words.asked, why=why)


@dataclass(frozen=True)
class Agent:
    """A bound name: its binding as the daemon holds it, the directors its session runs
    with, and the part of them only the box's `[policy] directors` gave. `seat_mark` is a
    `SeatMark` (`seat`, `reason`) when the name is a seat's and its bind showed no launch
    of that seat, else None. `steered_by` (`anyone`, `director`, `nobody`), `lead` (where
    it counts) and `takes_steer` (whether its session takes a message mid-turn) are what
    its adapter told the daemon (interface 14), each None where it told nothing; a
    `steered_by` of None is also a launch that set none, which any sender steers."""

    qualified: str
    name: str
    scope: str
    tier: str | None
    adapter: str | None
    directors: tuple = ()
    policy_directors: tuple = ()
    seat_mark: _name_holders.SeatMark | None = None
    steered_by: str | None = None
    lead: str | None = None
    takes_steer: bool | None = None


@dataclass(frozen=True)
class Standing:
    """A standing identity: a directory row (`kind` `agent`), or a send-only name (`kind`
    `send-only`: active, or kept from an older comms). `module` names the module the name
    is reserved for, or declared by when it is in conflict; None for a name no module
    owns. `holder` says who holds a send-only name: `module`, `program` (a name a program
    registered, with no module), or None (one an older comms kept)."""

    qualified: str
    name: str
    scope: str
    kind: str
    module: str | None = None
    holder: str | None = None


@dataclass(frozen=True)
class Waiting:
    """Mail queued for one name: how many messages, and the oldest one's time (epoch
    seconds). One queue holds mail for a name that is offline, cold or flagged alike, and
    no reason is kept, so a bound name can have mail waiting too."""

    qualified: str
    count: int
    oldest: float


@dataclass(frozen=True)
class Roster:
    """Who can be messaged: the bound names, the standing rows, and the names with mail
    waiting."""

    bound: tuple = ()
    standing: tuple = ()
    waiting: tuple = ()


@dataclass(frozen=True)
class Owner:
    """Which identity owns one session id now (`identity` None when no live binding
    does), its adapter kind, its directors (and the policy part of them), and whom it
    awaits."""

    session_id: str
    identity: str | None
    adapter: str | None = None
    directors: tuple = ()
    awaiting: tuple = ()
    policy_directors: tuple = ()


def _declared_directors() -> dict:
    """qualified -> (the directors its live claim holds, the policy part of them). Claim
    files that can't be read declare none: the daemon's answer stands without them."""
    out = {}
    try:
        records = _claimfile.live_records()
    except OSError:
        return out
    for _key, record in records:
        qualified = _claimfile.held_identity(record)
        if qualified:
            claim = record.get("claim") or {}
            out.setdefault(qualified, (tuple(claim.get("directors") or ()),
                                       tuple(claim.get("policy_directors") or ())))
    return out


def policy_directors() -> tuple:
    """The names the box's `[policy] directors` sets that hold a standing row now,
    qualified, in the setting's order: the policy directors that can direct. Empty when
    comms' config or its directory can't be read (`moxi comms doctor` says why)."""
    try:
        names = _config.load().policy.directors
    except _config.ConfigError:
        return ()
    held = _directory.provisioned(names)
    return tuple(name for name in names if name in held) if held else ()


def effective(declared, config=None, *, own: str, use_policy: bool) -> tuple[list, list]:
    """A launch's directors and the part of them only the box's policy gave
    (`directors.effective`): `declared` then the policy directors not already there, when
    `use_policy`, without `own`, the launching session's qualified identity.

    `config` is left out by a caller outside comms: the box's comms config is then
    loaded when `use_policy`, as comms' own wrappers load it. A comms caller holding one
    already passes it. Raises `moxi.config.ConfigError` when that config can't be read,
    and `ValueError` for a declared name that is not a name."""
    if config is None and use_policy:
        config = _config.load()
    return _directors.effective(declared, config, own=own, use_policy=use_policy)


def roster(*, timeout_s: float = READ_DEADLINE) -> Roster:
    """The bound agents with their directors (the launch-declared ones and the policy
    ones, `policy_directors` saying which), the standing names (the
    directory's standing rows and the reserved send-only names) and the mail waiting per
    name, as the daemon's `agents` answer lists them. Raises `DaemonOffline` or
    `DaemonError`."""
    client = _daemon(timeout_s)
    try:
        answer = client.call("agents")
    finally:
        client.close()
    directors = _declared_directors()
    bound = tuple(Agent(qualified=b["qualified"], name=b.get("name"), scope=b.get("scope"),
                        tier=b.get("tier"), adapter=b.get("adapter"),
                        directors=directors.get(b["qualified"], ((), ()))[0],
                        policy_directors=directors.get(b["qualified"], ((), ()))[1],
                        seat_mark=_name_holders.mark_of(b.get("seat_mark")),
                        **_steering_of(b))
                  for b in answer.get("bindings") or ())
    standing = tuple(Standing(qualified=s["qualified"], name=s.get("name"),
                              scope=s.get("scope"), kind=s.get("kind"),
                              module=s.get("module"), holder=s.get("holder"))
                     for s in answer.get("standing") or ())
    waiting = tuple(Waiting(qualified=q, count=w.get("count"), oldest=w.get("oldest"))
                    for q, w in (answer.get("waiting") or {}).items())
    return Roster(bound=bound, standing=standing, waiting=waiting)


def _steering_of(binding: dict) -> dict:
    """`steered_by`, `lead` and `takes_steer` as an `agents` row gives them, each None
    where the daemon gave none or another type."""
    steered_by, lead = binding.get("steered_by"), binding.get("lead")
    takes = binding.get("takes_steer")
    return {"steered_by": steered_by if isinstance(steered_by, str) else None,
            "lead": lead if isinstance(lead, str) else None,
            "takes_steer": takes if isinstance(takes, bool) else None}


#: The kind a reserved name reads as in `roster().standing`.
SEND_ONLY = _reserved_mod.SEND_ONLY


def _reserved_rows(conn) -> dict:
    """qualified -> (the module each send-only name is reserved for, or None when no
    module owns it; its state; its holder), for every row not freed."""
    return {row["name"]: (row["module"], row["state"], row["holder"])
            for row in conn.execute("SELECT name, module, state, holder FROM reserved "
                                    "WHERE freed_at IS NULL")}


def _reserved(qualified: str) -> tuple[bool, str | None, str | None]:
    """Whether `qualified` is a send-only name (a `reserved` row not freed: active, in
    conflict or unowned, each of which the daemon's bind refuses), its module, and its
    holder. A store that can't be read holds none."""
    from ..store.open import Unmoved

    try:
        conn = _directory.connect(_paths.comms_db(), read_only=True)
    except (sqlite3.Error, Unmoved, OSError):
        return False, None, None
    try:
        rows = _reserved_rows(conn)
    except sqlite3.Error:
        return False, None, None
    finally:
        conn.close()
    module, _state, holder = rows.get(qualified, (None, None, None))
    return (qualified in rows), module, holder


def _held_for_connector(qualified: str) -> bool:
    """Whether `qualified` is held for the connector now (`name_holders`). A config that
    can't be read, or any other failure, holds nothing."""
    try:
        if not _name_holders.connector_installed():
            return False
        return _name_holders.is_held(qualified, _name_holders.held_names(
            _config.load(), installed=True))
    except Exception:  # noqa: BLE001 - a question this can't answer holds nothing
        return False


def owner(session_id: str, *, timeout_s: float = READ_DEADLINE) -> Owner:
    """Which identity owns `session_id` now, with its directors (launch-declared and
    policy, `policy_directors` saying which) and whom it awaits. Raises `DaemonOffline`,
    or `DaemonError` (an empty id among them)."""
    client = _daemon(timeout_s)
    try:
        answer = client.call("owner", {"session_id": str(session_id)})
    finally:
        client.close()
    identity = answer.get("owner")
    held, policy = _declared_directors().get(identity, ((), ())) if identity else ((), ())
    return Owner(session_id=answer.get("session_id", session_id), identity=identity,
                 adapter=answer.get("adapter"), directors=held,
                 awaiting=tuple(answer.get("awaiting") or ()), policy_directors=policy)


@dataclass(frozen=True)
class CacheFact:
    """A live name's cache as the daemon's `session` answer reads it, the read its gate
    delivers by: `kind` is `warm` or `cold`, and `until` is when it goes cold (warm) or
    went cold (cold), in epoch seconds rounded to the whole second: the read's time less
    the cache's age plus the lifetime the read used."""

    kind: str
    until: float


@dataclass(frozen=True)
class RosterRow:
    """One address on the roster: a name a live session holds (`live`), or a standing
    name nobody holds now.

    `kind`, `module` and `holder` are the name's standing row's (`agent`, or `send-only`
    with the module it is reserved for and who holds it), None with no standing row. `tier`, `adapter` and
    `directors` are the binding's, so a standing row has none. `session_id`, `bound_at`
    (the daemon's clock, epoch seconds), `awaiting` (whom that session waits on) and
    `cache` (a `CacheFact`) are a live row's, empty when the daemon couldn't say. `cache`
    is None too for any read but `warm` or `cold`, and for one with no age or lifetime,
    so it is None for every row on a box without the cache module. `policy_directors` is
    the part of a live row's `directors` only the box's `[policy] directors` gave. `via`
    is comms' words
    for what a live row's binding is when its adapter kind says so: `a chat app,
    through the connector` for the connector's kind while the connector module is
    installed; None for every other row. `seat_mark` is a live row's `Agent.seat_mark`:
    why a seat's name is bound with no launch of that seat; None for every other row.
    `steered_by`, `lead` and `takes_steer` are a live row's `Agent`'s, None for every
    other row (interface 14)."""

    qualified: str
    name: str
    scope: str | None
    live: bool
    kind: str | None
    module: str | None
    tier: str | None
    adapter: str | None
    directors: tuple = ()
    session_id: str | None = None
    bound_at: float | None = None
    awaiting: tuple = ()
    cache: CacheFact | None = None
    holder: str | None = None
    via: str | None = None
    policy_directors: tuple = ()
    seat_mark: _name_holders.SeatMark | None = None
    steered_by: str | None = None
    lead: str | None = None
    takes_steer: bool | None = None


#: The module that hosts comms' tools in the Claude apps, which bind as the connector kind.
_CONNECTOR_MODULE = "connector"


def _via(adapter: str | None) -> str | None:
    """comms' words for a binding of kind `adapter`: the connector's words for its kind
    while the connector module can be imported here, else None."""
    if adapter != _kinds.CONNECTOR_KIND or not _modules.available(_CONNECTOR_MODULE):
        return None
    return _kinds.CONNECTOR_VIA


def roster_rows(*, timeout_s: float = READ_DEADLINE, with_roster: bool = False):
    """Who can be messaged, one row per address: `roster()` joined with each bound
    name's `session()` and its session's `owner()`. `moxi comms agents --json` prints
    these rows, and comms' page shows them. With `with_roster` it returns `(rows,
    roster)`, the `Roster` the rows were joined from, so a caller that needs its
    `waiting` too asks the daemon for `agents` once.

    A bound name is a live row, carrying its standing row's `kind` and `module` when it
    has one, and `via` when its adapter kind is the connector's; a standing name nobody
    holds is a standing row. Live rows come first, then
    each group by `qualified`. `timeout_s` goes to every daemon call.

    Raises `DaemonOffline` the first time any call does, making no further call, and
    `DaemonError` when `roster()` does. A `DaemonError` on one name's `session()` or
    `owner()` leaves that row's `session_id`, `bound_at`, `awaiting` and `cache`
    empty."""
    got = roster(timeout_s=timeout_s)
    standing: dict = {}
    for row in got.standing:
        standing.setdefault(row.qualified, row)
    rows = []
    for agent in got.bound:
        kept = standing.pop(agent.qualified, None)
        try:
            session_id, bound_at, awaiting, cache = _live_fields(agent.qualified,
                                                                 timeout_s)
        except DaemonError:
            session_id, bound_at, awaiting, cache = None, None, (), None
        rows.append(RosterRow(
            qualified=agent.qualified, name=agent.name, scope=agent.scope, live=True,
            kind=kept.kind if kept else None,
            module=getattr(kept, "module", None) if kept else None,
            tier=agent.tier, adapter=agent.adapter, directors=tuple(agent.directors),
            session_id=session_id, bound_at=bound_at, awaiting=awaiting, cache=cache,
            holder=getattr(kept, "holder", None) if kept else None,
            via=_via(agent.adapter),
            policy_directors=tuple(getattr(agent, "policy_directors", ()) or ()),
            seat_mark=getattr(agent, "seat_mark", None),
            steered_by=getattr(agent, "steered_by", None),
            lead=getattr(agent, "lead", None),
            takes_steer=getattr(agent, "takes_steer", None)))
    for row in standing.values():
        rows.append(RosterRow(
            qualified=row.qualified, name=row.name, scope=row.scope, live=False,
            kind=row.kind, module=getattr(row, "module", None), tier=None, adapter=None,
            holder=getattr(row, "holder", None)))
    rows = tuple(sorted(rows, key=lambda r: (not r.live, r.qualified)))
    return (rows, got) if with_roster else rows


def _finite(value) -> bool:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return False
    try:
        return math.isfinite(value)
    except OverflowError:
        return False


def _cache_fact(held: dict, read_at: float) -> CacheFact | None:
    """The `CacheFact` of one `session()` answer read at `read_at`, or None."""
    kind, age, ttl = held.get("cache_kind"), held.get("age_s"), held.get("cache_ttl")
    if kind not in (_cache.WARM, _cache.COLD) or not (_finite(age) and _finite(ttl)):
        return None
    until = read_at - age + ttl
    return CacheFact(kind=kind, until=float(round(until))) if _finite(until) else None


def _live_fields(qualified: str, deadline: float) -> tuple:
    """(session_id, bound_at, awaiting, cache) of one bound name, from `session()` and,
    when it names a session, `owner()`."""
    held = session(qualified, timeout_s=deadline)
    read_at = time.time()
    if not held.get("bound"):
        return None, None, (), None
    at = held.get("bound_at")
    bound_at = float(at) if isinstance(at, (int, float)) and not isinstance(at, bool) \
        else None
    cache = _cache_fact(held, read_at)
    sid = held.get("session_id")
    if not (isinstance(sid, str) and sid):
        return None, bound_at, (), cache
    return sid, bound_at, tuple(owner(sid, timeout_s=deadline).awaiting), cache


#: What `identity_state` says of a name.
IDENTITY_STATES = ("free", "held", "standing", "reserved", "retired", "offline")


@dataclass(frozen=True)
class Holder:
    """The live binding that holds a name: its adapter kind and its session's id (None
    while the binding has reported none)."""

    adapter: str | None
    session_id: str | None

    def __str__(self) -> str:
        if self.session_id:
            return f"{self.adapter or 'a'} session {self.session_id}"
        return f"a {self.adapter} session" if self.adapter else "a live session"


@dataclass(frozen=True)
class IdentityState:
    """Whether a name is free for a launch to take, and if not, why.

    `state` is one of `IDENTITY_STATES`: `free`; `held` by a live binding (`holder`, a
    `Holder`); `standing` (a standing identity's directory row, not bound now);
    `reserved` as a send-only name (`module`, None for a name no module owns, and
    `registered` True for a name a program registered), or as a name held for the
    connector and not bound (`module` "connector", `registered` False); `retired`; or
    `offline`, when the daemon can't be asked (`reason` says why). Branch on `state`,
    never on text."""

    qualified: str
    state: str
    holder: Holder | None = None
    module: str | None = None
    reason: str | None = None
    registered: bool = False


@dataclass(frozen=True)
class ChatLink:
    """Whether the connector can reach one identity's chat now.

    `held` says the connector, rather than another adapter, holds the identity.
    `recorded` says its address is on record. `wake` is the address's wake state.
    `linked` is true only when ringing is on, the connector holds the identity, an
    address is recorded and the wake state is `works` with the last ring to it accepted,
    the test startup's own `works` takes. An address nothing has rung yet isn't linked,
    nor is one that fell back to an earlier chat. The result contains no session id.
    """

    identity: str | None
    held: bool
    recorded: bool
    wake: str
    linked: bool


def identity_state(name: str, scope: str | None = None, *,
                   timeout_s: float = READ_DEADLINE) -> IdentityState:
    """Whether `name` (in `scope`, else the global identity) is free for a launch to
    claim, from the daemon's `resolve` and `session` answers, the store's reserved
    names and the names held for the connector (its `[connector]` names while the
    connector module is installed; a config that can't be read holds none). A held name
    that is bound answers `held`; one that is not answers `reserved` for the connector,
    ahead of `standing` and `free`. `name` may be qualified (`name@scope`) when `scope`
    is None. Raises
    `ValueError` for what is not a name a launch can claim, and `DaemonError` for an
    answer it can't read as a state."""
    name, scope = _launch_name(name, scope)
    qualified = qualify(name, scope)
    try:
        client = _daemon(timeout_s)
    except DaemonOffline as exc:
        return IdentityState(qualified, "offline", reason=str(exc))
    try:
        try:
            answer = client.call("resolve", {"name": qualified})
        except DaemonError as exc:
            if exc.code == _wire.NAME_RETIRED:
                return IdentityState(qualified, "retired", reason=str(exc))
            raise
        if answer.get("bound"):
            held = client.call("session", {"identity": qualified})
            return IdentityState(qualified, "held", holder=Holder(
                adapter=held.get("adapter"), session_id=held.get("session_id")))
    except DaemonOffline as exc:
        return IdentityState(qualified, "offline", reason=str(exc))
    finally:
        client.close()
    reserved, module, holder = _reserved(qualified)
    if reserved:
        return IdentityState(qualified, "reserved", module=module,
                             registered=holder == _reserved_mod.PROGRAM_HOLDER)
    if _held_for_connector(qualified):
        return IdentityState(qualified, "reserved", module=_name_holders.CONNECTOR_MODULE)
    if answer.get("standing_row"):
        return IdentityState(qualified, "standing")
    return IdentityState(qualified, "free")


def chat_link(identity: str | None = None, *,
              timeout_s: float = READ_DEADLINE) -> ChatLink:
    """Whether the connector can reach `identity`'s chat now, without ringing or
    writing anything. By default `identity` is `[connector] identity`.

    A daemon that cannot be reached means the identity is not held. A missing or
    unreadable address means it is not recorded and its wake state is `missing`, and so
    does an identity the connector doesn't act for (`ConnectorConfig.name_set`), which has
    no address file.
    """
    try:
        connector = _config.load().connector
    except _config.ConfigError:
        return ChatLink(identity, held=False, recorded=False, wake=_chat_address.MISSING,
                        linked=False)
    identity = connector.identity if identity is None else identity
    try:
        state = identity_state(identity, timeout_s=timeout_s)
    except DaemonError:
        held = False
    else:
        held = (state.state == "held" and state.holder is not None
                and state.holder.adapter == _kinds.CONNECTOR_KIND)
    try:
        doc = _chat_address.read(name=identity, names=connector.name_set)
    except _chat_address.NotListed:
        doc = None
    recorded = bool(doc and doc.get("identity") == identity and doc.get("session"))
    wake = _chat_address.wake_state(doc, identity)
    # A file from before these fields reads as `works`, and startup writes `worked` into
    # it, so only `accepted`, written by a ring alone, proves one arrived.
    linked = bool(connector.ring_chat and held and recorded
                  and wake == _chat_address.WORKS and doc.get("accepted") is True)
    return ChatLink(identity, held, recorded, wake, linked)


def _launch_name(name, scope) -> tuple[str, str]:
    """(name, scope) of what a launch would claim, checked as the wrappers check it."""
    name = str(name)
    if "@" in name:
        if scope is not None:
            raise ValueError(f"{name!r} names its scope; pass the bare name with scope=")
        name, scope = split_tag(name)
    scope = GLOBAL if scope in (None, "") else str(scope)
    if not NAME_RE.match(name) or (scope != GLOBAL and not NAME_RE.match(scope)):
        raise ValueError(f"{qualify(name, scope)!r} is not a name: a comms identity is "
                         f"{NAME_RE.pattern}")
    if is_auto_name(name):
        raise ValueError(f"{name!r} is an agent-N name, which the daemon mints and no "
                         "launch claims")
    return name, scope


DeliveredMessage = _delivered.DeliveredMessage


def delivered_messages(text: str) -> tuple[DeliveredMessage, ...]:
    """The messages comms framed in `text`, a text a session was handed, in order: each
    one's id and where it runs in `text`. Empty for a text that holds none."""
    return _delivered.read(text)


def ring_chat(*, by: str, what: str, identity: str | None = None) -> Ringing:
    """Ring the connector identity's chat with one line of `by`'s fixed words, `what`, and
    say what happened (a `Ringing`). Runs `claude` here and waits for it."""
    return _ring.ring_chat(by=by, what=what, identity=identity)


# --------------------------------------------------------------------------- the chat's activity

#: What carried a receipt's text (`ChatReceipt.by`): a tool's answer, or an accepted ring.
RECEIPT_BY = (_chat_activity.BY_ANSWER, _chat_activity.BY_RING)

ChatCall = _chat_activity.Call
ChatReceipt = _chat_activity.Receipt


@dataclass(frozen=True)
class ChatActivity:
    """The connector's record of its chats, as one read saw it (interface 16).

    `now` is the time of the read and `seq` the record's last sequence number;
    `identities` the names a chat app acts as (the connector's names, then the app names
    it can act for). `live` holds the calls in flight; `completed` each identity's latest
    completed call, its `start`, `end` and `seq`; `last_started` each identity's completed
    call with the highest `start_seq`, which is not `completed` when calls overlapped and
    an older one ended later, so a call that started after a receipt and has completed
    stays to be seen; `latest` each identity's latest receipt;
    `receipts` the kept receipts that name one of the ids asked for, oldest first. A
    `ChatReceipt` says the text of the messages `ids` was handed to `identity`'s chat at
    `at`, the record's event `seq`, `by` a tool's answer or an accepted ring. Times are Unix
    seconds; a later event has a higher `seq`, even in the same second."""

    now: float
    seq: int
    identities: tuple[str, ...]
    live: tuple[ChatCall, ...]
    completed: Mapping[str, ChatCall]
    latest: Mapping[str, ChatReceipt]
    receipts: tuple[ChatReceipt, ...]
    last_started: Mapping[str, ChatCall]


def chat_activity(ids=()) -> ChatActivity:
    """The connector's record of its chats' calls and of the mail they were handed
    (interface 16): which calls are in flight, each identity's latest completed call, its
    completed call that started last and its latest receipt, and the receipts of the
    message ids `ids`. A call of every one of the
    connector's four tools counts, a refused one too; a call whose process ended in it
    reads as ended when it started. A receipt is written only when a tool's answer that
    carried a message's text was written, or a ring that carried it was accepted: a
    cleared message, one a ring only counted, a push and a message still in an open digest
    have none. Writes nothing and asks no daemon; raises `OSError` when the record can't
    be read and `ConfigError` when comms' config can't."""
    names = tuple(_config.load().connector.name_set)
    snap = _chat_activity.read(ids)
    return ChatActivity(now=snap.now, seq=snap.seq, identities=names, live=snap.live,
                        completed=snap.completed, latest=snap.latest,
                        receipts=snap.receipts, last_started=snap.last_started)


#: Where `session_place` finds this process: inside a live session, or where comms
#: can't tell.
SESSION_INSIDE = _reserved_mod.INSIDE
SESSION_UNPLACED = _reserved_mod.UNPLACED


def session_place() -> str | None:
    """Where this process stands against the live sessions (interface 16), as comms'
    daemon judges a sender under a send-only name: `SESSION_INSIDE` a live session,
    `SESSION_UNPLACED` when its ancestry can't be read far enough to tell, or None
    outside every session, where such a send goes. Reads the claim files only, so it
    answers with the daemon down."""
    return _reserved_mod.session_place()


def record_dir() -> Path:
    """The directory that holds the box's record file (`[local] record`, else comms.db
    under comms' state directory)."""
    record = _config.load().local.record
    return (Path(record).expanduser() if record else _paths.comms_db()).parent


def daemon_socket() -> Path:
    """The comms daemon's socket path."""
    return _paths.daemon_socket()


__all__ = [
    "INTERFACE", "send", "send_as", "send_under", "check", "delete", "DeleteResult", "Sender", "SendResult",
    "send_scoped", "scoped_sender", "scoped_state", "ScopedSender", "ScopedState",
    "SCOPED_REASONS", "grant_sender", "claim", "deliver", "revoke_grant", "Claim", "Delivery",
    "GrantError", "GrantConflict",
    "GrantRefused", "GRANT_CONFLICT", "GRANT_REFUSED",
    "ChatLink",
    "DeliveredMessage",
    "Ringing",
    "chat_link",
    "check_tell_steering",
    "delivered_messages",
    "ring_chat",
    "RINGING_STATES",
    "Recipient", "Refusal", "CODEX_INSTRUCTIONS_FILE", "CODEX_RESUME", "ACP_WRAPPER_FLAGS", "TERMINAL_WRAPPER",
    "WRAPPERS",
    "ENDS_ON_BIND_TIMEOUT", "BIND_WAIT",
    "HEADLESS", "parse_exit", "OUTCOMES", "DELIVERIES", "EXIT_CODES", "POSTURES", "ClaimServer", "attributed",
    "session", "session_of", "caller_identity", "roster", "owner", "Roster", "Agent",
    "Standing", "Waiting", "Owner", "roster_rows", "RosterRow", "CacheFact",
    "identity_state", "IdentityState", "Holder", "IDENTITY_STATES", "record_dir",
    "daemon_socket", "GLOBAL", "qualify", "split_tag", "NAME_RE", "policy_directors",
    "end_replies",
    "keeps_marked_replies",
    "keeps_person_mark",
    "leaves_start_text_out",
    "LEAD_ENV",
    "MAX_CONTENT_LENGTH",
    "MESSAGE_FILE_DIR_ENV",
    "message_file_dir",
    "queue_owner",
    "replies_to",
    "STEERED_BY",
    "STEERED_BY_ENV",
    "STEERED_BY_WRAPPERS",
    "COMMS_TOOLS_WRAPPERS",
    "effective", "POLICY_DIRECTORS_ENV",
    "DaemonError", "DaemonOffline", "BACKEND_ENV", "CLAIM_SOCKET_ENV", "COMMAND_ENV",
    "DIRECTORS_ENV", "GLOBAL_ENV", "MOCK_BACKEND_ENV", "NAME_ENV", "OPERATOR_ENV",
    "PROJECT_ENV", "SCOPE_ENV", "SECRET_PREFIX_ENV", "SHELL_REACH_ENV",
    "SHIM_SOCKET_ENV", "TOKEN_ENV", "TOKEN_STORE_ENV", "URL_ENV",
    "tell", "retry_told", "told_records", "Told", "Send", "Try", "TELL_BOUND_S",
    "TELL_KEEP_DAYS", "SENDING_S", "TOLD_STATES", "SEND_STATES", "RETRIED",
    "tell_operator", "OperatorTell", "OPERATOR_RING_WAIT_MAX_S",
    "operator_words", "OperatorWords",
    "ChatActivity",
    "ChatCall",
    "ChatReceipt",
    "RECEIPT_BY",
    "SESSION_INSIDE",
    "SESSION_UNPLACED",
    "Fresh",
    "chat_activity",
    "session_place",
]
