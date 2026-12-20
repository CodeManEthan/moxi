"""A recall's first search and the recall brief builder.

**The query (`keywords`).** The prompt's words as memory's index cuts them, each kept
once, less the common words of `COMMON` and words of fewer than `MIN_CHARS` characters.
A prompt that leaves none runs no first search.

**The first search (`prefetch`).** It runs in parts (`Part`), each searching past
sessions with `moxi_memory.api.search` for the keywords and keeping the best
`recall.prefetch_hits` hits, leaving out the session itself (the fork holds its
whole conversation) and subagent rows, and reading the notes: the Markdown files under
the part's notes directories whose text holds the most of the keywords, at most
`NOTES_SHOWN` of each part, each with its first `NOTES_LINES` matching lines and one line
around each, every shown line cut at `NOTES_LINE_CHARS` characters. Every file under a
directory is read once per first search, however many there are, and only its score is
kept; the files shown are read again for their lines. A keyword counts in a file when
it is in it with case ignored: an ASCII keyword is looked for in the file's bytes,
lowered once, and a keyword with other letters by a case-ignoring search of its text, so
a letter outside ASCII that case-folds to ASCII letters (a long s, a sharp s, the Kelvin
sign, a ligature) does not match an ASCII keyword. Directories and files whose names
start with a dot are not read; a file larger than `NOTES_FILE_MAX_BYTES`, or one that
isn't valid UTF-8, is skipped; files that match alike are ordered by path. A notes
directory that doesn't exist is none. The parts' session searches and the notes scan
run at once, each in its own thread, and what one part leaves out because another
showed it is left out when all of them have returned.

`recall.scope` says where. `project`: one part, the session's project and its
notes directory. `everywhere`: one part, the whole index and the notes root.
`project-first`: two parts, both run every time: the project's, then everything beyond
it, which is the whole index's best hits less the sessions the project's part showed and
the notes root's best files less the files it showed (a file known by
`os.path.normcase(os.path.realpath(path))`). One walk of the notes root serves both
parts when the walk reaches the project's notes directory; one it doesn't reach
(outside the root, under a dot name, or reached only through a link) is walked on its
own. A session with no project label has no project part and searches everywhere under
any scope.

**The builder (`recall`).** The brief of a child whose brief comes from `memory.recall`:
the prompt or the caller's text, the first search's hits (the project's part first under
its own heading when there are two), where the child may look further, and how it
answers (`RECALL`). Under `project-first` the child's own searches run without
`--project`, and the brief names the project and its notes directory so the child can
tell the project's hits from the rest. It is called with the firing's facts and returns
the brief's text, or None when the prompt and the caller's text are both empty. When the
facts say the firing can steer a later part in (`later_ok`) and there is a first search
to run, it returns the brief at once, with a line saying the first search's hits are on
their way where its block goes, and a function that runs the first search and returns
that block. The launcher runs it in a process that carries the firing session's
environment, so a session's notes directory override (notes' `NOTES_DIR_ENV`, which the
launcher's `notes_dir` row sets) is its notes directory (`notes_override`). It reads `recall.scope`,
`recall.prefetch_hits` and `recall.max_points`. The report, and the command that sends
it, come from turns.

Standard library at import; the search is imported at use.
"""

from __future__ import annotations

import os
import re
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path

#: Words a query leaves out.
COMMON = frozenset(
    "a an and are as at be but by can could do does for from had has have how i if in "
    "into is it its let's lets me my of on or our so that the their them then there "
    "these this those to up was we were what when where which who why will with would "
    "you your again last time now just put make use way want don't dont need still "
    "please should".split())
#: Words shorter than this are left out of a query.
MIN_CHARS = 3
#: The most notes files each part of the first search shows.
NOTES_SHOWN = 3
#: The notes files it reads: Markdown files, up to this size in bytes.
NOTES_SUFFIX = ".md"
NOTES_FILE_MAX_BYTES = 1 << 20
#: How many characters of a notes line it shows.
NOTES_LINE_CHARS = 200
#: The most matching lines it shows of one notes file, with one line around each.
NOTES_LINES = 3
#: How many characters of the prompt the answer's heading quotes.
PROMPT_HEAD_CHARS = 80
#: The most hits one search of the first search asks for, while the hits it leaves out
#: (this session's, or sessions an earlier part showed) leave fewer than it keeps.
SEARCH_ASK_MAX = 2000
#: The scopes.
PROJECT = "project"
PROJECT_FIRST = "project-first"
EVERYWHERE = "everywhere"

NO_KEYWORD = "(no first search: the prompt holds no keyword to search for)"
NO_HITS = "(the first search found nothing)"
NO_PART_HITS = "(found nothing here)"
#: The parts of the first search.
PROJECT_PART = "project"
BEYOND_PART = "beyond"
PROJECT_HEADING = "In this project, {project}:"
BEYOND_HEADING = "Beyond this project:"
NO_SEARCH = "(no first search: recall.prefetch_hits is 0)"

START_PROMPT = ("The user has just sent the prompt below, and the main agent is about to "
                "answer it while you work.")
START_CALLER = "A caller asked for a recall on the text below."
NOTES_LINE = ("- Notes: the files under {notes_dirs}. Search them with grep and read the "
              "files that match.\n")
PROJECT_LINE = ("These search past this project too. This project is {project}: its hits "
                "are this project's own record, and --project {project_arg} searches its "
                "sessions alone.")
PROJECT_NOTES = " Its own notes are under {project_notes}."
#: The builder's brief. The report's duty, including the command that sends it, comes
#: from turns, so this text does not name that command; the child preset's run limits
#: bound its time and calls.
RECALL = """\
{opening}
{job}

{what}:
<<<
{prompt}
>>>
{first_search}

Answer from these hits if they hold what is needed. Only if they don't, you may look
further:
- Past sessions: moxi memory search "<a few keywords>"{scope_args}
  Hits with every keyword come first, then hits with any keyword, best match first
  within each, so search with the distinctive words, not a sentence; add --results to
  search tool output too. To read around a hit, run the moxi sessions read
  line printed under the hits.{skip}
{notes}{project_line}Only read and search. Change no file, send no message and start no agent.

- If nothing you found is relevant, or what is already known covers it, answer with the
  single word NOTHING.
- Otherwise begin with the line: Recalled from past sessions and notes for "{prompt_head}":
  then at most {max_points} points, one or two lines each. Each point states the fact
  itself: the decision and its reason, the value, the path, the command, what failed and
  why. Write it so the reader never needs to open the source.
- After a point you may add where it came from: a session as [session <id>], or a file
  path in backticks. A citation never stands in for the fact.
- Whenever you write about a claim or an assumption, quote the statement as it was made,
  in its speaker's own words, then give the verdict and what is true, with its source:
  Claim "the release hasn't shipped yet": false: version 2.3 shipped on March 4
  [session <id>]. Never restate the statement in other words with the verdict in front
  of it: that can turn its sense around.
- No preamble, no advice on how to answer, nothing already known.
- Send the whole report as one double-quoted argument to moxi turns report. An apostrophe
  needs no escape. Backslash-escape each backslash, dollar sign, backtick or double quote
  inside it.
"""

#: The first search's block in a brief, and in the rest of a brief sent later.
FIRST_SEARCH = """\
A first search of past sessions and notes, already run for you:
<<<
{prefetch}
>>>"""
#: The line that stands for the first search's block in a brief sent before it ran.
FIRST_SEARCH_LATER = ("A first search of past sessions and notes is running now. Its hits "
                      "will be steered in to you within seconds. Don't wait for them: start "
                      "your own searches now.")

JOB_FORK = ("Your one job: find facts from past work that the main agent needs for this "
            "and does not already have in this conversation, and hand them over.")
JOB_CALLER = ("Your one job: find facts from past work that the caller needs and does "
              "not already have, and hand them over.")


def keywords(text: str) -> list[str]:
    """The first search's keywords in `text`, in order, each once."""
    from .search import MAX_TOKENS, token_char

    out: list[str] = []
    seen: set[str] = set()
    word: list[str] = []
    for ch in f"{text or ''} ":
        if token_char(ch) or ch == "'":
            word.append(ch)
            continue
        token = "".join(word).strip("'")
        word.clear()
        folded = token.casefold()
        if (len(token) < MIN_CHARS or folded in COMMON or folded in seen):
            continue
        seen.add(folded)
        out.append(token)
        if len(out) >= MAX_TOKENS:
            break
    return out


@dataclass
class Part:
    """One part of the first search: its name (`PROJECT_PART` or `BEYOND_PART`), the
    sessions' hits, (path, lines) for each notes file shown, and why the sessions could
    not be searched, or None."""

    name: str
    hits: list = field(default_factory=list)
    notes: list[tuple[str, list[str]]] = field(default_factory=list)
    error: str | None = None

    @property
    def count(self) -> int:
        return len(self.hits) + len(self.notes)


@dataclass
class Prefetch:
    """What the first search found. `keywords`, the query; `scope`, the scope it ran
    under (`everywhere` for a session with no project label); `parts`, its parts in the
    order the brief shows them; `project`, the session's project label, or None;
    `project_dir`, the project's notes directory when it exists; `notes_root`, the notes
    root when notes gives one; `notes_dirs`, the notes directories the brief names for
    the fork's own greps."""

    keywords: list[str]
    scope: str = EVERYWHERE
    parts: list[Part] = field(default_factory=list)
    project: str | None = None
    project_dir: str | None = None
    notes_root: str | None = None
    notes_dirs: list[str] = field(default_factory=list)

    def part(self, name: str) -> Part | None:
        return next((p for p in self.parts if p.name == name), None)

    @property
    def hits(self) -> list:
        return [hit for part in self.parts for hit in part.hits]

    @property
    def notes(self) -> list[tuple[str, list[str]]]:
        return [note for part in self.parts for note in part.notes]

    @property
    def count(self) -> int:
        return sum(part.count for part in self.parts)

    def counts(self) -> dict[str, int | None]:
        """Each part's hit count (sessions and notes files) for the log: the project's
        and the one beyond it, None for a part this search had none of."""
        out: dict[str, int | None] = {PROJECT_PART: None, BEYOND_PART: None}
        for part in self.parts:
            out[part.name] = part.count
        return out


def path_key(path: str | os.PathLike) -> str:
    """How the first search knows a notes file or directory: its resolved path,
    case-folded where the system's paths are."""
    return os.path.normcase(os.path.realpath(path))


def within(path: str, root: str) -> bool:
    """Whether `path` is `root` or lies under it, both known by `path_key`."""
    path, root = path_key(path), path_key(root)
    try:
        return os.path.commonpath([path, root]) == root
    except ValueError:  # different drives
        return False


def _sessions(words: list[str], session_id: str, project: str | None, limit: int,
              search, *, skip: frozenset[str] = frozenset(), first=None) -> list:
    """The best `limit` hits for `words`, none of this session's or of a session in
    `skip`; asks for more hits while the ones left out leave fewer than `limit`. `first`
    is the answer to the first ask (`limit` and 50 more) when it was asked already."""
    if limit < 1:
        return []
    asked = _first_ask(limit)
    while True:
        result = first if first is not None else search(
            " ".join(words), project=project, limit=asked)
        first = None
        kept = [h for h in result.hits
                if h.session_id != session_id and h.session_id not in skip][:limit]
        if len(kept) >= limit or len(result.hits) < asked or asked >= SEARCH_ASK_MAX:
            return kept
        asked = min(asked * 4, SEARCH_ASK_MAX)


def _first_ask(limit: int) -> int:
    return limit + 50


class _Words:
    """The keywords as the notes scan looks for them: the ASCII ones lowered, as bytes,
    and the others as case-ignoring patterns of their lowered and case-folded forms."""

    def __init__(self, words: list[str]):
        self.folded = [w.casefold() for w in words]
        self.ascii = [w.lower().encode("ascii") for w in words if w.isascii()]
        self.other = [re.compile("|".join(re.escape(form) for form in
                                          dict.fromkeys((w.lower(), w.casefold()))),
                                 re.IGNORECASE)
                      for w in words if not w.isascii()]

    def score(self, path: Path) -> int:
        """How many keywords notes file `path` holds; 0 when it holds none, is past
        `NOTES_FILE_MAX_BYTES`, can't be read or isn't UTF-8."""
        try:
            if path.stat().st_size > NOTES_FILE_MAX_BYTES:
                return 0
            data = path.read_bytes()
        except OSError:
            return 0
        low = data.lower()
        score = sum(1 for w in self.ascii if w in low)
        if not score and not self.other:
            return 0
        try:
            text = data.decode("utf-8")
        except UnicodeDecodeError:
            return 0
        return score + sum(1 for pattern in self.other if pattern.search(text))


@dataclass
class _Note:
    """A notes file that holds a keyword: its place in the walk, how the first search
    knows it (`path_key`), its path as the walk names it, its score, and its path as a
    walk of the project's notes directory names it when it lies there."""

    order: int
    key: str
    path: str
    score: int
    project_path: str | None = None


def _scan(words: _Words, roots: list[str], *,
          project_dir: str | None = None) -> tuple[list[_Note], bool]:
    """Every notes file under `roots` that holds a keyword, in walk order, and whether
    the walk reached `project_dir`; a file reached there has its `project_path`."""
    target = path_key(project_dir) if project_dir else None
    found: list[_Note] = []
    reached = False
    order = 0
    for root in roots:
        dir_keys: dict[str, str] = {}
        project_top: str | None = None
        for dirpath, dirnames, filenames in os.walk(root):
            dirnames[:] = sorted(d for d in dirnames if not d.startswith("."))
            dir_key = _dir_key(dirpath, dir_keys)
            inside = target is not None and (
                dir_key == target or dir_key.startswith(target.rstrip(os.sep) + os.sep))
            shown_dir = None
            if inside and project_dir:
                if project_top is None:
                    project_top, reached = dirpath, True
                shown_dir = Path(project_dir) / os.path.relpath(dirpath, project_top)
            for name in sorted(filenames):
                if name.startswith(".") or not name.lower().endswith(NOTES_SUFFIX):
                    continue
                path = Path(dirpath) / name
                order += 1
                score = words.score(path)
                if not score:
                    continue
                key = (path_key(path) if os.path.islink(path)
                       else os.path.join(dir_key, os.path.normcase(name)))
                found.append(_Note(order, key, str(path), score,
                                   str(shown_dir / name) if shown_dir else None))
    return found, reached


def _dir_key(dirpath: str, dir_keys: dict[str, str]) -> str:
    """`path_key(dirpath)`, from its parent's when the walk came through the parent
    and `dirpath` is no link, so the walk resolves each directory once."""
    parent = dir_keys.get(os.path.dirname(dirpath))
    if parent is not None and not (os.path.islink(dirpath) or os.path.isjunction(dirpath)):
        key = os.path.join(parent, os.path.normcase(os.path.basename(dirpath)))
    else:
        key = path_key(dirpath)
    dir_keys[dirpath] = key
    return key


def _project_scan(words: _Words, project_dir: str) -> list[_Note]:
    found, _ = _scan(words, [project_dir], project_dir=project_dir)
    return found


def _shown(found: list[_Note], words: _Words, *, project: bool = False,
           skip: frozenset[str] = frozenset()) -> list[tuple[str, list[str]]]:
    """The best `NOTES_SHOWN` of `found` with their lines: the project's notes alone and
    by their project paths when `project`, none whose key is in `skip`, each file once."""
    seen: set[str] = set(skip)
    scored = []
    for note in found:
        path = note.project_path if project else note.path
        if path is None or note.key in seen:
            continue
        seen.add(note.key)
        scored.append((-note.score, path))
    scored.sort()
    out = []
    for _score, path in scored:
        text = _note_text(Path(path))
        if text is None:
            continue
        lines = text.splitlines()
        shown: list[int] = []
        for i, line in enumerate(lines):
            if any(w in line.casefold() for w in words.folded):
                shown.append(i)
                if len(shown) >= NOTES_LINES:
                    break
        keep = sorted({j for i in shown for j in (i - 1, i, i + 1) if 0 <= j < len(lines)})
        out.append((path, [f"{j + 1}: {lines[j][:NOTES_LINE_CHARS]}" for j in keep]))
        if len(out) >= NOTES_SHOWN:
            break
    return out


def _note_text(path: Path) -> str | None:
    """Notes file `path`'s text, or None when it is past `NOTES_FILE_MAX_BYTES`, can't
    be read or isn't UTF-8."""
    try:
        if path.stat().st_size > NOTES_FILE_MAX_BYTES:
            return None
        return path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return None


def notes_places(cwd: str | None, override: str | None) -> tuple[str | None, str | None]:
    """(the session's notes directory, the notes root), each None where notes gives
    none, where it does not exist, or where notes is not installed."""
    from . import links

    link = links.notes()
    if not link.ready:
        return None, None
    project_dir = root = None
    try:
        if cwd and os.path.isabs(cwd):
            found = link.api.notes_dir(cwd, override=override).dir
            project_dir = str(found) if found is not None else None
    except Exception:  # noqa: BLE001 - notes that can't say give no directory
        project_dir = None
    try:
        root = str(link.api.root())
    except Exception:  # noqa: BLE001
        root = None
    return _existing(project_dir), _existing(root)


def notes_override(env: Mapping[str, str] | None = None) -> str | None:
    """The session's notes directory override from `env` (this process's environment
    when None), when notes is installed and names one."""
    from . import links

    link = links.notes()
    if not link.ready:
        return None
    name = getattr(link.api, "NOTES_DIR_ENV", None)
    value = (os.environ if env is None else env).get(name) if isinstance(name, str) \
        else None
    return value or None


def _existing(path: str | None) -> str | None:
    return path if path and os.path.isdir(path) else None


def _search_once(search, query: str, project: str | None, limit: int):
    """The first ask of one part's session search: its result, or the exception it
    raised."""
    try:
        return search(query, project=project, limit=_first_ask(limit))
    except Exception as exc:  # noqa: BLE001 - a search that fails is said in the brief
        return exc


def _part_sessions(part: Part, first, words: list[str], session_id: str,
                   project: str | None, hits: int, search, *,
                   skip: frozenset[str] = frozenset()) -> None:
    try:
        if isinstance(first, Exception):
            raise first
        part.hits = _sessions(words, session_id, project, hits, search, skip=skip,
                              first=first)
    except Exception as exc:  # noqa: BLE001 - a search that fails is said in the brief
        part.error = str(exc) or type(exc).__name__


def _notes_scan(words: _Words, scope: str, notes_dirs: list[str],
                project_dir: str | None,
                root: str | None) -> tuple[list[_Note], list[_Note]]:
    """The notes files that hold a keyword: (the project part's, the other part's).
    Under `project-first` one walk of the root serves both when it reaches the
    project's notes directory; otherwise the project's is walked on its own. Under
    the other scopes the first list is empty and the second holds `notes_dirs`'."""
    if scope != PROJECT_FIRST:
        return [], _scan(words, notes_dirs)[0]
    if root is None:
        return (_project_scan(words, project_dir) if project_dir else []), []
    beyond, reached = _scan(words, [root], project_dir=project_dir)
    if reached or not project_dir:
        return beyond, beyond
    return _project_scan(words, project_dir), beyond


def prefetch(text: str, *, session_id: str, cwd: str | None, notes_dir: str | None,
             scope: str, hits: int, search=None, places=None) -> Prefetch:
    """The first search for prompt or topic `text`. See the module's docstring."""
    found = _plan(text, cwd=cwd, notes_dir=notes_dir, scope=scope, places=places)
    _run(found, session_id=session_id, hits=hits, search=search)
    return found


def _plan(text: str, *, cwd: str | None, notes_dir: str | None, scope: str,
         places=None) -> Prefetch:
    """The first search for `text` before it runs: its keywords, scope, project and
    notes directories, with no part. Searches nothing."""
    from .labels import project_label

    words = keywords(text)
    project = None
    try:
        project = project_label(cwd) if cwd else None
    except (OSError, ValueError):
        project = None
    project_dir, root = (places or notes_places)(cwd, notes_dir)
    project_dir, root = _existing(project_dir), _existing(root)
    if project is None:
        scope = EVERYWHERE
    found = Prefetch(words, scope=scope, project=project, project_dir=project_dir,
                     notes_root=root)
    if scope == PROJECT:
        found.notes_dirs = [project_dir] if project_dir else []
    else:
        found.notes_dirs = [root] if root else []
        if project_dir and not (root and within(project_dir, root)):
            found.notes_dirs.append(project_dir)
    return found


def _pending(found: Prefetch, hits: int) -> bool:
    """Whether planned first search `found` has searching left to run."""
    return bool(found.keywords) and hits >= 1


def _at_once(*calls):
    """Each of `calls` run at once, each in its own daemon thread; their results in
    order, once all have returned. A call that raised raises here. The threads are
    daemons, so a caller that stops waiting (the launcher's bound on the rest of a
    brief) leaves nothing that keeps its process alive."""
    import threading

    results: list = [None] * len(calls)

    def call(index: int, fn) -> None:
        try:
            results[index] = (True, fn())
        except BaseException as exc:  # noqa: BLE001 - raised again in the caller
            results[index] = (False, exc)

    threads = [threading.Thread(target=call, args=(i, fn), daemon=True,
                                name=f"recall-first-search-{i}")
               for i, fn in enumerate(calls)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    out = []
    for ok, value in results:
        if not ok:
            raise value
        out.append(value)
    return out


def _run(found: Prefetch, *, session_id: str, hits: int, search=None) -> Prefetch:
    """Runs planned first search `found` and sets its parts; returns it. The parts'
    session searches and the notes scan run at once, in threads, and the project
    part's sessions and files are left out of the other part when all have returned."""
    if not _pending(found, hits):
        return found
    if search is None:
        from .api import search
    words = found.keywords
    query = " ".join(words)
    note_words = _Words(words)
    if found.scope == PROJECT:
        parts = [(Part(PROJECT_PART), found.project)]
    elif found.scope == EVERYWHERE:
        parts = [(Part(BEYOND_PART), None)]
    else:
        parts = [(Part(PROJECT_PART), found.project), (Part(BEYOND_PART), None)]
    *firsts, (own_notes, other_notes) = _at_once(
        *[lambda project=project: _search_once(search, query, project, hits)
          for _part, project in parts],
        lambda: _notes_scan(note_words, found.scope, found.notes_dirs, found.project_dir,
                            found.notes_root))
    if found.scope != PROJECT_FIRST:
        part, project = parts[0]
        _part_sessions(part, firsts[0], words, session_id, project, hits, search)
        part.notes = _shown(other_notes, note_words)
        found.parts = [part]
        return found
    (own, own_project), (beyond, _beyond_project) = parts
    _part_sessions(own, firsts[0], words, session_id, own_project, hits, search)
    own.notes = _shown(own_notes, note_words, project=True)
    _part_sessions(beyond, firsts[1], words, session_id, None, hits, search,
                   skip=frozenset(h.session_id for h in own.hits))
    beyond.notes = _shown(other_notes, note_words,
                          skip=frozenset(path_key(p) for p, _ in own.notes))
    found.parts = [own, beyond]
    return found


def _part_lines(part: Part) -> list[str]:
    from .cli import read_line
    from .clock import show

    lines: list[str] = []
    if part.error:
        lines.append(f"(past sessions could not be searched: {part.error})")
    for hit in part.hits:
        when = show(hit.time) if hit.time is not None else "-"
        lines.append(f"- session {hit.session_id} ({hit.harness}), {when}, project "  # noqa: MX7 -- when is clock.show
                     f"{hit.project or '-'}: {hit.snippet}")
        lines.append(f"  {read_line(hit)}")
    for path, note_lines in part.notes:
        lines.append(f"- notes {path}")
        lines += [f"  {line}" for line in note_lines]
    return lines


def prefetch_text(found: Prefetch, hits: int) -> str:
    """The first search as the brief shows it: with two parts, each under its heading,
    the project's first, a part that found nothing saying so."""
    if not found.keywords or hits < 1:
        return NO_KEYWORD if not found.keywords else NO_SEARCH
    if len(found.parts) < 2:
        lines = [line for part in found.parts for line in _part_lines(part)]
        return "\n".join(lines) if lines else NO_HITS
    out: list[str] = []
    for part in found.parts:
        heading = (PROJECT_HEADING.format(project=found.project)
                   if part.name == PROJECT_PART else BEYOND_HEADING)
        out.append(heading)
        out += _part_lines(part) or [NO_PART_HITS]
    return "\n".join(out)


def split_recalled(text: str, sent: frozenset[str] | set[str]) -> tuple[str, list[str]]:
    """`text` less its lines that, stripped, equal a line memory sent (`sent`), and
    those lines, stripped."""
    kept, recalled = [], []
    for line in str(text).splitlines():
        if line.strip() and line.strip() in sent:
            recalled.append(line.strip())
        else:
            kept.append(line)
    return "\n".join(kept), recalled


def _where(found: Prefetch) -> tuple[str, str, str]:
    """How a brief tells a recall to search further: the `--project` argument for a
    project-only search, the notes line, and the project-first line that names the
    project. Each is empty when that scope has none."""
    import shlex

    project = found.project if found.scope != EVERYWHERE else None
    scope_args = (f" --project {shlex.quote(project)}"
                  if project is not None and found.scope == PROJECT else "")
    notes_line = (NOTES_LINE.format(notes_dirs=", ".join(found.notes_dirs))
                  if found.notes_dirs else "")
    project_line = ""
    if project is not None and found.scope == PROJECT_FIRST:
        project_line = PROJECT_LINE.format(project=project,
                                           project_arg=shlex.quote(project))
        if found.project_dir:
            project_line += PROJECT_NOTES.format(project_notes=found.project_dir)
        project_line += "\n"
    return scope_args, notes_line, project_line


def _fact_text(facts, name: str) -> str:
    value = getattr(facts, name, None)
    return value if isinstance(value, str) else ""


def recall(facts, *, search=None, places=None):
    """The brief for one firing. `facts` carries the prompt, the parent session, the
    harness, the directory, the child's name, recent turns, a caller's text and
    `later_ok`. Returns the brief's text, or None when the prompt and the caller's text
    are both empty. A config that cannot be read raises. `search` and `places` stand in
    for the first search.

    When `facts.later_ok` is true and the first search has searching to run, returns the
    pair (first text, later) instead: the first text is the brief with
    `FIRST_SEARCH_LATER` where the first search's block goes, built without searching,
    and `later()` runs the first search and returns its block (`FIRST_SEARCH`)."""
    prompt = _fact_text(facts, "prompt")
    caller = _fact_text(facts, "caller_text")
    if prompt.strip():
        text, what = prompt, "The prompt"
    elif caller.strip():
        text, what = caller, "The text"
    else:
        return None
    session_id = _fact_text(facts, "session")
    cwd = _fact_text(facts, "cwd") or None
    from .settings import read

    held = read()
    scope = str(held["recall.scope"])
    hits = int(held["recall.prefetch_hits"])
    points = int(held["recall.max_points"])
    found = _plan(text, cwd=cwd, notes_dir=notes_override(), scope=scope, places=places)
    scope_args, notes_line, project_line = _where(found)
    if session_id:
        opening = ("You are a recall fork of this session. You have its whole "
                   f"conversation so far. {START_PROMPT}")
        job = JOB_FORK
        skip = (f" Skip any hit from session {session_id}: it is this\n"
                "  conversation, which you already have.")
    else:
        opening = f"You are recalling with no parent session. {START_CALLER}"
        job = JOB_CALLER
        skip = ""

    def brief(first_search: str) -> str:
        return RECALL.format(
            opening=opening, job=job, what=what, prompt=text, first_search=first_search,
            scope_args=scope_args, skip=skip, notes=notes_line, project_line=project_line,
            prompt_head=text[:PROMPT_HEAD_CHARS], max_points=points)

    def block() -> str:
        _run(found, session_id=session_id, hits=hits, search=search)
        return FIRST_SEARCH.format(prefetch=prefetch_text(found, hits))

    if getattr(facts, "later_ok", False) is True and _pending(found, hits):
        return brief(FIRST_SEARCH_LATER), block
    return brief(block())


__all__ = ["COMMON", "MIN_CHARS", "NOTES_SHOWN", "NOTES_SUFFIX", "NOTES_LINE_CHARS",
           "PROJECT", "PROJECT_FIRST", "EVERYWHERE", "PROJECT_PART", "BEYOND_PART",
           "NO_KEYWORD", "NO_HITS", "NO_SEARCH", "NO_PART_HITS", "RECALL",
           "FIRST_SEARCH", "FIRST_SEARCH_LATER",
           "keywords", "Part", "Prefetch", "path_key", "within", "notes_override",
           "notes_places", "prefetch", "prefetch_text", "split_recalled", "recall"]
