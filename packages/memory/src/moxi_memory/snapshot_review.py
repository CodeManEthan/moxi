"""Settling a memory snapshot's moment: the markers and the review.

The moment is set by the person cutting the snapshot, never inferred. What this module
does is show that person what most likely carries the test's prompt or its plan, and
refuse the cut until each such record is settled. It writes nothing outside the part
folder of the cut it serves.

**Markers.** A marker is a line of a file in config `snapshot.marker_files` or one named
by `--markers` (the prompts of every hand-test set), or the prompt file's opening, its
first `OPENING_WORDS` words. A line holding fewer than `snapshot.marker_min_words` words
stops the cut, naming its file and line; a blank line is skipped. A marker matches where
its words stand in that order with nothing between them. The cut refuses a name whose
words stand in a marker.

- **In the index** (`index_hits`): each marker is an FTS5 phrase over the copy's rows and
  tool-result tails dated before the moment; each session's earliest hit is the one that
  counts. With `--sweep-transcripts`, sessions also reads every transcript file a cut
  list for the moment would hold, up to its byte (`moxi_sessions.api.find_markers`),
  since the index holds only the end of each tool result; an earlier hit there wins.
- **A session with a hit keeps its lead-up**: it is cut just before its hit's record, in
  the index, the state template and the cut list. A hit in a message the person at the
  keyboard typed (`TYPED`: a user message whose writer is the person, or one whose
  harness doesn't say who wrote it) is not cut alone, since that may be where they first
  said it: it waits
  for `--cut-session` (the same cut, asked for by name), `--keep-session` (kept to the
  moment, the marker not applied) or `--exclude-session` (left out whole), and the cut
  refuses until one is given. `--cut-session` naming a session with no hit is refused.
- **In the notes** (`drop_marked_notes`): each notes file the snapshot froze whose text
  holds a marker is removed from the frozen copy and listed in `excluded.jsonl`.

**The review** runs when a prompt file is given. It reads the live index (read-only) over
the `snapshot.review_days` before the moment, and the notes the snapshot froze whose live
file changed in those days (or is gone), and lists, oldest first:

- every record that holds the prompt's opening as a phrase;
- the `snapshot.review_shown` records that share the most of the prompt's subject: each
  word of the prompt, glue words (`weigh.load_glue`) dropped, is weighed by how rare it is
  in the index, `ln(1 + (N + 1) / (n + 1))` for a word in `n` of the index's `N` rows and
  tails, words of one stem counted once; a record scores the weights of the words it
  holds. There is no cutoff, so a word common in a project still counts, for less.

Each listed record shows its session or notes file, time, kind (`typed`, `agent`,
`tool call`, `tool result`, or the writer of a delivered message), the words it shares
and a `SNIPPET_CHARS` snippet. Each listed index record must be settled: its session left
out, kept (`--keep-session`), run in a snapshot seat (the runs ledger), cut at a marker
before it, or in a harness no snapshot holds. Each listed notes file must be kept by
`--keep-notes` (its path, or its path under its notes folder); `--exclude-notes` leaves it
out of the copy, so it is not listed again. Otherwise the cut refuses, listing each
unsettled record with the ways to settle it, or to move the moment to its time or
earlier.

The manifest keeps how it was settled: each listed session id or notes path, its time,
score, kind and how it was settled, with a SHA-256 of the prompt and of each marker file,
and never their text, nor any record's.
"""

from __future__ import annotations

import hashlib
import math
import os
import re
import sqlite3
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from . import index, settings
from .snapshot import Refused

#: How many of the prompt's first words are its opening.
OPENING_WORDS = 12
#: How long a listed record's snippet is, in characters.
SNIPPET_CHARS = 200
#: Seconds in a day.
DAY_S = 86_400
#: How each hit, listed record or marker session was settled.
CUT = "cut"
KEPT = "kept"
EXCLUDED = "excluded"
RUN = "run"
HARNESS = "harness"
MARKER = "marker"
#: The harnesses a snapshot's transcripts hold; a session of any other is left out.
SNAPSHOT_HARNESSES = ("claude", "codex", "pi")
#: The kind a listed record or a marker hit shows for a message the person typed.
TYPED = "typed"

_WORD = re.compile(r"\w+")
_PERSON = "person"
_MODEL = "model"
_UNKNOWN = "unknown"


# -- words -------------------------------------------------------------------------------

def tokens(text: str) -> list[str]:
    """`text`'s tokens, case folded, in order, cut as the index tokenizer cuts text."""
    return [word.casefold() for word in _words(text)]


def _opening_words(prompt: str) -> tuple[str, ...]:
    """The prompt's first `OPENING_WORDS` words as written, not case folded."""
    return tuple(_words(prompt)[:OPENING_WORDS])


def _words(text: str) -> list[str]:
    from .search import token_char

    out, word = [], []
    for ch in text:
        if token_char(ch):
            word.append(ch)
            continue
        if word:
            out.append("".join(word))
            word = []
    if word:
        out.append("".join(word))
    return out


def _phrase_query(words: Sequence[str]) -> str:
    return '"' + " ".join(words).replace('"', '""') + '"'


def _plain(text: str) -> str:
    return " " + " ".join(_WORD.findall(text.casefold())) + " "


# -- markers -----------------------------------------------------------------------------

@dataclass(frozen=True)
class Marker:
    """One marker: its words, where it came from (a file and line, or the prompt), and how
    a file shows it: a marker line as fixed text, the prompt's opening as its words as
    written, in order, whatever stands between them (punctuation, spaces, line breaks)."""

    words: tuple[str, ...]
    source: str
    line: int
    text: str = ""
    opening: tuple[str, ...] = ()

    @property
    def plain(self) -> str:
        return " " + " ".join(_WORD.findall(" ".join(self.words))) + " "

    def opening_in(self, text: str) -> bool:
        """Whether `text` holds the opening's words, as written and in order, with only
        characters that are no part of a word between them."""
        if not self.opening:
            return False
        return " " + " ".join(self.opening) + " " in " " + " ".join(_words(text)) + " "


@dataclass
class Markers:
    """The markers of one cut and the files they came from, for the manifest."""

    markers: list[Marker] = field(default_factory=list)
    files: list[dict[str, Any]] = field(default_factory=list)
    prompt_opening: bool = False

    def texts(self) -> list[str]:
        return [" ".join(m.words) for m in self.markers]

    def holds(self, text: str) -> bool:
        plain = _plain(text)
        return any(m.plain in plain for m in self.markers)

    def keys(self) -> list[bytes | None]:
        """For each marker its longest ASCII word as bytes, which a text holding the
        marker holds in some case."""
        out: list[bytes | None] = []
        for m in self.markers:
            ascii_words = [w for w in _WORD.findall(" ".join(m.words)) if w.isascii()]
            out.append(max(ascii_words, key=len).encode() if ascii_words else None)
        return out


def load_markers(files: Iterable[str], *, prompt: str | None, min_words: int) -> Markers:
    """The marker lines of `files` and the opening of `prompt`. Raises `Refused` for a
    file that can't be read and for a line or opening of fewer than `min_words` words."""
    fix = (f"make each marker line at least {min_words} words, or lower "
           "snapshot.marker_min_words")
    out = Markers()
    seen: set[str] = set()
    for name in files:
        path = os.path.abspath(os.path.expanduser(name))
        if path in seen:
            continue
        seen.add(path)
        try:
            data = Path(path).read_bytes()
        except OSError as exc:
            raise Refused(f"marker file {path} can't be read: {exc.strerror or exc}",
                          "name a marker file that exists") from None
        count = 0
        for number, line in enumerate(data.decode("utf-8", errors="replace").splitlines(),
                                      start=1):
            words = tokens(line)
            if not words:
                continue
            if len(words) < min_words:
                raise Refused(f"marker file {path} line {number} holds {len(words)} words, "
                              f"fewer than {min_words}: {line.strip()[:80]}", fix)
            out.markers.append(Marker(tuple(words), path, number, text=line.strip()))
            count += 1
        out.files.append({"path": path, "sha256": hashlib.sha256(data).hexdigest(),
                          "lines": count})
    if prompt is not None:
        words = tokens(prompt)[:OPENING_WORDS]
        if len(words) < min_words:
            raise Refused(f"the prompt file's opening holds {len(words)} words, fewer than "
                          f"{min_words}, too few to mark the test", fix)
        out.markers.append(Marker(tuple(words), "prompt", 0,
                                  opening=_opening_words(prompt)))
        out.prompt_opening = True
    return out


def check_name(name: str, markers: Markers) -> None:
    """Raise `Refused` when `name`'s words stand in a marker."""
    words = " " + " ".join(_WORD.findall(name.replace("-", " ").casefold())) + " "
    if any(words in m.plain for m in markers.markers):
        raise Refused(f"the name {name} stands in a marker, so it would name the test",
                      "choose a name that says nothing of the test, such as p5")


@dataclass
class Hit:
    """A session's earliest marker hit: its harness, the hit record's time, its kind
    (`TYPED` for a message the person typed), and where it was found (`index` or
    `transcript`)."""

    harness: str
    session: str
    time: float
    kind: str
    found_in: str


def _kind(kind: str | None, writer: str | None) -> str:
    from .rows import TOOL

    if writer == _PERSON or (writer in (None, _UNKNOWN) and kind == "user"):
        return TYPED
    if kind in (TOOL, "tool_call"):
        return "tool call"
    if kind in ("tool_result", "result"):
        return "tool result"
    if writer in (None, _MODEL, _UNKNOWN):
        return "agent"
    return writer


def index_hits(conn: sqlite3.Connection, markers: Markers, *, at: float) -> dict[str, Hit]:
    """Each session's earliest record dated before `at` holding a marker, in the index
    `conn` reads."""
    wrote = "r.writer" if index.has_writer(conn) else "NULL"
    out: dict[str, Hit] = {}
    for marker in markers.markers:
        query = _phrase_query(marker.words)
        found = list(conn.execute(
            f"SELECT r.harness, r.session_id, r.time, r.kind, {wrote} FROM rows_fts "
            "JOIN rows AS r ON r.id = rows_fts.rowid WHERE rows_fts MATCH ? "
            "AND r.time < ?", (query, at)))
        found += conn.execute(
            "SELECT r.harness, r.session_id, r.time, 'tool_result', NULL FROM tails_fts "
            "JOIN tails AS r ON r.id = tails_fts.rowid WHERE tails_fts MATCH ? "
            "AND r.time < ?", (query, at)).fetchall()
        for harness, session, when, kind, writer in found:
            held = out.get(session)
            if held is None or when < held.time:
                out[session] = Hit(harness, session, float(when), _kind(kind, writer),
                                   "index")
    return out


def transcript_hits(markers: Markers, *, at: float) -> tuple[dict[str, Hit], int]:
    """Each session's earliest hit in the transcript files a cut list for `at` would
    hold, and how many files were read."""
    from .snapshot import sessions_api

    api = sessions_api()
    found = api.find_markers(at, markers.texts())
    out = {}
    for session, hit in found.hits.items():
        kind = TYPED if (hit.kind == "message" and hit.writer in (_PERSON, _UNKNOWN)) \
            else _kind(hit.kind, hit.writer)
        out[session] = Hit(hit.harness, session, float(hit.time), kind, "transcript")
    return out, found.files


# -- the review ------------------------------------------------------------------------------

@dataclass
class Listed:
    """One record the review lists: an index row or tail (`session` set) or a notes file
    (`notes` set, its live path; `rel` its path under its notes folder)."""

    time: float
    score: float
    kind: str
    words: tuple[str, ...]
    snippet: str
    opening: bool = False
    harness: str | None = None
    session: str | None = None
    notes: str | None = None
    rel: str | None = None
    settled: str | None = None

    def line(self) -> str:
        from .clock import show

        where = (f"{self.harness} session {self.session}" if self.session
                 else f"notes {self.notes}")
        shares = ", ".join(self.words) if self.words else "the opening"
        return (f"{where}  {show(self.time)}  {self.kind}  score {self.score:.1f}  "
                f"shares {shares}  \u00ab{self.snippet}\u00bb")

    def record(self) -> dict[str, Any]:
        out: dict[str, Any] = ({"harness": self.harness, "session": self.session}
                               if self.session else {"notes": self.notes})
        out.update(time=self.time, score=round(self.score, 3), kind=self.kind,
                   opening=self.opening, settled=self.settled)
        return out


@dataclass
class Prompt:
    """The prompt's words for the review: each stem's weight and the word that stands
    for it, the opening, and the prompt's SHA-256."""

    sha256: str
    opening: tuple[str, ...]
    weights: dict[str, float] = field(default_factory=dict)


def _in_memory() -> sqlite3.Connection:
    """A database held in memory, for full-text tables that cut text as the index does;
    no file is written."""
    return sqlite3.connect(":memory:")


def _stems(words: Sequence[str]) -> dict[str, str]:
    """Each distinct word's stem under the index tokenizer."""
    conn = _in_memory()
    try:
        conn.execute(f"CREATE VIRTUAL TABLE w USING fts5(text, tokenize = '{index.TOKENIZER}')")
        conn.executemany("INSERT INTO w (rowid, text) VALUES (?, ?)",
                         list(enumerate(words, start=1)))
        conn.execute("CREATE VIRTUAL TABLE v USING fts5vocab(w, instance)")
        out = {}
        for term, doc in conn.execute("SELECT term, doc FROM v ORDER BY doc"):
            out.setdefault(words[doc - 1], term)
        return out
    finally:
        conn.close()


def weigh_prompt(conn: sqlite3.Connection, text: str, *, glue: frozenset[str]) -> Prompt:
    """The prompt `text`'s opening and the weight of each of its stems, by how few of the
    index's rows and tails hold it."""
    words = tokens(text)
    subject = list(dict.fromkeys(w for w in words if w not in glue and len(w) > 1
                                 and not w.isdigit()))
    total = sum(conn.execute(f"SELECT count(*) FROM {t}").fetchone()[0]
                for t in ("rows", "tails"))
    by_stem: dict[str, str] = {}
    for word, stem in _stems(subject).items():
        by_stem.setdefault(stem, word)
    weights = {}
    for word in by_stem.values():
        query = _phrase_query([word])
        n = sum(conn.execute(f"SELECT count(*) FROM {t}_fts WHERE {t}_fts MATCH ?",
                             (query,)).fetchone()[0] for t in ("rows", "tails"))
        weights[word] = math.log(1 + (total + 1) / (n + 1))
    return Prompt(hashlib.sha256(text.encode()).hexdigest(), tuple(words[:OPENING_WORDS]),
                  weights)


def _snippet(text: str, words: Sequence[str]) -> str:
    flat = " ".join(text.split())
    folded = flat.casefold()
    found = [folded.find(w) for w in words]
    start = min((i for i in found if i >= 0), default=0)
    start = max(0, start - SNIPPET_CHARS // 4)
    return flat[start:start + SNIPPET_CHARS]


def _score(conn, table: str, prompt: Prompt, where: str, params: Sequence[Any]
           ) -> tuple[dict[int, list[str]], set[int]]:
    """For `table`'s full-text index in `conn`, each row id the `where` clause admits with
    the prompt words it holds, and the row ids holding the opening."""
    held: dict[int, list[str]] = {}
    sql = (f"SELECT r.rowid FROM {table}_fts JOIN {table} AS r ON r.rowid = {table}_fts.rowid "
           f"WHERE {table}_fts MATCH ? AND {where}")
    for word in prompt.weights:
        for (rid,) in conn.execute(sql, (_phrase_query([word]), *params)):
            held.setdefault(rid, []).append(word)
    opening = {rid for (rid,) in conn.execute(sql, (_phrase_query(prompt.opening), *params))}
    return held, opening


def _best(held: Mapping[Any, list[str]], opening: set, prompt: Prompt, shown: int) -> list:
    scored = sorted(held, key=lambda k: -sum(prompt.weights[w] for w in held[k]))
    return list(dict.fromkeys([*scored[:shown], *sorted(opening, key=str)]))


def review_index(conn: sqlite3.Connection, prompt: Prompt, *, at: float, days: int,
                 shown: int) -> list[Listed]:
    """The index records the review lists, from the `days` before `at`, best first."""
    since = at - days * DAY_S
    held: dict[tuple[str, int], list[str]] = {}
    opening: set[tuple[str, int]] = set()
    for table in ("rows", "tails"):
        found, opened = _score(conn, table, prompt, "r.time >= ? AND r.time < ?",
                               (since, at))
        held.update(((table, rid), words) for rid, words in found.items())
        opening |= {(table, rid) for rid in opened}
    wrote = "writer" if index.has_writer(conn) else "NULL"
    out = []
    for table, rid in _best(held, opening, prompt, shown):
        if table == "rows":
            row = conn.execute(f"SELECT harness, session_id, time, kind, {wrote}, text "
                               "FROM rows WHERE id = ?", (rid,)).fetchone()
        else:
            row = conn.execute("SELECT harness, session_id, time, 'tool_result', NULL, text "
                               "FROM tails WHERE id = ?", (rid,)).fetchone()
        harness, session, when, kind, writer, text = row
        words = tuple(held.get((table, rid), ()))
        out.append(Listed(time=float(when), score=sum(prompt.weights[w] for w in words),
                          kind=_kind(kind, writer), words=words,
                          snippet=_snippet(text, words or prompt.opening[:1]),
                          opening=(table, rid) in opening, harness=harness,
                          session=session))
    return out


@dataclass(frozen=True)
class NotesCopy:
    """A notes folder the snapshot froze: the live folder and its frozen copy."""

    live: Path
    copy: Path


def _files(top: Path) -> Iterable[tuple[str, Path]]:
    for here, dirs, names in os.walk(top):
        dirs[:] = sorted(d for d in dirs if d != ".git")
        for name in sorted(names):
            path = Path(here) / name
            if path.is_file() and not path.is_symlink():
                yield path.relative_to(top).as_posix(), path


def _read_text(path: Path) -> str | None:
    try:
        data = path.read_bytes()
    except OSError:
        return None
    if b"\0" in data[:8192]:
        return None
    return data.decode("utf-8", errors="replace")


def review_notes(copies: Sequence[NotesCopy], prompt: Prompt, *, at: float, days: int,
                 shown: int) -> list[Listed]:
    """The notes files the review lists: of each frozen copy, the files whose live file
    changed in the `days` before `at` or later, or is gone, read as the copy holds them."""
    since = at - days * DAY_S
    conn = _in_memory()
    try:
        conn.execute(f"CREATE VIRTUAL TABLE notes_fts USING fts5(text, "
                     f"tokenize = '{index.TOKENIZER}')")
        conn.execute("CREATE TABLE notes (rowid INTEGER PRIMARY KEY, text TEXT)")
        place: dict[int, tuple[NotesCopy, str, float]] = {}
        for each in copies:
            for rel, path in _files(each.copy):
                live = each.live / rel
                try:
                    changed = live.stat().st_mtime
                except OSError:
                    changed = at
                if changed < since:
                    continue
                text = _read_text(path)
                if text is None:
                    continue
                rid = len(place) + 1
                place[rid] = (each, rel, changed)
                conn.execute("INSERT INTO notes (rowid, text) VALUES (?, ?)", (rid, text))
                conn.execute("INSERT INTO notes_fts (rowid, text) VALUES (?, ?)", (rid, text))
        held, opening = _score(conn, "notes", prompt, "1", ())
        out = []
        for rid in _best(held, opening, prompt, shown):
            each, rel, changed = place[rid]
            words = tuple(held.get(rid, ()))
            text = conn.execute("SELECT text FROM notes WHERE rowid = ?", (rid,)).fetchone()[0]
            out.append(Listed(time=changed, score=sum(prompt.weights[w] for w in words),
                              kind="notes", words=words,
                              snippet=_snippet(text, words or prompt.opening[:1]),
                              opening=rid in opening, notes=f"{each.live}/{rel}", rel=rel))
        return out
    finally:
        conn.close()


# -- one cut's review ------------------------------------------------------------------------

@dataclass
class Review:
    """What a cut's checks found before anything is copied: the markers, and with a
    prompt the prompt's weights and the index records the review lists."""

    markers: Markers
    prompt: Prompt | None = None
    listed: list[Listed] = field(default_factory=list)


@dataclass
class Settled:
    """What the settling gives the cut: the moment each session is cut at, and the
    manifest's `review` and `markers` tables."""

    session_cuts: dict[str, float] = field(default_factory=dict)
    review: dict[str, Any] = field(default_factory=dict)
    markers: dict[str, Any] = field(default_factory=dict)
    notes_left_out: list[str] = field(default_factory=list)


def prepare(ask, config: Mapping[str, Any], *, env: Mapping[str, str] | None = None
            ) -> Review:
    """Before anything is cut: read the prompt and the markers, check the name against
    them, and with a prompt run the review's index half on the live index. Writes
    nothing."""
    prompt_text = None
    if ask.prompt_file:
        path = os.path.expanduser(ask.prompt_file)
        try:
            prompt_text = Path(path).read_bytes().decode("utf-8", errors="replace")
        except OSError as exc:
            raise Refused(f"the prompt file {path} can't be read: "
                          f"{exc.strerror or exc}") from None
    markers = load_markers((*config["snapshot.marker_files"], *ask.markers),
                           prompt=prompt_text, min_words=config["snapshot.marker_min_words"])
    check_name(ask.name, markers)
    for session in ask.cut_sessions:
        if session in ask.keep_sessions or session in ask.exclude_sessions:
            raise Refused(f"session {session} is both cut and kept or left out",
                          "settle each session one way")
    out = Review(markers)
    if prompt_text is None:
        return out
    from .weigh import load_glue

    try:
        reader = index.open_read(env, read_only=True)
    except index.IndexMissing:
        raise Refused("there is no memory index to review",
                      "run `moxi memory ingest`, wait for it to finish, and cut again") from None
    except index.IndexUnreadable as exc:
        raise Refused(f"the memory index can't be read: {exc}") from None
    with reader:
        out.prompt = weigh_prompt(reader.conn, prompt_text,
                                  glue=load_glue(config["weigh.glue"] or None))
        out.listed = review_index(reader.conn, out.prompt, at=ask.at,
                                  days=config["snapshot.review_days"],
                                  shown=config["snapshot.review_shown"])
    return out


def drop_marked_notes(copies: Sequence[NotesCopy], markers: Markers) -> list[str]:
    """Remove from each frozen copy every file whose text holds a marker. Returns each
    removed file's live path."""
    if not markers.markers:
        return []
    keys = markers.keys()
    out = []
    for each in copies:
        for rel, path in list(_files(each.copy)):
            try:
                data = path.read_bytes()
            except OSError:
                continue
            lowered = data.lower()
            if not any(key is None or key in lowered for key in keys):
                continue
            if not markers.holds(data.decode("utf-8", errors="replace")):
                continue
            os.chmod(path.parent, 0o700)
            try:
                path.unlink()
            except PermissionError:
                if os.name != "nt":
                    raise
                os.chmod(path, 0o600)   # Windows removes no read-only file
                path.unlink()
            out.append(f"{each.live}/{rel}")
    return out


def settle(review: Review, ask, *, db: Path, copies: Sequence[NotesCopy], runs: Iterable[str],
           config: Mapping[str, Any], say=None) -> Settled:
    """The settling, on the cut's own copies: the marker hits in the index copy
    `db`, and in the transcripts when asked; the marked notes files dropped from the
    frozen `copies`; the review's notes half; then each hit and listed record settled.
    Raises `Refused`, listing what is unsettled, when any is."""
    from moxi import store

    out = Settled()
    conn = store.connect(db, create=False)
    try:
        hits = index_hits(conn, review.markers, at=ask.at) if review.markers.markers else {}
    finally:
        conn.close()
    swept_files = 0
    if ask.sweep_transcripts and review.markers.markers:
        if say is not None:
            say("sweeping every transcript file for the markers")
        swept, swept_files = transcript_hits(review.markers, at=ask.at)
        for session, hit in swept.items():
            if session not in hits or hit.time < hits[session].time:
                hits[session] = hit
    out.notes_left_out = drop_marked_notes(copies, review.markers)
    listed = list(review.listed)
    if review.prompt is not None:
        notes = review_notes(copies, review.prompt, at=ask.at,
                             days=config["snapshot.review_days"],
                             shown=config["snapshot.review_shown"])
        listed = _merge(listed, notes, config["snapshot.review_shown"])
    ran = set(runs)
    unsettled: list[str] = []
    for session in ask.cut_sessions:
        if session not in hits:
            raise Refused(f"--cut-session {session}: the session holds no marker before "
                          "the moment", "name a session the cut listed as holding a marker")
    sessions = []
    for session, hit in sorted(hits.items(), key=lambda item: item[1].time):
        how = _left_out(session, hit.harness, ask, ran)
        if how is None:
            if session in ask.keep_sessions:
                how = KEPT
            elif hit.kind != TYPED or session in ask.cut_sessions:
                how = CUT
                out.session_cuts[session] = hit.time
        if how is None:
            unsettled.append(f"{hit.harness} session {session}: a message typed at "
                             f"{_show(hit.time)} holds a marker")
        sessions.append({"harness": hit.harness, "session": session, "at": hit.time,
                         "kind": hit.kind, "found_in": hit.found_in, "settled": how})
    keep_notes = set(ask.keep_notes)
    for item in listed:
        if item.session is not None:
            how = _left_out(item.session, item.harness or "", ask, ran)
            if how is None and item.session in ask.keep_sessions:
                how = KEPT
            cut_at = out.session_cuts.get(item.session)
            if how is None and cut_at is not None and cut_at <= item.time:
                how = CUT
        else:
            how = KEPT if (item.rel in keep_notes or item.notes in keep_notes) else None
        item.settled = how
        if how is None:
            unsettled.append(item.line())
    if unsettled:
        raise Refused(
            f"{len(unsettled)} records before the moment may carry the prompt, its plan or "
            "a marker: settle each, then cut again", _fix(review), unsettled)
    out.markers = {"files": review.markers.files,
                   "prompt_opening": review.markers.prompt_opening,
                   "count": len(review.markers.markers),
                   "sweep_transcripts": bool(ask.sweep_transcripts),
                   "transcript_files_swept": swept_files,
                   "sessions": sessions, "notes_left_out": len(out.notes_left_out)}
    if review.prompt is None:
        out.review = {"ran": False}
    else:
        out.review = {"ran": True, "prompt_sha256": review.prompt.sha256,
                      "days": config["snapshot.review_days"],
                      "shown": config["snapshot.review_shown"],
                      "listed": [item.record() for item in listed]}
    return out


def _left_out(session: str, harness: str, ask, ran: set[str]) -> str | None:
    if session in ask.exclude_sessions:
        return EXCLUDED
    if session in ran:
        return RUN
    if harness and harness not in SNAPSHOT_HARNESSES:
        return HARNESS
    return None


def _merge(found: list[Listed], notes: list[Listed], shown: int) -> list[Listed]:
    both = [*found, *notes]
    best = sorted(both, key=lambda item: -item.score)[:shown]
    chosen = {id(item) for item in best} | {id(item) for item in both if item.opening}
    return sorted((item for item in both if id(item) in chosen), key=lambda item: item.time)


def _fix(review: Review) -> str:
    ways = ["leave a session out (--exclude-session ID)",
            "keep it to the moment as unrelated (--keep-session ID)"]
    if review.markers.markers:
        ways.append("cut a session holding a typed marker just before it (--cut-session ID)")
    ways += ["leave a notes file out (--exclude-notes PATH under its notes folder)",
             "keep it as unrelated (--keep-notes PATH)",
             "or move --at to the record's time or earlier"]
    return "; ".join(ways)


def _show(at: float) -> str:
    from .clock import show

    return show(at)


def notes_copies(part: Path, notes_manifest: Mapping[str, Any]) -> list[NotesCopy]:
    """The notes copies a cut froze into its part folder, from the manifest's `notes`."""
    return [NotesCopy(Path(entry["live"]), part / entry["copy"])
            for entry in notes_manifest.get("folders", ())]


__all__ = [
    # keep-sorted start
    "CUT",
    "DAY_S",
    "EXCLUDED",
    "HARNESS",
    "Hit",
    "KEPT",
    "Listed",
    "MARKER",
    "Marker",
    "Markers",
    "NotesCopy",
    "OPENING_WORDS",
    "Prompt",
    "RUN",
    "Review",
    "SNAPSHOT_HARNESSES",
    "SNIPPET_CHARS",
    "Settled",
    "TYPED",
    "check_name",
    "drop_marked_notes",
    "index_hits",
    "load_markers",
    "notes_copies",
    "prepare",
    "review_index",
    "review_notes",
    "settle",
    "tokens",
    "transcript_hits",
    "weigh_prompt",
    # keep-sorted end
]
