"""Claim files: where each adapter writes what it holds, before it answers.

One file per claim holder, 0600 in the 0700 runtime dir, written whole and atomically on
every change. The file is found again by whatever outlives the adapter's process inside
one session, and by nothing else:

  * the Claude shim: `comms-claim-<session>.json`, keyed by the session id
    `moxi-comms-claude` launched with (the key of its control socket too), so a respawned
    shim inside the same Claude session comes back in the recorded state;
  * a harness adapter (moxi-comms-codex, moxi-comms-opencode):
    `comms-claim-<pid>-<start>.json`, keyed by its own pid and that pid's start time,
    since the adapter is its session's top process and a respawn is a new launch;
  * a `ClaimServer` binding: `comms-claim-srv-<pid>-<start>-<qualified>.json`.

A joined session's claim (`adapters.joined`) is keyed `joined-<pid>-<start>`, the pid
and start time of its `claude`, and carries `joined` (true) and `pending`: it is written
pending, and counts as joined only once the handler that started its adapter took the
word `bound`. Every reader here passes over a pending claim: it holds no identity, is
no live session, and no adapter of it is gone. The daemon's sweep removes a pending
claim whose adapter's lock nobody holds (`adapters.respawn.sweep_pending`).

A file is LIVE when its socket answers, or failing that when one of its `tree` roots is
alive (the recorded pid with the recorded start time). A file whose socket answers no one
while a `tree` root is alive is an adapter that died under a running session
(`adapter_gone`): the daemon starts a new adapter for a Claude session at once, comms'
listener at the session's next start or prompt when that one didn't bind
(`adapters.respawn`), and `moxi comms doctor` names it until one binds. A clean shutdown deletes the file; the runtime dir is cleared at
boot.
"""

from __future__ import annotations

import json
import os
import threading
from pathlib import Path

from moxi import files

from .membership import DEFAULT_PROC, TREE, ProcView, Root
from .paths import runtime_root

PREFIX, SUFFIX = "comms-claim-", ".json"

#: The adapter states. A process speaks as a claim only in `bound` and `offline`.
#: A file in any other state (an old file's `passing`) loads as `standby`.
BOUND, OFFLINE, WAITING, STANDBY = "bound", "offline", "waiting", "standby"
STATES = (BOUND, OFFLINE, WAITING, STANDBY)
HOLDS = (BOUND, OFFLINE)


#: The start of a joined session's claim key, `joined-<pid>-<start>`.
JOINED_PREFIX = "joined-"


def joined_key(pid: int, start: str) -> str:
    """The claim key of the joined session whose `claude` is `pid`, started at `start`."""
    return f"{JOINED_PREFIX}{pid}-{start}"


def is_pending(record: dict | None) -> bool:
    """Whether the record is a joined claim whose word no handler has taken yet."""
    return bool(record) and record.get("joined") is True and bool(record.get("pending"))


def is_joined(record: dict | None) -> bool:
    """Whether the record is a joined session's claim that is no longer pending."""
    return bool(record) and record.get("joined") is True and not record.get("pending")


def pending_records(env=None) -> list:
    """`(key, record)` for every joined claim still pending."""
    return [(k, r) for k, r in all_records(env) if is_pending(r)]


def claim_dir(env=None) -> Path:
    return runtime_root(env)


def file_for(key: str) -> Path:
    return claim_dir() / f"{PREFIX}{key}{SUFFIX}"


def key_of(path) -> str:
    name = Path(path).name
    return name[len(PREFIX):-len(SUFFIX)]


def write(key: str, record: dict) -> Path:
    """Whole file, atomic replace, 0600 in a 0700 dir. The replace is the core's
    (`moxi.files.replace`): on Windows a reader holding the file open refuses a replace
    for a moment, and it is tried again."""
    target = file_for(key)
    try:
        files.private_dir(target.parent)
    except PermissionError:                 # not ours to change; write into it as it is
        pass
    tmp = target.parent / f".claim.{os.getpid()}.{threading.get_ident()}.{key}.tmp"
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    try:
        with os.fdopen(fd, "w") as fh:
            json.dump(record, fh, indent=1, sort_keys=True)
            fh.write("\n")
        os.chmod(tmp, 0o600)
        files.replace(tmp, target)
        tmp = None
    finally:
        if tmp is not None:
            try:
                os.unlink(tmp)
            except OSError:
                pass
    return target


def read(key: str) -> dict | None:
    return read_path(file_for(key))


def read_path(path) -> dict | None:
    try:
        record = json.loads(Path(path).read_text())
    except (OSError, ValueError):
        return None
    return record if isinstance(record, dict) else None


def remove(key: str) -> None:
    """Remove the claim file, waiting out readers that block unlink on Windows."""
    try:
        files.windows_retry(file_for(key).unlink)
    except FileNotFoundError:
        pass


def all_records(env=None) -> list:
    """Every claim file readable in the runtime dir (`env`'s, else this process's), as
    (key, record)."""
    out = []
    try:
        entries = sorted(claim_dir(env).glob(f"{PREFIX}*{SUFFIX}"))
    except OSError:
        return out
    for p in entries:
        record = read_path(p)
        if record is not None:
            out.append((key_of(p), record))
    return out


def roots_of(record: dict) -> list:
    return [r for r in (Root.from_dict(x) for x in record.get("roots") or ()) if r]


#: How long `serves` waits for a connect: a blocking connect onto a full
#: listen backlog would otherwise wait forever.
PROBE_TIMEOUT = 0.5


def socket_answers(record: dict) -> bool:
    """Whether something serves the claim record's socket now (`serves`)."""
    sock = record.get("socket")
    return bool(sock) and serves(sock)


def serves(address) -> bool:
    """Whether a holder serves the claim socket at `address` now: a `moxi.ipc.connect`
    within `PROBE_TIMEOUT` and a close, nothing sent (a socket connect on Linux and
    macOS, a pipe open on Windows). A server too busy to take the connect in that time
    serves; any other failure reads as no."""
    from moxi import ipc

    try:
        client = ipc.connect(str(address), timeout_s=PROBE_TIMEOUT)
    except ipc.Timeout:
        return True
    except Exception:                                           # noqa: BLE001
        return False
    client.close()
    return True


def tree_root_alive(record: dict, proc: ProcView | None = None) -> bool:
    proc = proc or DEFAULT_PROC
    return any(r.reach == TREE and proc.alive(r.pid, r.start) for r in roots_of(record))


def is_live(record: dict | None, proc: ProcView | None = None) -> bool:
    if not record or is_pending(record):
        return False
    return socket_answers(record) or tree_root_alive(record, proc)


def adapter_gone(record: dict | None, proc: ProcView | None = None) -> bool:
    """Is this the file of an adapter that is gone while its session runs: nothing
    answers its socket, and one of its `tree` roots is alive? Mail to the identity it
    held has stopped until a new adapter binds it (`adapters.respawn`). A pending
    joined claim is not one: it held no name."""
    return (bool(record) and not is_pending(record) and tree_root_alive(record, proc)
            and not socket_answers(record))


def gone_records(env=None, proc: ProcView | None = None) -> list:
    """`(key, record)` for every file whose adapter is gone while its session runs
    (`adapter_gone`)."""
    return [(k, r) for k, r in all_records(env) if adapter_gone(r, proc)]


def live_records(proc: ProcView | None = None) -> list:
    return [(k, r) for k, r in all_records() if is_live(r, proc)]


def membership_table(records) -> list:
    """`(key, roots)` for `membership.sessions_of`."""
    return [(k, roots_of(r)) for k, r in records]


def held_identity(record: dict | None) -> str | None:
    """The comms identity a record holds (a claim file, or a `claim` op's answer): its
    claim's qualified name while its state is one that holds, and only when the claim
    names an identity, a qualified name and a bare name both. A claim that names none
    (an auto-named launch before its first bind, or through a daemon outage when it
    never bound) holds no comms identity in any state. None when it holds none."""
    if not record or record.get("state") not in HOLDS or is_pending(record):
        return None
    claim = record.get("claim") or {}
    if not claim.get("qualified") or not claim.get("name"):
        return None
    return claim["qualified"]


def names_identity(record: dict, qualified: str) -> bool:
    """Does this file's claim name `qualified`, in any state (a waiting launch's
    included)? The interim stamp refusal counts it, not only a claim that may bind."""
    return (record.get("claim") or {}).get("qualified") == qualified


def sweep_dead_harness_files(proc: ProcView | None = None) -> list:
    """Remove harness files whose pid and start time no longer match a live process
    (a start ignores and removes them). Returns the keys removed."""
    proc = proc or DEFAULT_PROC
    gone = []
    for key, record in all_records():
        if record.get("keying") != "pid":
            continue
        roots = roots_of(record)
        if roots and not any(proc.alive(r.pid, r.start) for r in roots):
            remove(key)
            gone.append(key)
    return gone


__all__ = ["BOUND", "HOLDS", "JOINED_PREFIX", "OFFLINE", "STANDBY", "STATES", "WAITING",
           "adapter_gone", "all_records", "claim_dir", "file_for", "gone_records",
           "held_identity", "is_joined", "is_live", "is_pending", "joined_key", "key_of",
           "live_records", "membership_table", "names_identity", "pending_records",
           "read", "read_path",
           "remove", "roots_of", "serves", "socket_answers", "sweep_dead_harness_files",
           "tree_root_alive", "write"]
