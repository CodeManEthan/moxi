"""The handlers of rounds' page, the gather that makes the board, and its cache.

**One gather** makes the board's value (`gather`), under one lock, in this order: it
takes the token; reads the open builds once (`open_builds.read`), and nothing else in
that gather reads them again; reads each project's listing once, with no git; keeps
each open round's row or makes it again (the round's show, `seen` read with
that one reading of the open builds, `steps.of` once, the groups without any step's
lines); keeps each open build's git state from this gather's reading for the records;
makes the strip; makes what waits on the operator and the closed rounds from the
listing, with no git; works out what each session and lead works on (`work`,
`session_work.work`) from each open round's work, kept beside its part, the workers of
every round read and the queue of each queue repo with an open build, each read once
(see The queues, below); works out from the same rounds' work what each started build and
unfinished design is doing and where it stands (`doing`, `right_now.doing`); makes what
of what waits the summary counts (`counted`, `listing.counted_rows`); and works out each project's usual building time (`usual`, by
repo, `usual_time.usual`) from the span items of every round the listing gives, open,
closed or dropped, so no log is folded for it, and a round whose log can't be read
gives none. A repo with too few build times and an open build still with its builder
gets the guess (`usual_time.guessed`) from the count of files at its target's head, as
this gather's reading of that build gives the head: one git read per commit while it is
the head (`gitreads.Git.file_count`). A build that couldn't be read, or a count
git fails, gives no guess, and the gather goes on. It takes the usual usage of the repos
of the board's stages, of its open builds and of the landed ones the page shows (among
the builds last acted on, and each open round's stages) from the board's asker of usage
(`page_usage.Asker`) at once, which asks usage in a thread of its own and never makes
the gather wait; a newer answer gathers the board again. Nothing is written: not a log,
not the index.

**The token** (`Token`) is the stat (size, `mtime_ns`) of every round's log, every
project's log, every round's `design.md` and rounds' config file, the listing of each
rounds folder, and each round's status: whether a gather runs. Each file is stat'ed
before it is read, so an append between the two is caught at the next tick, never filed
under the new token. A round's status is read again only when its log's stat changed.

**A round's row** (`kept_rows.Row`) is kept, with no log or fold of it, while every
answer its making used is as it was (`kept_rows.Asked`): each file it read or looked
for, each folder it listed, its project's home and root, each other round it asked
was closed, its open builds as the gather read them, its operator's items, and on a
git pass what git, the modules' settings and the timers answered. What needs every row
(what the listing gives a round, the board's columns and the builds' workers) is laid
over each row at the end of every gather (`kept_rows.Row.handed`), with no log read. An
open round's work (`session_work.of_part`) is made with its row and kept
with it; a round whose row can't be made has a row of its own in `unreadable`, and the
gather goes on. Git can change with no file written, so every `GIT_PASS_S` seconds a
gather runs whatever the token says (the git pass). A round's part and its fold go once
its row is made (`needs.let_go`), so a gather holds a few rounds whole and never all of
them; another round that cites it reads the little that is kept of it (`needs.cited`).
What needs and citations read of a round stays from one gather to the next while its log
is unchanged and a row names it (`needs.Kept`), so a row made again reads its own log and
none of the rounds it cites.

**When a gather runs.** One gather runs at a time, in a thread of its own that the
server's end doesn't wait for, and every asker shares it. Whoever wants the value, the
poller or a route, takes the token: when it matches the last gather's and the git pass is
not due, the last value answers and nothing is gathered. Else it waits for a gather that
holds what its token says: the running one only when that gather's own token is the
same, else the one that follows it at once and takes the token again as it starts. The
stream's first call starts the poller, which every `PERIOD_S` seconds takes the token and
starts a gather only when none runs and the token changed, the git pass is due or no
board has been made. The poller survives every exception, logged once per class, and
never holds the server's idle exit.

**The topic** (`TOPIC`) carries no board: only its `mark`, `<start>.<n>`, where `start`
is a random word made with the board and `n` counts the boards that differ (the value
without `read_at`); `read_at`, when the files were last read; and `reading`, null, or
`{done, of}` while the first board is read, published at most every `READING_EVERY_S`
seconds. Each finished gather publishes it, so a gather that changed nothing moves
`read_at` alone.

**The board route** (`Board.answer`) waits up to `ANSWER_WITHIN_S` seconds for a gather
that holds what its request's token says, with at most `WAITING_MAX` requests waiting at
once and no worker thread held by one. Not done by then, or with that many waiting, it
gives the last whole board with `behind` true and its own `read_at`, whatever its age;
before the first whole board it gives `mark` and `reading` and no board keys, with
`so_far` once what every row shares is read, and gives them as soon as one row is made,
though no sooner than `FIRST_ROWS_AFTER_S` seconds after it was asked. So a board that
is read by then comes whole, and an asker that asks again at once is slowed. A gather that fails gives every waiting
request the board in `state` `error`, and the next request starts a new one.

**The first rows.** While no board is whole, the gather reads first what every row
shares: the projects, what waits on the operator, the closed rounds and every queue
repo's notices (its file kept from then, and let go at the gather's end when the repo
has no open build). Then it makes the open rounds' rows, those holding the operator's items
first, most items first, then the rest, newest log first, with the open builds read
beside them (`at_once.Beside`); a round whose summary holds a build waits for that
reading (`at_once.each`'s `after`). Each row made goes to the first rows
(`_FirstRows`), and an ask is given all those made when it is answered, under the
columns and workers of the rows made so far and with no counts, stalls or holds. The whole board is put in the listing's order.

**The strip** is the `board.STRIP_SIZE` builds last acted on, open rounds and closed. A
closed round is read only while its log was written at or after the oldest act of the
strip found so far, newest log first: every event of a log is at or before its last
write, so a round not read could not have put an act in.

**The queues.** The board keeps the queue file of each queue repo with an open build
(`queue_file.kept`) from the first gather that reads it until a gather finds the repo
with no open build or the board is closed (`Board.close`), so a gather parses only the
lines appended to the file since the last one. The reader parses the whole file again
when it was replaced or cut short, reads no member while it is not there, and leaves a
last line with no line end until its line end is written. The page server closes `BOARD`
at exit; a close that meets a running gather leaves the files to that gather's end.

**The record route** answers from the last gather's rows and never gathers: the
round's part is made when asked from its log and its row's `seen`, so git is not asked
again, and kept under that row (`Keep`): `RECORDS_MAX` rounds at most, closed ones
too, each let go `RECORDS_FOR_S` seconds after its last use. Before the first whole
board it answers `reading`. A gather replaces the rows whole when it finishes, so a
record never waits on one in flight. **The name route** answers from the last whole
board, waiting for a newer one as the board route does, and before the first whole
board at once in `state` `error`. It makes no part and reads no log of an open round:
each row keeps what the name read needs of its round (`by_name.facts`), and a closed
round that ended in the span gives its facts from its log alone, kept under the log's
stat and its project's lead until its folder is gone.
**The step** a round is at is the one `next` reads, with git and its design read. On a
round whose `design.md` changed since its version was frozen, `moxi rounds list` keeps
the step its log alone gives; the board follows `next`, as its here marks and its
group do.

Free text is cut to `TEXT_MAX_CHARS`, and a question's passage to `PASSAGE_MAX_CHARS`,
before a value leaves a handler, so one huge question can't break an answer.

**The acts** (`answers`) run `pageacts` off the server's event loop, with the one store
of receipts this server process keeps (`RECEIPTS`) and comms' API as `comms_api` gives
it: an act posted twice with one act id runs once while the process lives, and the
round's log guards it after a restart.

Like `page`, this module reaches loopback only through `moxi.modules.load`.
"""

from __future__ import annotations

import asyncio
import atexit
import contextlib
import dataclasses
import functools
import hashlib
import json
import logging
import os
import secrets
import threading
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from moxi import aio, modules, times

from . import at_once, board, by_name, checking, corrections, folders, gitreads, index
from . import build_times, kept_rows
from . import listing, log, needs, notices, queue_file, telling
from . import open_builds, page_usage, pageacts, paths, questions, showing, waits, workers
from . import usual_time
from . import ci_times, lander, right_now, session_work
from . import tracing
from . import settings as own
from . import state as states
from .errors import RoundsError, UnfencedTest

_ui = modules.load("ui", interface=3)
if not _ui.ok:
    raise ImportError(f"rounds' page needs the ui module: {_ui.reason}")
lb = _ui.api.loopback

#: Seconds between the poller's ticks.
PERIOD_S = 5.0
#: Seconds between git passes: a part fed by git lags git by at most this.
GIT_PASS_S = 60.0
TOPIC = "rounds"
#: Seconds the board route waits for a board that holds what its request's token says.
ANSWER_WITHIN_S = 3.0
#: The least seconds the board route waits, while no board is whole, before it gives the
#: rows read so far: a board that is whole by then is given whole.
FIRST_ROWS_AFTER_S = 1.0
#: How many requests wait for a gather at once; one more is answered at once.
WAITING_MAX = 16
#: The least seconds between two publications of the first reading's count.
READING_EVERY_S = 2.0
#: The name route's detail before the first whole board.
STILL_READING = "rounds is still reading its rounds"
#: The longest free text a value carries; longer text is cut, ending in `…`.
TEXT_MAX_CHARS = 2000
#: The longest passage of a question's design a record carries.
PASSAGE_MAX_CHARS = 4000
#: How many whole rounds the records keep at most (`Keep`).
RECORDS_MAX = 8
#: The seconds a whole round for the records is kept after its last use.
RECORDS_FOR_S = 60.0

_logger = logging.getLogger("moxi.rounds.page")

_logged: set = set()
_logged_lock = threading.Lock()


def _log_once(err: BaseException, what: str) -> None:
    with _logged_lock:
        first = type(err) not in _logged
        _logged.add(type(err))
    if first:
        _logger.error("%s (%s)", what, type(err).__name__, exc_info=err)


# -- the token ---------------------------------------------------------------------------

Stat = tuple[int, int] | None


def _stat(path: Path) -> Stat:
    try:
        found = os.stat(path)
    except OSError:
        return None
    return (found.st_size, found.st_mtime_ns)


def _listed(rounds_dir: Path) -> tuple[str, ...]:
    try:
        return tuple(sorted(os.listdir(rounds_dir)))
    except OSError:
        return ()


@dataclass(frozen=True)
class Token:
    """What the board was made from, read without reading a log through: `stats`, by
    path, of every file the gather reads; `listings`, each rounds folder's entries;
    `statuses`, each round's status by its name folded to one case; `config`, the config
    file's path. `settings`, `homes` and `unplaced` ride along and are not compared."""

    stats: tuple[tuple[str, Stat], ...]
    listings: tuple[tuple[str, tuple[str, ...]], ...]
    statuses: tuple[tuple[str, str | None], ...]
    config: str
    settings: Any = field(default=None, compare=False)
    homes: tuple = field(default=(), compare=False)
    unplaced: tuple = field(default=(), compare=False)

    def stat(self, path: Path | str) -> Stat:
        return dict(self.stats).get(str(path))

    def on_closed(self) -> Callable[[str], bool]:
        """Whether a round, by name, is closed, as the statuses say."""
        statuses = dict(self.statuses)
        return lambda name: statuses.get(str(name).casefold()) == states.CLOSED


class _Memo:
    """What taking the token reads, kept under the stat it was read at."""

    def __init__(self):
        self.lock = threading.Lock()
        self.settings: tuple[Stat, Any] | None = None
        self.statuses: dict[str, tuple[Stat, str | None]] = {}


def take_token(memo: _Memo) -> Token:
    """The token as the files stand now. Raises what finding the rounds folders
    raises."""
    config = paths.LAYOUT.config_file()
    with memo.lock:
        config_stat = _stat(config)
        if memo.settings is None or memo.settings[0] != config_stat:
            memo.settings = (config_stat, own.load())
        settings = memo.settings[1]
        homes, unresolved = folders.homes(settings)
        notice_record = notices.record_file()
        queue_root = queue_file.queue_dir("placeholder").parent
        stats: list[tuple[str, Stat]] = [(str(config), config_stat),
                                        (str(notice_record), _stat(notice_record))]
        listings, statuses = [(str(queue_root), _listed(queue_root))], []
        for entry in sorted(queue_root.iterdir(), key=lambda path: path.name) \
                if queue_root.is_dir() else ():
            if entry.is_dir():
                path = queue_file.queue_file(entry.name)
                stats.append((str(path), _stat(path)))
        for home in homes:
            listings.append((str(home.rounds_dir), _listed(home.rounds_dir)))
            stats.append((str(log.project_log(home.rounds_dir)),
                          _stat(log.project_log(home.rounds_dir))))
            for slug in folders.slugs(home.rounds_dir):
                round_dir = home.round_dir(slug)
                own_log = log.round_log(round_dir)
                stat = _stat(own_log)
                stats += [(str(own_log), stat),
                          (str(round_dir / "design.md"), _stat(round_dir / "design.md"))]
                name = f"{home.project}/{slug}"
                kept = memo.statuses.get(str(own_log))
                if kept is None or kept[0] != stat:
                    kept = (stat, _status(home, slug))
                    memo.statuses[str(own_log)] = kept
                statuses.append((name.casefold(), kept[1]))
    return Token(tuple(stats), tuple(listings), tuple(sorted(statuses)), str(config),
                 settings=settings, homes=tuple(homes), unplaced=tuple(unresolved))


def _status(home: folders.Home, slug: str) -> str | None:
    try:
        return index.read(home.project, home.rounds_dir, slug).status
    except RoundsError:
        return None


# -- the shared state --------------------------------------------------------------------

@dataclass(frozen=True)
class Closed:
    """A closed round the strip read, with no log or fold of it: the key it was read
    under (its log's stat and the config file's), its strip entries
    (`board.strip_entries`), its history cut to what the workers read (`claims`), what
    was read of its builds (`seen`) and its build events of the last day (`day`,
    `board.day_acts`)."""

    key: tuple
    acts: tuple
    claims: tuple
    seen: Mapping
    day: tuple = ()


@dataclass(frozen=True)
class Held:
    """What the records answer from, replaced whole by each gather: the open rounds'
    kept rows and the closed ones the strip read, by name (`kept_rows.Row`, `Closed`),
    with `on_closed` as the gather read it; each open build's git state as
    the gather read it, by round and then stage; what waits on the operator as the value
    has it; the round folders, by name; the settings; and the builds' workers as every
    round read together gives them."""

    rows: Mapping[str, Any] = field(default_factory=dict)
    on_closed: Callable[[str], bool] | None = None
    reading: Mapping[str, Mapping[str, open_builds.OpenBuild]] = field(
        default_factory=dict)
    waiting: Mapping = field(default_factory=dict)
    round_dirs: Mapping[str, Path] = field(default_factory=dict)
    settings: Any = None
    rev: Mapping[str, str] = field(default_factory=dict)
    known: workers.Workers | None = None


class Keep:
    """The whole rounds the records are made from, closed ones too, by round: each under
    the key it was made for, `RECORDS_MAX` at most, the one used longest ago let go
    first, and each let go `RECORDS_FOR_S` seconds after its last use. A key is the
    round's kept row, compared by identity, or a tuple, compared by value."""

    def __init__(self, clock: Callable[[], float]):
        self.clock = clock
        self.lock = threading.Lock()
        self.kept: dict[str, tuple[Any, Any, float]] = {}

    def get(self, name: str, key: Any, make: Callable[[], Any]) -> Any:
        """The round `name`'s value kept under `key`, else `make()`'s, kept when it is
        not None."""
        now = self.clock()
        with self.lock:
            self._prune(now)
            found = self.kept.pop(name, None)
            if found is not None and _same_key(found[0], key):
                self.kept[name] = (key, found[1], now)
                return found[1]
        made = make()
        if made is None:
            return None
        with self.lock:
            self.kept.pop(name, None)
            self.kept[name] = (key, made, self.clock())
            while len(self.kept) > RECORDS_MAX:
                self.kept.pop(next(iter(self.kept)))
        return made

    def prune(self) -> None:
        """Let go of each round not used for `RECORDS_FOR_S` seconds."""
        with self.lock:
            self._prune(self.clock())

    def _prune(self, now: float) -> None:
        for name in [name for name, (_key, _value, used) in self.kept.items()
                     if now - used >= RECORDS_FOR_S]:
            del self.kept[name]

    def __len__(self) -> int:
        with self.lock:
            return len(self.kept)


def _same_key(one: Any, other: Any) -> bool:
    return one is other or (isinstance(one, tuple) and isinstance(other, tuple)
                            and one == other)


class _Run:
    """One gather and the askers that wait for it: its token and whether it is a git
    pass, both set as it starts; whether it is done, its value or the exception that
    must reach its askers; and the futures of the askers waiting on an event loop."""

    def __init__(self, token: Token | None = None, *, git_pass: bool = False):
        self.token = token
        self.git_pass = git_pass
        self.lock = threading.Lock()
        self.done = threading.Event()
        self.value: dict | None = None
        self.error: BaseException | None = None
        self.waiters: list[tuple[asyncio.AbstractEventLoop, asyncio.Future]] = []

    def future(self, loop: asyncio.AbstractEventLoop) -> asyncio.Future:
        """A future on `loop` that is done when this gather is."""
        made = loop.create_future()
        with self.lock:
            if not self.done.is_set():
                self.waiters.append((loop, made))
                return made
        made.set_result(None)
        return made

    def finish(self, value: dict | None, error: BaseException | None = None) -> None:
        with self.lock:
            self.value, self.error = value, error
            self.done.set()
            waiters, self.waiters = self.waiters, []
        _wake(waiters)


def _wake(waiters: list[tuple[asyncio.AbstractEventLoop, asyncio.Future]]) -> None:
    """Settle each waiting asker's future, from any thread."""
    for loop, made in waiters:
        with contextlib.suppress(RuntimeError):  # that asker's loop has closed
            loop.call_soon_threadsafe(_settle, made)


def _settle(made: asyncio.Future) -> None:
    if not made.done():
        made.set_result(None)


class _FirstRows:
    """What the first gather has read so far, for the board route's `so_far` while no
    board is whole: what every row shares, whole (`shared`: the day, what waits on the
    operator and what of it is counted, the closed rounds and the queue notices), and
    each open round's row made so far (`rows`). `value` lays them under the columns and
    workers of them all, once for each number of rows."""

    def __init__(self, shared: dict):
        self.shared = shared
        self.rows: dict[str, kept_rows.Row] = {}
        self.lock = threading.Lock()
        self.laid: tuple[int, dict] | None = None

    def value(self) -> dict:
        with self.lock:
            rows = dict(self.rows)
            if self.laid is None or self.laid[0] != len(rows):
                columns = board.columns([one.steps for one in rows.values()]) \
                    if rows else []
                known = workers.read({name: one.claims for name, one in rows.items()})
                self.laid = (len(rows), cut({
                    **self.shared, "columns": columns, "rounds": board.ordered(
                        one.handed(columns, known).value for one in rows.values())}))
            return self.laid[1]


class Board:
    """The board's one shared place: the lock every gather runs under, the last token,
    value and git pass, the kept rows, what the records answer from, and the queue
    files it keeps (`close` lets go of them)."""

    def __init__(self, *, clock: Callable[[], float] = time.monotonic):
        self.lock = threading.Lock()
        self.clock = clock
        self.memo = _Memo()
        self.token: Token | None = None
        self.value: dict | None = None
        self.git_at: float | None = None
        self.rows: dict[str, kept_rows.Row] = {}
        self.closed: dict[str, Closed] = {}
        #: What the rows' needs and citations read of other rounds (`needs.Kept`).
        self.cited = needs.Kept()
        self.held = Held()
        #: The whole rounds the records were made from (`Keep`).
        self.records = Keep(clock)
        #: Each closed round's facts for the name read (`by_name.facts`), by round, under
        #: its log's stat and its project's lead; dropped when its folder is gone.
        self.ended: dict[str, tuple[tuple, by_name.Facts]] = {}
        self.ended_lock = threading.Lock()
        #: How many gathers have run: a poller that published an older one asks again.
        self.gathers = 0
        #: The queue files this board keeps (`queue_file.kept`), each held open by its
        #: stack, by the file's path.
        self.queues: dict[str, contextlib.ExitStack] = {}
        #: The mark's random word, so a mark of another board is never one of this.
        self.start = secrets.token_hex(4)
        #: How many boards that differ this board has made, and the last one's digest.
        self.n = 0
        self.digest: str | None = None
        #: The first reading's count, `{done, of}`, while no board has been made.
        self.reading: dict | None = None
        self.reading_at: float | None = None
        #: Held while the count moves and is told, so it is never told going back.
        self.counting = threading.Lock()
        #: What the first gather has read so far (`_FirstRows`), while it runs.
        self.first: _FirstRows | None = None
        #: The askers waiting for the first gather's first row, under `state`.
        self.row_waiters: list[tuple[asyncio.AbstractEventLoop, asyncio.Future]] = []
        #: The topic's last value, and where it is published (`_Feed` sets it).
        self.topic: dict | None = None
        self.publish: Callable[[dict], None] | None = None
        #: The running gather, the one that follows it, and the askers waiting now.
        self.state = threading.Lock()
        self.run: _Run | None = None
        self.next_run: _Run | None = None
        self.waiting = 0
        self.closing = False
        #: The usual usage asked of usage beside the gathers (`page_usage.Asker`).
        self.usage_asker = page_usage.Asker(on_new=self._usage_moved)

    def _usage_moved(self) -> None:
        """A usage answer differs from the board's: the next ask gathers again."""
        with self.state:
            self.token = None

    def close(self) -> None:
        """Let go of every queue file this board keeps. A later gather keeps them
        again. A close that meets a running gather doesn't wait for it: that gather lets
        go of them as it ends."""
        if not self.lock.acquire(blocking=False):
            self.closing = True
            return
        try:
            self._let_go(set())
        finally:
            self.lock.release()

    def _let_go(self, keep: set[str]) -> None:
        """Let go of each queue file this board keeps whose path is not in `keep`."""
        for path in [path for path in self.queues if path not in keep]:
            self.queues.pop(path).close()

    def _members(self, settings, held: list[session_work.RoundWork],
                 queues: dict[str, queue_file.Queue | None]) -> dict[str, set]:
        """The `(round, stage)` of each member of each queue repo's queue
        (`lander.queue_repos`), each queue read once, in its short form, only for a repo
        with an open build in `held`, through the file this board keeps of it
        (`queue_file.kept` with `short`); the files of the other repos are let go. Each
        queue read is put in `queues` by repo, for the notices; one this gather has
        read through its kept file already is not read again. A queue that can't be
        read, or holds a line that is no event, gives none and is None there."""
        wanted = {one.build.repo for work in held for one in work.builds}
        keep = self._kept_queues(settings, wanted, queues)
        found: dict[str, set] = {}
        for repo in lander.queue_repos(settings):
            if repo not in wanted or queues.get(repo) is None:
                continue
            try:
                found[repo] = {one.key for one in queues[repo].queued()}
            except UnfencedTest:
                raise
            except Exception as exc:  # noqa: BLE001 - its builds go by their verdicts
                _log_once(exc, "reading a queue for the session facts failed")
        self._let_go(keep)
        return found

    def _kept_queues(self, settings, wanted: set[str],
                     queues: dict[str, queue_file.Queue | None]) -> set[str]:
        """Each queue repo's queue (`lander.queue_repos`) of `wanted` read into `queues`
        in its short form through the file this board keeps of it, kept from now on; a
        queue `queues` holds already from its kept file is not read again. The paths of
        those files; a queue that can't be read is None in `queues`."""
        keep: set[str] = set()
        for repo in lander.queue_repos(settings):
            if repo not in wanted:
                continue
            try:
                path = str(queue_file.queue_file(repo))
                keep.add(path)
                if path in self.queues and repo in queues:
                    continue
                if path not in self.queues:
                    stack = contextlib.ExitStack()
                    stack.enter_context(queue_file.kept(repo, short=True))
                    self.queues[path] = stack
                queues[repo] = queue_file.read(repo, short=True)
            except UnfencedTest:
                raise
            except Exception as exc:  # noqa: BLE001 - its builds go by their verdicts
                _log_once(exc, "reading a queue for the session facts failed")
                queues[repo] = None
        return keep

    def _git_due(self) -> bool:
        return self.git_at is None or self.clock() - self.git_at >= GIT_PASS_S

    def mark(self) -> str:
        """This board's mark now: its random word and how many boards that differ it
        has made."""
        return f"{self.start}.{self.n}"

    def current(self) -> dict:
        """The board's value: the last one, when the token is as it was and the git
        pass is not due; else the value of a gather that holds what the token says,
        waited for however long it takes. Never raises but what a test's fence raises: a
        failure of the reads every row needs is a value in `state` `error`."""
        run = self._wanted()
        if run is None:
            return self.value
        run.done.wait()
        if run.error is not None:
            raise run.error
        return run.value

    async def answer(self) -> dict:
        """The board route's value: as `current`'s, but waited for at most
        `ANSWER_WITHIN_S` seconds, taking the token included, with at most `WAITING_MAX`
        askers waiting for a gather at once, which holds no worker thread. Not in time,
        the last whole board with `behind` true; before the first, `mark` and `reading`,
        with the rows read so far, given as soon as there is one but no sooner than
        `FIRST_ROWS_AFTER_S` seconds after the ask. A token not taken in time is still
        taken, and the gather it asks for starts, for the next asker."""
        loop = asyncio.get_running_loop()
        ends = loop.time() + ANSWER_WITHIN_S
        rows = None if self.value is not None else loop.create_task(self._row_made())

        async def came(what: asyncio.Future) -> bool:
            """Whether `what` came before the first rows and the end of the wait."""
            await asyncio.wait({what} if rows is None else {what, rows},
                               timeout=max(0.0, ends - loop.time()),
                               return_when=asyncio.FIRST_COMPLETED)
            return what.done()

        try:
            wanted = asyncio.ensure_future(aio.offload(self._wanted))
            if not await came(wanted):
                return await self._not_yet()
            run = wanted.result()
            if run is None:
                return self._given(self.value)
            with self.state:
                full = self.waiting >= WAITING_MAX
                if not full:
                    self.waiting += 1
            if full:
                return await self._not_yet()
            try:
                if not await came(run.future(loop)):
                    return await self._not_yet()
            finally:
                with self.state:
                    self.waiting -= 1
            if run.error is not None:
                raise run.error
            return self._given(run.value)
        finally:
            if rows is not None:
                rows.cancel()

    async def _row_made(self) -> None:
        """Ends once the first gather has made a row, and no sooner than
        `FIRST_ROWS_AFTER_S` seconds from now."""
        loop = asyncio.get_running_loop()
        entry = (loop, loop.create_future())
        with self.state:
            if self.first is not None and self.first.rows:
                entry[1].set_result(None)
            else:
                self.row_waiters.append(entry)
        try:
            await asyncio.sleep(FIRST_ROWS_AFTER_S)
            await entry[1]
        finally:
            with self.state:
                if entry in self.row_waiters:
                    self.row_waiters.remove(entry)

    def kick(self) -> None:
        """Starts a gather, waiting for none, when none runs and one is due: the token
        changed, the git pass is due or no board has been made."""
        if self.run is None and self.due():
            self._wanted()

    def _given(self, value: dict, *, behind: bool = False) -> dict:
        return {**value, "behind": behind, "reading": None}

    async def _not_yet(self) -> dict:
        value = self.value
        if value is not None:
            return self._given(value, behind=True)
        made = {"mark": self.mark(), "behind": False,
                "reading": dict(self.reading or {"done": 0, "of": 0})}
        first = self.first
        if first is not None:
            # In a thread: laying some hundred rows would hold the server's loop.
            made["so_far"] = await aio.offload(first.value)
        return made

    def _wanted(self) -> _Run | None:
        """The gather that holds what the token now says, started when none does; None
        when the last value does."""
        try:
            token = take_token(self.memo)
        except UnfencedTest:
            raise
        except Exception as exc:  # noqa: BLE001 - the page shows it whole
            _log_once(exc, "finding the rounds folders failed")
            token = None
            failed = exc
        due = self._git_due()
        with self.state:
            if token is None:
                if self.run is not None:
                    return self.run
                self._failed(failed)
                return None
            if self.value is not None and token == self.token and not due:
                return None
            run = self.run
            if run is not None:
                if run.token == token and (run.git_pass or not due):
                    return run
                if self.next_run is None:
                    self.next_run = _Run()
                return self.next_run
            run = self.run = _Run(token, git_pass=due)
        threading.Thread(target=self._work, args=(run,), daemon=True,
                         name="rounds board gather").start()
        return run

    def _work(self, run: _Run) -> None:
        """Runs `run` and each gather asked for while one ran, one after another. A
        test's fence refusal in taking a gather's token finishes that gather with it and
        ends the thread; one in telling a finished board's topic, which no asker waits
        for, is raised as the thread ends. Either way `self.run` is None by then."""
        told: UnfencedTest | None = None
        refused: tuple[_Run, UnfencedTest] | None = None
        while True:
            try:
                self._one(run)
            except UnfencedTest as exc:  # in telling the topic, after `run.finish`
                told = exc
            with self.state:
                run = self.next_run
                self.next_run = None
                if run is not None:
                    try:
                        run.token = self._token()
                    except UnfencedTest as exc:
                        refused, run = (run, exc), None
                if run is None:
                    self.run = None
                    break
                run.git_pass = self._git_due()
                self.run = run
        if refused is not None:
            refused[0].finish(None, refused[1])
        if told is not None:
            raise told

    def _token(self) -> Token | None:
        """The token now; None, logged, when the rounds folders can't be found."""
        try:
            return take_token(self.memo)
        except UnfencedTest:
            raise
        except Exception as exc:  # noqa: BLE001 - the page shows it whole
            _log_once(exc, "finding the rounds folders failed")
            return None

    def _one(self, run: _Run) -> None:
        error: BaseException | None = None
        with self.lock:
            try:
                value = self._made(run)
            except UnfencedTest as exc:  # reaches the gather's askers
                value, error = None, exc
            self.first = None
            if self.closing:
                self.closing = False
                self._let_go(set())
        run.finish(value, error)
        if value is not None:
            self._tell({"mark": value["mark"], "read_at": value.get("read_at"),
                        "reading": None})

    def _made(self, run: _Run) -> dict:
        """The value `run` holds: the last one when its token is as it was and it is
        no git pass, else a gather's; a failure but a test's fence refusal is a value in
        `state` `error`."""
        try:
            if run.token is None:
                return self._failed(RoundsError("the rounds folders can't be found"))
            if self.value is not None and run.token == self.token and not run.git_pass:
                return self.value
            return self._gathered(run.token, git_pass=run.git_pass)
        except UnfencedTest:
            raise
        except Exception as exc:  # noqa: BLE001 - the page shows it whole
            _log_once(exc, "gathering the board failed")
            return self._failed(exc)

    def _gathered(self, token: Token, *, git_pass: bool) -> dict:
        if self.value is None:
            self.reading = {"done": 0, "of": sum(
                1 for _name, status in token.statuses if status == states.OPEN)}
            self._told_reading(force=True)
        value = self._marked(self._gather(token, git_pass=git_pass))
        # Set together, and only once the value has its mark: an asker that finds its own
        # token here is given the value beside it as the present one.
        with self.state:
            # A usage answer newer than the one this gather took gathers again.
            self.value = value
            self.token = None if self.usage_asker.moved else token
            if git_pass:
                self.git_at = self.clock()
        self.gathers += 1
        self.reading = None
        return value

    def _marked(self, value: dict) -> dict:
        """`value` with its mark: `n` moves when it differs from the last value but for
        `read_at`."""
        digest = hashlib.sha256(json.dumps(
            {key: one for key, one in value.items() if key != "read_at"},
            sort_keys=True, separators=(",", ":"), default=str).encode("utf-8")).hexdigest()
        if digest != self.digest:
            self.n += 1
            self.digest = digest
        value["mark"] = self.mark()
        return value

    def _read_one(self, row: kept_rows.Row | None = None) -> None:
        """One more open round of the first reading handled, asked from any thread that
        makes a row; `row`, when it was made, goes to the first rows, and the askers
        that wait for one are told."""
        first = self.first
        if first is not None and row is not None:
            with first.lock:
                first.rows[row.name] = row
            with self.state:
                waiters, self.row_waiters = self.row_waiters, []
            _wake(waiters)
        with self.counting:
            if self.reading is not None:
                self.reading = {**self.reading, "done": self.reading["done"] + 1}
                self._told_reading()

    def _made_one(self, *args) -> kept_rows.Row:
        """`_made`, its round counted as read once the row is made or has failed."""
        made = None
        try:
            made = _made(*args)
            return made
        finally:
            self._read_one(made)

    def _told_reading(self, *, force: bool = False) -> None:
        now = self.clock()
        if not force and self.reading_at is not None \
                and now - self.reading_at < READING_EVERY_S:
            return
        self.reading_at = now
        self._tell({"mark": self.mark(), "read_at": None, "reading": dict(self.reading)})

    def _tell(self, topic: dict) -> None:
        self.topic = topic
        if self.publish is not None:
            try:
                self.publish(topic)
            except UnfencedTest:
                raise
            except Exception as exc:  # noqa: BLE001 - the next gather tells again
                _log_once(exc, "publishing the rounds topic failed")

    def due(self) -> bool:
        """Whether a gather is due: the token changed or the git pass is due. False
        while a gather runs, since that gather is the one the asker would get."""
        self.records.prune()
        if not self.lock.acquire(blocking=False):
            return False
        try:
            if self.value is None or self._git_due():
                return True
            return take_token(self.memo) != self.token
        finally:
            self.lock.release()

    def _failed(self, exc: BaseException) -> dict:
        value = _empty(log.stamp())
        value["notices"] = []
        value.update(state="error", detail=_detail(exc))
        self.value, self.token = self._marked(value), None
        self.gathers += 1
        return value

    # -- one gather ----------------------------------------------------------------------

    def _gather(self, token: Token, *, git_pass: bool) -> dict:
        """One gather, inside one `needs.reading()` block: each log's index summary,
        each round's and each project's fold, and each needed or cited round's log are
        read once while unchanged, and let go when the gather ends, a round's fold once
        its row is made; what needs and citations read stays while a row names its log
        (`cited`)."""
        with needs.reading(self.cited):
            return self._gather_all(token, git_pass=git_pass)

    def _gather_all(self, token: Token, *, git_pass: bool) -> dict:
        """The gather's body. While no board is whole it reads first what every row
        shares, then the rounds holding the operator's items, most first, then the
        rest, newest log first, with the open builds read beside them; each row made
        goes to the first rows (`_FirstRows`). A later gather reads the open builds
        first, since its kept rows are compared with them."""
        now = log.stamp()
        settings = token.settings
        value = _empty(now)
        value["notices"] = []
        first = self.value is None
        beside: at_once.Beside | None = None
        try:
            if first:
                beside = at_once.Beside(
                    functools.partial(open_builds.read, settings=settings, now=now),
                    name="rounds open builds")
            try:
                return self._gather_from(token, git_pass=git_pass, now=now, value=value,
                                         beside=beside)
            finally:
                if beside is not None:
                    beside.done.wait()
        except UnfencedTest:
            raise
        except _Unread as exc:
            _log_once(exc.error, "reading the open builds or the projects failed")
            value = _empty(now)
            value["notices"] = []
            value.update(state="error", detail=_detail(exc.error))
            return value

    def _gather_from(self, token: Token, *, git_pass: bool, now: str, value: dict,
                     beside: at_once.Beside | None) -> dict:
        settings = token.settings
        try:
            reading = None if beside is not None else open_builds.read(
                settings=settings, now=now)
            given = listing.projects(settings=settings, now=now, refresh=False)
        except UnfencedTest:
            raise
        except Exception as exc:  # noqa: BLE001 - the page shows it whole
            raise _Unread(exc) from exc
        on_closed = token.on_closed()
        # What every row shares, read before any row: what waits on the operator, the
        # closed rounds and, while no board is whole, the queues' notices.
        waited = listing.waiting(given=given, now=now, read_git=False)
        waiting = _waiting(waited)
        ended = listing.rounds(given=given, now=now, ended=True, read_step=False)
        queues: dict[str, queue_file.Queue | None] = {}
        if beside is not None:
            # Every queue repo's file is kept from here; the gather's members let go of
            # those with no open build.
            self._kept_queues(settings, set(lander.queue_repos(settings)), queues)
            shared = {"today": value["today"], "waiting": waiting,
                      "counted": _counted(waited), "closed": _closed(ended, given),
                      "notices": _notices(queues)}
            self.first = _FirstRows(shared)
        by_round: dict[str, dict[str, open_builds.OpenBuild]] = {}
        # The rounds whose open builds a row waits for, while those are read beside.
        with_builds: set[str] = set()

        def builds_of(name: str) -> Mapping:
            """The round's open builds: while they are read beside, none for a round
            whose summary holds no build, and the reading waited for for one that does."""
            if reading is not None:
                return by_round.get(name, {})
            if name not in with_builds:
                return {}
            return _by_round(_read(beside)).get(name, {})

        if reading is not None:
            by_round.update(_by_round(reading))

        def items_of(name: str) -> board.Items:
            return board.items_of(waiting, name)

        asked = kept_rows.Asked(settings=settings, on_closed=on_closed, builds=by_round,
                                items=items_of, git_pass=git_pass)
        unreadable = [{"name": error.project, "reason": error.reason, "fix": error.fix}
                      for error in token.unplaced]
        rows: dict[str, kept_rows.Row] = {}
        round_dirs: dict[str, Path] = {}
        closed_summaries = []
        # The open rounds in the listing's order, and each row to make: its round and
        # where its row goes in `unreadable` should it fail. A kept row whose every
        # answer is as it was is kept.
        order: list[str] = []
        making: list[tuple[str, int]] = []
        for project in given.found:
            if project.unreadable is not None:
                unreadable.append(_row(project.home.project, project.unreadable))
            for summary in project.rounds:
                round_dirs[summary.name] = summary.log_dir
                if summary.unreadable is not None:
                    unreadable.append(_row(summary.name, summary.unreadable))
                    continue
                if summary.status != states.OPEN:
                    # An idea is neither under way nor ended.
                    if states.ended(summary.status):
                        closed_summaries.append((project.home, summary))
                    continue
                order.append(summary.name)
                if summary.of(index.BUILD):
                    with_builds.add(summary.name)
                kept = self.rows.get(summary.name)
                if kept is None or not asked.holds(kept.answers):
                    making.append((summary.name, len(unreadable)))
                    continue
                self._read_one()
                rows[summary.name] = kept
        # The rows are made at most `at_once.AT_MOST` at a time, so their reads of git
        # wait together; each outcome is taken in the listing's order, as one after
        # another would give it. While no board is whole the operator's rounds come
        # first, and a round with open builds waits for their reading.
        after = None
        if beside is not None:
            making.sort(key=lambda entry: (
                -items_of(entry[0]).count,
                -(token.stat(log.round_log(round_dirs[entry[0]])) or (0, 0))[1]))
            after = (beside.done, [at for at, (name, _at) in enumerate(making)
                                   if name in with_builds])
        made_now = self._each(making, token, on_closed, builds_of, items_of, counted=True,
                              after=after)
        if beside is not None:
            reading = _read(beside)
            by_round.update(_by_round(reading))
            # A round whose builds were read after its summary said it had none.
            late = [at for at, ((name, _at), _outcome) in enumerate(made_now)
                    if name not in with_builds and by_round.get(name)]
            again = self._each([making[at] for at in late], token, on_closed, builds_of,
                               items_of, counted=False)
            for at, one in zip(late, again, strict=True):
                made_now[at] = one
        failed: list[tuple[int, int, dict]] = []
        for (name, at), outcome in made_now:
            try:
                rows[name] = outcome.get()
            except UnfencedTest:
                raise
            except Exception as exc:  # noqa: BLE001 - one round's, shown on its row
                failed.append((at, order.index(name), _row(name, exc)))
        for at, _place, row in sorted(failed, key=lambda one: one[:2], reverse=True):
            unreadable.insert(at, row)
        rows = {name: rows[name] for name in order if name in rows}
        since = board.day_since(now)
        closed = self._strip_closed(token, closed_summaries,
                                    [one.acts for one in rows.values()], on_closed,
                                    since=since)
        listed = listing.rounds(given=given, now=now, read=reading,
                                seen={name: one.seen for name, one in rows.items()},
                                on_closed=on_closed, read_step=False)
        given_of = {one.name: {"counts": dict(one.counts), "stalls": one.stalls,
                               "on_hold": one.on_hold}
                    for one in listed.rounds if one.unreadable is None}
        columns = board.columns([one.steps for one in rows.values()])
        # A claim in any round read moves a worker off a build of another.
        known = workers.read({name: one.claims
                              for name, one in [*rows.items(), *closed.items()]})
        rows = {name: one.handed(columns, known, **given_of.get(name, {}))
                for name, one in rows.items()}
        held_work = [one.work for one in rows.values() if one.work is not None]
        work = session_work.work(held_work, known,
                                 self._members(settings, held_work, queues),
                                 ci_times.when(now))
        doing = right_now.doing(
            held_work, on_hold={name: one["on_hold"] for name, one in given_of.items()},
            parked_projects={one.project for one in listed.rounds if one.is_project_parked},
            now=ci_times.when(now))
        rounds = [one.value for one in rows.values()]
        entries = [entry for one in [*rows.values(), *closed.values()] for entry in one.acts]
        recent = board.strip_of(entries, known)
        value.update(
            columns=columns, waiting=waiting, counted=_counted(waited), work=work,
            doing=doing,
            recent=recent,
            acts=board.day_of([one.day for one in [*rows.values(), *closed.values()]], since),
            rounds=board.ordered(rounds), closed=_closed(ended, given),
            unreadable=unreadable, notices=_notices(queues),
            usual=_usual(given, by_round), usual_parts=_usual_parts(given),
            **self.usage_asker.take(page_usage.wanted_of(rounds, (
                (name, stage, one.build.repo) for name, by_stage in by_round.items()
                for stage, one in by_stage.items()), columns,
                page_usage.landed_of(recent, entries,
                                     shown=(one.get("name") for one in rounds)))))
        self.rows = rows
        self.closed = closed
        self.cited.keep_only({key for one in rows.values() for kind, key, _value
                              in one.answers if kind == kept_rows.FILE})
        with self.ended_lock:
            for gone in [name for name in self.ended if name not in round_dirs]:
                del self.ended[gone]
        self.records.prune()
        self.held = Held(
            rows={**closed, **rows}, on_closed=on_closed,
            reading=by_round, waiting=waiting, round_dirs=round_dirs, settings=settings,
            rev={one["name"]: one["rev"] for one in rounds}, known=known)
        return cut(value)

    def _each(self, making: list[tuple[str, int]], token: Token, on_closed,
              builds_of: Callable[[str], Mapping],
              items_of: Callable[[str], board.Items], *, counted: bool,
              after: tuple | None = None) -> list:
        """Each round of `making` made (`kept_rows.make`), at most `at_once.AT_MOST` at
        a time, with its outcome, in the order given; its open builds as `builds_of`
        gives them when its making starts, its operator's items as `items_of` does; each
        counted as read with `counted`;
        `after` as `at_once.each` takes it."""
        made = self._made_one if counted else _made
        config_stat = token.stat(token.config)

        def call(name: str) -> kept_rows.Row:
            return made(name, token.settings, on_closed, builds_of(name), items_of(name),
                        token.config, config_stat)

        outcomes = at_once.each([functools.partial(call, name) for name, _at in making],
                                after=after)
        return list(zip(making, outcomes, strict=True))

    def _strip_closed(self, token: Token, summaries, open_acts, on_closed, *,
                      since: str) -> dict:
        """The closed rounds the strip and the day's acts read: newest log first, each
        while its log was written at or after the oldest act of the strip found so far,
        or at or after `since`. `open_acts` holds each open row's strip entries."""
        made: dict[str, Closed] = {}
        # When each act of the rows found so far was written, newest first; the tenth
        # newest is `board.tenth_act`'s.
        times = sorted((at for acts in open_acts for at in _act_times(acts)),
                       reverse=True)
        newest = sorted(summaries, key=lambda pair: (
            token.stat(log.round_log(pair[1].log_dir)) or (0, 0))[1], reverse=True)
        for _home, summary in newest:
            tenth = (times[board.STRIP_SIZE - 1] if len(times) >= board.STRIP_SIZE
                     else None)
            stat = token.stat(log.round_log(summary.log_dir))
            if stat is None or (tenth is not None and _when(stat) < min(tenth, since)):
                break
            key = (stat, token.stat(token.config))
            kept = self.closed.get(summary.name)
            if kept is None or kept.key != key:
                try:
                    part_ = _make(summary.name, token.settings, on_closed, read={})
                except UnfencedTest:
                    raise
                except Exception as exc:  # noqa: BLE001 - the strip goes on without it
                    _log_once(exc, "reading a closed round for the strip failed")
                    continue
                kept = Closed(key, tuple(board.strip_entries(part_)), _claims(part_),
                              part_.seen, board.day_acts(part_, since))
                needs.let_go(log.round_log(summary.log_dir))
            made[summary.name] = kept
            times = sorted([*times, *_act_times(kept.acts)], reverse=True)
        return made

    # -- the records ---------------------------------------------------------------------

    def record(self, what: str, name: str, *, column: str | None = None,
               stage: str | None = None, item_id: str | None = None) -> dict | None:
        """The record of one marker, item or card, from the last gather's rows; None
        for a round the last gather held no part of. Never gathers."""
        held = self.held
        if what == board.QUESTION:
            return self._question(name, item_id)
        if what == board.RULING:
            return self._ruling(name, item_id)
        if what in (board.DECISION, board.WAIT, board.SWITCH):
            entry = _item(held.waiting, what, name, item_id)
            if entry is None:
                return None
            round_dir = held.round_dirs.get(name)
            return cut(board.item_record(what, entry, round_dir=round_dir,
                                         max_chars=PASSAGE_MAX_CHARS))
        part_ = _part(self.records, held, name)
        if what == board.CARD:
            if part_ is None:
                part_ = _closed_card(self.records, name, held.settings)
                if part_ is None:
                    return None
            items = board.items_of(held.waiting, name)
            return cut({**board.card(part_, items), "rev": held.rev.get(name)})
        if part_ is None:
            return None
        items = board.items_of(held.waiting, name)
        made = board.record(part_, column, stage, items, now=held.reading.get(name),
                            settings=held.settings, known=held.known)
        return cut({**made, "rev": held.rev.get(name)})


    def _question(self, name: str, item_id: str | None) -> dict | None:
        """A question's record in whatever state it reads now: the entry as what waits
        on the operator has it, or for one that no longer waits as its log gives it,
        with the ruling that put it there. None when neither holds it."""
        held = self.held
        entry = _item(held.waiting, board.QUESTION, name, item_id)
        found = _question_of(self.records, held, name, item_id)
        if entry is None and found is None:
            return None
        if entry is None:
            question, logged, on_closed = found
            entry = board.question_entry(name, question, logged, on_closed=on_closed)
        made = board.item_record(board.QUESTION, entry, round_dir=held.round_dirs.get(name),
                                 max_chars=PASSAGE_MAX_CHARS)
        made["ruling"] = None if found is None else board.ruling_of(*found[:2])
        return cut(made)

    def _ruling(self, name: str, item_id: str | None) -> dict | None:
        """A ruling's record from its log, with the newest ruling that replaces it.
        None when the round or project can't be read or has no such ruling."""
        found = _log_of(self.records, self.held, name) if item_id else None
        if found is None:
            return None
        logged, _on_closed = found
        ruling = corrections.find(logged, item_id)
        if ruling is None:
            return None
        return cut(board.ruling_record(name, ruling, logged))


def _log_of(keep: Keep, held: Held, name: str):
    """The log of the round or project `name` as it reads now, with `on_closed`, or
    None. A round's comes from its part in `keep` (`_part`), else from the same
    log-backed part its card uses; a project's is read now."""
    part_ = _part(keep, held, name)
    if part_ is not None:
        return part_.state, part_.found.on_closed
    if "/" in name:
        part_ = _closed_card(keep, name, held.settings)
        return None if part_ is None else (part_.state, part_.found.on_closed)
    register = _register(name, held.settings)
    return None if register is None else (register, None)


def _part(keep: Keep, held: Held, name: str) -> board.Part | None:
    """The part of a round the last gather held a row of, kept in `keep` under that
    row, else made now from its log with what that gather read of its builds (its
    row's `seen`) and its `on_closed`, so no git is asked; None for another round or
    one whose log can't be read now."""
    row = held.rows.get(name)
    if row is None:
        return None
    return keep.get(name, row, lambda: _part_of(held, name, row))


def _part_of(held: Held, name: str, row) -> board.Part | None:
    try:
        found = showing.show(name, settings=held.settings, refresh=False)
    except RoundsError:
        return None
    if found.unreadable is not None:
        return None
    found = dataclasses.replace(found, on_closed=held.on_closed or found.on_closed)
    return board.part(found, row.seen, models=held.settings["models"])


def _question_of(keep: Keep, held: Held, name: str, item_id: str | None):
    """The question `item_id` of the round or project `name` as its log gives it:
    `(question, the log's state, on_closed)`, or None."""
    found = _log_of(keep, held, name) if item_id else None
    if found is None:
        return None
    logged, on_closed = found
    question = questions.find(logged, item_id)
    return None if question is None else (question, logged, on_closed)


class _Unread(Exception):
    """The open builds or the projects could not be read: the whole board says so."""

    def __init__(self, error: BaseException):
        super().__init__(str(error))
        self.error = error


def _read(beside: at_once.Beside) -> open_builds.OpenBuilds:
    """The open builds read beside the rows; what that raised, as `_Unread`."""
    try:
        return beside.get()
    except UnfencedTest:
        raise
    except Exception as exc:  # noqa: BLE001 - the page shows it whole
        raise _Unread(exc) from exc


def _by_round(reading: open_builds.OpenBuilds) -> dict[str, dict[str, open_builds.OpenBuild]]:
    """The open builds, by round and then stage."""
    found: dict[str, dict[str, open_builds.OpenBuild]] = {}
    for one in reading.builds:
        found.setdefault(one.round, {})[one.build.stage] = one
    return found


def _register(project: str, settings) -> states.State | None:
    """The project's own log as it reads now, or None when it can't be read."""
    try:
        home = folders.home(project, settings)
        return states.fold(log.read(log.project_log(home.rounds_dir)))
    except (RoundsError, OSError, ValueError):
        return None


def _act_times(acts: tuple) -> list[str]:
    """When each act of a row's strip entries (`board.strip_entries`) was written, as
    the strip sorts them."""
    return [entry["act_at"] or "" for _when, entry, _build in acts]


def _claims(part_: board.Part) -> tuple:
    """The round's history cut to what the workers read (`workers.READS`)."""
    return tuple(one for one in part_.state.history if one.get("type") in workers.READS)


def _made(name: str, settings, on_closed, read: Mapping, items: board.Items,
          config_file: str, config_stat: Stat) -> kept_rows.Row:
    """An open round's row made under its own recording (`kept_rows.make`), and its fold
    let go. Raises what making the part raises."""
    row = kept_rows.make(
        name, lambda asked: _make(name, settings, asked, read=read), on_closed=on_closed,
        read=read, items=items, config_file=config_file, config_stat=config_stat)
    project, slug = folders.split(name)
    needs.let_go(log.round_log(needs.home(project, settings).round_dir(slug)))
    return row


def _notices(queues: dict[str, queue_file.Queue | None]) -> list[dict]:
    """Every repo's unresolved queue notice (`telling.unresolved_rows`), each queue read
    once: from `queues`, as this gather read it, else in its short form now, and put
    there.
    A queue that can't be read, or holds a line that is no event, gives none."""

    def read(repo: str) -> queue_file.Queue | None:
        if repo not in queues:
            try:
                queues[repo] = queue_file.read(repo, short=True)
            except UnfencedTest:
                raise
            except Exception as exc:  # noqa: BLE001 - the other repos' notices stand
                _log_once(exc, "reading a queue for its notices failed")
                queues[repo] = None
        return queues[repo]

    return telling.unresolved_rows(read=read)


def _make(name: str, settings, on_closed, *, read: Mapping) -> board.Part:
    """A round's part: its show from its logs alone, what git says of its open builds
    with `read` the gather's reading of them, its steps read once and its groups."""
    found = showing.show(name, settings=settings, refresh=False)
    if found.unreadable is not None:
        raise found.unreadable
    found = dataclasses.replace(
        found, on_closed=on_closed,
        others=tracing.rounds_of(found.project, found.round_dir.parent, cited=True))
    seen = checking.seen_of(found.state, found.name, settings=settings, read=read)
    return board.part(found, seen, models=settings["models"])


def _closed_card(keep: Keep, name: str, settings) -> board.Part | None:
    """A closed round's part for its card, read from its log alone and kept in `keep`
    under the log's stat, its project's lead and the settings; None for a round that
    can't be found or read."""
    try:
        project, slug = folders.split(name)
        home = folders.home(project, settings)
    except RoundsError:
        return None
    key = (_stat(log.round_log(home.round_dir(slug))), home.lead, settings)
    return keep.get(name, key, lambda: _log_part(name, settings))


def _log_part(name: str, settings) -> board.Part | None:
    """A round's part from its log alone, with nothing read of its builds; None for a
    round that can't be read."""
    try:
        found = showing.show(name, settings=settings, refresh=False)
    except RoundsError:
        return None
    if found.unreadable is not None:
        return None
    return board.part(found, {}, models=None if settings is None else settings["models"])


def _ended_facts(board_: Board, held: Held, name: str) -> by_name.Facts | None:
    """A closed round's facts for the name read, kept under its log's stat and its
    project's lead, else made from its log alone; None for a round that can't be found
    or read."""
    try:
        project, slug = folders.split(name)
        home = folders.home(project, held.settings)
    except RoundsError:
        return None
    key = (_stat(log.round_log(home.round_dir(slug))), home.lead)
    with board_.ended_lock:
        found = board_.ended.get(name)
        if found is not None and found[0] == key:
            return found[1]
    part_ = _log_part(name, held.settings)
    if part_ is None:
        return None
    made = by_name.facts(part_)
    with board_.ended_lock:
        board_.ended[name] = (key, made)
    return made


# -- the value ---------------------------------------------------------------------------

def _empty(now: str) -> dict:
    return {"today": times.day(now), "home": _home(), "read_at": now,
            "state": "up", "detail": None, "columns": [],
            "waiting": {"questions": [], "parked_questions": [], "decisions": [],
                        "later": [], "waits": [], "switches": [], "parked": 0},
            "counted": {"questions": [], "decisions": [], "jobs": 0, "later": 0, "switches": 0},
            "work": [],
            "doing": [],
            "usual": {},
            "usual_parts": build_times.usual(()),
            "usual_usage": {}, "build_usage": {}, "landed_usage": {},
            "acts": [], "recent": [], "rounds": [], "closed": [], "unreadable": []}


def _usual_parts(given: listing.Projects) -> dict:
    """How long a build and each of its parts usually take, by project and for all
    together, from the time items of every round of the listing `given`."""
    return build_times.usual(
        (summary.project, kept) for project in given.found for summary in project.rounds
        for item in summary.of(index.TIMES)
        if (kept := build_times.from_item(item.id, item.body)) is not None)


def _usual(given: listing.Projects,
           read: Mapping[str, Mapping[str, open_builds.OpenBuild]]) -> dict:
    """Each repo's usual building time, from the span items of every round of the
    listing `given`, whatever its status, taken by project, round and line; with the
    guess for a repo with too few build times whose files are counted at its target's
    head, as `read` (this gather's reading of the open builds, by round and stage)
    gives it for the first such repo's open build with its builder."""
    summaries = sorted((summary for project in given.found for summary in project.rounds),
                       key=lambda summary: (summary.project, summary.slug))
    spans = [(summary.name, usual_time.from_item(one.id, one.body))
             for summary in summaries for one in summary.of(index.SPAN)]
    made = usual_time.usual(span for _name, span in spans)
    heads: dict[str, str] = {}
    for name, span in spans:
        entry = made.get(span.repo)
        if (entry is None or entry["builds"] >= entry["needed"] or span.repo in heads
                or span.started_at is None or span.handed_over_at is not None):
            continue
        found = read.get(name, {}).get(span.stage)
        head = (None if found is None or found.build.n != span.n or found.status is None
                else found.status.target_head)
        if head:
            heads[span.repo] = head
    for repo, head in heads.items():
        made[repo] = usual_time.guessed(made[repo], _file_count(repo, head))
    return made


def _file_count(repo: str, head: str) -> int | None:
    """How many files the repo `repo` tracks at `head`; None when it can't be counted."""
    try:
        _key, root = folders.root(repo)
        return gitreads.Git(root).file_count(head)
    except RoundsError:
        return None


def _home() -> str | None:
    try:
        return str(Path.home())
    except (RuntimeError, KeyError, OSError):
        return None


def _detail(exc: BaseException) -> str:
    if isinstance(exc, RoundsError):
        return exc.reason if exc.fix is None else f"{exc.reason}; {exc.fix}"
    return f"{type(exc).__name__}: {exc}"


def _row(name: str, exc: BaseException) -> dict:
    if isinstance(exc, RoundsError):
        return {"name": name, "reason": exc.reason, "fix": exc.fix}
    return {"name": name, "reason": f"{type(exc).__name__}: {exc}", "fix": None}


def _when(stat: tuple[int, int]) -> str:
    """A file's last write as an event's `at`."""
    return log.stamp(stat[1] / 1e9)


def _entry(data: Mapping) -> dict:
    """A question or decision as what waits on the operator gives it, with `blocks` a
    list and `blocks_word` the word it may be instead, and `prepared` None where no
    answer was prepared."""
    made = {key: value for key, value in data.items() if key != "held"}
    made["prepared"] = data.get("prepared")
    blocks = data.get("blocks")
    made["blocks"] = list(blocks) if isinstance(blocks, (list, tuple)) else []
    made["blocks_word"] = blocks if isinstance(blocks, str) else None
    return made


def _waiting(waited: listing.Waiting) -> dict:
    """What waits on the operator, as the board carries it: the operator's open
    questions, the majors not ruled, the operator's jobs (not the fixes the lead owes),
    the switches that are the operator's (waiting on an on or off, or a due step only the
    operator does; not the lead's steps), put-off work, and how many questions are parked. Parked
    questions are not put to the operator: they are listed apart."""
    found = dict(waited.found)
    return {"questions": [_entry(one.data()) for one in found["open"]],
            "parked_questions": [_entry(one.data()) for one in found["parked"]],
            "decisions": [_entry(one.data()) for one in found["decisions"]],
            "later": [one.data() for one in found["later"]],
            "waits": [one.data() for one in found["waits"] if waits.is_job(one.id)],
            "switches": [one.data() for one in found["switches"]],
            "parked": len(found["parked"])}


def _counted(waited: listing.Waiting) -> dict:
    """What the summary counts of what waits on the operator (`listing.counted_rows`):
    each question and decision as `{holder, id}`, in the listing's order, and how many
    jobs, put-off items and switches."""
    found = dict(listing.counted_rows(waited))
    return {"questions": [{"holder": one.holder, "id": one.id} for one in found["questions"]],
            "decisions": [{"holder": one.holder, "id": one.id} for one in found["decisions"]],
            "jobs": len(found["jobs"]), "later": len(found["later"]),
            "switches": len(found["switches"])}


def _closed(ended: listing.Rounds, given: listing.Projects) -> list[dict]:
    """Each ended round of `ended`, newest first, with when it opened and its last
    landing, or its end where nothing landed (`from_at`, `to_at`), from the time items
    of its summary in `given`, so no log is read."""
    summaries = {summary.name: summary for project in given.found
                 for summary in project.rounds}
    made = []
    for one in ended.rounds:
        if one.unreadable is not None:
            continue
        ended_at = (one.ended or {}).get("at")
        summary = summaries.get(one.name)
        found = () if summary is None else summary.of(index.TIMES)
        made.append({"name": one.name, "project": one.project, "flow": one.flow,
                     "ended_at": ended_at, "how": one.status,
                     **build_times.ends(((item.id, item.body) for item in found), ended_at)})
    return sorted(made, key=lambda one: one["ended_at"] or "", reverse=True)


def _item(waiting: Mapping, what: str, name: str, item_id: str | None) -> dict | None:
    listed = {board.QUESTION: "questions", board.DECISION: "decisions",
              board.WAIT: "waits", board.SWITCH: "switches"}[what]
    holder = "round" if what in (board.WAIT, board.SWITCH) else "holder"
    return next((one for one in waiting.get(listed, ())
                 if one.get(holder) == name and one.get("id") == item_id), None)


def cut(value: Any, *, max_chars: int = TEXT_MAX_CHARS) -> Any:
    """`value` with every string longer than `max_chars` cut to it, ending in `…`; a
    `passage` keeps its own size."""
    if isinstance(value, str):
        return value if len(value) <= max_chars else value[:max_chars - 1] + "…"
    if isinstance(value, Mapping):
        return {key: one if key == "passage" else cut(one, max_chars=max_chars)
                for key, one in value.items()}
    if isinstance(value, (list, tuple)):
        return [cut(one, max_chars=max_chars) for one in value]
    return value


# -- the routes --------------------------------------------------------------------------

BOARD = Board()
atexit.register(BOARD.close)


async def rounds(call: Any) -> dict:
    """`GET /api/rounds`: the board's value with the server's `now`, its `mark`, and
    `behind` and `reading` as `Board.answer` gives them."""
    value = await BOARD.answer()
    return {"now": time.time(), **value}


async def feed(call: Any) -> dict:
    """`GET /api/feed`: what Home's right side reads of the board (`feed_of`), with the
    server's `now`, and `mark`, `behind` and `reading` as `Board.answer` gives them;
    before the first whole board those alone. The board is the one `GET /api/rounds`
    answers from: the route reads nothing of its own."""
    value = await BOARD.answer()
    made = {"now": time.time(), "mark": value.get("mark"),
            "behind": value.get("behind", False), "reading": value.get("reading")}
    if "rounds" not in value:
        return made
    return {**made, **feed_of(value)}


def feed_of(value: Mapping) -> dict:
    """The feed's part of a board `value`: its `read_at` and `state`, its day's build
    events (`acts`), the open questions and decisions its `counted` names, in that order,
    each with its holder, id, text and time, and how many of its lines have an open
    build (`live`)."""
    waiting = value.get("waiting") or {}
    counted = value.get("counted") or {}

    def looked_up(listed: str) -> list[dict]:
        by_address = {(one.get("holder"), one.get("id")): one
                      for one in waiting.get(listed, ())}
        found = (by_address.get((one.get("holder"), one.get("id")))
                 for one in counted.get(listed, ()))
        return [{key: one.get(key) for key in ("holder", "id", "text", "at")}
                for one in found if one is not None]

    live = sum(1 for round_ in value.get("rounds", ()) for line in round_.get("lines", ())
               if line.get("building") is not None)
    return {"read_at": value.get("read_at"), "state": value.get("state"),
            "acts": list(value.get("acts", ())), "questions": looked_up("questions"),
            "decisions": looked_up("decisions"), "live": live}


def record(call: Any) -> dict:
    """`GET /api/record`: one marker's, item's or card's record, from the last gather;
    `gone` true for a round that is no longer open; before the first whole board,
    `reading` true, `gone` false and no record."""
    query = call.query
    what = query.get("what")
    if what not in board.WHATS:
        raise lb.BadRequest("what", "not a kind of record")
    name = query.get("round")
    if not name:
        raise lb.BadRequest("round", "missing")
    if what == board.STEP and not query.get("column"):
        raise lb.BadRequest("column", "missing")
    if what not in (board.STEP, board.CARD) and not query.get("id"):
        raise lb.BadRequest("id", "missing")
    if BOARD.value is None:
        return {"gone": False, "reading": True, "record": None}
    found = BOARD.record(what, name, column=query.get("column"),
                         stage=query.get("stage") or None, item_id=query.get("id"))
    return {"gone": found is None, "reading": False, "record": found}


async def name(call: Any) -> dict:
    """`GET /api/name`: the rounds the agent `name` leads or builds in, their events
    from `since` to `until` and the operator's open questions asked in that span that
    are the name's, from the last whole board, waited for as the board route waits
    (`by_name`); before the first whole board, at once in `state` `error`."""
    query = call.query
    who = query.get("name")
    if not who:
        raise lb.BadRequest("name", "missing")
    since = by_name.when(query.get("since"))
    if since is None:
        raise lb.BadRequest("since", "not an ISO time")
    until = None
    if query.get("until"):
        until = by_name.when(query["until"])
        if until is None:
            raise lb.BadRequest("until", "not an ISO time")
    made = {"name": who, "since": query["since"], "until": query.get("until") or None,
            "state": "up", "detail": None, "rounds": [], "events": [], "older": 0,
            "questions": []}
    if BOARD.value is None:
        await aio.offload(BOARD.kick)
        return {**made, "state": "error", "detail": STILL_READING}
    value = await BOARD.answer()
    if value.get("state") != "up":
        return {**made, "state": "error", "detail": value.get("detail")}
    return await aio.offload(_named, made, who, by_name.Span(since, until), value)


def _named(made: dict, who: str, span: by_name.Span, value: dict) -> dict:
    """The name read from the facts kept beside each open round's row, and each closed
    round's that ended in the span (`_ended_facts`): no part is made and no log read of
    an open round."""
    held = BOARD.held
    facts = [row.facts for row in (held.rows.get(one["name"])
                                   for one in value.get("rounds", ()))
             if isinstance(row, kept_rows.Row) and row.facts is not None]
    for one in value.get("closed", ()):
        if span.after_start(one.get("ended_at")):
            found = _ended_facts(BOARD, held, one["name"])
            if found is not None:
                facts.append(found)
    return cut({**made, **by_name.named(who, span, facts, held.waiting)})


#: The receipts of this server's acts, by act id, kept for the life of the process.
RECEIPTS = pageacts.Receipts()


def comms_api() -> Any | None:
    """comms' API, None when comms is not installed."""
    return pageacts.comms_loaded()


def _drafts(body: Mapping) -> list[pageacts.Draft]:
    try:
        return pageacts.drafts_of(body)
    except ValueError as exc:
        raise lb.BadRequest(str(exc), "a draft's value can't be read") from None


def person() -> bool:
    """Whether the request this handler answers carries ui's person mark, read through ui
    interface 4. A missing mark, a ui without that interface and a read that fails are
    all no mark, never an error."""
    try:
        found = modules.load("ui", interface=4)
        return bool(found.ok) and found.api.person() is True
    except UnfencedTest:
        raise
    except Exception as exc:  # noqa: BLE001 - a mark that can't be read is no mark
        _log_once(exc, "reading the page's person mark failed")
        return False


async def answers(call: Any) -> dict:
    """`POST /api/answers`: the tray's drafts sent to `to` (`each`, or one agent's
    name): the page's kinds recorded, then one message per recipient; a receipt per
    draft, in the order posted. The person mark is read here, once, before the work goes
    to a thread."""
    drafts = _drafts(call.body)
    to = call.body.get("to") or pageacts.EACH
    comms = comms_api()
    marked = person()
    return await aio.offload(lambda: pageacts.send(drafts, to, receipts=RECEIPTS,
                                                   comms=comms, person=marked))


async def agents(call: Any) -> dict:
    """`GET /api/agents`: the names comms' roster gives as bound, for the To picker; an
    empty list with comms' reason when comms is not installed or can't be read."""
    comms = comms_api()
    return await aio.offload(lambda: pageacts.agents(comms))


async def drop_confirm(call: Any) -> dict:
    """`GET /api/drop`: what the drop's confirm says of the open build of `stage` of
    `round`, read now; writes nothing."""
    name, stage = call.query.get("round"), call.query.get("stage")
    if not name:
        raise lb.BadRequest("round", "missing")
    if not stage:
        raise lb.BadRequest("stage", "missing")
    return await aio.offload(lambda: pageacts.drop_facts(name, stage))


async def drop(call: Any) -> dict:
    """`POST /api/drop/build`: the operator's drop of the open build of `stage` of
    `round`, with the page pointer of `act`, then the round's lead told."""
    body = call.body
    act = body.get("act") or ""
    if not pageacts.ACT_ID.fullmatch(act):
        raise lb.BadRequest("act", "not an act id")
    comms = comms_api()
    return await aio.offload(lambda: pageacts.drop(body["round"], body["stage"], act,
                                                   receipts=RECEIPTS, comms=comms))


async def events(call: Any) -> Any:
    """`GET /api/events`: the stream over the `rounds` topic. The first call starts the
    poller."""
    return call.stream(_feed().topics)


class _Feed:
    """The topic and the poller, on one event loop. The board publishes the topic after
    each gather and while its first reading counts."""

    def __init__(self, loop: asyncio.AbstractEventLoop, board_: Board):
        self.loop = loop
        self.board = board_
        self.topics = lb.Topics(TOPIC)
        if board_.topic is not None:
            self.topics.publish(TOPIC, board_.topic)
        board_.publish = lambda value: self.topics.publish(TOPIC, value)
        self.task = loop.create_task(self._poll(), name="rounds board poller")

    async def tick(self) -> None:
        """One tick: start a gather when none runs and one is due."""
        await aio.offload(self.board.kick)

    async def _poll(self) -> None:
        while True:
            try:
                await self.tick()
            except UnfencedTest:
                raise
            except Exception as exc:  # noqa: BLE001 - the poller outlives every failure
                _log_once(exc, "the rounds poller's tick failed")
            await asyncio.sleep(PERIOD_S)


_current: _Feed | None = None


def _feed() -> _Feed:
    # A page server runs one loop for its life; a loop of its own per in-process test
    # gets a fresh feed, since a task and its Snapshot belong to one loop.
    global _current
    loop = asyncio.get_running_loop()
    if _current is None or _current.loop is not loop:
        _current = _Feed(loop, BOARD)
    return _current


__all__ = [
    "ANSWER_WITHIN_S",
    "BOARD",
    "Board",
    "Closed",
    "FIRST_ROWS_AFTER_S",
    "GIT_PASS_S",
    "Held",
    "PASSAGE_MAX_CHARS",
    "PERIOD_S",
    "READING_EVERY_S",
    "STILL_READING",
    "TEXT_MAX_CHARS",
    "TOPIC",
    "Token",
    "WAITING_MAX",
    "cut",
    "events",
    "name",
    "record",
    "rounds",
    "take_token",
]
