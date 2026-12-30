"""The tmux adapter behind `moxi_slots.backend.Backend`.

Every tmux call, argv, environment rule and socket fence stays identical to the direct
tmux helpers in `tmux`, `panes`, `slots`, `launch`, `jobs`, `answer`, `server`, `setup`,
`health` and `doctor`.
"""

from __future__ import annotations

import os
import shlex
import time
from collections.abc import Iterator, Mapping

from moxi.doctor import Row

from . import (answer, doctor, health, jobs, launch, launchfile, panes, places, registry,
               runs, server, setup, shell, slots, tmux)
from .errors import Refused, TmuxError, TryAgain, UsageError
from .model import (ENDED, MISSING, Ended, Job, Listing, PaneUse, Placed,
                    session_name, session_target)
from .registry import Registry, Row as SlotRow
from .support import Support


class TmuxBackend:
    """The tmux backend for Linux, WSL2 and macOS."""

    name = "tmux"

    def supported(self) -> Support:
        from .settings import NotSetUp, tmux_path

        try:
            tmux_path()
        except NotSetUp as exc:
            return Support(ok=False, why=str(exc))
        return Support(ok=True)

    def setup(self) -> int:
        return setup.setup_tmux()

    def ping(self, timeout_s: float | None = None) -> int | None:
        if timeout_s is None:
            return tmux.ping()
        return tmux.ping(timeout=timeout_s)

    def ensure(self, *, wait_s: float | None = None) -> int:
        if wait_s is None:
            return server.ensure()
        return server.ensure(wait=wait_s)

    def snapshot(self, reg: Registry, *, now: float | None = None) -> Listing:
        return panes.listing(reg, now)

    def create_slot(self, number: int, reg: Registry) -> None:
        slots.make_session(number)

    def kill_slot(self, number: int, reg: Registry) -> None:
        tmux.call("kill-session", "-t", session_target(number))

    def attach_argv(self, number: int, reg: Registry) -> list[str]:
        from .settings import tmux_path

        path = tmux_path()
        verb = "switch-client" if slots.inside_this_server() else "attach-session"
        return [path, "-S", places.socket(), verb, "-t", session_target(number)]

    def attach_env(self, argv: list[str],
                   env: Mapping[str, str] | None = None) -> dict[str, str]:
        env_map = dict(os.environ if env is None else env)
        if "switch-client" in argv:
            return env_map
        return tmux.client_env(env_map)

    def quote_argv(self, argv: list[str]) -> str:
        return shlex.join(argv)

    def start_run(self, slot: int | str | None, argv: list[str], *,
                  env: dict[str, str], cwd: str, label: str, meta: dict | None,
                  hold: str | None, create: bool, status_trusted: bool) -> Placed:
        script = launchfile.trampoline()
        argv, plan = shell.launch_command(argv, env, cwd, server_pid=self.ensure())
        cgroup = runs.planned_cgroup(plan, env) if plan is not None else None
        with registry.locked():
            launchfile.sweep()
            reg = registry.read()
            seen = panes.read()
            listing = panes.join(reg, seen)
            made = made_new = False
            if slot is None:
                found = next((s for s in listing.slots
                              if launch._takes(s, hold, create=create)), None)
                if found is not None and found.state == MISSING:
                    number = found.number
                    self.create_slot(number, reg)
                    reg.rows[number].created = time.time()
                    made = True
                    found = None
                    seen = panes.read()
                elif found is not None:
                    number = found.number
                elif create:
                    slots.refuse_past_cap(reg, 1, launch=True)
                    number = slots._lowest_free(reg, listing)
                    if number is None:
                        raise Refused("no-free-slot",
                                      "every number from 1 to 999 is a slot "
                                      "and none takes a launch")
                    self.create_slot(number, reg)
                    reg.rows[number] = SlotRow(time.time())
                    made = made_new = True
                    seen = panes.read()
                else:
                    raise Refused("no-free-slot",
                                  "no slot is free; `moxi slots create` makes "
                                  "one, or start with create=True")
            else:
                number = slots.resolve(slot, reg)
                found = launch._registered(listing.find(number), number, reg)
                launch._taken(found, number, hold, occupied="occupied")
            try:
                path, window_id, pane_id = launch._place(
                    number, found, seen, reg, script, argv, env, cwd, label, meta,
                    hold, status_trusted=status_trusted, plan=plan, cgroup=cgroup)
            except BaseException:
                if made:
                    registry.write(reg)
                raise
            failure = launch._record(reg)
        return launch._verdict(number, path, window_id, pane_id, failure,
                               made_new=made_new)

    def respawn_run(self, slot: int | str, argv: list[str], *,
                    env: dict[str, str], cwd: str, label: str, meta: dict | None,
                    hold: str | None, status_trusted: bool) -> Placed:
        script = launchfile.trampoline()
        argv, plan = shell.launch_command(argv, env, cwd, server_pid=self.ensure())
        cgroup = runs.planned_cgroup(plan, env) if plan is not None else None
        with registry.locked():
            launchfile.sweep()
            reg = registry.read()
            seen = panes.read()
            listing = panes.join(reg, seen)
            number = slots.resolve(slot, reg)
            found = launch._registered(listing.find(number), number, reg)
            launch._taken(found, number, hold, occupied="live-pane")
            if found.state != ENDED:
                raise Refused("missing",
                              f"slot {number} has no run pane to reuse; `start` "
                              "places a launch there")
            path, window_id, pane_id = launch._place(
                number, found, seen, reg, script, argv, env, cwd, label, meta,
                hold, status_trusted=status_trusted, plan=plan, cgroup=cgroup)
            failure = launch._record(reg)
        return launch._verdict(number, path, window_id, pane_id, failure)

    def move_home(self, number: int, reg: Registry) -> bool:
        seen = panes.read()
        target = launch._shell_target(number, seen)
        return tmux.attempt("select-window", "-t", target).ok

    def move_to_run(self, number: int, reg: Registry) -> bool:
        found = panes.listing(reg).find(number)
        if found is None or found.window_id is None:
            return False
        return tmux.attempt("select-window", "-t", found.window_id).ok

    def wait_ended(self, number: int, *, pane_id: str, timeout_s: float) -> Ended:
        deadline = time.monotonic() + timeout_s
        seen = launchfile.read_pane(pane_id)
        if seen.exists and seen.session != session_name(number):
            raise UsageError(f"pane {pane_id} is not slot {number}'s (it is in "
                             f"{seen.session})")
        channel = launch.CHANNEL + pane_id.lstrip("%")
        if seen.exists and not seen.dead:
            tmux.call("set-hook", "-w", "-t", seen.window_id, launch.HOOK,
                      f"wait-for -S {channel}")
        while True:
            seen = launchfile.read_pane(pane_id)
            if not seen.exists:
                return Ended(number, pane_id, ended=True, dead_status=None, gone=True)
            if seen.dead:
                return Ended(number, pane_id, ended=True, dead_status=seen.dead_status)
            left = deadline - time.monotonic()
            if left <= 0:
                return Ended(number, pane_id, ended=False)
            try:
                woke = tmux.attempt("wait-for", channel, timeout=min(1.0, left))
            except TryAgain:
                continue
            if not woke.ok:
                time.sleep(min(0.25, max(0.0, deadline - time.monotonic())))

    def list_jobs(self) -> list[Job]:
        return jobs.jobs_tmux()

    def run_job(self, name: str, argv: list[str], *, env: dict[str, str],
                cwd: str) -> Job:
        return jobs.run_job_tmux(name, argv, env=env, cwd=cwd)

    def open_pane(self, number: int, pane_id: str) -> answer.TmuxPane:
        return answer.TmuxPane(number, pane_id)

    def pane_use(self, number: int, pane_id: str) -> PaneUse:
        result = tmux.attempt("display-message", "-p", "-t", pane_id,
                              "#{pane_id}\t#{pane_in_mode}\t#{window_activity}"
                              "\t#{session_attached}",
                              ";", "list-clients", "-t", session_target(number), "-F",
                              "#{client_activity}")
        lines = result.out.splitlines()
        parts = lines[0].split("\t") if lines else []
        if len(parts) != 4 or parts[0] != pane_id:
            if result.ok or tmux.no_server(result.err) or "can't find" in result.err:
                return PaneUse(number, None)
            raise TmuxError(f"tmux display-message failed (exit {result.code}): "
                            f"{result.err.strip() or 'no message'}")
        if not result.ok and not tmux.no_server(result.err):
            raise TmuxError(f"tmux list-clients failed (exit {result.code}): "
                            f"{result.err.strip() or 'no message'}")
        clients = [int(x) for x in (line.strip() for line in lines[1:]) if x.isdigit()]
        return PaneUse(number, pane_id, parts[1] not in ("", "0"),
                       int(parts[3]) if parts[3].isdigit() else 0,
                       float(max(clients)) if clients else None,
                       float(parts[2]) if parts[2].isdigit() else None)

    def health_row(self) -> Row:
        return health.check_tmux()

    def doctor_rows(self) -> Iterator[Row]:
        return doctor.tmux_rows()

    def run_server(self, argv: list[str]) -> int:
        return server.main_tmux(argv)


__all__ = ["TmuxBackend"]
