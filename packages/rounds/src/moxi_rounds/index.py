"""The index: a cache of what the logs say, so a listing of many rounds need not fold
every log.

`index.db` is in rounds' data directory. It holds nothing the logs do not: deleting it
loses no record, and `rebuild` makes the same rows from the logs again. Four tables:

    logs    one row per log this machine has read or written: the round's name (an empty
            slug for a project's own log), the file, its length and SHA-256 as last seen
            here and when that was, whether it could be read, and since when it has been
            known to have changed outside this machine
    rounds  one row per round: its folder, its status, the name of the flow it
            follows now, its own lead, and how it ended once it has
    items   what each log holds open, one row per item, by kind: its open questions
            and builds among them; and each build's span, open or not
    landings  each merge a finish recorded in a round's log, with its build's repo
            and target, kept whatever became of the build since

**Who writes it.** Every write to a log updates that log's rows before the lock is let go
(`on_append`, one of the write path's after-append callbacks). Each writer takes the
index's write lock, and other commands writing at once can keep a waiter from it past its
wait, `WRITE_WAIT_S`; such an update is tried once more, waiting up to `AGAIN_WAIT_S`.
`refresh` and `rebuild` bring rows up to the logs as they stand; they are for the
commands that show rounds. No other call writes: `read`, `rounds` and `glance` open the
index without creating or changing it, and for a log whose row is missing or stale they
fold the log themselves and answer from that, leaving the row as it was.

**Stale.** A row is fresh when the log's bytes are the bytes the row was made from (same
length, same SHA-256) by this version of the code (`DERIVED`). Anything else is stale.
`glance`, a look over many rounds, takes a row of this version as fresh while its log
keeps the row's length, and reads in full only the rounds its caller asks for.

**Changed outside this machine.** A log may be written on another machine and arrive
here, so more lines after the bytes already seen are simply read. But when those bytes
themselves differ, or the file is shorter than it was, something rewrote history this
machine had read. The log is still read as it stands, and its summary carries
`changed_since`, the time this machine last saw the old bytes, until the next event is
appended here.

**A later kind of record** joins the index in one of two ways. Something a log holds
open (a question, a waiting item) is a row of `items`: add its kind to `ITEMS` with the
function that lists it from a `State`, and add one to `DERIVED` so rows made before it
count as stale. A kind may hold what a log keeps rather than holds open: each build's
span (`SPAN`) and its stretches (`TIMES`) are there for every build of every round,
open, closed or dropped, so a closed round's build times are read without folding its
log. Something that needs a
column or a table of its own adds a step to `STEPS`, fills it in `_put` and reads it in
`_stored`, and adds one to `DERIVED` too.
"""

from __future__ import annotations

import hashlib
import json
import os
import sqlite3
from collections.abc import Callable, Iterable, Iterator, Mapping, Sequence
from contextlib import ExitStack, contextmanager, suppress
from dataclasses import dataclass
from pathlib import Path

from moxi import store, times
from moxi import words as word_cut

from . import (builds, decisions, folders, levels, log, on_hold, paths, questions, since,
               state, versions)
from . import usual_time
from .errors import NoLog, Unreadable

#: The schema, one step per version of it (`moxi.store.migrate`). A step is never
#: edited once released; a change is a new step.
STEPS = ("""
    CREATE TABLE logs (
        project TEXT NOT NULL,
        slug TEXT NOT NULL,
        path TEXT NOT NULL,
        length INTEGER NOT NULL,
        sha256 TEXT NOT NULL,
        readable INTEGER NOT NULL,
        derived INTEGER NOT NULL,
        seen_at TEXT NOT NULL,
        changed_since TEXT,
        PRIMARY KEY (project, slug)
    );
    CREATE TABLE rounds (
        project TEXT NOT NULL,
        slug TEXT NOT NULL,
        folder TEXT NOT NULL,
        status TEXT,
        flow TEXT,
        PRIMARY KEY (project, slug)
    );
    CREATE TABLE items (
        project TEXT NOT NULL,
        slug TEXT NOT NULL,
        kind TEXT NOT NULL,
        id TEXT NOT NULL,
        position INTEGER NOT NULL,
        body TEXT NOT NULL,
        PRIMARY KEY (project, slug, kind, id)
    );
""", """
    ALTER TABLE rounds ADD COLUMN ended TEXT;
""", """
    CREATE TABLE landings (
        project TEXT NOT NULL,
        slug TEXT NOT NULL,
        position INTEGER NOT NULL,
        stage TEXT NOT NULL,
        build INTEGER NOT NULL,
        n INTEGER NOT NULL,
        repo TEXT NOT NULL,
        target TEXT NOT NULL,
        landing TEXT NOT NULL,
        target_before TEXT NOT NULL,
        tip TEXT NOT NULL,
        PRIMARY KEY (project, slug, position)
    );
    CREATE INDEX landings_by_target ON landings (repo, target);
""", """
    ALTER TABLE rounds ADD COLUMN lead TEXT;
""", """
    ALTER TABLE rounds ADD COLUMN description TEXT;
    CREATE TABLE words (
        project TEXT NOT NULL,
        slug TEXT NOT NULL,
        kind TEXT NOT NULL,
        id TEXT NOT NULL,
        word TEXT NOT NULL,
        PRIMARY KEY (project, slug, kind, id, word)
    );
    CREATE INDEX words_by_word ON words (word, project);
""")

#: Counts the changes to what a row is made from. A row made under another count is
#: stale, so it is not trusted after an upgrade that derives more from a log.
DERIVED = 55

#: How long a write's update of the index waits for the index's write lock, in seconds.
WRITE_WAIT_S = 5.0
#: How long the one more try of an update that found the index busy or locked waits for
#: its lock, in seconds. The write's own lock is held meanwhile, so it is kept short.
AGAIN_WAIT_S = 2.0

#: What a log holds open, by kind: each function is given the log's `State` and lists
#: `(id, body)` pairs, the body a JSON-ready mapping. A question is here while it is
#: recorded as open or parked.
QUESTION = "question"
#: A round's plan is here too: each stage it has, with whether its build is finished
#: and the decisions that build's reports declared,
#: the current version of its design
#: with the design's standing, what that version took away and still waits for a
#: verdict or a ruling, each verdict recorded of the design, and each decision the
#: lead made on a thread of its verification.
STAGE = "stage"
VERSION = "version"
PENDING = "pending"
VERDICT = "verdict"
THREAD = "thread"
#: And the step the round is at, with `go` true when its go is on record.
STEP = "step"
#: And each build that is open, under its stage: its commission, readings and finish
#: tips, which with the round's landings make the build again (`builds.from_item`).
BUILD = "build"
#: And each waiting item that is still open, and each decision not yet ruled: `open`,
#: or `settled` by the lead, which no export draws. Each decision's body holds why the
#: round's flow puts no decision to the operator (`not_ratified`), None when it does.
WAIT = "wait"
DECISION = "decision"
#: And each ruling that stands, one replaced or taken back aside: the rulings an open
#: question shows as made since it was asked (`since`), and the rulings the ruling
#: search reads (`searching`).
STANDING = "standing"
#: And each open switch, due or not: what it is, how it is turned on, who it needs,
#: its stage, the operator's answer that stands, the log fields that determine its
#: open state, which way its step turns it, whether it is due, the lead's pick and
#: whether it is of the round's landed work (`switches.of_landed_work`), read from the
#: log alone (`switches.of_round`).
SWITCH = "switch"
#: And each hold mark that stands, held or released, under its stage's id, or in a
#: project's log under an empty one (`on_hold.items`).
HOLD = "hold"
#: And each stage whose open build is not plain, with its level, kind, rank and urgent
#: mark from before levels, and each kind a standing ruling of the round opens, under
#: `kind:` and its name (`levels.items`), which the list says with no log read.
LEVEL = "level"
#: And what a round opened past the small fixes' list says is broken now, with its
#: proof, under the id `opening`, or what a later mark says is broken, under `marked`,
#: or the pointer to where the person asked to have it now, under `asked`
#: (`small_fixes.broken_items`).
BROKEN = "broken"
#: And each build of the round, open or not, with its span: its repo, its stage, when
#: its builder started and when it was handed over, under the line of its commission
#: (`usual_time.items`). This is no item a log holds open: every build has one.
SPAN = "span"
#: And each build of the round, open or not, with its stretches, its landing and the
#: landed tip's passing check before it, under the line of its commission, and, for a
#: round that ended, when it opened under `round` (`build_times.items`). Like `SPAN`,
#: every build has one.
TIMES = "times"
#: And in a project's own log each put-off item that has not ended, with its state,
#: what it waits for and whose it is (`later.items`).
LATER = "later"
#: And each queue landing no finish can follow whose install check is still owed,
#: under `<stage>:<landing>` (`install_steps.unchecked`), so the install sweep finds it
#: in an ended round with no log read.
UNCHECKED = "unchecked"
#: And a round's finished line, under `line`, while it is ready or is to ask for its
#: sentence (`finished.item`), and in a project's own log its first use of the list,
#: under `began`, with the rounds ready then (`finished.began_item`).
FINISHED = "finished"
#: And an idea's entry, under `entry`, while the round is an idea: whose it is, its
#: newest note and how many there are (`ideas.item`).
IDEA = "idea"
#: And in a project's own log each small fix not taken off (`small_fixes.items`).
FIX = "fix"
#: The kind a round or idea carries in the `words` table.
ROUND = "round"


def _step(folded: state.State):
    # What says a step's state reads the modules of the verbs, which append through
    # this one: it is loaded when a log is first read, not with this module.
    from . import steps
    # An idea is at no step until its go.
    if folded.status == state.IDEA:
        return
    for key, body in steps.at(folded):
        if folded.started:
            body["go"] = True
        yield key, body


def _stages(folded: state.State):
    # Whether a stage's build is finished is an act on record, so it is read here
    # with no git: the ratification covers the builds that are, and of each only the
    # decisions its own reports declared. A dropped build counts for nothing, so its
    # stage then has none.
    for stage_id, body in versions.stages(folded):
        build = builds.current(folded, stage_id)
        own = (() if build is None or build.ended == builds.DROPPED
               else decisions.of_build(folded, build))
        yield stage_id, {**body, "finished": on_hold.finished(folded, stage_id),
                         "decisions": [one.key for one in own]}


def _switches(folded: state.State):
    # The switches' module writes through the write path, which updates the index: it
    # too is loaded when a log is first read. Its reads of the core are not made here.
    from . import switches
    for one in switches.open_of(folded):
        body = {"key": one.key, "what": one.what, "how": one.how,
                "needs": one.needs, "stage": one.stage, "answer": one.answer,
                "answered_by": one.answered_by, "install": one.install,
                "turned": one.turned, "step": one.step,
                "due": switches.is_due(folded, one), "by": one.by, "at": one.at,
                "pick": one.pick, "landed": switches.of_landed_work(folded, one)}
        if one.kind is not None:
            body.update(kind=one.kind, landing=one.landing, repo=one.repo,
                        prefix=one.prefix, host=one.host)
        yield one.id, body


def _broken(folded: state.State):
    # The small fixes' module opens and commissions through the write path, which
    # updates the index: it too is loaded when a log is first read.
    from . import small_fixes
    return small_fixes.broken_items(folded)


def _later(folded: state.State):
    # The put-off list writes through the write path, which updates the index: it too
    # is loaded when a log is first read.
    from . import later
    return later.items(folded)


def _times(folded: state.State):
    # The build times read the throughput's rule for a passing check, whose module
    # imports the index.
    from . import build_times
    return build_times.items(folded)


def _idea(folded: state.State):
    # The ideas' module writes through the write path, which updates the index: it too
    # is loaded when a log is first read.
    from . import ideas
    return ideas.item(folded)


def _fixes(folded: state.State):
    # The small fixes' module writes through the write path, which updates the index:
    # it too is loaded when a log is first read.
    from . import small_fixes
    return small_fixes.items(folded)


def _finished(folded: state.State):
    # The finished lines' module writes through the write path, which updates the
    # index: it too is loaded when a log is first read.
    from . import finished
    yield from finished.item(folded)
    yield from finished.began_item(folded)


def _unchecked(folded: state.State):
    # The install sweep records its check through the write path, which updates the
    # index: it too is loaded when a log is first read.
    from . import install_steps
    for one in install_steps.unchecked(folded):
        yield f"{one.stage}:{one.landing}", {"stage": one.stage, "n": one.n,
                                             "repo": one.repo, "target": one.target,
                                             "landing": one.landing}


def _waits(folded: state.State):
    # The waiting items' module marks one done or misfiled through the write path,
    # which updates the index: it too is loaded when a log is first read.
    from . import waits
    return waits.items(folded)


ITEMS: dict[str, Callable[[state.State], Iterable[tuple[str, Mapping]]]] = {
    QUESTION: questions.waiting, STAGE: _stages, VERSION: versions.newest,
    PENDING: versions.waiting, VERDICT: versions.verdicts,
    THREAD: versions.threads, STEP: _step, BUILD: builds.opened, WAIT: _waits,
    DECISION: decisions.items, STANDING: since.standing, SWITCH: _switches,
    HOLD: on_hold.items, LEVEL: levels.items,
    BROKEN: _broken, SPAN: usual_time.items, TIMES: _times, LATER: _later,
    UNCHECKED: _unchecked, FINISHED: _finished, IDEA: _idea, FIX: _fixes}

#: The slug the tables give a project's own log.
_PROJECT = ""


@dataclass(frozen=True)
class Item:
    """One thing a log holds open: its kind (a key of `ITEMS`), its id and its body."""

    kind: str
    id: str
    body: Mapping


@dataclass(frozen=True)
class Summary:
    """What the index answers about one log: a round's, or with no `slug` a project's
    own. `log_dir` is the round's folder, or for a project its rounds folder. A round
    whose log can't be read has its error in `unreadable` and nothing else from the log.
    `changed_since` is set while the log is known to have changed outside this machine."""

    project: str
    slug: str | None
    log_dir: Path
    status: str | None = None
    flow: str | None = None
    items: tuple[Item, ...] = ()
    changed_since: str | None = None
    unreadable: Unreadable | None = None
    #: The round's own lead, as its log names it; None when it names none, and for a
    #: project. `leads.of` gives the lead to use, which falls back to the project's.
    lead: str | None = None
    #: How a round that is open no longer ended: `{"how", "by", "record", "at",
    #: "numbers"}`, the status it has since, whose act it was, the pointer it carried,
    #: when, and the round's numbers as its ending event holds them; a round that
    #: closed has no `by` and no `record`. None for an open round and for a project.
    ended: Mapping | None = None
    #: Each merge a finish recorded in the round's log, in the log's order.
    landings: tuple[builds.Landing, ...] = ()
    #: What the round is for, in one line; None for a project's log.
    description: str | None = None

    @property
    def name(self) -> str:
        """The round's name, or the project's key."""
        return self.project if self.slug is None else f"{self.project}/{self.slug}"

    def of(self, kind: str) -> tuple[Item, ...]:
        """The items of one kind (a key of `ITEMS`), in the log's order."""
        return tuple(item for item in self.items if item.kind == kind)

    @property
    def notice(self) -> str | None:
        """The line to show while the log is known to have changed outside this
        machine, or None."""
        if self.changed_since is None:
            return None
        return f"log changed outside this machine since {times.moment(self.changed_since)}"


@dataclass(frozen=True)
class Landed:
    """A landing on record, and `round`, the name of the round whose log holds it."""

    round: str
    landing: builds.Landing


@dataclass(frozen=True)
class Disagreement:
    """One way the index and the logs differ: `name` is the round or the project, and
    `problem` finishes the sentence that starts with it."""

    name: str
    problem: str


# -- what the write path and the showing commands call ------------------------------------

def on_append(written) -> None:
    """Bring the index up to the logs a write just touched. Called by the write path
    with its `Written`, the lock still held. An update that finds the index busy or
    locked past `WRITE_WAIT_S` is tried once more, waiting up to `AGAIN_WAIT_S`; that
    try's error, or any other, is raised."""
    try:
        _bring_up(written, wait_s=WRITE_WAIT_S)
    except sqlite3.OperationalError as exc:
        if not _busy(exc):
            raise
        _bring_up(written, wait_s=AGAIN_WAIT_S)


def _busy(exc: sqlite3.OperationalError) -> bool:
    """Whether SQLite answered that another connection holds the store's lock."""
    code = getattr(exc, "sqlite_errorcode", None)
    return code is not None and code & 0xFF in (sqlite3.SQLITE_BUSY, sqlite3.SQLITE_LOCKED)


def _bring_up(written, *, wait_s: float) -> None:
    """One try of `on_append`, waiting up to `wait_s` for the index's write lock."""
    where = written.where
    wrote_round = len(written.round_events) > len(written.view.events)
    wrote_project = len(written.project_events) > len(written.view.project_events)
    with _writing(None, wait_s=wait_s) as conn:
        if where.slug is not None:
            _refresh(conn, where.project, where.slug, where.rounds_dir, wrote=wrote_round)
        # A round's verb that only read the project's log holds no lock on it, so that
        # log's row is left for whoever writes it.
        if where.slug is None or wrote_project:
            _refresh(conn, where.project, _PROJECT, where.rounds_dir, wrote=wrote_project)


def refresh(project: str, rounds_dir: Path, slug: str | None = None, *, env=None) -> Summary:
    """Bring the index up to one log as it stands, and answer from it: the round
    `<project>/<slug>` in the rounds folder `rounds_dir`, or the project's own log. For a
    command that shows a round. Raises `NoLog` for a round with no log."""
    with _writing(env) as conn:
        found = _refresh(conn, project, _PROJECT if slug is None else slug, rounds_dir,
                         wrote=False)
    if found is None:
        if slug is not None:
            raise NoLog(log.round_log(Path(rounds_dir) / slug))
        return Summary(project, None, Path(rounds_dir))
    return found


def rebuild(homes: Iterable[folders.Home], *, env=None) -> None:
    """Make the index what the logs of the projects `homes` say: a row for every log
    found there, and no row for anything else."""
    with _writing(env) as conn:
        kept = set()
        for home in homes:
            for slug in (_PROJECT, *folders.slugs(home.rounds_dir)):
                if _refresh(conn, home.project, slug, home.rounds_dir, wrote=False):
                    kept.add((home.project, slug))
        for project, slug in conn.execute("SELECT project, slug FROM logs").fetchall():
            if (project, slug) not in kept:
                _drop(conn, project, slug)


# -- reads, which write nothing -------------------------------------------------------------

def read(project: str, rounds_dir: Path, slug: str | None = None, *, env=None) -> Summary:
    """The round `<project>/<slug>` in the rounds folder `rounds_dir`, or with no slug the
    project's own log, from the index when its row is fresh and from the log itself when
    not. Writes nothing. Raises `NoLog` for a round with no log; a project with none
    holds nothing. Inside `needs.reading()` a log's summary is read once while the log
    is unchanged (`needs.kept_summary`)."""
    with _Lazy(env) as conn:
        return _kept(conn, project, _PROJECT if slug is None else slug, Path(rounds_dir),
                     env)


def rounds(project: str, rounds_dir: Path, *, env=None) -> list[Summary]:
    """Every round in the rounds folder `rounds_dir` of the project `project`, by slug, each
    as `read` gives it. Writes nothing."""
    found = []
    with _Lazy(env) as conn:
        for slug in folders.slugs(rounds_dir):
            try:
                found.append(_kept(conn, project, slug, Path(rounds_dir), env))
            except NoLog:  # removed since the folder was listed
                continue
    return found


def glance(project: str, rounds_dir: Path, *, whole: Callable[[Summary], bool],
           env=None, read_only: bool = False) -> list[Summary]:
    """Every round in the rounds folder `rounds_dir` of the project `project`, by slug,
    read with no more than a look over many rounds needs. A round whose row is of this
    version and was readable, and whose log is still the length the row was made from,
    is given from its row alone: no items, no landings, and the log not read, so a
    rewrite that keeps the log's length goes unseen. `whole` of that summary says
    whether it is read in full instead; every other round is as `read` gives it.
    With `read_only`, the index is opened read-only, whatever its journal mode."""
    rounds_dir = Path(rounds_dir)
    found = []
    with _reading(env, read_only=read_only) as conn:
        rows = {} if conn is None else _rows(conn, project)
        for slug in folders.slugs(rounds_dir):
            summary = _glanced(rows.get(slug), project, slug, rounds_dir)
            try:
                if summary is None or whole(summary):
                    summary = _kept(lambda: conn, project, slug, rounds_dir, env)
            except NoLog:  # removed since the folder was listed
                continue
            found.append(summary)
    return found


def landings(homes: Iterable[folders.Home], *, repo: str, target: str,
             env=None) -> list[Landed]:
    """Every landing on record for a build of the repo `repo` into the branch `target`,
    in any round of the projects `homes`, each as `read` gives its round, by project,
    then slug, then the log's order. A round whose log can't be read gives none.
    Writes nothing."""
    found = []
    for home in homes:
        for summary in rounds(home.project, home.rounds_dir, env=env):
            found += [Landed(summary.name, one) for one in summary.landings
                      if one.repo == repo and one.target == target]
    return found


def holding(kind: str, *, env=None) -> list[str] | None:
    """The projects whose own log has a row of `kind` (a key of `ITEMS`), made by this
    version's rules, in the order of their keys: one query. None when there is no index
    a read can use. Writes nothing."""
    found = holder_rows(kind, env=env)
    return None if found is None else [project for project, stale in found.items() if not stale]


def holder_rows(kind: str, *, env=None) -> dict[str, bool] | None:
    """The projects with a row of `kind` or a stale project log row, in key order.
    Each value says whether its row is stale. None when there is no usable index."""
    with _reading(env) as conn:
        if conn is None:
            return None
        try:
            found = conn.execute(
                "SELECT project, derived != ? FROM logs WHERE slug = ? AND (derived != ? "
                "OR EXISTS (SELECT 1 FROM items WHERE items.project = logs.project "
                "AND items.slug = logs.slug AND items.kind = ?)) ORDER BY project",
                (DERIVED, _PROJECT, DERIVED, kind)).fetchall()
        except sqlite3.Error:
            return None
    return {str(project): bool(stale) for project, stale in found}


def wait_rounds(*, env=None) -> list[tuple[str, str]] | None:
    """The open rounds and ideas, as `(project, slug)` in key order, whose log has a
    waiting item with an `until` code can read (`waits.items`), a put-off idea with a
    return date (`ideas.item`), or a row that is stale: one query. None when there is
    no usable index. Writes nothing."""
    with _reading(env) as conn:
        if conn is None:
            return None
        try:
            found = conn.execute(
                "SELECT logs.project, logs.slug FROM logs LEFT JOIN rounds ON "
                "rounds.project = logs.project AND rounds.slug = logs.slug "
                "WHERE logs.slug != ? AND (rounds.status IS NULL OR "
                "rounds.status IN (?, ?)) "
                "AND (logs.derived != ? OR EXISTS (SELECT 1 FROM items WHERE "
                "items.project = logs.project AND items.slug = logs.slug AND ("
                "(items.kind = ? AND json_extract(items.body, '$.until') IS NOT NULL) "
                "OR (items.kind = ? AND json_extract(items.body, '$.later_until') IS NOT NULL)))) "
                "ORDER BY logs.project, logs.slug",
                (_PROJECT, state.OPEN, state.IDEA, DERIVED, WAIT, IDEA)).fetchall()
        except sqlite3.Error:
            return None
    return [(str(project), str(slug)) for project, slug in found]


@dataclass(frozen=True)
class MatchedWords:
    """One match from the `words` table: its `project`, `slug` (None for a project's
    own log), `kind`, `id`, the distinct query words that matched, and how many of them
    were exact word matches."""

    project: str
    slug: str | None
    kind: str
    id: str
    matched: tuple[str, ...]
    exact: int


@dataclass(frozen=True)
class WordSearch:
    """What `search_words` read from the index for a set of projects: the matched rows,
    each round's `Summary` that a match or a grouped fix's group needs (by
    `(project, slug)`), each project log's `Summary` that a match needs (by project),
    and a line for each log that could not be read."""

    matches: tuple[MatchedWords, ...]
    rounds: Mapping[tuple[str, str], Summary]
    projects: Mapping[str, Summary]
    unreadable: tuple[str, ...] = ()


def _upper_prefix(word: str) -> str:
    """The smallest string greater than every string starting with `word`."""
    return word[:-1] + chr(ord(word[-1]) + 1)


def _sync_homes(homes: list[folders.Home], *, refresh: bool,
                env=None) -> tuple[dict[tuple[str, str], tuple[_Row, tuple[tuple[str, str, str], ...]]],
                                   set[tuple[str, str]], list[str]]:
    """Bring the index up to the logs of `homes`, touching only logs whose row is
    missing, stale, unreadable or of another length. Returns in-memory derived rows for
    any log not written to the index (`refresh` false or DB unavailable), the set of
    known `(project, slug)` pairs on disk, and unreadable reasons."""
    by_project = {home.project: home for home in homes}
    on_disk: dict[tuple[str, str], Path] = {}
    for home in homes:
        proj_path = _log_path(home.rounds_dir, _PROJECT)
        if proj_path.exists():
            on_disk[(home.project, _PROJECT)] = proj_path
        for slug in folders.slugs(home.rounds_dir):
            round_path = _log_path(home.rounds_dir, slug)
            if round_path.exists():
                on_disk[(home.project, slug)] = round_path

    stored_meta: dict[tuple[str, str], tuple[str, int, int, int]] = {}
    with _reading(env) as conn:
        if conn is not None and by_project:
            placeholders = ",".join("?" for _ in by_project)
            try:
                for project, slug, path, length, readable, derived in conn.execute(
                        "SELECT project, slug, path, length, readable, derived "
                        f"FROM logs WHERE project IN ({placeholders})",
                        tuple(by_project)):
                    stored_meta[(str(project), str(slug))] = (
                        str(path), int(length), int(readable), int(derived))
            except sqlite3.Error:
                stored_meta = {}

    stale: list[tuple[str, str]] = []
    for key, path in on_disk.items():
        meta = stored_meta.get(key)
        if meta is None:
            stale.append(key)
            continue
        stored_path, length, readable, derived = meta
        try:
            size = path.stat().st_size
        except OSError:
            stale.append(key)
            continue
        if derived != DERIVED or not readable or stored_path != str(path) or size != length:
            stale.append(key)

    vanished = [key for key in stored_meta if key not in on_disk]
    unreadable: list[str] = []
    in_memory: dict[tuple[str, str], tuple[_Row, tuple[tuple[str, str, str], ...]]] = {}

    if refresh and (stale or vanished):
        try:
            with _writing(env) as conn:
                for project, slug in vanished:
                    _drop(conn, project, slug)
                for project, slug in stale:
                    summary = _refresh(conn, project, slug, by_project[project].rounds_dir,
                                       wrote=False)
                    if summary is not None and summary.unreadable is not None:
                        unreadable.append(summary.unreadable.reason)
            return in_memory, set(on_disk), unreadable
        except (sqlite3.Error, OSError, store.StoreError):
            pass

    for project, slug in stale:
        path = on_disk[(project, slug)]
        try:
            data = path.read_bytes()
        except OSError:
            continue
        row, words_rows, error = _derive_with_words(project, slug, path, data)
        if error is not None:
            unreadable.append(error.reason)
            continue
        in_memory[(project, slug)] = (row, words_rows)
    return in_memory, set(on_disk), unreadable


def search_words(homes: Iterable[folders.Home], query_words: Sequence[str], *,
                 refresh: bool = True, env=None) -> WordSearch:
    """Find every entry in `homes` whose indexed words start with any word in
    `query_words`, reading rounds' index and never folding fresh logs. When
    `query_words` is empty, returns every idea in `homes` instead."""
    homes_list = list(homes)
    by_project = {home.project: home for home in homes_list}
    if not by_project:
        return WordSearch((), {}, {})
    in_memory, on_disk, unreadable = _sync_homes(homes_list, refresh=refresh, env=env)
    wanted = tuple(dict.fromkeys(query_words))

    matched_map: dict[tuple[str, str, str, str], tuple[set[str], set[str]]] = {}

    def record_hit(project: str, slug: str, kind: str, item_id: str,
                   qword: str, *, is_exact: bool) -> None:
        bucket = matched_map.setdefault((project, slug, kind, item_id), (set(), set()))
        bucket[0].add(qword)
        if is_exact:
            bucket[1].add(qword)

    with _reading(env) as conn:
        if not wanted:
            return _ideas_from_index(conn, by_project, in_memory, on_disk, unreadable)
        if conn is not None:
            placeholders = ",".join("?" for _ in by_project)
            projects_params = tuple(by_project)
            for qword in wanted:
                upper = _upper_prefix(qword)
                try:
                    found_rows = conn.execute(
                        "SELECT project, slug, kind, id, word FROM words "
                        f"WHERE word >= ? AND word < ? AND project IN ({placeholders})",
                        (qword, upper, *projects_params)).fetchall()
                except sqlite3.Error:
                    found_rows = ()
                for project, slug, kind, item_id, stored_word in found_rows:
                    key = (str(project), str(slug))
                    if key not in on_disk or key in in_memory:
                        continue
                    record_hit(str(project), str(slug), str(kind), str(item_id),
                               qword, is_exact=(str(stored_word) == qword))

        for (project, slug), (_row, words_rows) in in_memory.items():
            for kind, item_id, stored_word in words_rows:
                for qword in wanted:
                    if stored_word.startswith(qword):
                        record_hit(project, slug, kind, item_id, qword,
                                   is_exact=(stored_word == qword))

        matches = tuple(
            MatchedWords(
                project=project,
                slug=None if slug == _PROJECT else slug,
                kind=kind,
                id=item_id,
                matched=tuple(word for word in wanted if word in hit_words),
                exact=len(exact_words))
            for (project, slug, kind, item_id), (hit_words, exact_words)
            in matched_map.items())

        need_rounds = {(one.project, one.slug) for one in matches if one.slug is not None}
        need_projects = {one.project for one in matches if one.slug is None}
        project_summaries = _load_summaries(
            conn, [(project, _PROJECT) for project in need_projects],
            by_project, in_memory)
        # Grouped small fixes need their group round's summary to tell waiting from fixed.
        for one in matches:
            if one.kind == FIX and one.slug is None:
                proj_summary = project_summaries.get((one.project, _PROJECT))
                if proj_summary is None:
                    continue
                fix_item = next((item for item in proj_summary.of(FIX)
                                 if item.id == one.id), None)
                if fix_item is not None and fix_item.body.get("round"):
                    group_proj, _, group_slug = str(fix_item.body["round"]).partition("/")
                    if group_proj in by_project and group_slug:
                        need_rounds.add((group_proj, group_slug))
        # Parked questions waiting on another round need that round's status.
        for one in matches:
            if one.kind == QUESTION:
                summary_key = (one.project, _PROJECT if one.slug is None else one.slug)
                if one.slug is not None:
                    need_rounds.add((one.project, one.slug))
        round_summaries = _load_summaries(conn, list(need_rounds), by_project, in_memory)
        extra_rounds: set[tuple[str, str]] = set()
        for one in matches:
            if one.kind == QUESTION:
                holder = (project_summaries.get((one.project, _PROJECT)) if one.slug is None
                          else round_summaries.get((one.project, one.slug)))
                if holder is None:
                    continue
                q_item = next((item for item in holder.of(QUESTION)
                               if item.id == one.id), None)
                until = None if q_item is None else q_item.body.get("until")
                if isinstance(until, str) and until.startswith(questions.UNTIL_ROUND):
                    other = until[len(questions.UNTIL_ROUND):]
                    other_proj, _, other_slug = other.partition("/")
                    if other_proj in by_project and other_slug:
                        extra_rounds.add((other_proj, other_slug))
        if extra_rounds - set(round_summaries):
            round_summaries.update(_load_summaries(
                conn, list(extra_rounds - set(round_summaries)), by_project, in_memory))

    return WordSearch(
        matches=matches,
        rounds=round_summaries,
        projects={project: summary for (project, _), summary in project_summaries.items()},
        unreadable=tuple(unreadable))


def _ideas_from_index(conn, by_project: Mapping[str, folders.Home], in_memory,
                      on_disk: set[tuple[str, str]],
                      unreadable: list[str]) -> WordSearch:
    """Return every idea across `by_project` as `WordSearch`, for `find` with no words."""
    idea_keys: set[tuple[str, str]] = set()
    if conn is not None:
        placeholders = ",".join("?" for _ in by_project)
        try:
            for project, slug in conn.execute(
                    f"SELECT project, slug FROM rounds WHERE status = ? "
                    f"AND project IN ({placeholders})",
                    (state.IDEA, *by_project)):
                key = (str(project), str(slug))
                if key in on_disk and key not in in_memory:
                    idea_keys.add(key)
        except sqlite3.Error:
            pass
    for (project, slug), (row, _words) in in_memory.items():
        if slug != _PROJECT and row.status == state.IDEA:
            idea_keys.add((project, slug))
    round_summaries = _load_summaries(conn, sorted(idea_keys), by_project, in_memory)
    matches = tuple(
        MatchedWords(project=project, slug=slug, kind=ROUND, id="", matched=(), exact=0)
        for project, slug in sorted(idea_keys)
        if (project, slug) in round_summaries)
    return WordSearch(matches=matches, rounds=round_summaries, projects={},
                      unreadable=tuple(unreadable))


def _load_summaries(conn, keys: list[tuple[str, str]],
                    by_project: Mapping[str, folders.Home],
                    in_memory) -> dict[tuple[str, str], Summary]:
    """Load `Summary` objects for `keys` in bulk from `conn` and `in_memory`."""
    found: dict[tuple[str, str], Summary] = {}
    need_sql: list[tuple[str, str]] = []
    for key in keys:
        project, slug = key
        if key in in_memory:
            row, _words = in_memory[key]
            found[key] = _summary(row, None, by_project[project].rounds_dir, None)
        elif conn is not None:
            need_sql.append(key)
    if not need_sql or conn is None:
        return found
    # Batch SQL queries in chunks to stay well below SQLite's parameter limit.
    chunk_size = 200
    for start in range(0, len(need_sql), chunk_size):
        chunk = need_sql[start:start + chunk_size]
        clause = " OR ".join("(project = ? AND slug = ?)" for _ in chunk)
        params = tuple(part for pair in chunk for part in pair)
        meta: dict[tuple[str, str], tuple] = {}
        try:
            for row in conn.execute(
                    "SELECT logs.project, logs.slug, logs.path, logs.length, logs.sha256, "
                    "logs.readable, logs.changed_since, rounds.status, rounds.flow, "
                    "rounds.ended, rounds.lead, rounds.description "
                    "FROM logs LEFT JOIN rounds USING (project, slug) "
                    f"WHERE {clause.replace('project', 'logs.project').replace('slug', 'logs.slug')}",
                    params):
                meta[(str(row[0]), str(row[1]))] = row
        except sqlite3.Error:
            continue
        items_by_key: dict[tuple[str, str], list[Item]] = {}
        landings_by_key: dict[tuple[str, str], list[builds.Landing]] = {}
        try:
            for project, slug, kind, item_id, body in conn.execute(
                    "SELECT project, slug, kind, id, body FROM items "
                    f"WHERE {clause} ORDER BY position", params):
                items_by_key.setdefault((str(project), str(slug)), []).append(
                    Item(str(kind), str(item_id), json.loads(body)))
            for row in conn.execute(
                    "SELECT project, slug, stage, build, n, repo, target, landing, "
                    "target_before, tip FROM landings "
                    f"WHERE {clause} ORDER BY position", params):
                landings_by_key.setdefault((str(row[0]), str(row[1])), []).append(
                    builds.Landing(*row[2:]))
        except (sqlite3.Error, ValueError):
            continue
        for key, row in meta.items():
            project, slug = key
            (_p, _s, path, length, digest, readable, changed_since, status, flow,
             ended_raw, lead, description) = row
            if not readable:
                continue
            try:
                ended = None if ended_raw is None else json.loads(ended_raw)
            except ValueError:
                continue
            built = _Row(project, slug, str(path), int(length), str(digest),
                         readable=True, status=status, flow=flow,
                         items=tuple(items_by_key.get(key, ())), ended=ended,
                         landings=tuple(landings_by_key.get(key, ())), lead=lead,
                         description=description)
            found[key] = _summary(built, None, by_project[project].rounds_dir,
                                  changed_since)
    return found


def usable(*, env=None) -> bool:
    """Whether there is an index a read can use: a file of this code's schema that
    opens. With none, every read answers from the logs. Writes nothing."""
    with _reading(env) as conn:
        return conn is not None


@dataclass(frozen=True)
class Compared:
    """What `compared` found: the ways the index `differ`s from the logs, how many `logs`
    there are, and how many of them were compared `whole`."""

    differ: list[Disagreement]
    logs: int
    whole: int


def disagreements(homes: Iterable[folders.Home], *, env=None) -> list[Disagreement]:
    """Every way the index differs from the logs of the projects `homes`: a log with no
    row, a row whose log has changed since or says something else than the log does, and
    a row with no log. Empty when they agree, and when there is no index yet: the next
    write makes one. Writes nothing."""
    return compared(homes, env=env).differ


def compared(homes: Iterable[folders.Home], *, newest: int | None = None,
             env=None) -> Compared:
    """`disagreements`, and how much was compared. Every log's bytes are held against
    those its row was made from; what the row says is held against the log only for the
    `newest` logs, by when each was last written, or for all without it, since that
    folds the whole log."""
    homes = list(homes)
    found: list[Disagreement] = []
    with _reading(env) as conn:
        if conn is None:
            return Compared(found, 0, 0)
        whole = None if newest is None else _newest(homes, newest)
        seen = set()
        for home in homes:
            for slug in (_PROJECT, *folders.slugs(home.rounds_dir)):
                name = home.project if slug == _PROJECT else f"{home.project}/{slug}"
                path = _log_path(Path(home.rounds_dir), slug)
                try:
                    data = path.read_bytes()
                except FileNotFoundError:
                    continue
                seen.add((home.project, slug))
                stored = _stored(conn, home.project, slug)
                if stored is None:
                    found.append(Disagreement(name, "has a log and no row in the index"))
                elif not _fresh(stored, path, data):
                    found.append(Disagreement(
                        name, "has a log that changed since the index last read it"))
                elif ((whole is None or path in whole)
                      and stored.row != _derive(home.project, slug, path, data)[0]):
                    found.append(Disagreement(
                        name, "has rows in the index that its log does not give"))
        for project, slug in conn.execute("SELECT project, slug FROM logs ORDER BY 1, 2"):
            if (project, slug) not in seen:
                name = project if slug == _PROJECT else f"{project}/{slug}"
                found.append(Disagreement(name, "has a row in the index and no log"))
    return Compared(found, len(seen), len(seen) if whole is None else len(whole))


def _newest(homes: Iterable[folders.Home], count: int) -> set[Path]:
    """The `count` logs of `homes` written last."""
    written = []
    for home in homes:
        for slug in (_PROJECT, *folders.slugs(home.rounds_dir)):
            path = _log_path(Path(home.rounds_dir), slug)
            with suppress(OSError):
                written.append((path.stat().st_mtime_ns, path))
    return {path for _at, path in sorted(written, reverse=True)[:count]}


# -- a log, as the index holds it ---------------------------------------------------------

@dataclass(frozen=True)
class _Row:
    """Everything the index keeps that the log's bytes alone decide."""

    project: str
    slug: str
    path: str
    length: int
    sha256: str
    readable: bool
    status: str | None = None
    flow: str | None = None
    items: tuple[Item, ...] = ()
    ended: Mapping | None = None
    landings: tuple[builds.Landing, ...] = ()
    lead: str | None = None
    description: str | None = None


@dataclass(frozen=True)
class _Stored:
    """A row as found in the index, with what depends on when it was made."""

    row: _Row
    derived: int
    seen_at: str
    changed_since: str | None


def _log_path(rounds_dir: Path, slug: str) -> Path:
    return log.project_log(rounds_dir) if slug == _PROJECT else log.round_log(rounds_dir / slug)


def _words_of(project: str, slug: str, folded: state.State,
              items: tuple[Item, ...]) -> tuple[tuple[str, str, str], ...]:
    """The searchable words derived from one log: `(kind, id, word)` tuples, each cut
    and folded by `moxi.words.cut`."""
    found: list[tuple[str, str, str]] = []

    def add(kind: str, item_id: str, parts: Iterable[object]) -> None:
        text = " ".join(str(one) for one in parts if isinstance(one, str) and one)
        for token in word_cut.cut(text):
            found.append((kind, item_id, token))

    if slug != _PROJECT:
        parts: list[object] = [project, slug, folded.description, folded.parent,
                               folded.for_round]
        for note in folded.notes:
            parts.extend(note.get(key) for key in ("said", "asked", "so_far", "next"))
        if folded.started is not None:
            parts.append(folded.started.get("said"))
        for event in folded.history:
            kind = event.get("type")
            if kind in ("idea.later", "go.tried"):
                parts.append(event.get("said"))
            elif kind == "finished.line":
                parts.append(event.get("line"))
            elif kind == "idea.taken_in":
                parts.extend((event.get("idea"), event.get("description"),
                              event.get("said")))
        for question in folded.questions:
            parts.append(question.id)
            parts.append(question.text)
            parts.extend(question.tags)
            parts.extend(line for _k, line in question.options)
        for one in folded.rulings:
            if one.revoked_by is not None:
                continue
            parts.extend((one.id, one.text, one.said, *one.tags))
        add(ROUND, "", parts)
        if not state.ended(folded.status):
            for item in items:
                if item.kind != QUESTION:
                    continue
                opts = item.body.get("options") or {}
                q_parts = [item.id, item.body.get("text"),
                           *(item.body.get("tags") or ()),
                           *(opts.values() if isinstance(opts, Mapping) else ())]
                add(QUESTION, item.id, q_parts)
    else:
        for item in items:
            if item.kind == LATER:
                l_parts = [item.id, item.body.get("text"), item.body.get("round"),
                           item.body.get("owner"), item.body.get("stage"),
                           item.body.get("reason"), *(item.body.get("until") or ())]
                add(LATER, item.id, l_parts)
            elif item.kind == FIX:
                f_parts = [item.id, item.body.get("text"),
                           *(item.body.get("packages") or ()),
                           *(item.body.get("files") or ())]
                add(FIX, item.id, f_parts)
            elif item.kind == QUESTION:
                opts = item.body.get("options") or {}
                q_parts = [item.id, item.body.get("text"),
                           *(item.body.get("tags") or ()),
                           *(opts.values() if isinstance(opts, Mapping) else ())]
                add(QUESTION, item.id, q_parts)
    return tuple(found)


def _derive_with_words(project: str, slug: str, path: Path,
                       data: bytes) -> tuple[_Row, tuple[tuple[str, str, str], ...],
                                             Unreadable | None]:
    """The row and searchable words the bytes `data` of the log `path` give, and the
    error when they can't be read as a log."""
    digest = hashlib.sha256(data).hexdigest()
    try:
        # A round's log is read as a round's: one that opens no round is unreadable.
        parse = log.parse if slug == _PROJECT else log.parse_round
        folded = state.fold(parse(path, data))
    except Unreadable as exc:
        return _Row(project, slug, str(path), len(data), digest, readable=False), (), exc
    items = tuple(Item(kind, item_id, _plain(body))
                  for kind, listed in ITEMS.items() for item_id, body in listed(folded))
    row = _Row(project, slug, str(path), len(data), digest, readable=True,
               status=folded.status, flow=folded.flow, items=items,
               ended=_ended(folded),
               landings=builds.landings(folded) if slug != _PROJECT else (),
               lead=folded.lead,
               description=folded.description if slug != _PROJECT else None)
    return row, _words_of(project, slug, folded, items), None


def _derive(project: str, slug: str, path: Path,
            data: bytes) -> tuple[_Row, Unreadable | None]:
    """The row the bytes `data` of the log `path` give, and the error when they can't be
    read as a log."""
    row, _words, error = _derive_with_words(project, slug, path, data)
    return row, error


def _ended(folded: state.State) -> dict | None:
    """How the round ended, as the index keeps it, or None while it has not."""
    end = folded.ended
    if end is None:
        return None
    data = {"how": end.how, "by": end.by, "record": end.record, "at": end.at,
            "numbers": end.numbers}
    if end.taken_into is not None:
        data["taken_into"] = end.taken_into
    return data


def _plain(body: Mapping) -> dict:
    """`body` as it reads back from the index, so a row derived and a row stored are
    equal when they hold the same."""
    return json.loads(json.dumps(body))


def _fresh(stored: _Stored | None, path: Path, data: bytes, *,
           digest: str | None = None) -> bool:
    """Whether the row `stored` was made from exactly the bytes `data` of `path`, by
    this version's rules. `digest` is the SHA-256 of `data` where the caller has it."""
    return (stored is not None and stored.derived == DERIVED
            and stored.row.path == str(path) and stored.row.length == len(data)
            and stored.row.sha256 == (digest or hashlib.sha256(data).hexdigest()))


def _changed_since(stored: _Stored | None, path: Path, data: bytes, *,
                   digest: str | None = None) -> str | None:
    """Since when the log `path`, now holding `data`, is known to have changed outside
    this machine, or None: the time already kept, else the time the row's bytes were
    seen when they are no longer how the file starts. `digest` is the SHA-256 of `data`
    where the caller has it, which is the start's when the length is the row's."""
    if stored is None or stored.row.path != str(path):
        return None
    if stored.changed_since is not None:
        return stored.changed_since
    known = stored.row.length
    if len(data) < known:
        return stored.seen_at
    start = (digest if digest is not None and len(data) == known
             else hashlib.sha256(data[:known]).hexdigest())
    return stored.seen_at if start != stored.row.sha256 else None


def _summary(row: _Row, error: Unreadable | None, rounds_dir: Path,
             changed_since: str | None) -> Summary:
    project_own = row.slug == _PROJECT
    return Summary(project=row.project, slug=None if project_own else row.slug,
                   log_dir=rounds_dir if project_own else rounds_dir / row.slug,
                   status=row.status, flow=row.flow, items=row.items,
                   changed_since=changed_since, unreadable=error, ended=row.ended,
                   landings=row.landings, lead=row.lead, description=row.description)


class _Lazy:
    """The index open for a read (`_reading`), opened the first time the block calls
    it, so a block whose every summary is kept opens nothing."""

    def __init__(self, env):
        self.env = env
        self.stack = ExitStack()
        self.conn = None
        self.opened = False

    def __enter__(self) -> Callable[[], sqlite3.Connection | None]:
        return self.get

    def get(self) -> sqlite3.Connection | None:
        if not self.opened:
            self.conn = self.stack.enter_context(_reading(self.env))
            self.opened = True
        return self.conn

    def __exit__(self, *exc) -> None:
        self.stack.close()


def _kept(conn: Callable[[], sqlite3.Connection | None], project: str, slug: str,
          rounds_dir: Path, env) -> Summary:
    """`_read` of one log, with the index `conn()` gives; inside `needs.reading()`, and
    with no `env` of its own, the block's summary while the log is unchanged."""
    if env is not None:
        return _read(conn(), project, slug, rounds_dir)
    # The block is the needs module's, which reads through the write path that
    # updates this index: it is loaded when a summary is first read.
    from . import needs
    return needs.kept_summary(("index", project, slug, str(rounds_dir)),
                              _log_path(rounds_dir, slug),
                              lambda: _read(conn(), project, slug, rounds_dir))


def _read(conn, project: str, slug: str, rounds_dir: Path) -> Summary:
    path = _log_path(rounds_dir, slug)
    try:
        data = path.read_bytes()
    except FileNotFoundError:
        if slug != _PROJECT:
            raise NoLog(path) from None
        return Summary(project, None, rounds_dir)
    stored = None if conn is None else _stored(conn, project, slug)
    digest = hashlib.sha256(data).hexdigest()
    changed_since = _changed_since(stored, path, data, digest=digest)
    if _fresh(stored, path, data, digest=digest) and stored.row.readable:
        return _summary(stored.row, None, rounds_dir, changed_since)
    # Stale, or a log that could not be read (its error is not kept): the log itself
    # answers, and the row stays as it is.
    row, error = _derive(project, slug, path, data)
    return _summary(row, error, rounds_dir, changed_since)


# -- the store ------------------------------------------------------------------------------

@contextmanager
def _writing(env, *, wait_s: float = WRITE_WAIT_S) -> Iterator[sqlite3.Connection]:
    """The index open for a change, made and brought to this schema when need be, inside
    one transaction, each lock waited for up to `wait_s`."""
    conn = store.connect(paths.index_file(env), timeout_s=wait_s)
    try:
        store.migrate(conn, STEPS)
        with store.transaction(conn):
            yield conn
    finally:
        conn.close()


@contextmanager
def _reading(env, *, read_only: bool = False) -> Iterator[sqlite3.Connection | None]:
    """The index open for a read, or None when there is none a read can use: no file,
    one not set up yet, one of another schema, or one that can't be opened. A read then
    answers from the logs. With `read_only`, opening leaves the database and any
    pending WAL untouched."""
    conn = _open(paths.index_file(env), read_only=read_only)
    try:
        yield conn
    finally:
        if conn is not None:
            conn.close()


def _open(path: Path, *, read_only: bool = False) -> sqlite3.Connection | None:
    try:
        if os.path.getsize(path) == 0:
            # Created a moment ago by a write that has not set it up; opening it for a
            # read must not do that for it.
            return None
        conn = (store.connect_read_only(path) if read_only
                else store.connect(path, create=False))
    except (OSError, store.StoreError, sqlite3.Error):
        return None
    try:
        version = int(conn.execute("PRAGMA user_version").fetchone()[0])
    except sqlite3.Error:
        version = None
    if version != len(STEPS):
        conn.close()
        return None
    return conn


def _stored(conn, project: str, slug: str) -> _Stored | None:
    """The row of one log as the index holds it, or None: no row, or an index that
    can't be read, which is the same to a caller that then reads the log."""
    try:
        found = conn.execute(
            "SELECT logs.path, logs.length, logs.sha256, logs.readable, logs.derived, "
            "logs.seen_at, logs.changed_since, rounds.status, rounds.flow, "
            "rounds.ended, rounds.lead, rounds.description "
            "FROM logs LEFT JOIN rounds USING (project, slug) "
            "WHERE logs.project = ? AND logs.slug = ?", (project, slug)).fetchone()
        if found is None:
            return None
        items = tuple(Item(kind, item_id, json.loads(body)) for kind, item_id, body in
                      conn.execute("SELECT kind, id, body FROM items WHERE project = ? "
                                   "AND slug = ? ORDER BY position", (project, slug)))
        landed = tuple(builds.Landing(*found) for found in conn.execute(
            "SELECT stage, build, n, repo, target, landing, target_before, tip "
            "FROM landings "
            "WHERE project = ? AND slug = ? ORDER BY position", (project, slug)))
    except (sqlite3.Error, ValueError):
        return None
    (path, length, digest, readable, derived, seen_at, changed_since, status, flow,
     ended, lead, description) = found
    try:
        ended = None if ended is None else json.loads(ended)
    except ValueError:
        return None
    return _Stored(_Row(project, slug, path, length, digest, bool(readable), status, flow,
                        items, ended, landed, lead, description), derived, seen_at,
                   changed_since)


def _rows(conn, project: str) -> dict[str, tuple]:
    """Each log's row of the project `project` as the index holds it, by slug, without
    its items or landings; none where the index can't be read."""
    try:
        return {found[0]: found[1:] for found in conn.execute(
            "SELECT logs.slug, logs.path, logs.length, logs.readable, logs.derived, "
            "logs.changed_since, rounds.status, rounds.flow, rounds.ended, rounds.lead, "
            "rounds.description "
            "FROM logs LEFT JOIN rounds USING (project, slug) WHERE logs.project = ?",
            (project,))}
    except sqlite3.Error:
        return {}


def _glanced(row: tuple | None, project: str, slug: str, rounds_dir: Path) -> Summary | None:
    """One round's summary from its row `row` alone, or None where the row can't stand
    for the log unread: no row, one of another version or file, a log that could not be
    read, or one no longer of the row's length."""
    if row is None:
        return None
    (path, length, readable, derived, changed_since, status, flow, ended, lead,
     description) = row
    log_path = _log_path(rounds_dir, slug)
    if derived != DERIVED or not readable or path != str(log_path):
        return None
    try:
        if log_path.stat().st_size != length:
            return None
        ended = None if ended is None else json.loads(ended)
    except (OSError, ValueError):
        return None
    return Summary(project=project, slug=slug, log_dir=rounds_dir / slug, status=status,
                   flow=flow, changed_since=changed_since, ended=ended, lead=lead,
                   description=description)


def _refresh(conn, project: str, slug: str, rounds_dir: Path, *, wrote: bool) -> Summary | None:
    """Make one log's rows what the log says now, inside the caller's transaction, and
    answer from them; None, with its rows removed, when the log is not there. `wrote`
    says an event was just appended here, which ends a changed-outside notice."""
    rounds_dir = Path(rounds_dir)
    path = _log_path(rounds_dir, slug)
    try:
        # Read inside the transaction: of two refreshes of one log, the one that writes
        # its row last is then the one that read the file last.
        data = path.read_bytes()
    except FileNotFoundError:
        _drop(conn, project, slug)
        return None
    changed_since = None if wrote else _changed_since(_stored(conn, project, slug), path,
                                                      data)
    row, words_rows, error = _derive_with_words(project, slug, path, data)
    _drop(conn, project, slug)
    _put(conn, row, rounds_dir, seen_at=log.stamp(), changed_since=changed_since,
         words_rows=words_rows)
    return _summary(row, error, rounds_dir, changed_since)


def _put(conn, row: _Row, rounds_dir: Path, *, seen_at: str, changed_since: str | None,
         words_rows: tuple[tuple[str, str, str], ...] = ()) -> None:
    conn.execute("INSERT INTO logs (project, slug, path, length, sha256, readable, "
                 "derived, seen_at, changed_since) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                 (row.project, row.slug, row.path, row.length, row.sha256,
                  int(row.readable), DERIVED, seen_at, changed_since))
    if row.slug != _PROJECT:
        conn.execute("INSERT INTO rounds (project, slug, folder, status, flow, ended, "
                     "lead, description) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                     (row.project, row.slug, str(rounds_dir / row.slug), row.status, row.flow,
                      None if row.ended is None
                      else json.dumps(row.ended, sort_keys=True), row.lead,
                      row.description))
    conn.executemany(
        "INSERT INTO items (project, slug, kind, id, position, body) "
        "VALUES (?, ?, ?, ?, ?, ?)",
        [(row.project, row.slug, item.kind, item.id, position,
          json.dumps(item.body, sort_keys=True))
         for position, item in enumerate(row.items)])
    conn.executemany(
        "INSERT INTO landings (project, slug, position, stage, build, n, repo, target, "
        "landing, target_before, tip) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        [(row.project, row.slug, position, one.stage, one.build, one.n, one.repo,
          one.target, one.landing, one.target_before, one.tip)
         for position, one in enumerate(row.landings)])
    if words_rows:
        conn.executemany(
            "INSERT OR IGNORE INTO words (project, slug, kind, id, word) "
            "VALUES (?, ?, ?, ?, ?)",
            [(row.project, row.slug, kind, item_id, word)
             for kind, item_id, word in words_rows])


def _drop(conn, project: str, slug: str) -> None:
    for table in ("logs", "rounds", "items", "landings", "words"):
        conn.execute(f"DELETE FROM {table} WHERE project = ? AND slug = ?", (project, slug))


__all__ = ["STEPS", "DERIVED", "QUESTION", "STAGE", "VERSION", "VERDICT", "THREAD", "STEP",
           "BUILD", "WAIT", "DECISION", "STANDING", "SWITCH", "HOLD", "LEVEL",
           "SPAN", "TIMES", "LATER", "UNCHECKED", "FINISHED", "IDEA", "FIX", "ROUND",
           "PENDING", "ITEMS", "Item", "Summary", "Landed", "Disagreement",
           "MatchedWords", "WordSearch", "on_append", "refresh", "rebuild", "read",
           "rounds", "glance", "landings", "holding", "wait_rounds", "search_words",
           "usable", "disagreements"]
