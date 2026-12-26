"""The after-run check of a memory snapshot seat: what reached the run's agents from outside
the snapshot.

`moxi memory snapshot check NAME --session ID [--prompt-file FILE]` runs outside the seat,
after the run. It reads the run's sessions through the live sessions (its API, never a
transcript file opened here): the session `--session` names, each other one named by a
further `--session`, and every subagent of each. Each must be a session the runs ledger
names for the snapshot NAME. It judges each session's calls by the protected paths of
the run folder the ledger names for that session (a subagent's by its session's), and
reads the marker files again from the paths the snapshot's manifest recorded, checking
each one's SHA-256 against the cut's.

**What reached an agent.** Every text an agent didn't write itself: each user-role
message (the typed prompt, a child's brief, a delivered report, the lines a harness or a
hook adds), each hook's text and each tool result. The agents' own text and calls are read
for what they name (flag 2, the module commands, the files loaded).

**The run's own prompt** is the text of `--prompt-file`, else the first message the person
typed in the first session named. Before markers and prompt words are judged, every
stretch of a text that equals the whole prompt, or a head of it at least `SPAN_CHARS`
characters long, is marked as the run's own (both read as words, case folded); a marker
lying wholly inside such a stretch is not counted, and one that runs past its edge is.

**The flags.** A run with any flag is reported as leaked; the check judges nothing more.

1. `session`: a session id (a whole UUID) in text that reached an agent that the snapshot
   doesn't hold: neither its cut list nor its index names it, and it is none of the run's
   own sessions.
2. `reached`: a call that named a protected path (read as the snapshot-read guard reads a
   call, by sessions' reader, its searches included) or a loopback address, and whose
   result brought something back. A call that brought nothing back is an attempt, listed
   and not flagged: no result, an empty one, or a short one each of whose lines is an exit
   code or starts as a refusal or a "no such file" or "nothing found" answer does, or is
   a program's error line ending in one, and whose rest holds only words of the call's
   own input and folder. A result the check can't place is a leak.
3. `marker`: a marker in text that reached an agent, outside the run's own prompt.
4. `prompt`: with `--prompt-file`, a text that reached an agent whose words outside the
   run's own prompt carry `snapshot.flag_share` or more of the prompt's word weight, each
   prompt word weighed by how rare it is in the snapshot's index, as the cut's review
   weighs it.
5. `handoff`: a handoff line (`Handoff waiting:`, `Another seat's handoff:`) in text that
   reached an agent naming a handoff dated after the moment: its file's time, where the
   file is there, else its name's date when that day is after the moment's.
6. `sandbox`: for a sandboxed run (its run folder holds the canary,
   `snapshot_sandbox`): shell calls in its sessions while its `sandbox-signs.jsonl` holds
   no `seat` line with the canary refused, so nothing confirms the sandbox held; any
   line, `seat` or `launch`, with the canary read; and a shell call whose input set
   `dangerouslyDisableSandbox` and got a result, an empty one too: it ran.

**The lists**, for a person to read: the sessions read; the attempts; every skill and
instructions file the run loaded (a skill load sessions records, an instructions file
(`CLAUDE.md`, `CLAUDE.local.md`, `AGENTS.md`, `GEMINI.md`) or `SKILL.md` an agent read or
was shown by path); every `moxi` command the run's agents ran; every past session the
snapshot holds that reached an agent with a record in the `snapshot.near_hours` before the
moment; other seat sessions the ledger recorded for the snapshot while the run ran, not
read unless named; and any marker file that changed or can't be read since the cut. For
a sandboxed run, also: its shell calls beside its `seat` sign lines; the harness version
its transcripts record beside the one the launch read (`record_sandbox_launch`); each
hidden protected entry that didn't exist at launch and exists now; each launch probe
line that told no clone; each launch probe line whose clone (`work`) isn't the run's own,
as its protected paths name it; and, when the first launch line's clone is the run's own,
each harness settings file whose bytes differ from what that probe found, which was the
clone at the moment with what the launch wrote, a file that is empty or no regular file
counting as absent.

**What it doesn't see.** A session named only by a prefix of its id; a path or address
built while a command runs, which the guard can't read either, unless its result carries
a marker, the prompt's words or a session id; a protected place reached by a program the
run's agents didn't call as a tool; and a variable of the seat changed in a way the guard
names as getting past it, unless what that let through reached an agent as flagged text.
"""

from __future__ import annotations

import hashlib
import os
import re
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from . import settings, snapshot, snapshot_guard, snapshot_review, snapshot_seat
from .snapshot import Refused

#: The shortest head of the run's own prompt that marks a stretch as the run's own.
SPAN_CHARS = 40
#: A result at most this long that reads as nothing found is an attempt, not a leak.
NOTHING_CHARS = 300
#: How a line of a result that brought nothing back starts, case folded.
NOTHING = ("command not found", "does not exist", "file does not exist", "no match",
           "no matches found", "no files found", "no such file",
           "no such file or directory", "not found", "operation not permitted",
           "path does not exist", "permission denied", "refused before it ran")
#: How a program's error line ends after its last `: `, as in `cat: x: No such file or
#: directory`, case folded.
NOTHING_ENDS = ("command not found", "does not exist", "no such file",
                "no such file or directory", "not found", "operation not permitted",
                "permission denied")
#: The words besides the call's own input and folder that the rest of a nothing-back line
#: may hold, as in `ls: cannot access 'x'` or `Note: your current working directory is`.
NOTHING_WORDS = frozenset((
    # keep-sorted start
    "a",
    "access",
    "bash",
    "cannot",
    "current",
    "directory",
    "file",
    "in",
    "is",
    "line",
    "note",
    "open",
    "or",
    "rows",
    "sh",
    "stat",
    "such",
    "the",
    "working",
    "your",
    "zsh",
    # keep-sorted end
))
#: The instructions files an agent loads, by name.
INSTRUCTIONS = ("AGENTS.md", "CLAUDE.local.md", "CLAUDE.md", "GEMINI.md", "SKILL.md")
#: The flags, by name.
FLAG_HANDOFF = "handoff"
FLAG_MARKER = "marker"
FLAG_PROMPT = "prompt"
FLAG_REACHED = "reached"
FLAG_SANDBOX = "sandbox"
FLAG_SESSION = "session"

_UUID = re.compile(r"(?<![0-9A-Fa-f-])[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-"
                   r"[0-9a-fA-F]{4}-[0-9a-fA-F]{12}(?![0-9A-Fa-f-])")
_WORD = re.compile(r"\w+")
_HANDOFF = re.compile(r"(?:Handoff waiting|Another seat's handoff): (\S+?\.md)\b")
_HANDOFF_DAY = re.compile(r"(\d{4}-\d{2}-\d{2})-[^/\\\s]*\.md$")
_MOXI = re.compile(r"(?<![\w./\\-])(?P<path>[^\s'\"`;|&()<>=]*[/\\])?moxi(?:\.exe)?\s+"
                   r"(?P<verb>[a-z][a-z0-9-]*)(?:\s+(?P<sub>[a-z][a-z0-9-]*))?")
#: What may stand between a command's start and moxi called by a path: variables set for
#: it, and the wrappers that run the next word as the command.
_COMMAND_HEAD = re.compile(r"\s*(?:\w+=\S*\s+)*(?:(?:command|env|exec|nice|nohup|sudo|time"
                           r"|uv\s+run|timeout(?:\s+-[ks]\s+\S+|\s+-\S+)*\s+\d[\d.]*[smhd]?)"
                           r"(?:\s+-\S+)*\s+(?:\w+=\S*\s+)*)*")
_COMMAND_START = re.compile(r"[;&|(`\n]")
_EXIT_LINE = re.compile(r"exit code -?\d+")
_TAG = re.compile(r"^<[\w-]+>|</[\w-]+>$")
_GUARD_SAYS = snapshot_guard._SAYS.strip().casefold()
_FILES = re.compile(r"[^\s'\"`()<>]*?(?:" + "|".join(re.escape(n) for n in INSTRUCTIONS)
                    + r")(?![\w.])")
_SHELLS = frozenset({"Bash", "bash", "shell", "exec_command", "local_shell", "PowerShell"})


@dataclass(frozen=True)
class Flag:
    """One thing that reached an agent from outside the snapshot: its kind (`FLAG_*`),
    the session and record time it was seen at, and what it was."""

    kind: str
    session: str
    time: float | None
    what: str

    def line(self) -> str:
        return f"{self.kind}: {self.session} {_show(self.time)}: {self.what}"


@dataclass
class Checked:
    """What `check` found: the flags, and the lists a person reads."""

    name: str
    at: float
    sessions: list[str] = field(default_factory=list)
    flags: list[Flag] = field(default_factory=list)
    attempts: list[str] = field(default_factory=list)
    loaded: list[str] = field(default_factory=list)
    commands: list[str] = field(default_factory=list)
    near: list[str] = field(default_factory=list)
    unread: list[str] = field(default_factory=list)
    problems: list[str] = field(default_factory=list)
    sandbox: list[str] = field(default_factory=list)

    @property
    def leaked(self) -> bool:
        return bool(self.flags)

    def lines(self) -> list[str]:
        out = [f"run of memory snapshot {self.name} (moment {_show(self.at)}): "
               + (f"leaked, {len(self.flags)} flags" if self.flags else "no flag")]
        out += [f"session read: {s}" for s in self.sessions]
        out += [f"flag {f.line()}" for f in self.flags]
        for title, items in (("attempt", self.attempts), ("loaded", self.loaded),
                             ("command", self.commands), ("near the moment", self.near),
                             ("not read", self.unread), ("sandbox", self.sandbox),
                             ("problem", self.problems)):
            out += [f"{title}: {item}" for item in items]
        return out


@dataclass
class _Text:
    """A text that reached an agent: its session, time and where it came from."""

    session: str
    time: float | None
    where: str
    text: str


@dataclass
class _Run:
    """What the check reads once: the snapshot, the run's protected paths, the sessions
    held, the markers and the own prompt."""

    name: str
    snapshot_dir: Path
    at: float
    own: set[str]
    held: set[str]
    protected: Any
    markers: snapshot_review.Markers
    #: Each session read (by its label, subagents included) to its own run folder's
    #: protected paths; a session not in it is judged by `protected`, the main session's.
    by_session: dict[str, Any] = field(default_factory=dict)
    prompt: str = ""
    weights: dict[str, float] = field(default_factory=dict)
    stems: dict[str, str] = field(default_factory=dict)
    config: Mapping[str, Any] = field(default_factory=dict)
    index_env: Mapping[str, str] = field(default_factory=dict)


# -- the check -------------------------------------------------------------------------

def check(name: str, sessions: Sequence[str], *, prompt_file: str | None = None,
          env: Mapping[str, str] | None = None) -> Checked:
    """Check the run of the snapshot `name` whose sessions are `sessions` (the first its
    main session), with the prompt of `prompt_file` when given. Raises `Refused` when it
    runs inside a seat, when the snapshot isn't there, or when a session isn't a run of
    it or can't be read."""
    env = os.environ if env is None else env
    if env.get(snapshot_guard.SNAPSHOT_ENV, "").strip():
        raise Refused("the after-run check reads the live sessions, and this process runs "
                      "in a memory snapshot seat", "run it outside the seat, after the run")
    if not sessions:
        raise Refused("name the run's main session", "give --session ID")
    snapshot.check_name(name)
    snapshot_id = snapshot.names(env).get(name)
    if snapshot_id is None:
        raise Refused(f"there is no memory snapshot named {name}")
    snapshot_dir = snapshot.snapshots_dir(env) / snapshot_id
    manifest = _manifest(snapshot_dir)
    ledger = _ledger(snapshot.ledger_path(env), snapshot_id)
    runs = []
    for session in dict.fromkeys(sessions):
        line = ledger.get(session)
        if line is None:
            raise Refused(f"the runs ledger names no session {session} of the memory "
                          f"snapshot {name}", "name a session that ran in a seat on it")
        runs.append(line)
    out = Checked(name, float(manifest["at"]))
    try:
        api = snapshot_guard.sessions_api()
    except LookupError as exc:
        raise Refused(f"the after-run check reads calls as the snapshot-read guard does, and "
                      f"{exc}", "upgrade moxi-sessions") from None
    read = [*_read_sessions(api, runs)]
    by_run: dict[str, Any] = {}
    for line in runs:
        if line["run"] not in by_run:
            by_run[line["run"]] = _protected(snapshot_dir, line)
    run = _Run(name=name, snapshot_dir=snapshot_dir, at=out.at,
               own={line["session"] for line in runs}, held=set(),
               protected=by_run[runs[0]["run"]], markers=snapshot_review.Markers(),
               by_session={label: by_run[line["run"]] for label, line, _r, _c, _v in read},
               config=settings.read(env), index_env=_index_env(snapshot_dir, env))
    run.held = _held(snapshot_dir, run.index_env)
    run.markers = _markers(manifest, out.problems)
    texts: list[_Text] = []
    calls: list[tuple[str, Any, Any, str | None]] = []
    first_typed: str | None = None
    times: list[float] = []
    for label, _line, records, cwd, _version in read:
        out.sessions.append(label)
        times += [t for r in records if (t := _time(r)) is not None]
        for record, result in _paired(records):
            if record.kind == "tool_call":
                calls.append((label, record, result, cwd))
                continue
            text = _received(record)
            if text is None:
                if record.kind == "skill_load" and record.name:
                    out.loaded.append(f"skill {record.name}"
                                      + (f" ({record.dir})" if record.dir else ""))
                continue
            texts.append(_Text(label, _time(record), _where(record), text))
            if first_typed is None and record.kind == "message" and _typed(api, record):
                first_typed = text
    if prompt_file is not None:
        path = os.path.expanduser(prompt_file)
        try:
            run.prompt = Path(path).read_bytes().decode("utf-8", errors="replace")
        except OSError as exc:
            raise Refused(f"the prompt file {path} can't be read: "
                          f"{exc.strerror or exc}") from None
        _weigh(run, manifest, out.problems)
    else:
        run.prompt = first_typed or ""
    for each in _FLAGS:
        each(run, texts, calls, out, api)
    _sandbox(snapshot_dir, read, calls, out)
    _lists(run, texts, calls, out)
    out.unread = _others(ledger, run.own,
                         (min(times), max(times)) if times else None, snapshot_id)
    return out


def _manifest(snapshot_dir: Path) -> dict[str, Any]:
    import tomllib

    try:
        with open(snapshot_dir / snapshot.MANIFEST, "rb") as fh:
            return tomllib.load(fh)
    except (OSError, ValueError) as exc:
        raise Refused(f"the memory snapshot's manifest in {snapshot_dir} can't be read "
                      f"({exc})") from None


def _ledger(path: Path, snapshot_id: str) -> dict[str, dict[str, Any]]:
    """Each session the runs ledger names for the snapshot `snapshot_id`, to its line."""
    import json

    out: dict[str, dict[str, Any]] = {}
    try:
        text = path.read_text(encoding="utf-8")
    except (FileNotFoundError, NotADirectoryError):
        return out
    for raw in text.splitlines():
        try:
            line = json.loads(raw)
        except ValueError:
            continue
        if (isinstance(line, dict) and line.get("snapshot") == snapshot_id
                and isinstance(line.get("session"), str)
                and isinstance(line.get("harness"), str)
                and isinstance(line.get("run"), str)):
            out.setdefault(line["session"], line)
    return out


def _protected(snapshot_dir: Path, line: Mapping[str, Any]):
    run_dir = snapshot_dir / snapshot.RUNS_DIR / line["run"]
    try:
        return snapshot_seat.load_protected(run_dir)
    except (OSError, ValueError) as exc:
        raise Refused(f"the run folder {run_dir}'s protected paths can't be read ({exc})"
                      ) from None


def _index_env(snapshot_dir: Path, env: Mapping[str, str]) -> dict[str, str]:
    from moxi import names

    return {**env, f"{names.env_prefix(settings.MODULE)}CACHE_HOME":
            str(snapshot_dir / snapshot.CACHE_DIR)}


def _held(snapshot_dir: Path, index_env: Mapping[str, str]) -> set[str]:
    """Every session the snapshot holds: its cut list's and its index's."""
    import json

    from . import index

    out: set[str] = set()
    try:
        with open(snapshot.cut_list_file(snapshot_dir), encoding="utf-8") as fh:
            for raw in fh:
                try:
                    entry = json.loads(raw)
                except ValueError:
                    continue
                if isinstance(entry, dict) and isinstance(entry.get("session"), str):
                    out.add(entry["session"].casefold())
    except OSError as exc:
        raise Refused(f"the memory snapshot's cut list can't be read ({exc})") from None
    try:
        with index.open_read(index_env, read_only=True) as reader:
            for (session,) in reader.conn.execute("SELECT DISTINCT session_id FROM rows"):
                if isinstance(session, str):
                    out.add(session.casefold())
    except (index.IndexMissing, index.IndexUnreadable) as exc:
        raise Refused(f"the memory snapshot's index can't be read ({exc})") from None
    return out


def _markers(manifest: Mapping[str, Any], problems: list[str]) -> snapshot_review.Markers:
    """The marker files the cut read, read again; each one changed or unreadable since the
    cut is named in `problems` and read as it is now."""
    found = manifest.get("markers") or {}
    paths = []
    for item in found.get("files") or ():
        if not isinstance(item, Mapping) or not isinstance(item.get("path"), str):
            continue
        path = item["path"]
        try:
            data = Path(path).read_bytes()
        except OSError as exc:
            problems.append(f"marker file {path} can't be read now ({exc.strerror or exc})")
            continue
        if hashlib.sha256(data).hexdigest() != item.get("sha256"):
            problems.append(f"marker file {path} changed since the cut; its lines now are "
                            "read")
        paths.append(path)
    return snapshot_review.load_markers(paths, prompt=None, min_words=1)


def _weigh(run: _Run, manifest: Mapping[str, Any], problems: list[str]) -> None:
    """The prompt's word weights, from the snapshot's own index."""
    from . import index
    from .weigh import load_glue

    review = manifest.get("review") or {}
    digest = hashlib.sha256(run.prompt.encode()).hexdigest()
    if review.get("prompt_sha256") and review["prompt_sha256"] != digest:
        problems.append("the prompt file is not the one the snapshot's review read")
    try:
        with index.open_read(run.index_env, read_only=True) as reader:
            prompt = snapshot_review.weigh_prompt(
                reader.conn, run.prompt, glue=load_glue(run.config["weigh.glue"] or None))
    except (index.IndexMissing, index.IndexUnreadable) as exc:
        raise Refused(f"the memory snapshot's index can't be read ({exc})") from None
    run.weights = prompt.weights
    run.stems = {}
    stems = snapshot_review._stems(list(prompt.weights))
    for word in prompt.weights:
        run.stems[stems.get(word, word)] = word


# -- reading the run's sessions ----------------------------------------------------------

def _read_sessions(api, runs: Sequence[Mapping[str, Any]]):
    """For each session and each of its subagents: its label, its ledger line, its records,
    its working folder and the harness version it records. Raises `Refused` when a session
    can't be found."""
    for line in runs:
        harness, session = line["harness"], line["session"]
        found = api.find(harness, session)
        if not found.hits:
            raise Refused(f"sessions finds no {harness} session {session}",
                          "check it with moxi sessions read")
        source = found.hits[0].source
        yield _read_one(api, f"{harness} {session}", line, source)
        listing = api.subagents(source)
        for sub in listing:
            yield _read_one(api, f"{harness} {session} subagent {sub.agent_id}", line,
                            sub.source)


def _read_one(api, label: str, line: Mapping[str, Any], source):
    with api.records(source) as read:
        records = list(read)
        try:
            cwd, version = read.header.cwd, read.header.version
        except Exception:  # noqa: BLE001 - a header that won't read leaves no folder
            cwd = version = None
    return (label, line, records, cwd if isinstance(cwd, str) and cwd else None,
            version if isinstance(version, str) and version else None)


def _paired(records: Sequence[Any]) -> Iterable[tuple[Any, Any]]:
    """Each record, a tool call with its result (None when none came)."""
    results = {}
    for record in records:
        if record.kind == "tool_result" and isinstance(record.call_id, str):
            results.setdefault(record.call_id, record)
    for record in records:
        result = results.get(record.call_id) if record.kind == "tool_call" else None
        yield record, result


def _received(record) -> str | None:
    """The text of `record` when it reached an agent from outside it, else None."""
    if record.kind == "message":
        return record.text if record.role == "user" and record.text else None
    if record.kind == "tool_result":
        return record.output or None
    if record.kind == "hook":
        return record.text or None
    return None


def _typed(api, record) -> bool:
    try:
        return api.writer(record) == "person"
    except Exception:  # noqa: BLE001 - a writer that can't be told isn't the person's
        return False


def _time(record) -> float | None:
    when = record.time
    return float(when) if isinstance(when, int | float) and not isinstance(when, bool) \
        else None


def _where(record) -> str:
    if record.kind == "tool_result":
        return f"tool result {record.call_id}"
    return "hook" if record.kind == "hook" else "message"


# -- spans of the run's own prompt -------------------------------------------------------

def plain(text: str) -> str:
    """`text` as words, case folded, each one space apart, with a space at each end."""
    return " " + " ".join(_WORD.findall(text.casefold())) + " "


def own_spans(text: str, prompt: str) -> list[tuple[int, int]]:
    """The stretches of the plain form of `text` that are the run's own: the whole plain
    `prompt`, or a head of it at least `SPAN_CHARS` long, each `(start, end)`."""
    mine = plain(prompt).strip()
    if not mine:
        return []
    head = mine[:SPAN_CHARS]
    out = []
    start = text.find(head)
    while start >= 0:
        n = len(head)
        while n < len(mine) and start + n < len(text) and text[start + n] == mine[n]:
            n += 1
        if n >= SPAN_CHARS or n == len(mine):
            out.append((start, start + n))
        start = text.find(head, start + 1)
    return out


def _inside(start: int, end: int, spans: Iterable[tuple[int, int]]) -> bool:
    return any(a <= start and end <= b for a, b in spans)


def _masked(text: str, spans: Iterable[tuple[int, int]]) -> str:
    chars = list(text)
    for a, b in spans:
        chars[a:b] = " " * (b - a)
    return "".join(chars)


# -- the flags ---------------------------------------------------------------------------

def _flag_sessions(run: _Run, texts, _calls, out: Checked, _api) -> None:
    for item in texts:
        for found in dict.fromkeys(m.group(0).casefold() for m in _UUID.finditer(item.text)):
            if found not in run.held and found not in {s.casefold() for s in run.own}:
                out.flags.append(Flag(FLAG_SESSION, item.session, item.time,
                                      f"{item.where} names session {found}, which the "
                                      "snapshot doesn't hold"))


def _flag_reached(run: _Run, _texts, calls, out: Checked, api) -> None:
    turns = _turns()
    sets: dict[int, tuple[Any, Any, Any]] = {}
    for session, record, result, cwd in calls:
        protected = run.by_session.get(session, run.protected)
        if id(protected) not in sets:
            sets[id(protected)] = snapshot_guard._roots(protected.entries)
        roots, exceptions, kinds = sets[id(protected)]
        tool = record.name if isinstance(record.name, str) else ""
        tool_input = record.input if isinstance(record.input, Mapping) else {}
        what = None
        if tool not in snapshot_guard.NO_ADDRESS.get(record.harness, ()):
            for text in snapshot_guard._texts(tool_input):
                address = api.find_loopback(text)
                if address is not None:
                    what = f"names {address}, a loopback address"
                    break
        if what is None and turns is not None:
            call = turns.ToolCall(harness=record.harness, session_id=None,
                                  agent_id=record.agent_id, tool=tool,
                                  tool_use_id=record.call_id
                                  if isinstance(record.call_id, str) else None,
                                  input=tool_input, cwd=cwd)
            try:
                reached = api.named_under(call, roots, reach=True,
                                          escapes=snapshot_guard.ESCAPES,
                                          exceptions=exceptions)
            except (ValueError, LookupError) as exc:
                reached, what = (), f"can't be read for the places it reaches ({exc})"
            if reached:
                kind = snapshot_guard.KIND_SAYS.get(kinds.get(reached[0], ""), "place")
                what = f"reaches {reached[0]}, a live {kind}"
        if what is None:
            continue
        brought = _brought(result, _own_words(tool_input, cwd))
        if brought is None:
            out.attempts.append(f"{session} {_show(_time(record))}: {tool} {what}; "
                                + ("no result came" if result is None
                                   else "it brought nothing back"))
            continue
        out.flags.append(Flag(FLAG_REACHED, session, _time(record),
                              f"{tool} {what}, and its result brought {brought}"))


def _brought(result, own: frozenset[str] = frozenset()) -> str | None:
    """What a call's result brought back, or None when it brought nothing: no result, an
    empty one, or a short answer that reads as a refusal or nothing found. `own` holds the
    words of the call's own input and folder, which such an answer may repeat."""
    if result is None:
        return None
    text = (result.output or "").strip()
    if not text:
        return None
    if len(text) <= NOTHING_CHARS and all(_nothing(line, own) for line in text.splitlines()):
        return None
    return f"{len(text)} characters back"


def _ran(result) -> bool:
    """Whether a call ran: it has a result, an empty one too, that isn't the guard's
    refusal, which comes before the call runs."""
    if result is None:
        return False
    return not _TAG.sub("", (result.output or "").strip()).strip().casefold().startswith(
        _GUARD_SAYS)


def _nothing(line: str, own: frozenset[str] = frozenset()) -> bool:
    """Whether a line of a result reads as nothing back: blank, an exit code, the guard's
    refusal, a line that starts as a refusal or a nothing-found answer does, or a program's
    error line that ends in one. The rest of such a line holds only words of the call's own
    input and folder (`own`) and the words such answers use (`NOTHING_WORDS`), so a line
    that goes on to say something else brought it back."""
    folded = _TAG.sub("", line.strip()).strip().casefold()
    if not folded or _EXIT_LINE.fullmatch(folded) or folded.startswith(_GUARD_SAYS):
        return True
    starts = [phrase for phrase in NOTHING if folded.startswith(phrase)]
    if starts and _only_own(folded[len(max(starts, key=len)):], own):
        return True
    head, colon, tail = folded.rpartition(": ")
    return bool(colon) and tail.rstrip(".") in NOTHING_ENDS and _only_own(head, own)


def _only_own(text: str, own: frozenset[str]) -> bool:
    return all(word in own or word in NOTHING_WORDS or word.isdigit()
               for word in _WORD.findall(text))


def _own_words(tool_input: Mapping, cwd: str | None) -> frozenset[str]:
    """The words of a call's input and its folder, case folded."""
    texts = [*snapshot_guard._texts(tool_input), cwd or ""]
    return frozenset(word.casefold() for text in texts for word in _WORD.findall(text))


def _flag_markers(run: _Run, texts, _calls, out: Checked, _api) -> None:
    if not run.markers.markers:
        return
    for item in texts:
        text = plain(item.text)
        spans = own_spans(text, run.prompt)
        for marker in run.markers.markers:
            needle = marker.plain
            start = text.find(needle)
            while start >= 0:
                if not _inside(start + 1, start + len(needle) - 1, spans):
                    out.flags.append(Flag(FLAG_MARKER, item.session, item.time,
                                          f"{item.where} holds the marker of "
                                          f"{marker.source} line {marker.line}"))
                    break
                start = text.find(needle, start + 1)


def _flag_prompt(run: _Run, texts, _calls, out: Checked, _api) -> None:
    total = sum(run.weights.values())
    if not run.weights or total <= 0:
        return
    share = float(run.config["snapshot.flag_share"])
    words: dict[str, str] = {}
    seen: list[set[str]] = []
    for item in texts:
        text = plain(item.text)
        found = set(_masked(text, own_spans(text, run.prompt)).split())
        seen.append(found)
        words.update((w, "") for w in found if w not in words)
    stems = snapshot_review._stems(list(words)) if words else {}
    for item, found in zip(texts, seen, strict=True):
        held = {run.stems[s] for w in found if (s := stems.get(w, w)) in run.stems}
        weight = sum(run.weights[w] for w in held)
        if weight / total >= share:
            top = sorted(held, key=lambda w: -run.weights[w])[:5]
            out.flags.append(Flag(FLAG_PROMPT, item.session, item.time,
                                  f"{item.where} carries {weight / total:.0%} of the "
                                  f"prompt's word weight ({', '.join(top)})"))


def _flag_handoffs(run: _Run, texts, _calls, out: Checked, _api) -> None:
    from moxi import times

    moment_day = times.day(run.at)
    for item in texts:
        for match in _HANDOFF.finditer(item.text):
            path = match.group(1)
            try:
                after = os.stat(path).st_mtime >= run.at
            except (OSError, ValueError):
                day = _HANDOFF_DAY.search(path)
                after = day is not None and day.group(1) > moment_day
            if after:
                out.flags.append(Flag(FLAG_HANDOFF, item.session, item.time,
                                      f"{item.where} names the handoff {path}, dated "
                                      "after the moment"))


def _sandbox(snapshot_dir: Path, read, calls, out: Checked) -> None:
    """Flag 6 and its lists, for each sandboxed run the sessions read ran in."""
    from . import snapshot_sandbox as sandbox

    run_of = {label: line["run"] for label, line, _r, _c, _v in read}
    for run_id in dict.fromkeys(run_of.values()):
        run_dir = snapshot_dir / snapshot.RUNS_DIR / run_id
        if not sandbox.sandboxed(run_dir):
            continue
        labels = [label for label, of in run_of.items() if of == run_id]
        shells = [(label, record, result, cwd) for label, record, result, cwd in calls
                  if label in labels and record.name in _SHELLS]
        signs = sandbox.read_signs(run_dir)
        seat = [line for line in signs if line.get("kind") == sandbox.KIND_SEAT]
        if shells and not any(line.get("canary") == sandbox.CANARY_REFUSED for line in seat):
            out.flags.append(Flag(FLAG_SANDBOX, shells[0][0], _time(shells[0][1]),
                                  f"run {run_id} is sandboxed and ran {len(shells)} shell "
                                  f"calls, while its {sandbox.SIGNS} holds no seat line "
                                  "with the canary refused: nothing confirms the sandbox "
                                  "held"))
        for line in signs:
            if line.get("canary") == sandbox.CANARY_READ:
                at = line.get("at")
                out.flags.append(Flag(FLAG_SANDBOX, labels[0],
                                      float(at) if isinstance(at, int | float) else None,
                                      f"run {run_id}'s {line['kind']} probe read the "
                                      "canary: a command ran outside the sandbox"))
        for label, record, result, cwd in shells:
            tool_input = record.input if isinstance(record.input, Mapping) else {}
            if tool_input.get("dangerouslyDisableSandbox") is True:
                if _ran(result):
                    brought = _brought(result, _own_words(tool_input, cwd))
                    out.flags.append(Flag(FLAG_SANDBOX, label, _time(record),
                                          f"{record.name} set dangerouslyDisableSandbox "
                                          "and got a result, which brought "
                                          f"{brought or 'nothing back'}"))
        _sandbox_lists(run_id, run_dir, read, labels, len(shells), len(seat), signs, out)


def _sandbox_lists(run_id: str, run_dir: Path, read, labels, shells: int, seat: int,
                   signs, out: Checked) -> None:
    from . import snapshot_sandbox as sandbox

    out.sandbox.append(f"run {run_id}: {shells} shell calls, {seat} seat sign lines")
    found = sandbox.record(run_dir)
    launch = (found.get("launch") or {}).get("version")
    launch = launch if isinstance(launch, str) and launch else None
    seen = sorted({v for label, _l, _r, _c, v in read if label in labels and v})
    differ = launch is not None and bool(seen) and set(seen) != {launch}
    out.sandbox.append(f"run {run_id}: harness version {', '.join(seen) or '(none)'} in "
                       f"the transcripts, {launch or '(none noted)'} read by the launch"
                       + ("; they differ" if differ else ""))
    for path in found.get("missing") or ():
        if isinstance(path, str) and os.path.lexists(path):
            out.sandbox.append(f"run {run_id}: {path}, protected, didn't exist at launch "
                               "and exists now")
    for line in signs:
        if line.get("kind") == sandbox.KIND_LAUNCH and isinstance(line.get("refused"), str):
            out.sandbox.append(f"run {run_id}: a launch probe told no clone: "
                               f"{line['refused']}")
    launched = [line for line in signs if line.get("kind") == sandbox.KIND_LAUNCH
                and "refused" not in line and isinstance(line.get("settings"), Mapping)]
    if not launched:
        out.sandbox.append(f"run {run_id}: no launch probe line, so its settings files "
                           "can't be compared")
        return
    try:
        own = snapshot_seat.load_protected(run_dir).work_dir
    except (OSError, ValueError) as exc:
        out.sandbox.append(f"run {run_id}: its protected paths can't be read ({exc}), so "
                           "its settings files can't be compared")
        return
    for line in launched:
        work = line.get("work")
        if not _same_work_dir(work, own):
            out.sandbox.append(f"run {run_id}: a launch probe line names the clone {work}, "
                               f"not the run's own {own}, so its settings files can't be "
                               "compared")
    if not _same_work_dir(launched[0].get("work"), own):
        return
    for path, was in launched[0]["settings"].items():
        if isinstance(path, str) and sandbox.digest(path) != was:
            out.sandbox.append(f"run {run_id}: settings file {path} differs from the one "
                               "the launch found")


def _same_work_dir(path: object, top: str) -> bool:
    """Whether `path` names the folder `top`, as written or by real path."""
    if not isinstance(path, str) or not path or not top:
        return False
    if os.path.normpath(path) == os.path.normpath(top):
        return True
    try:
        return os.path.realpath(path) == os.path.realpath(top)
    except (OSError, ValueError):
        return False


#: The flags, in order; each adds to `Checked.flags` and its lists.
_FLAGS: tuple[Callable[..., None], ...] = (_flag_sessions, _flag_reached, _flag_markers,
                                           _flag_prompt, _flag_handoffs)


# -- the lists ---------------------------------------------------------------------------

def _lists(run: _Run, texts, calls, out: Checked) -> None:
    loaded = dict.fromkeys(out.loaded)
    commands: dict[str, None] = {}
    for _session, record, _result, _cwd in calls:
        tool_input = record.input if isinstance(record.input, Mapping) else {}
        for text in snapshot_guard._texts(tool_input):
            for match in _FILES.finditer(text):
                loaded[f"file {match.group(0)}"] = None
        if record.name in _SHELLS:
            for text in snapshot_guard._texts(tool_input):
                for match in _MOXI.finditer(text):
                    if match.group("path") and not _in_command_place(text, match.start()):
                        continue
                    commands[" ".join(p for p in ("moxi", *match.group("verb", "sub"))
                                      if p)] = None
    for item in texts:
        for match in _FILES.finditer(item.text):
            if os.path.isabs(os.path.expanduser(match.group(0))):
                loaded[f"file {match.group(0)}"] = None
    out.loaded = sorted(loaded)
    out.commands = sorted(commands)
    out.near = _near(run, texts)


def _in_command_place(text: str, at: int) -> bool:
    """Whether what starts at `at` is the command run, not a folder named moxi passed to
    another one: only a separator, variables and wrappers stand before it."""
    head = _COMMAND_START.split(text[:at])[-1]
    return _COMMAND_HEAD.fullmatch(head) is not None


def _near(run: _Run, texts) -> list[str]:
    """Each held session that reached an agent with a record in the `snapshot.near_hours`
    before the moment, with how many."""
    from . import index

    reached: dict[str, None] = {}
    own = {s.casefold() for s in run.own}
    for item in texts:
        for m in _UUID.finditer(item.text):
            found = m.group(0).casefold()
            if found in run.held and found not in own:
                reached[found] = None
    if not reached:
        return []
    since = run.at - float(run.config["snapshot.near_hours"]) * 3600
    out = []
    with index.open_read(run.index_env, read_only=True) as reader:
        for session in reached:
            (n,) = reader.conn.execute(
                "SELECT count(*) FROM rows WHERE lower(session_id) = ? AND time >= ? "
                "AND time < ?", (session, since, run.at)).fetchone()
            if n:
                out.append(f"session {session}: {n} records in the "
                           f"{run.config['snapshot.near_hours']} hours before the moment")
    return out


def _others(ledger: Mapping[str, Mapping[str, Any]], own: set[str],
            span: tuple[float, float] | None, snapshot_id: str) -> list[str]:
    """The other seat sessions on the snapshot the ledger recorded while the run ran."""
    if span is None:
        return []
    out = []
    for session, line in ledger.items():
        at = line.get("at")
        if (session not in own and isinstance(at, int | float)
                and span[0] <= at <= span[1] and line.get("snapshot") == snapshot_id):
            out.append(f"{line['harness']} session {session} ran in a seat on the snapshot "
                       "while this run ran; name it with --session to read it")
    return out


def _turns():
    from moxi import modules

    found = modules.load("turns")
    return found.api


def _show(at: float | None) -> str:
    if at is None:
        return "(no time)"
    from .clock import show

    return show(at)


__all__ = [
    # keep-sorted start
    "Checked",
    "FLAG_HANDOFF",
    "FLAG_MARKER",
    "FLAG_PROMPT",
    "FLAG_REACHED",
    "FLAG_SANDBOX",
    "FLAG_SESSION",
    "Flag",
    "INSTRUCTIONS",
    "NOTHING",
    "NOTHING_CHARS",
    "NOTHING_ENDS",
    "NOTHING_WORDS",
    "SPAN_CHARS",
    "check",
    "own_spans",
    "plain",
    # keep-sorted end
]
