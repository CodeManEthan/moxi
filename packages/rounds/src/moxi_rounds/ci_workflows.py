"""What a repo's GitHub Actions workflow files say, read at one commit: which workflows run
for a pushed branch or for a pull request into the target, with their filters and jobs,
and "not known" wherever the files can't say.

**The read** (`read_at`) lists `.github/workflows` at a commit (`git ls-tree`, that folder
alone, as GitHub reads it) and reads each `.yml` and `.yaml` file there with PyYAML's
`BaseLoader`, which keeps every value as the text the file wrote: `on` stays the word
`on`, where a YAML 1.1 reader takes it for true, and a branch named `2024` stays a
name. Anchors and aliases are YAML's own and are
read as such. A file that isn't UTF-8, isn't YAML, isn't a table or has no `on` or no
jobs comes back with its `problem`, and every answer about it is `NOT_KNOWN`.

**The answers** are `RUNS`, `NOT_RUN`, `BY_PATHS` (it runs only where the push or pull
request changes a file its path filter takes in, and the files weren't given) and
`NOT_KNOWN`, each with why (`Answer`). `for_push(flow, branch, changed)` answers for a
push of `branch`; `for_pull_request(flow, target, changed)` for a pull request into
`target` opened or pushed to. A filter is read as GitHub's filter patterns read it (`*`
any text but `/`, `**` any text, `**/` at the start or after a `/` also no folder at all,
`?` and `+` the character before it zero or one and one or more times, `[...]` one of the
characters, `\\` the next character as itself, and a leading `!` taking out what the
patterns before it took in), and every doubt ends in `NOT_KNOWN`, whether or not the
changed files are given: a pattern that can't be read, a list of `!` patterns alone, a `!` in an
`-ignore` list, a filter and its `-ignore` form together, a key under an event that isn't
known here, a value that isn't text or a list of it, and more than 300 changed files (GitHub
reads only the first 300 of a diff). A workflow started by another's end (`workflow_run`)
is `NOT_KNOWN` for both, since what starts it is not in its file. One started only by
`workflow_call` runs as part of its caller and never on its own.

**What decides whether a job runs** (`decides`) is the workflow's `on` and top-level
`env`, the job's `if:` and `needs`, and each job whose result or output that `if:` reads
(`needs.NAME`, `needs['NAME']`, or `needs` whole, which reads every job it needs),
each of those whole with every job it needs, all the way down. `alike(tip, target, key)`
is true only where both files give that the same, and `filters_alike` where both give the
same `on`: the reader of a skipped job or a filtered workflow excuses it only then. A job
key that can't be tied to its lines, or an `if:` that reads a job the file doesn't have,
decides nothing (None), so it is never alike, and so does a job that calls another
workflow and every job of one `workflow_call` starts. `needs` and job names are read in
any case. **Nothing a build writes on GitHub excuses a job**: `held_by` names the field of
`github.event` that decides a job where it is one a build may write, its commits'
messages and authors, a pull request's title, description, labels or draft state, or
any other field outside `ALLOWED_EVENT_FIELDS`, and a read it can't tell apart
(`toJSON(github)`, `toJSON(github.event)`, an index that is not a plain name in quotes).
It reads the job's `if:`, each job that `if:` reads with every job that one needs, and
the file's top-level `env`, in any letter case. Such a job is never `alike` and never
`skippable`. `speaks_of_pull_request` reads a job's `if:` and any workflow `env` values or
needed job outputs it names. It finds conditions that name pull requests or read the
run's event in any way but the one that shows a push alone. `skippable` gives the jobs
an `if:` of their own may skip and that may be
excused for it, and `skipped_with` the jobs with no `if:` of their own that need one of
them, all the way down. A job whose `if:` reads one that calls a workflow, anywhere down
what it needs, decides nothing here. `github.*` and `github[*]` read the whole of
`github`, and a `}}` in single quotes doesn't end a `${{ }}`.
"""

from __future__ import annotations

import json
import re
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import PurePosixPath

import yaml

from . import gitreads

#: The folder GitHub reads workflow files from, at the top of the repo.
WORKFLOWS_DIR = ".github/workflows"
#: The endings of the files GitHub reads there.
ENDINGS = (".yml", ".yaml")

RUNS = "runs"
NOT_RUN = "not run"
BY_PATHS = "by its paths"
NOT_KNOWN = "not known"

#: The most changed files GitHub's path filters read.
PATHS_READ = 300
#: The pull request activities a push of a build's branch or its opening starts.
OPENED = ("opened", "reopened", "synchronize")

PUSH = "push"
PULL_REQUEST_EVENTS = ("pull_request", "pull_request_target")
CHAINED = "workflow_run"
CALLED = "workflow_call"

#: What YAML writes for no value, as BaseLoader keeps it.
_EMPTY = (None, "", "~", "null", "Null", "NULL")
_PUSH_KEYS = frozenset({"branches", "branches-ignore", "paths", "paths-ignore", "tags",
                        "tags-ignore"})
_PULL_KEYS = frozenset({"branches", "branches-ignore", "paths", "paths-ignore", "types"})
_NEEDS_NAMED = re.compile(r"\bneeds\s*(?:\.\s*([A-Za-z_][\w-]*)|\[\s*'([^']*)'\s*\]|"
                          r"\[\s*\"([^\"]*)\"\s*\])", re.IGNORECASE)
_NEEDS = re.compile(r"\bneeds\b", re.IGNORECASE)
#: What in an `if:` reads the event that started the run: `github.event_name` in either
#: spelling, `github.event` or the `github` context whole, a `*` under either, and an
#: index of `github` that isn't a plain name.
_EVENT_READ = re.compile(r"\bgithub\s*(?:\.\s*event_name\b|\[\s*['\"]event_name['\"]\s*\]"
                         r"|\.\s*event\b(?!\s*[.\[])|\[\s*['\"]event['\"]\s*\](?!\s*[.\[])"
                         r"|(?:\.\s*event\b|\[\s*['\"]event['\"]\s*\])\s*(?:\.\s*\*|\[\s*\*\s*\])"
                         r"|\[\s*[^'\"\s]|\.\s*\*|(?![\w.\[\s-]))", re.IGNORECASE)
_PULL_WORDS = re.compile(r"pull_request|refs/pull/|\bgithub\s*(?:\.\s*(?:head_ref|base_ref)\b|"
                         r"\[\s*['\"](?:head_ref|base_ref)['\"]\s*\])", re.IGNORECASE)
#: The one `if:` read of the event that shows a job is not meant for a pull request:
#: the run's event is a push, with nothing else in the condition that could undo it.
#: The fields of `github.event` an `if:` that decides a skipped job may read and still be
#: excused, each as its names from `event` down; a field read is allowed where one of these
#: begins it, in any letter case. No build writes any of them: everything else under
#: `event` may be the build's own words, its commits' messages and authors or its pull
#: request's title, description, labels and draft state.
ALLOWED_EVENT_FIELDS = (
    # The repo: which one it is and how it is set up, which a commit doesn't change.
    ("repository",),
    ("pull_request", "head", "repo"),
    ("pull_request", "base", "repo"),
    # The branches, commits and number: names and hashes, never what a build wrote
    # into them.
    ("ref",),
    ("base_ref",),
    ("before",),
    ("after",),
    ("head_commit", "id"),
    ("number",),
    ("pull_request", "number"),
    ("pull_request", "head", "ref"),
    ("pull_request", "head", "sha"),
    ("pull_request", "base", "ref"),
    ("pull_request", "base", "sha"),
    # Who started it: the account a build acts as, which the build doesn't choose.
    ("sender",),
    ("pusher",),
    ("pull_request", "user"),
    # How it was started: the kind of act, never its words. `forced` is not here: a
    # build that rebases after its first push sets it.
    ("action",),
    ("created",),
    ("deleted",),
    ("inputs",),
    ("schedule",),
    ("pull_request", "merged"),
)
#: Words for the fields a build writes most often, by the names that begin them.
_FIELD_WORDS = (
    (("commits",), "the commits' messages and authors"),
    (("forced",), "whether the push was forced, which a build's rebase sets"),
    (("head_commit", "message"), "the commit message"),
    (("head_commit",), "the commit's message and author"),
    (("label",), "a label"),
    (("pull_request", "body"), "the pull request's description"),
    (("pull_request", "draft"), "the pull request's draft state"),
    (("pull_request", "labels"), "the pull request's labels"),
    (("pull_request", "title"), "the pull request's title"),
)
_WORD = re.compile(r"[A-Za-z_][\w-]*")
_INDEX = re.compile(r"\[\s*(?:'([^']*)'|\"([^\"]*)\")\s*\]")
_STAR_INDEX = re.compile(r"\[\s*\*\s*\]")
_PLAIN = re.compile(r"[A-Za-z_][\w-]*\Z")
_PUSH_ONLY = re.compile(r"(?:github\s*(?:\.\s*event_name|\[\s*'event_name'\s*\])\s*==\s*"
                        r"'push'|'push'\s*==\s*github\s*(?:\.\s*event_name|"
                        r"\[\s*'event_name'\s*\]))", re.IGNORECASE)
_EVENT_NAME_ONLY = re.compile(
    r"github\s*(?:\.\s*event_name|\[\s*['\"]event_name['\"]\s*\])", re.IGNORECASE)


class Unknown(Exception):
    """A filter or file that can't be read for sure; `why` says how."""

    def __init__(self, why: str):
        super().__init__(why)
        self.why = why


@dataclass(frozen=True)
class Answer:
    """Whether a workflow runs: `word` one of `RUNS`, `NOT_RUN`, `BY_PATHS` and
    `NOT_KNOWN`, and `why` in words."""

    word: str
    why: str


@dataclass(frozen=True)
class Job:
    """One job as its workflow file has it: its `key` under `jobs`, the `name` it shows
    (the key where it gives none), its `condition` (`if:`, None where it has none), the
    jobs it `needs`, and `problem` where its lines can't be read."""

    key: str
    name: str
    condition: str | None
    needs: tuple[str, ...]
    problem: str | None = None


@dataclass(frozen=True)
class Workflow:
    """One workflow file at a commit: its `path` from the repo's top, its `name`, what
    starts it (`events`, each event's table of filters as the file gave it), its jobs,
    and `problem` where it can't be read. `raw` is the file as read."""

    path: str
    name: str
    events: Mapping[str, object] = field(default_factory=dict)
    jobs: tuple[Job, ...] = ()
    problem: str | None = None
    raw: Mapping = field(default_factory=dict, repr=False, compare=False)

    @property
    def file_name(self) -> str:
        return PurePosixPath(self.path).name

    @property
    def is_chained(self) -> bool:
        """Whether another workflow's end starts it."""
        return CHAINED in self.events

    @property
    def is_called_only(self) -> bool:
        """Whether it starts only when another workflow calls it."""
        return set(self.events) == {CALLED}

    def job(self, key: str) -> Job | None:
        return next((one for one in self.jobs if one.key == key), None)


@dataclass(frozen=True)
class Files:
    """The workflow files at `commit`, and `problem` where the folder couldn't be
    listed."""

    commit: str
    workflows: tuple[Workflow, ...] = ()
    problem: str | None = None

    def by_path(self, path: str) -> Workflow | None:
        return next((one for one in self.workflows if one.path == path), None)


def read_at(root, commit: str) -> Files:
    """The workflow files of the repo at `root` at `commit`."""
    git = gitreads.Git(root)
    listing = git.answer("ls-tree", "-z", "--name-only", commit, "--", f"{WORKFLOWS_DIR}/")
    if not listing.ok:
        said = listing.err.decode(errors="replace").strip().splitlines()
        return Files(commit, problem=f"git could not list {WORKFLOWS_DIR} at {commit}"
                     + (f": {said[-1]}" if said else ""))
    names = sorted(name.decode("utf-8", errors="replace")
                   for name in listing.out.split(b"\0") if name)
    found = []
    for path in names:
        if not path.lower().endswith(ENDINGS) or "/" in path.removeprefix(f"{WORKFLOWS_DIR}/"):
            continue
        try:
            text = git.text_at(commit, path)
        except UnicodeDecodeError:
            found.append(_unread(path, "is not UTF-8 text"))
            continue
        except gitreads.GitError as exc:
            found.append(_unread(path, f"git could not read it: {exc}"))
            continue
        if text is None:
            continue
        found.append(parse(path, text))
    return Files(commit, tuple(found))


def _unread(path: str, why: str) -> Workflow:
    return Workflow(path=path, name=PurePosixPath(path).name, problem=why)


def parse(path: str, text: str) -> Workflow:
    """The workflow `path` holds as `text`."""
    try:
        found = yaml.load(text, Loader=yaml.BaseLoader)  # noqa: S506 -- BaseLoader builds no objects
    except yaml.YAMLError as exc:
        first = str(exc).strip().splitlines()
        return _unread(path, "is not YAML that can be read" + (f": {first[0]}" if first else ""))
    if not isinstance(found, dict):
        return _unread(path, "is not a table")
    keys = [key for key in found if key == "on"]
    if len(keys) != 1:
        return _unread(path, "names no `on`" if not keys else "names `on` twice")
    try:
        events = _events(found[keys[0]])
    except Unknown as exc:
        return _unread(path, exc.why)
    jobs = found.get("jobs")
    if not isinstance(jobs, dict) or not jobs:
        return _unread(path, "names no jobs")
    named = found.get("name")
    name = named if isinstance(named, str) and named.strip() else PurePosixPath(path).name
    return Workflow(path=path, name=name, events=events,
                    jobs=tuple(_job(str(key), value) for key, value in jobs.items()),
                    raw=found)


def _events(on: object) -> dict[str, object]:
    if isinstance(on, str) and on.strip():
        return {on.strip(): {}}
    if isinstance(on, list) and on and all(isinstance(one, str) and one.strip()
                                           for one in on):
        return {one.strip(): {} for one in on}
    if isinstance(on, dict) and on:
        events: dict[str, object] = {}
        for key, value in on.items():
            if not isinstance(key, str):
                raise Unknown(f"names an event that is not a word: {key!r}")
            events[key] = {} if value in _EMPTY else value
        return events
    raise Unknown("has an `on` that names no event")


def _job(key: str, value: object) -> Job:
    if not isinstance(value, dict):
        return Job(key=key, name=key, condition=None, needs=(),
                   problem="is not a table")
    named = value.get("name")
    name = named if isinstance(named, str) and named.strip() else key
    condition = value.get("if")
    needs = value.get("needs", ())
    if isinstance(needs, str):
        needs = (needs,)
    problem = None
    if not isinstance(needs, (list, tuple)) or not all(isinstance(one, str) for one in needs):
        needs, problem = (), "has a `needs` that is not a job's name or a list of them"
    if condition is not None and not isinstance(condition, str):
        condition, problem = None, "has an `if:` that is not text"
    return Job(key=key, name=name, condition=condition, needs=tuple(needs), problem=problem)


def pattern(text: str) -> re.Pattern:
    """The regular expression of one GitHub filter pattern, without its leading `!`.
    Raises `Unknown` where it can't be read."""
    out: list[str] = []
    position = 0
    while position < len(text):
        char = text[position]
        if char == "\\":
            if position + 1 >= len(text):
                raise Unknown(f"the pattern {text!r} ends in a backslash")
            out.append(re.escape(text[position + 1]))
            position += 2
            continue
        if char == "*":
            if text.startswith("**/", position) and (position == 0
                                                      or text[position - 1] == "/"):
                out.append("(?:.*/)?")
                position += 3
            elif text.startswith("**", position):
                out.append(".*")
                position += 2
            else:
                out.append("[^/]*")
                position += 1
            continue
        if char in "?+":
            if not out or out[-1].endswith(("*", "?", "+")):
                raise Unknown(f"the pattern {text!r} has a {char} with nothing before it")
            out[-1] = f"(?:{out[-1]}){char}"
            position += 1
            continue
        if char == "[":
            end = text.find("]", position + 1)
            if end == position + 1 or end < 0:
                raise Unknown(f"the pattern {text!r} has a [ that isn't closed")
            inside = text[position + 1:end]
            if any(one in inside for one in "[\\^!"):
                raise Unknown(f"the pattern {text!r} has a [...] that can't be read")
            out.append(f"[{inside}]")
            position = end + 1
            continue
        out.append(re.escape(char))
        position += 1
    try:
        return re.compile("".join(out))
    except re.error as exc:
        raise Unknown(f"the pattern {text!r} can't be read: {exc}") from None


def _patterns(filters: Mapping, key: str) -> list[str] | None:
    if key not in filters:
        return None
    value = filters[key]
    if isinstance(value, str):
        value = [value]
    if not isinstance(value, list) or not value or not all(
            isinstance(one, str) and one for one in value):
        raise Unknown(f"its `{key}` is not a list of patterns")
    return value


def takes_in(patterns: Sequence[str], name: str) -> bool:
    """Whether a filter list with `!` patterns takes `name` in: the last pattern that
    matches decides. Raises `Unknown` for a list of `!` patterns alone, or where any
    pattern of it can't be read."""
    _check(patterns, ignore=False)
    taken = False
    for one in patterns:
        negated = one.startswith("!")
        if pattern(one[1:] if negated else one).fullmatch(name):
            taken = not negated
    return taken


def _check(patterns: Sequence[str], *, ignore: bool) -> None:
    """Raises `Unknown` where any pattern of the list can't be read, before any is
    matched: a `!` in an `-ignore` list, a list of `!` patterns alone, or one `pattern`
    can't read."""
    if ignore and any(one.startswith("!") for one in patterns):
        raise Unknown("its `-ignore` filter has a `!` pattern")
    if not ignore and all(one.startswith("!") for one in patterns):
        raise Unknown("its filter has `!` patterns alone")
    for one in patterns:
        pattern(one[1:] if not ignore and one.startswith("!") else one)


def _ignores(patterns: Sequence[str], name: str) -> bool:
    _check(patterns, ignore=True)
    return any(pattern(one).fullmatch(name) for one in patterns)


def _by_name(filters: Mapping, key: str, name: str) -> bool | None:
    """Whether `key` and `key-ignore` take `name` in; None where neither is given."""
    taken = _patterns(filters, key)
    ignored = _patterns(filters, f"{key}-ignore")
    if taken is not None and ignored is not None:
        raise Unknown(f"it has both `{key}` and `{key}-ignore`")
    if taken is not None:
        return takes_in(taken, name)
    if ignored is not None:
        return not _ignores(ignored, name)
    return None


def _by_files(filters: Mapping, changed: Sequence[str] | None, what: str) -> Answer | None:
    taken = _patterns(filters, "paths")
    ignored = _patterns(filters, "paths-ignore")
    if taken is None and ignored is None:
        return None
    if taken is not None and ignored is not None:
        raise Unknown("it has both `paths` and `paths-ignore`")
    _check(taken if taken is not None else ignored, ignore=taken is None)
    if changed is None:
        return Answer(BY_PATHS, f"for {what} that changes a file its path filter takes in")
    if len(changed) > PATHS_READ:
        raise Unknown(f"the change has more than {PATHS_READ} files, and GitHub reads only "
                      f"the first {PATHS_READ}")
    if taken is not None:
        hit = [one for one in changed if takes_in(taken, one)]
    else:
        hit = [one for one in changed if not _ignores(ignored, one)]
    if hit:
        return Answer(RUNS, f"its path filter takes in {hit[0]}")
    return Answer(NOT_RUN, "its path filter takes in none of the changed files")


def _filters(value: object, keys: frozenset[str]) -> Mapping:
    if value == {}:
        return {}
    if not isinstance(value, dict):
        raise Unknown("its event's filters are not a table")
    unknown = sorted(str(key) for key in value if key not in keys)
    if unknown:
        raise Unknown(f"its event has a key not read here: {unknown[0]}")
    return value


def _unknown_of(flow: Workflow) -> Answer | None:
    if flow.problem is not None:
        return Answer(NOT_KNOWN, f"{flow.file_name} {flow.problem}")
    if flow.is_chained:
        return Answer(NOT_KNOWN, f"{flow.file_name} starts when another workflow ends")
    return None


def for_push(flow: Workflow, branch: str, changed: Sequence[str] | None = None) -> Answer:
    """Whether `flow` runs for a push of the branch `branch` that changes `changed`
    (None where the changed files aren't given)."""
    unknown = _unknown_of(flow)
    if unknown is not None:
        return unknown
    if PUSH not in flow.events:
        if flow.is_called_only:
            return Answer(NOT_RUN, "it runs only when another workflow calls it")
        return Answer(NOT_RUN, "it doesn't run for a push")
    try:
        filters = _filters(flow.events[PUSH], _PUSH_KEYS)
        by_branch = _by_name(filters, "branches", branch)
        has_tags = "tags" in filters or "tags-ignore" in filters
        if by_branch is None and has_tags:
            return Answer(NOT_RUN, "it runs for a push of tags only")
        if by_branch is False:
            return Answer(NOT_RUN, f"its branch filter leaves out {branch}")
        files = _by_files(filters, changed, "a push")
    except Unknown as exc:
        return Answer(NOT_KNOWN, f"{flow.file_name}: {exc.why}")
    if files is not None:
        return files
    if by_branch:
        return Answer(RUNS, f"its branch filter takes in {branch}")
    return Answer(RUNS, "it runs for every pushed branch")


def for_pull_request(flow: Workflow, target: str,
                     changed: Sequence[str] | None = None) -> Answer:
    """Whether `flow` runs for a pull request into `target` that changes `changed`, as
    it is opened or pushed to."""
    unknown = _unknown_of(flow)
    if unknown is not None:
        return unknown
    answers = [_pull_answer(flow, event, target, changed) for event in PULL_REQUEST_EVENTS
               if event in flow.events]
    if not answers:
        return Answer(NOT_RUN, "it doesn't run for a pull request")
    for word in (RUNS, NOT_KNOWN, BY_PATHS):
        found = next((one for one in answers if one.word == word), None)
        if found is not None:
            return found
    return answers[0]


def _pull_answer(flow: Workflow, event: str, target: str,
                 changed: Sequence[str] | None) -> Answer:
    try:
        filters = _filters(flow.events[event], _PULL_KEYS)
        if "types" in filters:
            types = filters["types"]
            types = [types] if isinstance(types, str) else types
            if not isinstance(types, list) or not all(isinstance(one, str) for one in types):
                raise Unknown("its `types` is not a list of words")
            if not set(types) & set(OPENED):
                return Answer(NOT_RUN, f"its {event} types leave out a pull request "
                              "opened or pushed to")
        if _by_name(filters, "branches", target) is False:
            return Answer(NOT_RUN, f"its {event} branch filter leaves out {target}")
        files = _by_files(filters, changed, "a pull request")
    except Unknown as exc:
        return Answer(NOT_KNOWN, f"{flow.file_name}: {exc.why}")
    if files is not None:
        return files
    return Answer(RUNS, f"it runs for a pull request into {target}")


def reads_of(job: Job) -> tuple[str, ...] | None:
    """The jobs whose result or output `job`'s `if:` reads, in the order it names them:
    every job it needs where it reads `needs` whole. None where it reads a job it doesn't
    need, since GitHub gives such an `if:` nothing to read. `needs` and the names after it
    are read in any case, and a name stands for every job it needs that it names so."""
    if job.condition is None:
        return ()
    named: list[str] = []
    matches = list(_NEEDS_NAMED.finditer(job.condition))
    for match in matches:
        one = next(group for group in match.groups() if group is not None)
        if one == "*":
            continue
        tied = [need for need in job.needs if need.casefold() == one.casefold()]
        if not tied:
            return None
        named += [need for need in tied if need not in named]
    whole = len(_NEEDS.findall(job.condition)) > len(matches)
    if whole:
        named += [one for one in job.needs if one not in named]
    return tuple(named)


def _closure(flow: Workflow, start: Iterable[str]) -> dict[str, object] | None:
    """Each job of `start` whole, with every job it needs, all the way down; None where
    one can't be tied to its lines or calls a workflow, whose result and outputs come from
    another file."""
    jobs = flow.raw.get("jobs", {})
    found: dict[str, object] = {}
    left = list(start)
    while left:
        key = left.pop()
        if key in found:
            continue
        one = flow.job(key)
        if one is None or one.problem is not None or key not in jobs or _calls(flow, key):
            return None
        found[key] = jobs[key]
        left += [need for need in one.needs if need not in found]
    return found


def decides(flow: Workflow, key: str) -> str | None:
    """Everything in `flow`'s file that decides whether its job `key` runs, as one text
    two files can be compared by; None where the job can't be tied to its lines.

    It is None, too, for a job that calls a workflow (`uses:`), for a job whose `if:` reads
    one that does, directly or through the jobs it needs, and for every job of a workflow
    that `workflow_call` starts: what decides those lies partly in another file (the called
    one, or the caller's `with:` and `secrets:`), which this text doesn't hold. So such a
    job is never `alike`, and is never excused by its own condition."""
    if flow.problem is not None or CALLED in flow.events:
        return None
    job = flow.job(key)
    if job is None or job.problem is not None or _calls(flow, key):
        return None
    read = reads_of(job)
    if read is None:
        return None
    whole = _closure(flow, read)
    if whole is None:
        return None
    return json.dumps({"on": flow.raw.get("on"), "env": flow.raw.get("env"),
                       "if": job.condition, "needs": list(job.needs), "read": whole},
                      sort_keys=True)


@dataclass(frozen=True)
class Held:
    """What makes a skipped job owed by what a build writes: the `field` of `github.event`
    that decides it (`github.event.head_commit.message`, or a read Moxi can't tell apart,
    such as `toJSON(github.event)`), the `words` that say it, and `where` it is read
    ("its condition", a job that condition reads, or the file's top-level `env`)."""

    field: str
    words: str
    where: str


def event_fields(text: str) -> tuple[tuple[str | None, ...], ...]:
    """Each read of the `github` context in the expression `text`, as its names from
    `github` down, in lower case: `github.event.head_commit.message` and
    `GitHub['event']['HEAD_COMMIT'].message` are both `("event", "head_commit",
    "message")`. `*` stands for `.*` and `[*]`, and None ends a read at an index that is
    not a plain name in quotes. Text in quotes is left out, and so is a name that follows
    a `.`."""
    return tuple(names for _, _, _, names in _context_spans(text, "github"))


def _context_spans(
    text: str, *contexts: str,
) -> tuple[tuple[int, int, str, tuple[str | None, ...]], ...]:
    """Each read of any named context in `text`, with its start, end, context, and fields."""
    wanted = {name.casefold() for name in contexts}
    found: list[tuple[int, int, str, tuple[str | None, ...]]] = []
    position = 0
    while position < len(text):
        char = text[position]
        if char == "'":
            end = position + 1
            while end < len(text):
                if text.startswith("''", end):
                    end += 2
                    continue
                if text[end] == "'":
                    break
                end += 1
            position = end + 1
            continue
        word = _WORD.match(text, position)
        if word is None:
            position += 1
            continue
        start = position
        before = text[:position].rstrip()
        position = word.end()
        context = word[0].casefold()
        if context not in wanted or before.endswith("."):
            continue
        names, position = _names_after(text, position)
        found.append((start, position, context, names))
    return tuple(found)


def _names_after(text: str, position: int) -> tuple[tuple[str | None, ...], int]:
    names: list[str | None] = []
    while True:
        at = position
        while at < len(text) and text[at].isspace():
            at += 1
        if text.startswith(".", at):
            at += 1
            while at < len(text) and text[at].isspace():
                at += 1
            if text.startswith("*", at):
                names.append("*")
                position = at + 1
                continue
            word = _WORD.match(text, at)
            if word is None:
                names.append(None)
                return tuple(names), at
            names.append(word[0].casefold())
            position = word.end()
            continue
        if text.startswith("[", at):
            index = _INDEX.match(text, at)
            if index is not None:
                name = index[1] if index[1] is not None else index[2]
                if _PLAIN.match(name):
                    names.append(name.casefold())
                    position = index.end()
                    continue
            elif _STAR_INDEX.match(text, at):
                names.append("*")
                position = _STAR_INDEX.match(text, at).end()
                continue
            names.append(None)
            return tuple(names), at + 1
        return tuple(names), position


def _spelled(names: Sequence[str | None]) -> str:
    out = "github"
    for one in names:
        out += "[...]" if one is None else f".{one}"
    return out


def _judged(names: tuple[str | None, ...]) -> tuple[str, str] | None:
    """None where a read of `github` reads no field a build writes; else the field as
    spelled and the words for it."""
    if names and names[0] not in (None, "*", "event"):
        return None
    under = names[1:]
    if names and names[0] == "*":
        spelled = _spelled(names)
        return spelled, f"{spelled}, which Moxi can't tell apart from what a build writes"
    if any(under[:len(one)] == one for one in ALLOWED_EVENT_FIELDS):
        return None
    spelled = _spelled(names)
    for start, words in _FIELD_WORDS:
        if under[:len(start)] == start:
            return spelled, f"{words} ({spelled})"
    if not names or names[0] is None or not under or None in under or "*" in under:
        return spelled, f"{spelled}, which Moxi can't tell apart from what a build writes"
    return spelled, spelled


def expressions_in(text: str) -> list[tuple[int, int]]:
    """Where each `${{ }}` of `text` begins and ends, as the slice of the whole of it. A
    `}}` in single quotes (with `''` inside) doesn't end one, and one that isn't closed
    runs to the end of `text`."""
    found: list[tuple[int, int]] = []
    position = text.find("${{")
    while position >= 0:
        at, quoted = position + 3, False
        while at < len(text):
            if quoted:
                if text.startswith("''", at):
                    at += 2
                    continue
                quoted = text[at] != "'"
            elif text[at] == "'":
                quoted = True
            elif text.startswith("}}", at):
                break
            at += 1
        end = min(at + 2, len(text))
        found.append((position, end))
        position = text.find("${{", end)
    return found


def _inside(text: str, start: int, end: int) -> str:
    inner = text[start + 3:end]
    return inner[:-2] if inner.endswith("}}") else inner


def _expressions(value: object, *, whole: bool) -> list[str]:
    """The expressions in a value of a workflow file: the value whole where `whole`, and
    every `if:` below it whole; else what stands in each `${{ }}`."""
    if isinstance(value, str):
        if whole:
            return [value]
        return [_inside(value, start, end) for start, end in expressions_in(value)]
    if isinstance(value, dict):
        out = []
        for key, one in value.items():
            out += _expressions(one, whole=whole or key == "if")
        return out
    if isinstance(value, list):
        return [text for one in value for text in _expressions(one, whole=whole)]
    return []


def _first_written(texts: Iterable[str]) -> tuple[str, str] | None:
    for text in texts:
        for names in event_fields(text):
            judged = _judged(names)
            if judged is not None:
                return judged
    return None


def held_by(flow: Workflow, key: str) -> Held | None:
    """The field a build may write that decides whether job `key` runs, where one does:
    in its `if:`, in each job that `if:` reads with every job that one needs (the whole
    job, where every `if:` is read whole and every other value by its `${{ }}`), and in
    the file's top-level `env`. A field is allowed where it is outside `github.event` or
    one of `ALLOWED_EVENT_FIELDS` begins it; a read of `github` or `github.event` whole, or
    an index that is not a plain name in quotes, is one Moxi can't tell, and it holds the
    job too. None for a job that reads none, and for one `decides` can't tie to its
    lines."""
    if decides(flow, key) is None:
        return None
    job = flow.job(key)
    found = _first_written([job.condition or ""])
    if found is not None:
        return Held(found[0], found[1], "its condition")
    whole = _closure(flow, reads_of(job) or ()) or {}
    for one in flow.jobs:
        if one.key in whole:
            found = _first_written(_expressions(whole[one.key], whole=False))
            if found is not None:
                return Held(found[0], found[1], f"{one.name}, a job its condition reads,")
    found = _first_written(_expressions(flow.raw.get("env"), whole=False))
    if found is not None:
        return Held(found[0], found[1], "the file's top-level env")
    return None


def _calls(flow: Workflow, key: str) -> bool:
    value = flow.raw.get("jobs", {}).get(key)
    return isinstance(value, dict) and "uses" in value


def alike(tip: Workflow, target: Workflow | None, key: str) -> bool:
    """Whether everything that decides whether job `key` runs reads the same in the
    tip's file and the target's, and none of it reads a field a build may write
    (`held_by`)."""
    if target is None or held_by(tip, key) is not None:
        return False
    here = decides(tip, key)
    return here is not None and here == decides(target, key)


def filters_alike(tip: Workflow, target: Workflow | None) -> bool:
    """Whether the tip's file and the target's give the same `on`."""
    if target is None or tip.problem is not None or target.problem is not None:
        return False
    return json.dumps(tip.raw.get("on"), sort_keys=True) == json.dumps(
        target.raw.get("on"), sort_keys=True)


def speaks_of_pull_request(job: Job, *, flow: Workflow | None = None) -> bool:
    """Whether `job`'s `if:` may mean it for pull requests: it names `pull_request`,
    `refs/pull/`, `github.head_ref`, `github.base_ref` or `github.event.number`, or it reads
    the run's event in any way (`github.event_name` in either spelling, `github.event` or
    `github` whole) other than the one shown not to: a condition that is the event being a
    push, joined by `&&` alone to parts that read no event. Given its workflow, any
    top-level `env` value or needed job output named by the condition that only passes
    `github.event_name` through is read in place with the condition's own comparison, and
    the expressions in other named values are read as well. Names are read in any case."""
    if job.condition is None:
        return False
    if flow is None:
        return _pull_expression(job.condition)
    condition, values = _resolved_condition(flow, job)
    return _pull_expression(condition) or any(
        _pull_expression(expression) for expression in values)


def _pull_expression(text: str) -> bool:
    return (bool(_PULL_WORDS.search(text)) or ("event", "number") in event_fields(text)
            or (bool(_EVENT_READ.search(text)) and not _push_only(text)))


def _passes_event_name(value: str) -> bool:
    """Whether a workflow value only passes `github.event_name` through."""
    spans = expressions_in(value)
    if spans != [(0, len(value))] or not value.endswith("}}"):
        return False
    return bool(_EVENT_NAME_ONLY.fullmatch(_inside(value, 0, len(value)).strip()))


def _resolved_condition(flow: Workflow, job: Job) -> tuple[str, list[str]]:
    """`job`'s condition with event-name passthrough references substituted as
    `github.event_name`, and the expressions inside other named workflow values."""
    condition = job.condition or ""
    needed = {name.casefold() for name in job.needs}
    parts: list[str] = []
    values: list[str] = []
    cursor = 0
    for start, end, context, names in _context_spans(condition, "env", "needs"):
        value = _referenced_value(flow, needed, context, names)
        if not isinstance(value, str):
            continue
        if _passes_event_name(value):
            parts.append(condition[cursor:start])
            parts.append("github.event_name")
            cursor = end
        else:
            values.extend(_expressions(value, whole=False))
    parts.append(condition[cursor:])
    return "".join(parts), values


def _referenced_value(
    flow: Workflow, needed: set[str], context: str, names: tuple[str | None, ...],
) -> object:
    """The top-level `env` value or needed job output a reference names, or None."""
    if context == "env":
        if len(names) == 1 and names[0] is not None:
            return _named_value(flow.raw.get("env"), names[0])
        return None
    if len(names) != 3:
        return None
    need, section, output = names
    if need not in needed or section != "outputs" or output is None:
        return None
    return _named_value(flow.raw.get("jobs"), need, "outputs", output)


def _named_value(value: object, *names: str) -> object:
    """Read a YAML value by lower-case field names."""
    for name in names:
        if not isinstance(value, dict):
            return None
        value = next((item for key, item in value.items() if key.casefold() == name), None)
    return value


def _push_only(condition: str) -> bool:
    """Whether `condition` is the run's event being a push, `&&` other parts that read no
    event, with no `||` and no `!` around it."""
    text = condition.strip()
    if "${{" in text:
        spans = expressions_in(text)
        if spans != [(0, len(text))] or not text.endswith("}}"):
            return False
        text = _inside(text, 0, len(text)).strip()
    parts = _top_level_and(text)
    if parts is None:
        return False
    pushes = [one for one in parts if _PUSH_ONLY.fullmatch(one)]
    others = [one for one in parts if not _PUSH_ONLY.fullmatch(one)]
    return bool(pushes) and not any(_EVENT_READ.search(one) for one in others)


def _top_level_and(text: str) -> list[str] | None:
    """`text` split at each `&&` outside brackets and literals; None where an `||`
    stands there too, or the brackets or literals don't close."""
    parts, depth, start, position, quoted = [], 0, 0, 0, False
    while position < len(text):
        char = text[position]
        if quoted:
            if char == "'":
                if text.startswith("''", position):
                    position += 2
                    continue
                quoted = False
        elif char == "'":
            quoted = True
        elif char in "([":
            depth += 1
        elif char in ")]":
            depth -= 1
            if depth < 0:
                return None
        elif depth == 0 and text.startswith("||", position):
            return None
        elif depth == 0 and text.startswith("&&", position):
            parts.append(text[start:position].strip())
            start = position + 2
            position += 2
            continue
        position += 1
    if quoted or depth:
        return None
    parts.append(text[start:].strip())
    return parts


def skippable(flow: Workflow) -> tuple[Job, ...]:
    """The jobs of `flow` that an `if:` of their own may skip and that may be excused
    when it does: each `decides` can tie to its lines and none `held_by` holds. One it
    can't (a job that calls a workflow, a job of one a call starts, an `if:` on a job it
    doesn't need), and one whose condition reads what a build may write, are waited for
    whatever their condition says."""
    return tuple(one for one in flow.jobs
                 if one.condition is not None and decides(flow, one.key) is not None
                 and held_by(flow, one.key) is None)


def skipped_with(flow: Workflow, start: Iterable[Job] | None = None) -> tuple[Job, ...]:
    """The jobs of `flow` with no `if:` of their own that a skipped job may skip with it:
    each that needs one of `start` (`skippable` where it isn't given), or one of these, all
    the way down. A job with an `if:` of its own is neither named nor walked through, since
    that `if:` decides whether it runs when a job it needs is skipped."""
    reached = {one.key for one in (skippable(flow) if start is None else start)}
    found: list[Job] = []
    grew = True
    while grew:
        grew = False
        for one in flow.jobs:
            if (one.key not in reached and one.condition is None and one.problem is None
                    and any(need in reached for need in one.needs)):
                reached.add(one.key)
                found.append(one)
                grew = True
    return tuple(one for one in flow.jobs if one in found)
