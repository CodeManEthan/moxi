"""memory's doctor checks: `rows()`, which the announcement's `DOCTOR` names.

- index: the current generation, its schema and tokenizer, which secrets `redact` stored
  its rows (`redact version N`), rows per tier, old sessions and first-read progress,
  a rebuild running, older generations left to remove and the sessions the last
  rebuild dropped and kept. `warn` with no index yet, when a live root holds the
  first read open, when a rebuild was killed
  before it finished and none has finished since, and while the redact version is below
  the installed secrets' (rows stored before may hold secrets today's `redact` catches,
  until `moxi memory reindex` redacts them again). It says how many rows record no
  writer, told apart: those stored before rows recorded one, which `moxi memory
  reindex` reads again (or a generation at schema 1 that memory's next write brings up
  to date); those of compressed Codex rollouts, which no reindex reads; and how many
  sessions wait on a folder that didn't answer, which each walk reads again. The chat's
  `search_memory` leaves out every row with no writer. It says when the generation was
  made before memory kept delivered messages, so holds none for the sessions it read
  until `moxi memory reindex`. An index that can't be read is a `fail`, fixed by `moxi
  memory reindex`; with old sessions off that command leaves an index that can't be read
  now, or that a newer memory wrote, as it is, so the row says why and what to do instead.
- ingest: each harness's last catch-up walk, the sources changed since it (behind, the
  same count as `moxi memory status`'s backlog), the compressed Codex rollouts memory
  can't read, and a request waiting for the writer lock. `warn` for a harness whose
  sessions are here and that memory leaves out because the sessions installed is too old
  to read it right (`ingest.reader_is_right`), with the fix that updates sessions. A request queued behind a
  running rebuild, or one younger than `WAITING_WARN`, is said and needs nothing; an
  older one is a `warn` whose fix is `moxi memory ingest`, since any child that takes
  and frees the lock starts it. A failed child's message is the core's record row
  `record ingest`, not this one.
- folders: each folder of each harness as the last run found it, from the index's
  `meta`, testing none itself. `warn` for one that didn't answer (since when and why:
  offline, failed during the run with its first error's path, or lists nothing with which
  fact holds), for an archive folder never listed whole, and for each folder walked before that sessions'
  config no longer names.
- sets: memory's redaction sets load in secrets. `fail` when one can't run: every child
  stops on it.
- export: each project of config `export.dirs` with its export folder, and the sets an
  export redacts with. `fail` when a set can't run (every export stops on it); `warn` for
  a project folder or an export folder that isn't there, for an export folder that is the
  project's own checkout or, with repo installed, isn't the top of a git clone with an
  `origin` to push to, when a push address of that origin reads with no credentials or is
  an address of the project's own repo, when a remote host could not be asked, when git
  can't say one of these (in its words), and when repo isn't installed (an export writes
  its files and the user commits and pushes them). The ask is repo's `reads_anonymously`,
  which stops at its own time limit, so the row makes no network call of its own. While
  the index came from an export (config `import.from`), the row says so: ingest is off.
  `off` with no project set and no import.
- start: turns' start plan for each harness memory reads that turns has a start for (the
  others are passed by), and memory's listener rows import. `ok` when each plan holds
  memory. With turns interface 20, memory can also be off `start.order`, which only
  sets the place of its start line and lists. With older turns, `warn` with the command
  to add memory to the list. `warn`
  when a plan skips memory for another reason, naming the harness and the plan's words,
  with `moxi install memory` as the fix for a listener registration that doesn't load or
  holds no start row; `fail` when a row doesn't import.
- sessions: rows in the session table, with an identity, settled, and with each launch
  kind. `warn` when memory's state store can't be opened or read.
- links: whether comms, the launcher and notes load, and what memory does without each.
  A link to a module that isn't installed is an `off` row of its own, `<m> link`, whose
  `needs` names the module; `links` keeps the links that load, fail to load, or reach an
  installed module without memory's interface, and is left out when none is left.
- retention: each harness's transcript retention, from sessions. `warn` where sessions
  warns.
- recall: the chat recall, off, or on with the reason none can start (`warn`). It is
  left out while memory's config can't be read.

No row names a Grok, Muse, Antigravity or Copilot that has no root on this machine and
nothing in the index (`status.left_out`).

No row writes anything: the index is opened to read, and the state store only when it
is there.
"""

from __future__ import annotations

from collections.abc import Iterator

from moxi.doctor import Row

MODULE = "memory"
CONFIG = "moxi config memory"
REINDEX = "moxi memory reindex"
#: The fix for a sessions too old to read a harness right.
UPDATE_SESSIONS = "moxi install sessions"
#: What a row says when every harness of config `harnesses` is left out of it.
NONE_HERE = "no session store of a configured harness on this machine"
#: A request waiting this many seconds for the writer lock, with no rebuild running, is
#: a `warn`: the child that held the lock didn't start it on its way out.
WAITING_WARN = 600.0


def rows() -> Iterator[Row]:
    """Every check's row."""
    from moxi.config import ConfigError

    from . import settings, status

    try:
        config = settings.read()
    except ConfigError as exc:
        yield Row(MODULE, "config", "fail", f"memory's config can't be read: {exc}", CONFIG)
        config = None
    harnesses = tuple(config["harnesses"]) if config else settings.HARNESSES
    absent = status.left_out(harnesses)
    harnesses = tuple(h for h in harnesses if h not in absent)
    checks = (("index", _index, ()), ("ingest", _ingest, (harnesses,)),
              ("folders", _roots_row, (harnesses,)), ("sets", _sets, (config,)),
              ("export", _export, (config,)),
              ("start", _start, (harnesses,)),
              ("sessions", _sessions, ()), ("links", _links, ()),
              ("retention", _retention, (harnesses,)),
              ("recall", _recall, (config,)))
    for name, check, args in checks:
        try:
            found = check(*args)
            yield from found if isinstance(found, list) else (found,)
        except Exception as exc:  # noqa: BLE001 - one broken check never hides the rest
            yield Row(MODULE, name, "fail", f"the check failed: {exc}")


def _plural(n: int, word: str) -> str:
    return f"{n} {word}{'' if n == 1 else 's'}"


# -- index ------------------------------------------------------------------------------

def _unreadable(exc: Exception) -> tuple[str, str | None]:
    """What to say of an index that `index.open_read` refused with `exc`, and its fix: not a
    rebuild where that would leave the index as it is (`old_sessions.IndexStays`)."""
    from moxi.config import ConfigError

    from . import index, old_sessions, settings
    from .clock import show

    if isinstance(exc, index.PointerUnreadable):
        return str(exc), None
    try:
        is_on = old_sessions.is_on(settings.read())
    except ConfigError:
        is_on = True
    if is_on:
        return str(exc), REINDEX
    stays = old_sessions.why_it_stays(exc)
    if stays is not None:
        return str(stays), old_sessions.UPDATE_LINE if stays.is_newer else None
    moment = old_sessions.read_moment()
    since = "memory was set up here" if moment is None else show(moment)
    return (f"{exc}. Old sessions are off, so what it held from before {since} goes with it; "  # noqa: MX7 -- since is clock.show
            f"{old_sessions.ENABLE_LINE} reads again what still has a file"), REINDEX


def _index() -> Row:
    import sqlite3

    from . import index, ingest, search, status
    from . import state as state_mod
    from .ingest import REPLACED_KEY

    scope = search.old_session_scope()
    try:
        reader = index.open_read()
    except index.IndexMissing:
        said, fix = search.missing_index(scope)
        return Row(MODULE, "index", "warn", f"no index yet. {said}", fix)
    except index.IndexUnreadable as exc:
        said, fix = _unreadable(exc)
        return Row(MODULE, "index", "fail", f"the index can't be read: {said}", fix)
    with reader as r:
        conn = r.conn
        tiers = conn.execute("SELECT count(*) FROM rows").fetchone()[0]
        tails = conn.execute("SELECT count(*) FROM tails").fetchone()[0]
        schema = index.meta_get(conn, "schema")
        tokenizer = index.meta_get(conn, "tokenizer")
        progress = search.filling(conn, scope=scope)
        dropped = index.meta_get(conn, "dropped")
        kept = index.meta_get(conn, "kept")
        replaced = index.meta_get(conn, REPLACED_KEY)
        stored = index.stored_redact_version(conn)
        delivered = index.keeps_delivered(conn)
        try:     # a state store that can't be read is the sessions row's to say
            alias = ("st" if r.attach_state("st") and state_mod.has_waiting(conn, "st")
                     else None)
        except sqlite3.DatabaseError:
            alias = None
        unwritten = ingest.writerless(conn, alias)
        waiting = state_mod.waiting_sessions(conn, alias) if alias else 0
        generation = r.generation
    parts = [f"generation {generation}", f"schema {schema}", f"tokenizer {tokenizer}",
             f"redact version {stored}", f"{tiers} messages and calls",
             f"{tails} result tails"]
    state = "ok"
    from .rows import redact_version

    now = redact_version()
    if stored < now:
        parts.append(f"rows stored under redact version {stored} may hold secrets that "
                     f"secrets' redact version {now} catches; run `{REINDEX}` once to "
                     "redact them again")
        state = "warn"
    if not delivered:
        parts.append(status.DELIVERED_BEHIND)
    if unwritten is None:
        parts.append("its rows record no writer until memory next writes to the index")
    else:
        if unwritten.fixable:
            parts.append(f"{_plural(unwritten.fixable, 'row')} stored before rows "
                         "recorded their writer, left out of the chat's search until "
                         f"`{REINDEX}`")
        if unwritten.compressed:
            parts.append(f"{_plural(unwritten.compressed, 'row')} of compressed Codex "
                         "rollouts, which sessions can't read: no reindex gives them a "
                         "writer, so the chat's search never finds them")
    if waiting:
        parts.append(f"{_plural(waiting, 'session')} waiting on a folder that didn't "
                     "answer: each walk reads them again until they read cleanly")
    running = index.rebuild_running()
    removal = status.removal_detail(scope, running)
    old_sessions = status.old_session_detail(scope, progress, removal)
    parts.append(f"old sessions: {old_sessions}")
    if running is not None:
        from .clock import show

        parts.append(f"a rebuild is running since {show(running.started)}"
                     if running.started else "a rebuild is running")
    older = [n for n in index.generations() if n != generation]
    if older:
        parts.append(f"{_plural(len(older), 'older generation')} left to remove")
    if dropped not in (None, "", 0, "0"):
        parts.append(f"the last rebuild dropped {dropped} sessions whose transcripts are "
                     "gone")
    if replaced is not None:
        parts.append(f"the last rebuild redacted again the rows stored under redact "
                     f"version {replaced}: it dropped no session, and kept what it couldn't "
                     f"read to its end of {kept or 0} sessions")
    elif kept not in (None, "", 0, "0"):
        parts.append(f"the last rebuild kept {kept} sessions it couldn't read, from folders "
                     "that didn't answer it or compressed rollouts")
    from . import state as store

    _, unfinished = store.peek()
    if unfinished is not None:
        from .clock import show

        parts.append(f"a rebuild started at {show(unfinished)} did not finish")
        state = "warn"
    fix = REINDEX if state == "warn" else None
    if scope.is_on is not False and progress is not None and progress.blocked:
        state = "warn"
    return Row(MODULE, "index", state, "; ".join(parts), fix)


# -- ingest -----------------------------------------------------------------------------

def _ingest(harnesses) -> Row:
    import os

    from moxi_sessions import api

    from . import index, ingest, search, status
    from .clock import show

    waiting, waiting_warn = _waiting()
    old = [h for h in harnesses if not ingest.reader_is_right(h) and status.has_root(h)]
    too_old = [f"{h}: not read, since the sessions installed doesn't offer interface "
               f"{ingest.WHOLE_READ[h]}; update sessions" for h in old]
    try:
        reader = index.open_read()
    except (index.IndexMissing, index.IndexUnreadable) as exc:
        is_missing = isinstance(exc, index.IndexMissing)
        if is_missing:
            fix = search.missing_index(search.old_session_scope())[1]
            said = "no index yet, so nothing is ingested"
        else:
            fix = _unreadable(exc)[1]
            said = "the index can't be read, as its row says"
        return Row(MODULE, "ingest", "warn", "; ".join([said, *too_old, *waiting]),
                   "; ".join([UPDATE_SESSIONS] * bool(old) + [fix] * bool(fix)) or None)
    with reader as r:
        walks = {h: index.meta_get(r.conn, f"last_walk.{h}") for h in harnesses}
        first_read_done = index.meta_get(r.conn, "first_read") == "1"
        compressed = ingest.not_read(r.conn)
        # the count `moxi memory status` shows as its backlog
        backlog = status.backlog(r.conn) or {}
    parts = []
    state = "ok"
    for harness, last in walks.items():
        if harness in old:
            continue
        root = api.root(harness)
        if not os.path.lexists(root):
            # a walk counts such a harness as read: it has nothing to read
            parts.append(f"{harness}: nothing to read, no root at {root}")
            continue
        if last is None:
            parts.append(f"{harness}: no walk yet")
            if first_read_done:
                state = "warn"
            continue
        behind = backlog.get(harness)
        said = (f"{_plural(behind, 'source')} changed since" if behind is not None
                else "its root can't be listed")
        parts.append(f"{harness}: last walk {show(float(last))}, {said}")
    if compressed:
        parts.append(f"{_plural(compressed, 'Codex session')} not read: Codex compressed "
                     "the rollout, which sessions can't read")
        state = "warn"
    parts += waiting
    if waiting_warn:
        state = "warn"
    fix = "moxi memory ingest" if state == "warn" else None
    if old:
        state, fix = "warn", "; ".join([UPDATE_SESSIONS, *([fix] if fix else [])])
    return Row(MODULE, "ingest", state, "; ".join([*too_old, *parts]) or NONE_HERE, fix)


#: The fix for an archive folder that didn't answer, or was never listed whole.
ANSWER_FIX = ("make it answer, or take it off sessions' config; its sessions then leave at "
              "the next `moxi memory reindex`")
#: The fix for a live root that didn't answer: it can't be taken off sessions' config.
LIVE_FIX = ("a live root answers again once a session lands there; to stop reading that "
            "harness, take it out of memory's `harnesses`")
#: The fix for an archive folder that lists nothing, though seen holding something.
EMPTIED_FIX = ("an archive folder emptied on purpose: take it off sessions' config, and its "
               "sessions leave at the next `moxi memory reindex`, unless old sessions are off")
#: The fix for a folder walked before that sessions' config no longer names.
REMOVED_FIX = "put it back in sessions' config, or let them go"


def _roots_row(harnesses) -> Row:
    """Each folder as the last run found it, from the index; tests no folder."""
    from . import roots, index, status

    try:
        with index.open_read() as reader:
            records = roots.read_all(reader.conn)
    except index.IndexMissing:
        return Row(MODULE, "folders", "off", "no index yet, so no folder has been walked")
    except index.IndexUnreadable:
        return Row(MODULE, "folders", "off", "the index can't be read, as its row says")
    records = status.against_config({h: records.get(h, []) for h in harnesses
                                     if h in records})
    lines = roots.lines(records)
    count = sum(len(recs) for recs in records.values())
    if not lines:
        if not count:
            return Row(MODULE, "folders", "ok", "no folders recorded yet")
        named = ", ".join(f"{h} {r.held_in} {r.path}"
                          for h, recs in sorted(records.items()) for r in recs)
        return Row(MODULE, "folders", "ok",
                   f"{_plural(count, 'folder')} answered the last run ({named})")
    fixes = []
    stuck = [r for recs in records.values() for r in recs
             if r.in_config and (not r.answered or (r.is_archive and not r.listed_whole)
                                 or r.missed_rebuild_at is not None)]
    if any(r.held_in == "archive" for r in stuck):
        fixes.append(ANSWER_FIX)
    if any(r.held_in == "live" for r in stuck):
        fixes.append(LIVE_FIX)
    if any(r.in_config and r.is_archive and not r.answered and r.why == roots.EMPTY
           for recs in records.values() for r in recs):
        fixes.append(EMPTIED_FIX)
    if any(not r.in_config for recs in records.values() for r in recs):
        fixes.append(f"for a folder no longer named: {REMOVED_FIX}")
    return Row(MODULE, "folders", "warn", "; ".join(lines), "; ".join(fixes) or None)


def _waiting(now: float | None = None) -> tuple[list[str], bool]:
    """The ingest row's words for a request waiting for the writer lock, and whether it
    is a `warn`."""
    import time

    from . import index, state
    from .clock import show

    request, _ = state.peek()
    if request is None:
        return [], False
    what = f"a {request.kind} request waiting since {show(request.asked)}"
    running = index.rebuild_running()
    if running is not None:
        return [f"{what}, queued behind the rebuild running since "
                f"{show(running.started) if running.started else 'a moment ago'}; "
                "it runs when that rebuild ends"], False
    now = time.time() if now is None else now
    if now - request.asked < WAITING_WARN:
        return [f"{what}, for the ingest holding the writer lock"], False
    return [f"{what}: no child has started it; any child that takes and frees the "
            "writer lock does"], True


# -- sets -------------------------------------------------------------------------------

def _sets(config) -> Row:
    import moxi_secrets

    if config is None:
        return Row(MODULE, "sets", "off", "memory's config can't be read", CONFIG)
    sets = tuple(config["redact.sets"])
    unknown = [s for s in sets if s not in moxi_secrets.SETS]
    if unknown:
        # Remove one unknown name; with no known name left, go back to the default sets.
        fix = ("moxi config unset memory redact.sets" if len(unknown) == len(sets) else
               f"moxi config set memory redact.sets --remove {unknown[0]}")
        known = ", ".join(moxi_secrets.SETS)
        return Row(MODULE, "sets", "fail", f"secrets has no set {', '.join(unknown)}; "
                   f"every ingest stops on it. Secrets' sets: {known}", fix)
    try:
        moxi_secrets.redact("memory doctor", sets)
    except moxi_secrets.SetUnavailable as exc:
        return Row(MODULE, "sets", "fail", f"a redaction set can't run: {exc}; every "
                   "ingest stops on it", "moxi doctor secrets")
    return Row(MODULE, "sets", "ok", f"{', '.join(sets)} load in secrets")


# -- export -----------------------------------------------------------------------------

def _export(config) -> Row:
    import os

    import moxi_secrets

    from . import export, importer, links

    if config is None:
        return Row(MODULE, "export", "off", "memory's config can't be read", CONFIG)
    source = importer.imported_from(config)
    dirs = dict(config["export.dirs"])
    if source is not None:
        return Row(MODULE, "export", "ok", f"the index came from the export in {source}; "
                   "memory reads no transcripts here while config import.from is set",
                   f"moxi config unset memory {importer.FROM_KEY}")
    if not dirs:
        return Row(MODULE, "export", "off", "no project has an export folder (config "
                   "export.dirs)")
    sets = tuple(config["export.sets"])
    try:
        moxi_secrets.redact("memory doctor", sets)
    except moxi_secrets.SetUnavailable as exc:
        return Row(MODULE, "export", "fail", f"an export set can't run: {exc}; every "
                   "export stops on it", "moxi doctor secrets")
    repo = links.repo()
    problems, parts = [], []
    for root, out_dir in sorted(dirs.items()):
        place = os.path.realpath(os.path.expanduser(out_dir))
        parts.append(f"{root} to {out_dir}")
        if not os.path.isdir(place):
            problems.append(f"{out_dir} isn't there: clone the project's private export "
                            "repo there")
            continue
        try:
            real_root = export.project_root(root)  # a linked worktree's main, as export's
        except export.Refused as exc:
            problems.append(str(exc))
            continue
        own, unread = export._own_checkout(place, real_root)
        if own:
            problems.append(export._own_checkout_refusal(out_dir))
        elif repo.ready and (problem := _clone_problem(out_dir, place)) is not None:
            problems.append(problem)
        else:
            reader = repo.api.reads_anonymously if repo.ready else None
            found = export._push_place(place, real_root, unread=unread, reader=reader)
            problems += [line for line in (found.refused, found.held, *found.unread) if line]
    text = f"{_plural(len(dirs), 'project')} ({'; '.join(parts)}), redacted with " \
           f"{', '.join(sets)}"
    if not repo.ready:
        problems.append(f"repo isn't linked ({repo.reason}): an export writes its files "
                        f"and you commit and push them ({export.REPO_INSTALL})")
    if problems:
        return Row(MODULE, "export", "warn", f"{text}; " + "; ".join(problems))
    return Row(MODULE, "export", "ok", text + "; each pushed through repo's committer")


def _clone_problem(out_dir: str, place: str) -> str | None:
    """Why export folder `out_dir`, resolved to `place`, is no git clone an export can push
    from, or what git couldn't say about it; None when it is one."""
    import os

    from moxi import git

    from . import export

    top = export.git_top(place)
    if not top.ok and top.state != git.NO_REPO:
        return (f"git can't say whether {out_dir} is the top of a git clone "
                f"({export._words(top)})")
    if not top.ok or os.path.realpath(top.line) != place:
        return f"{out_dir} isn't the top of a git clone"
    origin = git.run(place, "remote", "get-url", export.REMOTE)
    if origin.ok and origin.out.strip():
        return None
    if origin.ok or origin.code == 2:  # git's exit for a remote that isn't there
        return f"{out_dir} has no {export.REMOTE} remote to push to"
    return (f"git can't say whether {out_dir} has an {export.REMOTE} remote "
            f"({export._words(origin)})")


# -- start ------------------------------------------------------------------------------

ON_LIST = "moxi config set turns start.order --add memory"
REINSTALL = "moxi install memory"
#: The turns interface that asks unlisted start rows.
UNLISTED_START_INTERFACE = 20
#: turns' reason for a module with a start row that its list leaves out.
NOT_LISTED = "not on start.order"
#: turns' reasons that installing memory again mends: its listener registration.
MENDED_BY_INSTALL = ("its listener registration does not load", "registers no start row")


def _start(harnesses) -> Row:
    import importlib

    import moxi_turns
    from moxi import modules

    from .listeners import LISTENERS

    broken = []
    for row in LISTENERS:
        target = row[1]
        module, _, name = target.partition(":")
        try:
            getattr(importlib.import_module(module), name)
        except Exception as exc:  # noqa: BLE001 - a row that doesn't import is said
            broken.append(f"{target}: {exc}")
    if broken:
        return Row(MODULE, "start", "fail", "listener rows don't import: "
                   + "; ".join(broken), f"reinstall memory: {REINSTALL}")
    turns = modules.load("turns")
    asks_unlisted = UNLISTED_START_INTERFACE in turns.interfaces
    skipped, is_off_list = [], False
    for harness in harnesses:
        try:
            plan = moxi_turns.start_plan(harness)
        except ValueError:      # turns has no start for this harness
            continue
        if any(e.name == MODULE for e in plan.entries):
            continue
        said = [why for name, why in plan.skipped if name == MODULE]
        other = [why for why in said if NOT_LISTED not in why]
        if other:
            skipped.append(f"{harness} ({'; '.join(other)})")
        elif said or not asks_unlisted:
            is_off_list = True
            if not asks_unlisted:
                why = "; ".join(said) or NOT_LISTED
                skipped.append(f"{harness} ({why})")
    if skipped:
        words = ", ".join(skipped)
        fix = REINSTALL if any(known in words for known in MENDED_BY_INSTALL) else None
        if fix is None and is_off_list and not asks_unlisted:
            fix = ON_LIST
        return Row(MODULE, "start", "warn", "turns skips memory, so it adds no start line "
                   f"or lists for {words}", fix)
    place = (f"; {MODULE} is not on turns' start.order, which only sets their place"
             if is_off_list else "")
    return Row(MODULE, "start", "ok", "turns asks memory at each start for its start line "
               f"and lists{place}; {len(LISTENERS)} listener rows import")


# -- sessions ---------------------------------------------------------------------------

def _sessions() -> Row:
    import sqlite3

    from moxi.store import StoreError

    from . import state

    if not state.path().exists():
        return Row(MODULE, "sessions", "ok", "no session table yet: no session has "
                   "started or been read since install")
    try:
        conn = state.connect(timeout=2.0, create=False)
    except (StoreError, state.Late, sqlite3.DatabaseError) as exc:
        return Row(MODULE, "sessions", "warn", f"the session table can't be opened: {exc}")
    try:
        total, with_identity, settled = conn.execute(
            "SELECT count(*), count(identity), coalesce(sum(settled), 0) FROM sessions"
        ).fetchone()
        kinds = conn.execute("SELECT coalesce(kind, 'none'), count(*) FROM sessions "
                             "GROUP BY 1 ORDER BY 1").fetchall()
    except sqlite3.DatabaseError as exc:
        return Row(MODULE, "sessions", "warn", f"the session table can't be read: {exc}")
    finally:
        conn.close()
    by_kind = ", ".join(f"{kind} {n}" for kind, n in kinds) or "none"
    return Row(MODULE, "sessions", "ok", f"{_plural(total, 'session')}, "
               f"{with_identity} with an identity, {settled} settled; kinds: {by_kind}")


# -- links ------------------------------------------------------------------------------

_WITHOUT = {
    "comms": "no identities: no agent list, and the project list names harnesses",
    "launcher": "no launch kinds: every session is searched by default and may be listed",
    "notes": "a recall reads past sessions only, no notes",
}


def _links() -> list[Row]:
    from . import links

    parts = []
    absent = []
    state = "ok"
    for name, link in (("comms", links.comms()), ("launcher", links.launcher()),
                       ("notes", links.notes())):
        if link.ready:
            parts.append(f"{name} loads")
        elif link.state == links.FAILING:
            parts.append(f"{name} fails to load ({link.reason}): {_WITHOUT[name]}")
            state = "warn"
        elif links.NO_INTERFACE in link.reason:
            parts.append(f"{name} not linked ({link.reason}): {_WITHOUT[name]}")
        else:
            # The module isn't installed: a row of its own that names it.
            absent.append(Row(MODULE, f"{name} link", "off",
                              f"{name} not linked ({link.reason}): {_WITHOUT[name]}",
                              needs=name))
    found = [Row(MODULE, "links", state, "; ".join(parts))] if parts else []
    return found + absent


# -- retention --------------------------------------------------------------------------

def _retention(harnesses) -> Row:
    from moxi_sessions import api

    items = [item for item in api.retention() if item.harness in harnesses]
    warn = any(item.warn for item in items)
    return Row(MODULE, "retention", "warn" if warn else "ok",
               "; ".join(item.brief for item in items) or NONE_HERE,
               "moxi doctor sessions" if warn else None)


# -- the chat recall ----------------------------------------------------------------------

CHAT_ON = "moxi config set memory recall.chat.enabled true"


def _recall(config) -> list[Row]:
    """The chat recall's row: off, or on with the reason none can start (its start
    checks, as the connector's `recall` tool asks them), which warns. None while
    memory's config can't be read."""
    from . import recall_chat

    if config is None:
        return []
    if not config["recall.chat.enabled"]:
        return [Row(MODULE, "recall", "ok", f"the chat recall is off ({CHAT_ON} turns it on)")]
    skip = recall_chat.why_not(config)
    if skip is not None:
        return [Row(MODULE, "recall", "warn",
                    f"the chat recall is on, but none can start: {skip.reason}"
                    f"{f' ({skip.detail})' if skip.detail else ''}")]
    return [Row(MODULE, "recall", "ok",
                f"the chat recall is on, as the launcher's {recall_chat.PRESET} child preset")]


__all__ = ["rows"]
