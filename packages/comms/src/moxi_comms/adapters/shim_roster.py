"""The names comms gives a session at start and the joins and leaves at each prompt.

The start text follows the instructions for sending and replying, or sits between the
tools instructions and the CLI fallback. If the daemon doesn't answer, the start gives
the offline line. The instructions come from `context.layer_one`.

The roster memory is in the session's runtime directory (`listener.memory_path`). It
maps each live qualified name to its tier and adapter. Older memories hold a bare
tier. The diff reads only the names and leaves out the session's own. A failed roster
read leaves the memory in place. A missing or unreadable memory seeds quietly at the
next successful read. Notices ride prompts that happen anyway.

A session that goes without comms' start text (`context.leaves_start_text_out`) skips
the joins and leaves too. Its memory still advances and unanswered reminders still
come.
"""

from __future__ import annotations

import json
import os
import sys
import tempfile
from pathlib import Path

from .. import claimfile
from .. import directors as directors_mod
from ..constants import (CLAIM_SOCKET_ENV, COMMAND_ENV, GLOBAL_ENV, NAME_ENV,
                         PATH_CLASS_ENV, SCOPE_ENV)
from ..context import (BARE_COMMS, CONTEXT_BLOCK, PATH_CLASSES, layer_one, layer_one_form,
                       own_comms)
from ..name_holders import BY_HAND, NOT_LOGGED, NO_LAUNCH, mark_of
from ..client import DaemonClient
from ..scoping import GLOBAL, qualify

#: Layer one leads with the context block -- imported, never copied, so "from the one
#: canonical constant" holds by construction.
BLOCK = CONTEXT_BLOCK
NAMES_PREFIX = "You can write to: "
NO_PEERS = "Nobody else can be written to right now."
OFFLINE = ("comms was offline at session start; `moxi comms agents` shows the live roster "
           "once comms is back.")
#: The seat marks that call for a relaunch, and the words the agent sees.
_RELAUNCH_NOTES = {
    BY_HAND: "it was started by hand, not by its own launch, so relaunch it",
    NOT_LOGGED: "its launch isn't on record, so relaunch it",
    NO_LAUNCH: "it wasn't started by its own launch, so relaunch it",
}
DELTA_OPEN = "(comms roster update: "
DELTA_CLOSE = " — `moxi comms agents` is always current.)"


def fetch(socket_path=None, *, timeout: float = 2.0) -> dict | None:
    """The one daemon round-trip both modes share: the `agents` query, or None.

    Any failure -- socket gone, timeout, a refusal -- is None. The alternative is a
    hook that raises, and a raising hook is a blocked session.
    """
    try:
        client = DaemonClient(socket_path, timeout=timeout).connect()
        try:
            return client.call("agents")
        finally:
            client.close()
    except Exception as exc:                                       # noqa: BLE001
        print(f"comms roster: {exc}", file=sys.stderr)
        return None


def usable(info) -> bool:
    """Whether the daemon gave a roster with a list of live bindings."""
    return isinstance(info, dict) and isinstance(info.get("bindings"), list)


def roster_of(info: dict) -> dict[str, dict]:
    """The session's roster memory: qualified name -> its tier and its adapter, for
    every live binding.

    The diff is keyed by qualified name alone, so adapter churn under an unchanged name
    is still not news. Waiting mail earns no place in memory.
    """
    return {b["qualified"]: {"tier": b["tier"], "adapter": b.get("adapter")}
            for b in info["bindings"]}


def self_identity(env=None) -> str | None:
    """The session's own qualified name from its claim record or launch stamp.

    turns can render the roster from outside the session's process tree. The claim file
    gives the name without asking the adapter to authorize the rendering process.
    """
    from ..claimhold import record_at

    env = env if env is not None else os.environ
    if socket := env.get(CLAIM_SOCKET_ENV):
        found = record_at(socket, env)
        if found is not None:
            return claimfile.held_identity(found[1])
    name = env.get(NAME_ENV)
    if not name:
        return None
    scope = GLOBAL if env.get(GLOBAL_ENV) else (env.get(SCOPE_ENV) or GLOBAL)
    return qualify(name, scope)


# ---------------------------------------------------------------------- the snapshot

def snapshot(socket_path=None, *, env=None, timeout: float = 2.0) -> tuple[str, bool]:
    """The envelope text, and whether the daemon answered."""
    info = fetch(socket_path, timeout=timeout)
    return render_snapshot(info, env=env)


def _relaunch_notes(info: dict, names: list[str]) -> list[str]:
    """One note per named binding whose seat mark calls for a relaunch."""
    selected = set(names)
    notes = []
    for binding in info["bindings"]:
        name = binding["qualified"]
        if name not in selected:
            continue
        mark = mark_of(binding.get("seat_mark"))
        note = _RELAUNCH_NOTES.get(mark.reason) if mark else None
        if note:
            notes.append(f"{name}: {note}")
    return sorted(notes)


def roster_text(info: dict, *, self_q: str | None) -> str:
    """One sorted line of writable names, with relaunch notes below it."""
    names = sorted(b["qualified"] for b in info["bindings"] if b["qualified"] != self_q)
    if not names:
        return NO_PEERS
    return "\n".join([NAMES_PREFIX + ", ".join(names), *_relaunch_notes(info, names)])


def render_snapshot(info: dict | None, *, env=None) -> tuple[str, bool]:
    """The context block and the labeled snapshot envelope for a fetched roster (None --
    or anything `usable` cannot render -- is the offline branch). The block leads both
    branches: how to send and reply does not depend on liveness."""
    env = env if env is not None else os.environ
    # The session's launch-declared directors, as its `moxi-comms-claude` stamped them
    # (the full stamp less the policy stamp): a session with one gets the director
    # sentence after the block. A policy director changes standing, not reporting.
    directors = directors_mod.launch_declared(directors_mod.from_env(env),
                                              directors_mod.policy_from_env(env))
    comms, path_class = comms_details(env)
    # A launch carrying comms' tools gets layer one's tools form.
    form = layer_one_form(env)
    if not usable(info):
        return with_block(OFFLINE, directors=directors, comms=comms, form=form,
                          path_class=path_class), False
    body = roster_text(info, self_q=self_identity(env))
    return with_block(body, directors=directors, comms=comms, form=form,
                      path_class=path_class), True


def comms_details(env) -> tuple[str, str | None]:
    """The command and a new wrapper's class, or an older wrapper's fallback."""
    command = env.get(COMMAND_ENV)
    if command:
        path_class = env.get(PATH_CLASS_ENV)
        return command, path_class if path_class in PATH_CLASSES else None
    return own_comms() or BARE_COMMS, None


def comms_command(env) -> str:
    """The comms the session is told to run: its wrapper's stamp, else this process's
    own install, else the bare `moxi comms`, as the Codex and OpenCode wrappers say."""
    return comms_details(env)[0]


def with_block(body: str, *, directors=(), comms=None, form=None,
               path_class=None) -> str:
    """Layer one, in order: the block, one blank line, the line naming `comms` (when
    there is one) and one blank line, then the roster (or the offline line), as the
    Codex and OpenCode wrappers lay it out. The block is first because it is what the
    roster under it is FOR. A session with a declared director gets the director
    sentence at the block's end. A tools `form` (`context.layer_one_form`) puts the
    tools block first and the CLI fallback, with the line naming `comms`, last
    (`context.layer_one`)."""
    return layer_one(body, directors=directors, comms=comms, form=form,
                     path_class=path_class)


# ---------------------------------------------------------------------- roster memory

def read_state(path: Path) -> dict[str, str] | None:
    """The remembered roster, or None when there is no usable baseline.

    Unreadable and missing are the same answer on purpose: a corrupt memory is an
    unknown baseline, and an unknown baseline seeds quietly rather than announcing
    the world.
    """
    try:
        data = json.loads(Path(path).read_text())
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def write_state(path: Path, roster: dict[str, str]) -> bool:
    """Atomic advance: temp + rename in the state file's own directory.

    Same-event hook entries overlap, so a reader
    must only ever see a complete file. Failure is diagnosed to stderr and absorbed
    -- the state file is advisory memory and a hook must never block a turn over it.
    """
    path = Path(path)
    tmp = None
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=str(path.parent), prefix=f".{path.name}.")
        with os.fdopen(fd, "w") as fh:
            json.dump(roster, fh, sort_keys=True, separators=(",", ":"))
        os.replace(tmp, path)
        return True
    except OSError as exc:
        print(f"comms roster: state write failed: {exc}", file=sys.stderr)
        if tmp is not None:
            try:
                os.unlink(tmp)
            except OSError:
                pass
        return False


# ---------------------------------------------------------------------- the delta

def diff(before: dict[str, str], current: dict[str, str],
         self_q: str | None) -> tuple[list[str], list[str]]:
    """(joins, leaves), keyed by qualified name, self filtered from both sides."""
    joins = sorted(q for q in current if q not in before and q != self_q)
    leaves = sorted(q for q in before if q not in current and q != self_q)
    return joins, leaves


def render_delta(joins: list[str], leaves: list[str], info: dict) -> str:
    """One line of joins and leaves, with relaunch notes for new names below it."""
    parts = [f"{q} is now reachable" for q in joins]
    parts += [f"{q} left" for q in leaves]
    line = DELTA_OPEN + "; ".join(parts) + DELTA_CLOSE
    return "\n".join([line, *_relaunch_notes(info, joins)])


#: The key the delta keeps the ignored reminders it has already shown under, in the same
#: memory file. No qualified name can start with `#`.
SHOWN_KEY = "#unanswered-shown"

#: What the author's session is told, once per ignored reminder naming it. It reads the
#: same after the owing session asked something back, since the reminder it is built from
#: doesn't carry that mark; the line is true to the ledger but blunt in that case.
UNANSWERED_LINE = "(comms: {owing} ended a turn without answering your msg {message_id}.)"


def unanswered_for(info: dict, self_q: str | None, shown: list) -> tuple[list[str], list]:
    """(the lines to show, the shown-memory to keep) for the records naming `self_q`.

    Each record is shown once: its key joins the memory when it is shown, and leaves it
    when the daemon stops listing it (paid, expired, or the owing binding ended). A
    session with no identity stamp is shown nothing.
    """
    rows = [u for u in (info.get("unanswered") or ())
            if isinstance(u, dict) and self_q
            and (u.get("author") == self_q
                 or (self_q == "operator" and u.get("operator") is True))]
    keys = [f"{u.get('owing')}:{u.get('message_id')}" for u in rows]
    new = [(k, u) for k, u in zip(keys, rows) if k not in shown]
    lines = [UNANSWERED_LINE.format(owing=u.get("owing"), message_id=u.get("message_id"))
             for _, u in new]
    return lines, [k for k in shown if k in keys] + [k for k, _ in new]


def delta(socket_path=None, state_path: Path | str = "", *, env=None,
          timeout: float = 2.0, tell_changes: bool = True) -> tuple[str | None, bool]:
    """The delta envelope text (None = nothing to say), and whether the daemon
    answered.

    The advance-then-emit order is deliberate: the file advances BEFORE the line is
    emitted, and a failed advance emits nothing. Emitting first would repeat the same
    announcement every prompt until a write succeeded; skipping keeps the honest
    shape -- no advance, so the next successful diff carries the accumulated change.

    Beside the joins and leaves it carries, once each, the ignored reminders that name
    this session as the author: one line per record, on a turn that happens anyway. An
    unknown roster baseline still announces no roster change; the records are shown,
    since none has been shown to this memory yet. With `tell_changes` False the joins and
    leaves are left out and the memory advances all the same.
    """
    env = env if env is not None else os.environ
    state_path = Path(state_path)
    info = fetch(socket_path, timeout=timeout)
    if not usable(info):
        return None, False                     # silent skip: the file stays put
    current = roster_of(info)
    raw = read_state(state_path)
    before = None if raw is None else {q: v for q, v in raw.items() if q != SHOWN_KEY}
    shown_before = list((raw or {}).get(SHOWN_KEY) or [])
    self_q = self_identity(env)
    owed_lines, shown = unanswered_for(info, self_q, shown_before)
    memory = {**current, SHOWN_KEY: shown} if shown else dict(current)
    if before is None:
        # unknown baseline: seed, and announce no roster change
        if not write_state(state_path, memory):
            return None, True
        return ("\n".join(owed_lines) or None), True
    joins, leaves = diff(before, current, self_q)
    if (before != current or shown != shown_before) and not write_state(state_path, memory):
        return None, True                      # could not advance -> nothing announced
    parts = ([render_delta(joins, leaves, info)]
             if tell_changes and (joins or leaves) else [])
    parts += owed_lines
    return ("\n".join(parts) or None), True
