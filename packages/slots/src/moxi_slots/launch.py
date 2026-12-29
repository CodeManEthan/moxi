"""Placing a launch in a slot: `start`, `respawn`, and `wait_ended`.

Under the module lock, `start` reads the registry and tmux, checks the slot takes the
launch, writes the launch file, and then either makes the run window or, when the run
pane has ended, runs `respawn-pane` on it; it records the launch's label and meta as the
slot's last launch, and ends the caller's hold, in that same critical section. So two
starts into one slot cannot both pass the check. It then releases the lock and waits for
the exec verdict (see `launchfile`).

The run window comes from one tmux call: `new-window` at a fresh index, both of its
options (the run mark, and `remain-on-exit on` so the pane stays, dead, when its command
ends), and `select-window`, so an attached person sees it. The window's name is the
label. `respawn` is the strict form relaunch uses: the run pane must exist and have
ended, and its id is kept.

Every run window also gets the shell hook (`SHELL_HOOK`, a `pane-died` hook at its own
index): when the run pane dies it selects the slot's shell (home) window, so the slot
shows its shell instead of the dead run pane. Setting it at a fixed index replaces any
hook a placement set before, so a respawn never stacks it.

The rule: no slots call kills a live run pane. `respawn` refuses a live one
(`live-pane`), and `respawn-pane` runs without `-k`: a session ends through its own exit.

The rule for a start that names no slot and may create one: it takes the lowest
registered slot with no session running that it may use (free or ended, launchable, and
with its home pane running its shell; or missing with no hold but the caller's), making
a missing one's session again, and makes a new number only when no registered slot
takes it, and only while the registry holds fewer slots than `max_slots` allows (else
`no-free-slot`, naming the setting). A remade slot keeps its number, so the cap never
stops it, and gets a new run window, since its old pane went with its session.

Each placement is a new run: it records a fresh run token and the server's id in the
slot's last launch, and sets the run window's ended hook for that token (see `runs`).

Neither call needs an attached terminal, so a timer can launch into a slot.

On tmux the launch file holds the argv under the pane cap when slots' pane figures are on
(`shell.launch_argv`), worked out before the module lock: a cap that can't be made, or one
that is required and absent, refuses the start (`PaneCapError`) before any pane is made.
On Windows the run worker starts the child in a memory-limited job when configured.
If the job limit can't be made, the worker reports it and tries the start without a
limit when the core policy allows it.
"""

from __future__ import annotations

import time
from collections.abc import Mapping, Sequence
from os import PathLike
from typing import TYPE_CHECKING

from . import backend, launchfile, panes, registry, runs, tmux
from .errors import Refused, SlotsError, TmuxError, TryAgain, UsageError
from .model import (FREE, MISSING, OCCUPIED, RUN_MARK, Ended, Last, PaneScope, Placed, Slot,
                    check_holder, check_label, check_meta, launchable, session_name)
from .slots import _holder_of, resolve, until_words

if TYPE_CHECKING:
    from moxi.proc import CapPlan

#: The `pane-died` hook's index on a run window; the hook signals `wait_ended`.
HOOK = "pane-died[64]"
#: The `pane-died` hook's index on a run window; the hook selects the slot's shell
#: window when the run pane dies. Its own index, apart from `HOOK` and `runs.HOOK`.
SHELL_HOOK = "pane-died[66]"
#: The `wait-for` channel a pane's death signals.
CHANNEL = "moxi-slots-ended-"


def tmux_text(text: str) -> str:
    """`text` for a tmux argument that expands formats (a window's name)."""
    return text.replace("#", "##")


def _checked(argv, env, cwd, label, meta, hold, status_trusted):
    if not isinstance(status_trusted, bool):
        raise UsageError(f"status_trusted is True or False, not {status_trusted!r}")
    argv, env, cwd = launchfile.check(argv, env, cwd)
    check_label(label)
    meta = check_meta(meta)
    if hold is not None:
        check_holder(hold)
    return argv, env, cwd, meta


def _taken(found: Slot, number: int, hold: str | None, *, occupied: str) -> None:
    """Refuse a slot that is missing, occupied or held by another, naming who has it."""
    if found.state == MISSING:
        raise Refused("missing", f"slot {number} has no session (after a reboot, or with "
                                 f"the server stopped); `moxi slots create {number}` makes "
                                 "it again")
    if found.state == OCCUPIED:
        label = f" ({found.last.label})" if found.last is not None else ""
        raise Refused(occupied, f"slot {number} runs a launch{label}; it ends through its "
                                "own session", holder=_holder_of(found, "occupied"))
    if found.hold is not None and found.hold.holder != hold:
        raise Refused("held", f"slot {number} is held by {found.hold.holder} "
                              f"{until_words(found.hold)}",
                      holder=_holder_of(found, "held"))


def _takes(found: Slot, hold: str | None, *, create: bool) -> bool:
    """Whether a start that names no slot may take registered slot `found`: one that is
    launchable for `hold` and whose home pane runs its shell, or, with `create`, a
    missing one whose hold is absent or `hold`'s, which the start makes again."""
    if found.home_runs_shell and launchable(found.state, found.hold, hold):
        return True
    return create and found.state == MISSING and (found.hold is None
                                                   or found.hold.holder == hold)


def _registered(found: Slot | None, number: int, reg) -> Slot:
    if found is None or number not in reg.rows:
        extra = " (a session of that name runs with no registry row)" if found else ""
        raise Refused("no-slot", f"there is no slot {number}{extra}; `moxi slots create "
                                 f"{number}` makes it")
    return found


def _shell_target(number: int, seen: list[panes.Pane]) -> str:
    """The target of slot `number`'s shell (home) window: its window id when `seen`
    shows that window, else the session's first window (`=slot-<n>:^`)."""
    name = session_name(number)
    home = next((p for p in seen if p.session == name and p.home), None)
    return home.window_id if home is not None else f"={name}:^"


def shell_hook_args(window: str, shell: str) -> list[str]:
    """The tmux arguments that set the shell hook on run window `window`, selecting
    `shell` when its pane dies. The target is quoted as one word of the hook's tmux
    command, so a target needing quoting stays one target."""
    return ["set-hook", "-w", "-t", window, SHELL_HOOK,
            "select-window -t " + runs.tmux_quoted(shell)]


def _new_window(number: int, seen: list[panes.Pane], script: str, path,
                label: str, token: str) -> tuple[str, str, int | None]:
    """Make slot `number`'s run window at a fresh index, with run `token`'s ended hook
    and the shell hook, in one tmux call; return its window id, pane id and pid."""
    name = session_name(number)
    index = max((p.window_index for p in seen if p.session == name), default=0) + 1
    target = f"={name}:{index}"
    made = tmux.call("new-window", "-d", "-P", "-F", "#{window_id} #{pane_id} #{pane_pid}",
                     "-t", target, "-n", tmux_text(label), script, str(path),
                     ";", "set-option", "-w", "-t", target, RUN_MARK, "on",
                     ";", "set-option", "-w", "-t", target, "remain-on-exit", "on",
                     ";", *runs.set_hook_args(target, number, token),
                     ";", *shell_hook_args(target, _shell_target(number, seen)),
                     ";", "select-window", "-t", target)
    window_id, pane_id, *fields = made.out.split()
    pid = int(fields[0]) if fields and fields[0].isdigit() else None
    return window_id, pane_id, pid


def _respawn(number: int, found: Slot, script: str, path, label: str,
             token: str, seen: list[panes.Pane]) -> int | None:
    """Run the trampoline in slot `number`'s ended run pane, keeping its id, and set run
    `token`'s ended hook and the shell hook after it. Return the new pid. A live pane is refused
    (`live-pane`); tmux refuses it too, since no `-k` is given, and then sets no hook."""
    result = tmux.attempt("respawn-pane", "-t", found.pane_id, script, str(path),
                          ";", *runs.set_hook_args(found.window_id, number, token),
                          ";", *shell_hook_args(found.window_id,
                                                _shell_target(number, seen)),
                          ";", "rename-window", "-t", found.window_id, tmux_text(label),
                          ";", "select-window", "-t", found.window_id,
                          ";", "display-message", "-p", "-t", found.pane_id, "#{pane_pid}")
    if result.ok:
        pid = result.out.strip()
        return int(pid) if pid.isdigit() else None
    err = result.err.strip()
    if "still active" in err:
        raise Refused("live-pane", f"slot {number}'s run pane {found.pane_id} is live; "
                                   "it ends through its own session")
    if tmux.no_server(err):
        raise TryAgain(f"no slots server answers: {err}")
    raise TmuxError(f"tmux respawn-pane failed (exit {result.code}): "
                         f"{err or 'no message'}")


def _place(number: int, found: Slot | None, seen: list[panes.Pane], reg, script: str,
           argv, env, cwd, label: str, meta, hold: str | None, *,
           status_trusted: bool, plan: CapPlan | None = None,
           cgroup: str | None = None) -> tuple:
    """Write the launch file and make (or respawn) the run pane with a new run's ended
    hook; record the launch, its run token and server, and end the caller's hold. Runs
    under the module lock. Returns (path, window, pane)."""
    token = runs.new_token()
    server_id = runs.server_id(runs.server_pid())
    path = launchfile.write(argv, env, cwd)
    started_at = time.time()
    try:
        if found is None or found.state == FREE:
            window_id, pane_id, pid = _new_window(number, seen, script, path, label, token)
        else:
            pid = _respawn(number, found, script, path, label, token, seen)
            window_id, pane_id = found.window_id, found.pane_id
    except BaseException:
        launchfile.remove(path)
        raise
    row = reg.rows[number]
    scope = None
    if plan is not None and pid:
        scope = PaneScope(plan.unit, cgroup, pid, plan.cap.max_mib, plan.cap.swap_max_mib)
    row.last = Last(started_at, label, meta, run=token, server=server_id,
                    status_trusted=status_trusted, scope=scope)
    if hold is not None and row.hold is not None and row.hold.holder == hold:
        row.hold = None
    return path, window_id, pane_id


def _record(reg) -> SlotsError | None:
    """Write the registry once the pane is made; a failure is returned, not raised, so
    the launch file is still seen through its verdict (which removes it) first."""
    try:
        registry.write(reg)
    except SlotsError as exc:
        return exc
    return None


def _verdict(number: int, path, window_id: str, pane_id: str,
             failure: SlotsError | None, *, made_new: bool = False) -> Placed:
    """Wait for the exec verdict, outside the module lock; then raise a registry
    failure from the critical section, or return where the launch went."""
    verdict = launchfile.wait(path, pane_id)
    if failure is not None:
        raise failure
    return Placed(number, pane_id, window_id, verdict.exec, verdict.line,
                  verdict.dead_status, made_new=made_new)


def start(slot: int | str | None, argv: Sequence[str], *, env: Mapping[str, str],
          cwd: str | PathLike, label: str, meta: dict | None = None,
          hold: str | None = None, create: bool = False,
          status_trusted: bool = True) -> Placed:
    """Run `argv` in a slot with exactly `env` (and the pane's terminal names) in `cwd`;
    return once it has started, or has not.

    `slot=None, create=True`: the lowest registered slot that takes the launch, either
    launchable with its home pane running its shell, or missing with no hold but the
    caller's (made again, keeping its name, hold and last launch, with a new run window);
    a new number only when none does, and only under `max_slots` (else refused
    `no-free-slot`); `Placed.made_new` says a new number was made.
    `slot=None` alone: the lowest launchable slot whose home pane runs its shell, else
    refused `no-free-slot`; it never makes a session, so it skips missing slots. A number
    or name: that slot only, never created here; refused `no-slot`, `missing`,
    `occupied` (holder: the last launch's label and meta) or `held` (holder: the hold's
    holder and until). `create=True` with a named slot is a usage error: create it
    first. `hold` names the caller's hold, which lets it start in the slot it holds and
    ends with this start. `label` (64 printable characters) names the run window and the
    last launch; `meta` (a JSON object, 4 KiB) is kept with it. `status_trusted` False
    records that the command's exit status does not tell a clean end from a kill."""
    if slot is not None and create:
        raise UsageError("create=True makes a slot only for a start that names none; a "
                         "start into a named slot never creates it: create it first "
                         "(`moxi slots create N`)")
    argv, env, cwd, meta = _checked(argv, env, cwd, label, meta, hold, status_trusted)
    return backend.current().start_run(
        slot, argv, env=env, cwd=cwd, label=label, meta=meta, hold=hold,
        create=create, status_trusted=status_trusted)


def respawn(slot: int | str, argv: Sequence[str], *, env: Mapping[str, str],
            cwd: str | PathLike, label: str, meta: dict | None = None,
            hold: str | None = None, status_trusted: bool = True) -> Placed:
    """Run the next launch in a slot's ended run place (relaunch's call). Refuses
    `no-slot`, `missing`, `live-pane` (the run pane is live; nothing kills it) and
    `held` (another holder's live hold). The rest is as `start`.

    `missing` from `respawn` has two causes, told apart by `Slot.state` (from `show`):
    `missing`, the slot has no session, and `create(n)` makes it again; `free`, the
    session is there but has no run pane to reuse, and `start` places a first launch."""
    if slot is None:
        raise UsageError("respawn names the slot whose run pane it reuses")
    argv, env, cwd, meta = _checked(argv, env, cwd, label, meta, hold, status_trusted)
    return backend.current().respawn_run(
        slot, argv, env=env, cwd=cwd, label=label, meta=meta, hold=hold,
        status_trusted=status_trusted)


def wait_ended(slot: int | str, *, pane_id: str, timeout_s: float) -> Ended:
    """Wait at most `timeout_s` seconds for slot `slot`'s pane `pane_id` to end.

    A pane the server no longer has counts as ended (`gone`). Refuses (`UsageError`) a
    pane that is not in that slot's session."""
    if isinstance(timeout_s, bool) or not isinstance(timeout_s, (int, float)) or timeout_s < 0:
        raise UsageError(f"timeout_s is a number of seconds, not {timeout_s!r}")
    number = resolve(slot, registry.read())
    return backend.current().wait_ended(number, pane_id=pane_id, timeout_s=float(timeout_s))


__all__ = ["HOOK", "SHELL_HOOK", "CHANNEL", "tmux_text", "shell_hook_args", "start",
           "respawn", "wait_ended"]
