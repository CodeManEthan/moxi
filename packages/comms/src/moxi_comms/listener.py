"""comms' listener: the context a session `moxi comms claude` launched gets from comms.

turns asks it in the session's endpoint process (`moxi_comms.listeners` registers it),
with the session's facts and the environment the endpoint inherited from the session,
which carries the wrapper's identity stamps. What it answers is what the roster hooks
printed when comms wrote its own hooks (`adapters/shim_roster`):

    start    layer one: the context block, the line naming which comms to run (the
             command the wrapper stamped, `MOXI_COMMS_COMMAND`), then the roster
             snapshot (or the offline line)
    prompt   the roster's joins and leaves since this session last looked, and each
             ignored reminder naming this session as its author, once; or nothing

At either event, a session whose adapter is gone while it runs gets a new one
(`respawn_gone_adapter`), which binds the same name again with no relaunch, and one line
that says so, before the start's layer one and roster or the prompt's deltas, which it
gets as any session does. When no new adapter can be started, or its bind is refused,
the line says that mail has stopped and why. The daemon replaces a gone adapter first,
at once (`adapters.respawn`), and that adapter leaves the line in a one-shot note in the
session's runtime directory. A refusal note is printed once before the next event's own
line; an ordinary note is printed only when the event has no line (`take_note`).

**A session that goes without comms' start text** (`context.leaves_start_text_out`). turns
asks at its start all the same and drops the answer, so the listener does the start's
work there (it seeds the roster memory and replaces a gone adapter), takes no note and
answers None. The notes wait for the next prompt, which also tells what went wrong with
the new adapter: a refusal leaves its own note, an adapter that can't be started is tried
again by the prompt, and the listener itself leaves the note for `OFFLINE`, which nothing
else would tell. One it started here that bound, or was still binding when the wait ended,
is not told of; on Windows, and when the daemon started it, the adapter's own note tells.
A prompt leaves out the joins and leaves and nothing else.

**comms' tools.** A session whose launch carries comms' MCP entry (the wrapper stamped
the token and the URL, `moxi_comms.mcp.additions.carries`) gets layer one's tools form at
`start` (`context.layer_one_form`): the tools taught as the way to send and read, the CLI
named last as the fallback, or, when its shell can't reach comms, not at all. The event's
environment is the launch's, so the form follows only what the launch stamped. A Codex
thread and an OpenCode session get the same form in the layer one their wrappers write.

**Comms' wire.** A session with a comms name depends on comms' wire version, so at its
`start` the listener loads `moxi_comms.wire` in the session's turns process
(`hold_wire`), before it looks at the harness, so also where it answers nothing. turns'
held-code check then counts that file as held: any change to it, a compatible one
included, makes the session read as running old code. A session with no comms name loads
nothing of it here.

A session comms did not launch has no identity stamp, and comms binds no such session, so
the listener answers None there. It answers only for Claude Code sessions: a Codex thread
gets layer one as developer instructions at its launch.

**The roster memory.** The deltas diff against what this session last saw, kept in
`roster.json` in the session's runtime directory, the one named for the key of the claim
socket the wrapper stamped (`MOXI_COMMS_CLAIM_SOCKET`): `claim-<session id>`. `start`
seeds it on a roster it could read; a session with no such directory gets no deltas,
since deltas without memory would announce the world every prompt.

**Time.** turns bounds every listener of an event together by `listen.wait_ms` (2000 ms
by default) and gives the event no context from a listener that is late. The whole answer
here is bounded at `QUERY_TIMEOUT`, below that default: the daemon query first, then a
respawn's wait for its word in what is left, so a slow respawn costs the line's news,
never layer one. turns' library gives a caller no
way to read the setting, so the bound is fixed, and `docs/configuration.md` asks for a
`listen.wait_ms` above it.
"""

from __future__ import annotations

import _thread
import os
import time
from types import SimpleNamespace

from .constants import CLAIM_SOCKET_ENV, GLOBAL_ENV, NAME_ENV, SCOPE_ENV

TYPE_CHECKING = False
if TYPE_CHECKING:
    from collections.abc import Mapping
    from pathlib import Path

#: The harnesses this listener answers for.
HARNESSES = ("claude",)
#: The answer's bound, inside turns' default `listen.wait_ms` of 2 s. A box that sets
#: `listen.wait_ms` at or below it loses a late answer (docs/configuration.md).
QUERY_TIMEOUT = 1.5
#: The session's roster memory, beside its claim socket.
MEMORY = "roster.json"
#: The browser UI shell's default loopback port when ui's config names none.
DEFAULT_UI_PORT = 8460
#: The harnesses the Sessions page opens a session of by address. Any other's notice
#: names the page itself, whose list shows every request that waits.
SESSION_VIEWS = ("antigravity", "claude", "codex", "grok", "muse", "opencode")
#: The longest interaction title kept in a director notice, in characters.
INTERACTION_TITLE_MAX_CHARS = 200
#: How long one director notice send waits for comms, in seconds.
INTERACTION_SEND_TIMEOUT_S = 5.0
#: How many opened interaction ids this process remembers so each sends one notice.
_SEEN_INTERACTIONS_CAP = 512

# `threading` and `collections` stay unloaded: turns imports this module at every launch
# and session start. `_thread`'s lock is `threading.Lock`, and a dict keeps the ids in
# the order they came.
_seen_lock = _thread.allocate_lock()
_seen_interactions: dict[str, None] = {}


def memory_path(env) -> Path | None:
    """The session's roster memory file, or None when the session has no runtime
    directory of comms' own (`session_dir_of`)."""
    session_dir = session_dir_of(env)
    return None if session_dir is None else session_dir / MEMORY


def session_dir_of(env) -> Path | None:
    """The session's runtime directory, or None when it has none of comms' own (a
    session directory the wrapper made, named for its claim socket's key).

    The key is read from the socket's name, `claim-<key>.sock` in RUNTIME/comms (on
    Windows the pipe `moxi.ipc.address` names `claim-<key>`), or,
    for a short path the core gave a socket whose path there was too long, from the
    claim file that records it (the Claude adapter's is keyed by the session id)."""
    from .adapters.session import sessions_dir
    from .claimhold import CLAIM_SOCKET_ENV, checked_socket, record_at
    from .paths import OutsideRuntime, own_pipe, runtime_dir

    value = env.get(CLAIM_SOCKET_ENV)
    if not value:
        return None
    try:
        sock = checked_socket(value, env)
    except OutsideRuntime:
        return None
    name = sock.name
    pipe = own_pipe(value)
    if pipe is not None:
        key = pipe[len("claim-"):] if pipe.startswith("claim-") else None
    elif os.path.realpath(sock.parent) == os.path.realpath(runtime_dir(env)):
        key = (name[len("claim-"):-len(".sock")]
               if name.startswith("claim-") and name.endswith(".sock") else None)
    else:
        found = record_at(sock, env)
        key = found[0] if found is not None else None
    if not key or key in (".", "..") or "/" in key:
        return None
    session_dir = sessions_dir(env) / key
    return session_dir if session_dir.is_dir() else None


def take_file(session_dir: Path, name: str) -> str | None:
    """Take `name` from `session_dir` once, before reading it.

    The file is moved over this process's previous taken file, so a removal failure
    cannot block the next take on Windows. None means no file was moved; an unreadable
    or empty file that was moved answers "".
    """
    from moxi import files

    taken = session_dir / f".{name}.taken.{os.getpid()}"
    try:
        files.replace(session_dir / name, taken)
    except OSError:
        return None
    try:
        return taken.read_text().strip()
    except OSError:
        return ""
    finally:
        try:
            taken.unlink()
        except OSError:
            pass


def take_note(env, name: str | None = None) -> str | None:
    """The line in this session's respawn note `name` (`respawn.NOTE` by default),
    taken once: the note is renamed away before it is read, so two events at once print
    it once, and removed. None when there is none."""
    from .adapters.respawn import NOTE

    session_dir = session_dir_of(env)
    if session_dir is None:
        return None
    name = NOTE if name is None else name
    return take_file(session_dir, name) or None


def hold_wire() -> None:
    """Load comms' wire module in this process, so turns' held-code check counts it: a
    session with a comms name depends on its version. Never raises."""
    try:
        from . import wire  # noqa: F401  (loaded to be held, not used here)
    except Exception:  # noqa: BLE001  (a wire that can't load never breaks the answer)
        pass


def answer(event) -> str | None:
    """turns' `SessionEvent` in, the added context out (None for none)."""
    env = dict(event.env) if event.env else dict(os.environ)
    if not env.get(NAME_ENV):
        return None
    # Loaded for certain at a named session's start, whatever its harness: other imports
    # below load it only in passing (`claimhold` imports it, and `session_dir_of` imports
    # `claimhold`), and turns' held-code check counts only what is loaded.
    if event.event == "start":
        hold_wire()
    if event.harness not in HARNESSES or event.event not in ("start", "prompt"):
        return None
    from .adapters import shim_roster
    from .context import leaves_start_text_out
    from .paths import daemon_socket

    text_off = leaves_start_text_out(env)
    deadline = time.monotonic() + QUERY_TIMEOUT
    socket_path = daemon_socket(env)
    state = memory_path(env)
    text = None
    if event.event == "start":
        info = shim_roster.fetch(socket_path, timeout=QUERY_TIMEOUT)
        text, online = shim_roster.render_snapshot(info, env=env)
        if online and state is not None:
            shim_roster.write_state(state, shim_roster.roster_of(info))
    elif state is not None:
        text, _online = shim_roster.delta(socket_path, state, env=env,
                                          timeout=QUERY_TIMEOUT,
                                          tell_changes=not text_off)
    from .adapters import respawn

    wait_s = max(0.0, deadline - time.monotonic())
    if text_off and event.event == "start":
        # turns drops this answer, so a note taken here would be lost.
        respawn_gone_adapter(env, wait_s=wait_s, leave_note=True)
        return None
    line = respawn_gone_adapter(env, wait_s=wait_s)
    refused = take_note(env, respawn.REFUSED_NOTE)
    note = take_note(env, respawn.NOTE)
    if refused is not None:
        following = line if line is not None else note
        line = (refused if following is None or following == refused
                else f"{refused}\n{following}")
    elif line is None:
        line = note
    if line is None:
        return text
    if text is None:
        return line
    return f"{line}\n\n{text}" if event.event == "start" else f"{line}\n{text}"


def respawn_gone_adapter(env, *, wait_s: float = QUERY_TIMEOUT,
                         leave_note: bool = False) -> str | None:
    """Start a new adapter for this session when its adapter is gone while it runs
    (`claimfile.adapter_gone`, its claim file found by the claim socket the wrapper
    stamped), and say how that went in one line; None while the adapter serves.

    The new adapter (`adapters.respawn`) binds the same name from the claim file. Its
    start and its word are waited for at most `wait_s` together, inside turns' bound;
    one that comes later still binds. A respawn that can't run or whose bind fails leaves
    the claim file, so the next start or prompt tries again and says the same. A refusal
    that comes after this wait is kept in a one-shot note and said at the next event. A
    headless session's adapter is not replaced: the line says the session ends with it
    (`headless_ended_line`). On Windows a start or prompt leaves an ask for the session's
    wrapper (`session.Keeper`) and says that a new adapter is binding.

    `leave_note`, for a caller that shows nobody the line, also leaves it as the session's
    note (`respawn.NOTE`) when the new adapter's word is `OFFLINE`: mail is still stopped
    then, and no other note says so. On Windows the wrapper's new adapter leaves that note
    itself."""
    from . import claimfile
    from .adapters import respawn
    from .adapters.word import OFFLINE
    from .claimhold import CLAIM_SOCKET_ENV

    value = env.get(CLAIM_SOCKET_ENV)
    if not value:
        return None
    for key, record in claimfile.all_records(env):
        if record.get("socket") != str(value) or not claimfile.adapter_gone(record):
            continue
        who = (record.get("claim") or {}).get("qualified") or "this session"
        if respawn.WRAPPER_REPLACES:
            try:
                respawn.check_record(record)
            except respawn.HeadlessEnded:
                return headless_ended_line(who)
            except respawn.CannotRespawn as exc:
                return mail_stopped_line(who, f"a new one can't be started: {exc}")
            # Imported here: turns imports this module at every start and prompt, and
            # logging would weigh on each.
            import logging

            logging.getLogger("comms.listener").info(respawn.WRAPPER_REPLACES_LINE, key)
            return respawn_line(who, None) if respawn.ask_wrapper(key, env) else None
        try:
            word = respawn.respawn_adapter(env, key, record, wait_s=wait_s)
        except respawn.HeadlessEnded:
            return headless_ended_line(who)
        except respawn.CannotRespawn as exc:
            return mail_stopped_line(who, f"a new one can't be started: {exc}")
        line = respawn_line(who, word)
        if leave_note and word is not None and word[0] == OFFLINE:
            respawn.write_note(respawn.session_dir(key, env), line)
        return line
    return None


def respawn_line(who: str, word, *, stopped_at: float | None = None) -> str:
    """The line for a session whose adapter had stopped and a new one was started, by
    the new one's word (None when it gave none in time). `stopped_at`, when the old one's
    stop is known (the daemon's), is said in the shown zone and clock."""
    from moxi import times

    from .adapters.word import BOUND, OFFLINE, STARTING

    stopped = "had stopped" if stopped_at is None else \
        f"had stopped at {times.near(stopped_at)}"
    if word is None or word[0] == STARTING:
        return (f"comms: this session's comms adapter {stopped}. A new one is binding "
                f"{who} again; its mail resumes once it has.")
    code, why = word
    if code == BOUND:
        return (f"comms: this session's comms adapter {stopped}. A new one has bound "
                f"{who} again, and its mail resumes.")
    if code == OFFLINE:
        return (f"comms: this session's comms adapter {stopped}. A new one serves it "
                f"and binds {who} when the comms daemon is back.")
    return mail_stopped_line(who, "a new one could not bind it: "
                                  f"{why or 'it ended before it bound'}")


def headless_ended_line(who: str) -> str:
    """The line for a headless session whose adapter is gone: it ends with it, and no
    new one is started."""
    return (f"comms: this headless session's comms adapter is gone, so the session ends "
            f"with it and {who} is released; no new adapter is started for it.")


#: How `mail_stopped_line` ends where the next prompt tries again.
TRIES_AGAIN = ("the next prompt tries a new adapter again, or relaunch the session to "
               "get its mail back")


def mail_stopped_line(who: str, why: str, then: str = TRIES_AGAIN) -> str:
    """The line for a session whose adapter is gone and could not be replaced. `then`
    says what gets its mail back."""
    return (f"comms: mail has stopped for {who}. This session's comms adapter is gone, "
            f"and {why}. No message reaches this session and a send from it is refused; "
            f"{then}.")


def _ui_port(env) -> int:
    """The browser UI shell's configured loopback port, or `DEFAULT_UI_PORT`."""
    import tomllib

    from moxi import paths as moxi_paths

    config_file = moxi_paths.Layout("ui").config_dir(env) / "config.toml"
    try:
        data = tomllib.loads(config_file.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, ValueError):
        return DEFAULT_UI_PORT
    port = data.get("port")
    if isinstance(port, int) and not isinstance(port, bool) and 1 <= port <= 65535:
        return port
    return DEFAULT_UI_PORT


def sessions_page_url(harness: str | None, session_id: str | None, *, env=None) -> str:
    """The Sessions page's address for one session, or the page's own where the session
    has no id or the page has no view of its harness."""
    from urllib.parse import quote

    port = _ui_port(env)
    if harness in SESSION_VIEWS and isinstance(session_id, str) and session_id:
        return (f"http://127.0.0.1:{port}/m/sessions/"
                f"{quote(harness, safe='')}/{quote(session_id, safe='')}")
    return f"http://127.0.0.1:{port}/m/sessions/"


def _clean_title(value: object) -> str:
    """One single-line interaction title, bounded and free of control characters."""
    if not isinstance(value, str):
        return ""
    cleaned = " ".join("".join(" " if ord(ch) < 32 or ord(ch) == 127 else ch
                               for ch in value).split())
    if len(cleaned) <= INTERACTION_TITLE_MAX_CHARS:
        return cleaned
    return cleaned[:INTERACTION_TITLE_MAX_CHARS - 3].rstrip() + "..."


def interaction_notice_text(who: str, record: Mapping[str, object], *,
                            harness: str | None, session_id: str | None,
                            env=None) -> str:
    """One director notice for an interaction that waits: who waits, on what, and the
    Sessions page address. "On what" is the kind and the title the agent wrote, cut to
    `INTERACTION_TITLE_MAX_CHARS`, which may be the command itself. The raw tool input and
    the question's schema are never read."""
    from collections.abc import Mapping

    kind = record.get("kind")
    kind_words = "question" if kind == "question" else "permission prompt"
    detail = record.get("detail")
    raw_title = (record.get("title")
                 or (detail.get("title") if isinstance(detail, Mapping) else None))
    title = _clean_title(raw_title)
    agent_id = record.get("agent_id")
    subject = (f"{who} (subagent {agent_id})"
               if isinstance(agent_id, str) and agent_id else who)
    what = f"{kind_words}: {title}" if title else kind_words
    sid = (session_id if isinstance(session_id, str) and session_id
           else (record.get("session_id")
                 if isinstance(record.get("session_id"), str) else None))
    url = sessions_page_url(harness, sid, env=env)
    return f"{subject} is waiting on a {what}. Answer on the Sessions page: {url}"


def on_interaction(event) -> None:
    """Send one notice to the session's directors when an interaction waits for an answer
    in a session that holds a comms identity and at least one director. turns tells an
    open interaction only once its policy has left it open. Observe only: returns None."""
    from collections.abc import Mapping

    if getattr(event, "event", None) != "interaction":
        return None
    record = getattr(event, "interaction", None)
    if not isinstance(record, Mapping):
        return None
    if record.get("closed_at") is not None or record.get("how") is not None:
        return None
    env = dict(event.env) if getattr(event, "env", None) else dict(os.environ)
    name = env.get(NAME_ENV)
    if not name or not env.get(CLAIM_SOCKET_ENV):
        return None
    from . import directors as directors_mod
    from .scoping import GLOBAL, qualify

    targets = directors_mod.from_env(env)
    if not targets:
        return None
    interaction_id = record.get("interaction")
    if isinstance(interaction_id, str) and interaction_id:
        with _seen_lock:
            if interaction_id in _seen_interactions:
                return None
            _seen_interactions[interaction_id] = None
            if len(_seen_interactions) > _SEEN_INTERACTIONS_CAP:
                del _seen_interactions[next(iter(_seen_interactions))]
    scope = GLOBAL if env.get(GLOBAL_ENV) else (env.get(SCOPE_ENV) or GLOBAL)
    who = qualify(name, scope)
    text = interaction_notice_text(
        who, record, harness=getattr(event, "harness", None),
        session_id=getattr(event, "session_id", None), env=env)
    for target in targets:
        _send_notice(env, who, target, text)
    return None


def _send_notice(env, who: str, target: str, text: str) -> None:
    """Send one `[no reply]` notice to one director, so a director that can't be sent to
    costs the others nothing. Never raises."""
    import logging

    from . import machine_line, sending

    log = logging.getLogger("comms.listener")
    args = SimpleNamespace(
        text=text, posture=machine_line.POSTURE_NONE, cap=None, no_cap=False,
        audience=None, new=True, held=False, standing=False, new_name=True,
        interrupt=False, expires=None, ask=[], asks=[], see=[], on=None,
        check=False, reply_to=None, message_id=None)
    ctx = sending.Context(env=env, deadline=INTERACTION_SEND_TIMEOUT_S)
    try:
        result = sending.run(ctx, args, tags=[target])
        if result.outcome != sending.OUTCOME_SENT:
            log.warning("the interaction notice for %s was not sent to %s (%s)", who,
                        target, result.outcome)
    except Exception as exc:  # noqa: BLE001 -- an observe-only listener never raises
        log.warning("the interaction notice for %s to %s failed: %s", who, target, exc)
    finally:
        ctx.close()


__all__ = [
    "DEFAULT_UI_PORT",
    "HARNESSES",
    "INTERACTION_SEND_TIMEOUT_S",
    "INTERACTION_TITLE_MAX_CHARS",
    "MEMORY",
    "QUERY_TIMEOUT",
    "SESSION_VIEWS",
    "TRIES_AGAIN",
    "answer",
    "headless_ended_line",
    "interaction_notice_text",
    "mail_stopped_line",
    "memory_path",
    "on_interaction",
    "respawn_gone_adapter",
    "respawn_line",
    "session_dir_of",
    "sessions_page_url",
    "take_file",
    "take_note",
]
