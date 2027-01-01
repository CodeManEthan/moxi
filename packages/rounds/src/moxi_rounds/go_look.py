"""Follow the design step of rounds whose go is on record."""

from __future__ import annotations

import sys
import time

from moxi import files

from . import folders, going, index, log, paths, queue_read, standing, write
from . import settings as own
from . import state as states
from .errors import Locked, RoundsError, UnfencedTest

EVERY_S = 60
ACTOR = "go-look"


def _say(text: str) -> None:
    print(text, file=sys.stderr)


def look(*, settings=None, env=None, say=None, now_s: float | None = None) -> None:
    """Run at most once a minute, across all the callers that wake it."""
    say = say or _say
    try:
        with files.lock(paths.locks_dir(env) / "go-look.lock", timeout_s=0):
            now_s = time.time() if now_s is None else now_s
            last = paths.state_dir(env) / "go-look.at"
            try:
                elapsed_s = now_s - float(last.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                elapsed_s = EVERY_S
            if 0 <= elapsed_s < EVERY_S:
                return
            files.atomic_write(last, str(now_s))
            settings = own.load() if settings is None else settings
            _pass(settings, env, say, log.stamp(now_s))
    except files.LockTimeout:
        return
    except UnfencedTest:
        raise
    except Exception as exc:  # noqa: BLE001 -- a wake-up must not fail its caller
        say(f"go: the look stopped ({type(exc).__name__}: {exc})")


def _pass(settings, env, say, now: str) -> None:
    homes, _ = folders.homes(settings)
    access = None
    for home in homes:
        for row in index.glance(home.project, home.rounds_dir, whole=lambda _: False, env=env):
            if row.status != states.OPEN:
                continue
            try:
                state = states.fold(log.read_round(log.round_log(row.log_dir)))
                if not standing.follows(state):
                    continue
                if access is None:
                    access = going.queue_access()
                read = queue_read.read(state.started["at"], launches=True)
                work = standing.work_of(state, row.name, row.log_dir, read, settings=settings,
                                        now=now, access=access)
                if work.kind == "unasked":
                    _ask(row, settings, env, now, access)
            except Locked:
                continue
            except (RoundsError, OSError, ValueError, KeyError) as exc:
                say(f"{row.name}: the go could not be followed ({exc})")


def _ask(row, settings, env, now: str, access: going.Queue) -> None:
    where = write.Where(row.project, row.log_dir.parent, row.slug)

    def entries(view, _):
        state = view.state
        if not standing.follows(state):
            return None
        read = queue_read.read(state.started["at"], launches=True)
        work = standing.work_of(state, row.name, row.log_dir, read, settings=settings,
                                now=now, access=access)
        if work.kind != "unasked":
            return None
        brief = going.brief_for(state, row.name, row.log_dir, going.DESIGN,
                                fresh=False, register=view.project_state)
        asked = going.last_try(state, going.DESIGN)
        return [going.worker_mark(state, going.DESIGN, brief=brief),
                going.tried(going.DESIGN, "queue", number=1, said=asked.get("said"))]

    write.record(where, by=ACTOR, event=entries, wait_s=0, at=now, env=env)
