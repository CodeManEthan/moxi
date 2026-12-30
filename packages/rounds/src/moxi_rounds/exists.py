"""What exists already: a design's `[[exists]]` rows, which name, for each mechanism the
design adds, the code or command that does the same or nearly the same, and whether it
is reused, extended, or why not.

```toml
exists_at = "9234723c6"      # the commit the rows were read at; per repo key where a design spans repos

[[exists]]
id = "E1"
mechanism = "mark a ready step for the queue"
found = ["src/tool/workers.py:254"]   # repo paths with a line, a command, or [] for none
use = "reuse"                # reuse | extend | new
why = ""                     # for new, why not what exists; for extend, what is added
stages = ["B9"]
```

**An entry of `found`** that ends in `:<line>` is a path from the repo's top, with `/`
between its parts (not absolute, no `..` part, no backslash), the line from 1 up. Any
other entry of two or more words is a command, taken as written. An entry of one word
with no line is refused (`entry_problem`).

**`exists_at`** is one commit as text, for a block whose build stages are all in one
repo, or a table of one commit for each repo by project key (`{ alpha = "9234723c6" }`).
A commit is 7 to 64 hex digits; a branch or a tag moves, and is refused. It is needed
only where some row has a path.

**A question's `rebuilds`** names, for an option the question gives, the rows whose
found code that option builds again: `rebuilds = { b = ["E4"] }`. The option's text then
says "rebuild", in any case.

What the block shows on its own is checked as it is read (`between`): a row id used
twice, a `new` row over something found that gives no `why`, a row of a stage the block
does not declare, `rebuilds` of an option the question does not give, of a row the block
does not declare or on an option whose text does not say "rebuild", and `exists_at`
missing, or given as text for build stages in two repos, where a row has a path.

**What the freezing checks** (`problems`), under the round's lock: where the round's
home project asks for it (`exists_check`, on by default), that every build stage the
block declares and the log does not record as finished or left is named by a row
(`missing_rows`); and whatever the setting, that every path is a file of the tree of its
repo at `exists_at` and has its line (`tree_problems`). A path is looked for in the
repos of the row's own stages first, then in the other repos `exists_at` names, read
from git's objects and never from the work tree; a command is not checked. Each (repo,
commit, path) is read once in one freezing.

**The checker's search.** The design's verification over a version that declares rows
is told to search the code once for what the design adds (`search_line`), and a design
report of a full pass over such a version says `exists = "searched"` (`report_unmet`).
A finding the block missed is a major one, with `missed`, the path with its line or
the command.
"""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import TYPE_CHECKING

from . import datablock, folders, gitreads, questions
from . import settings as own
from . import state as states
from .errors import Problem, RoundsError, Unmet

if TYPE_CHECKING:
    from .brake import Asked
    from .design_block import DesignBlock
    from .report_block import ReportBlock

#: The keys of the block: the rows' table, the commit they were read at, and a
#: question's options that build again what a row found.
KEY = "exists"
AT = "exists_at"
REBUILDS = "rebuilds"
#: The round setting that asks for a row for every build stage.
SETTING = "exists_check"

#: What a row does with what it found.
REUSE = "reuse"
EXTEND = "extend"
NEW = "new"
USES = (REUSE, EXTEND, NEW)

#: A row's id, once in its block.
ROW_ID = re.compile(r"E[1-9][0-9]*")
#: A commit as `exists_at` names it: 7 to 64 hex digits.
COMMIT = re.compile(r"[0-9a-fA-F]{7,64}")
#: The word an option's text says when it builds again what a row found.
REBUILD = "rebuild"
#: What a design report says once the checker searched the code.
SEARCHED = "searched"

_PATH = re.compile(r"(?P<path>.+):(?P<line>[0-9]+)")
_DRIVE = re.compile(r"[A-Za-z]:")
_TOKEN = re.compile(r"\S+")

#: How the fix names the two forms of an entry of `found`.
FORMS = ('"<path from the repo\'s top>:<line>" or "<a command of two or more words>"')


# -- the shapes of the values ------------------------------------------------------------

def entry_problem(entry: object) -> str | None:
    """What is wrong with one entry of `found` (or a finding's `missed`), or None: a
    path with its line, or a command of two or more words."""
    if not datablock.is_line(entry):
        return f"{datablock.shown(entry)}, which is not one line of text"
    text = entry.strip()
    match = _PATH.fullmatch(text)
    if match is not None:
        return _path_problem(match["path"], match["line"])
    if len(text.split()) >= 2:
        return None
    return (f"{datablock.shown(entry)}, which is one word with no line: an entry is a "
            "path from the repo's top with its line, or a command of two or more words")


def _path_problem(path: str, number: str) -> str | None:
    shown = datablock.shown(f"{path}:{number}")
    if number.startswith("0"):
        return f"{shown}, which names line {number}, and a line is counted from 1"
    if "\\" in path:
        return f"{shown}, which has a backslash, and a path's parts are joined with /"
    if path.startswith("/") or _DRIVE.match(path):
        return f"{shown}, which is absolute, and a path is from the repo's top"
    if any(part in ("", ".", "..") for part in path.split("/")):
        return f"{shown}, which has an empty, . or .. part, and a path names each folder once"
    return None


def split(entry: str) -> tuple[str, int] | None:
    """An entry of `found` as `(path, line)`, or None for a command."""
    match = _PATH.fullmatch(entry.strip())
    if match is None:
        return None
    return match["path"], int(match["line"])


def found_problem(value: object) -> str | None:
    """What is wrong with a row's `found`, or None: a list of entries, each a path
    with its line or a command, each once; empty for none."""
    if not isinstance(value, list):
        return f"is {datablock.shown(value)}, not a list"
    for one in value:
        wrong = entry_problem(one)
        if wrong is not None:
            return f"holds {wrong}"
    twice = [one for one in dict.fromkeys(value) if value.count(one) > 1]
    return f"names {datablock.shown(twice[0])} twice" if twice else None


def missed_problem(value: object) -> str | None:
    """What is wrong with a finding's `missed`, or None: one entry, as `found` holds
    one."""
    wrong = entry_problem(value)
    return None if wrong is None else f"is {wrong}"


def _commit_problem(value: object) -> str | None:
    if isinstance(value, str) and COMMIT.fullmatch(value):
        return None
    return (f"{datablock.shown(value)}, which is not a commit's id of 7 to 64 hex digits; "
            "a branch or a tag moves, and a commit does not")


def at_problem(value: object) -> str | None:
    """What is wrong with `exists_at`, or None: one commit as text, or a table of one
    commit for each repo by project key."""
    if isinstance(value, dict):
        if not value:
            return "is an empty table; leave the key out where no row has a path"
        for key, commit in value.items():
            if not _TOKEN.fullmatch(key):
                return f"has the key {datablock.shown(key)}, which is not a project's key"
            wrong = _commit_problem(commit)
            if wrong is not None:
                return f"gives {key} {wrong}"
        return None
    wrong = _commit_problem(value)
    return None if wrong is None else f"is {wrong}"


def rebuilds_problem(value: object) -> str | None:
    """What is wrong with a question's `rebuilds`, or None: a table of option keys,
    each with one or more row ids, each once."""
    if not isinstance(value, dict):
        return f"is {datablock.shown(value)}, not a table of options"
    if not value:
        return "is an empty table; a question no option of which rebuilds leaves it out"
    for key, rows in value.items():
        wrong = datablock.wrong_ids(rows, ROW_ID, "E<n>", fewest=1)
        if wrong is not None:
            return f"gives {key} a list that {wrong}"
    return None


# -- what the block shows on its own -----------------------------------------------------

def _build_repos(data: Mapping) -> list[str]:
    """The repos of the block's build stages, each once, in the block's order."""
    found: dict[str, str] = {}
    for stage in data.get("stage", ()):
        if "round" not in stage and isinstance(stage.get("repo"), str):
            found.setdefault(stage["repo"].casefold(), stage["repo"])
    return list(found.values())


def _has_path(row: Mapping) -> bool:
    return any(split(one) is not None for one in row.get("found", ()))


def _offered(question: Mapping) -> dict[str, str]:
    """The options a question of the block gives, by key: its own, or where it has
    none, the ones its prepared answer gives with a text."""
    if "options" in question:
        return dict(question["options"])
    prepared = question.get("prepared") or {}
    return {one["key"]: one["text"] for one in prepared.get("option", ())
            if one.get("text")}


def between(found: datablock.Found) -> list[Problem]:
    """The problems of the rows, `exists_at` and `rebuilds` of a design's block whose
    keys and values are right."""
    data = found.data
    rows = data.get(KEY, ())
    problems: list[Problem] = []
    first: dict[str, int] = {}
    declared = {stage["id"] for stage in data.get("stage", ())}
    for number, row in enumerate(rows):
        at = (KEY, number)
        if row["id"] in first:
            problems.append(Problem(
                found.line_of(*at, "id"),
                f"the id {row['id']} is used twice: an `[[{KEY}]]` on line "
                f"{found.line_of(KEY, first[row['id']])} has it too",
                f"give each `[[{KEY}]]` an id of its own"))
        else:
            first[row["id"]] = number
        if row["use"] == NEW and row["found"] and not (row.get("why") or "").strip():
            problems.append(Problem(
                found.line_of(*at, "why"),
                f"the row {row['id']} is new over what it found "
                f"({', '.join(row['found'])}) and gives no why",
                'add why = "<why not what exists, in one line>", or use = "reuse" or '
                '"extend"'))
        for stage_id in row["stages"]:
            if stage_id not in declared:
                problems.append(Problem(
                    found.line_of(*at, "stages"),
                    f"the row {row['id']} names {stage_id}, which is no stage this "
                    "block declares",
                    f"declare {stage_id} as a [[stage]], or take it out of stages"))
    problems += _at_between(found, rows)
    problems += _rebuilds_between(found, set(first))
    return problems


def _at_between(found: datablock.Found, rows: Sequence[Mapping]) -> list[Problem]:
    """`exists_at` missing where a row has a path, and given as text where the build
    stages are in more repos than one, or in none."""
    data = found.data
    with_path = [row for row in rows if _has_path(row)]
    if not with_path:
        return []
    at = data.get(AT)
    if at is None:
        return [Problem(
            found.line_of(KEY, rows.index(with_path[0]), "found"),
            f"the row {with_path[0]['id']} names a path, and the block has no `{AT}`: a "
            "path is read in the tree of a commit",
            f'add {AT} = "<commit>" at the top of the block, the commit the rows were '
            "read at, or one for each repo by project key")]
    repos = _build_repos(data)
    if isinstance(at, str) and len(repos) != 1:
        said = (f"the build stages are in {', '.join(repos)}" if repos
                else "the block declares no build stage")
        return [Problem(
            found.line_of(AT),
            f"`{AT}` is one commit, and {said}: one commit as text is of one repo",
            f'give {AT} = {{ <project key> = "<commit>" }}, a commit for each repo a '
            "path is read in")]
    return []


def _rebuilds_between(found: datablock.Found, rows: set[str]) -> list[Problem]:
    """A question's `rebuilds` of an option it does not give, of a row the block does
    not declare, or on an option whose text does not say rebuild."""
    problems: list[Problem] = []
    for number, question in enumerate(found.data.get("question", ())):
        named = question.get(REBUILDS)
        if named is None:
            continue
        line = found.line_of("question", number, REBUILDS)
        offered = _offered(question)
        for key, ids in named.items():
            if key not in offered:
                problems.append(Problem(
                    line, f"`{REBUILDS}` names the option {key}, which {question['id']} "
                          "does not give in this block"
                          + (f" (it gives {', '.join(offered)})" if offered else ""),
                    f"name an option of {question['id']}, or give it the option"))
                continue
            unknown = [one for one in ids if one not in rows]
            if unknown:
                problems.append(Problem(
                    line, f"`{REBUILDS}` gives {key} {', '.join(unknown)}, which no "
                          f"`[[{KEY}]]` row of this block has",
                    f"name a row of this block, or add the row"))
            if REBUILD not in offered[key].casefold():
                problems.append(Problem(
                    line, f"the option {key} of {question['id']} builds again what "
                          f"{', '.join(ids)} found, and its text does not say "
                          f"{REBUILD}: {offered[key]!r}",
                    f"say in the option's text that it rebuilds what exists, or take "
                    f"{key} out of {REBUILDS}"))
    return problems


# -- the event ---------------------------------------------------------------------------

def declared(block: DesignBlock) -> dict:
    """The block's `exists_at` and rows as the freezing's event declares them, each
    only when the block gives it."""
    found: dict[str, object] = {}
    if block.exists_at is not None:
        found[AT] = (block.exists_at if isinstance(block.exists_at, str)
                     else dict(block.exists_at))
    if block.exists:
        found[KEY] = [_row(one) for one in block.exists]
    return found


def _row(one) -> dict:
    entry = {"id": one.id, "mechanism": one.mechanism, "found": list(one.found),
             "use": one.use}
    if one.why is not None:
        entry["why"] = one.why
    entry["stages"] = list(one.stages)
    return entry


def has_rows(declared_block: Mapping | None) -> bool:
    """Whether a version's block, as its event declares it, has `[[exists]]` rows."""
    return bool(isinstance(declared_block, Mapping) and declared_block.get(KEY))


# -- the freezing ------------------------------------------------------------------------

def missing_rows(state: states.State, block: DesignBlock, *, home: str) -> list[Problem]:
    """The build stages of `block` no row names, of those the log does not record as
    finished or left, as one problem naming every one of them; none where every such
    stage has a row."""
    named = {stage_id for row in block.exists for stage_id in row.stages}
    done = questions.finished_stages(state) | questions.left_stages(state)
    missing = [stage for stage in block.stages
               if stage.round is None and stage.id not in done and stage.id not in named]
    if not missing:
        return []
    ids = [stage.id for stage in missing]
    taken = {row.id for row in block.exists}
    number = 1
    while f"E{number}" in taken:
        number += 1
    listed = ", ".join(f'"{one}"' for one in ids)
    return [Problem(
        missing[0].line_of("id"),
        f"the build {'stage' if len(ids) == 1 else 'stages'} {', '.join(ids)} "
        f"{'is' if len(ids) == 1 else 'are'} named by no `[[{KEY}]]` row: the project "
        f"{home} asks a design to name, for each mechanism it adds, the existing code or "
        "command that does the same or nearly the same",
        f'add [[{KEY}]] with id = "E{number}", mechanism = "<what it adds>", found = '
        f'[{FORMS}] or [] for none, use = "reuse", "extend" or "new", why = "<for new '
        f'over something found, why not it>", stages = [{listed}]')]


@dataclass
class _Repo:
    """A repo a path is looked for in: its project `key`, the `commit` named for it,
    and once read, its `git` and the commit's whole id, or what kept it from being
    read (`failed`)."""

    key: str
    commit: str
    git: gitreads.Git | None = None
    whole: str | None = None
    failed: str | None = None


class _Reader:
    """The repos and files one freezing reads, each once."""

    def __init__(self):
        self.repos: dict[tuple[str, str], _Repo] = {}
        self.files: dict[tuple[str, str, str], tuple[str, int | None]] = {}

    def repo(self, key: str, commit: str) -> _Repo:
        if (key.casefold(), commit) not in self.repos:
            self.repos[key.casefold(), commit] = _open(key, commit)
        return self.repos[key.casefold(), commit]

    def lines(self, repo: _Repo, path: str) -> tuple[str, int | None]:
        """`("file", lines)` for a file of the repo's tree at its commit, or
        `("missing", None)`, `("not text", None)` or `("failed: ...", None)`."""
        key = (str(repo.git.root), repo.whole, path)
        if key not in self.files:
            self.files[key] = _lines_at(repo, path)
        return self.files[key]


def _open(key: str, commit: str) -> _Repo:
    """The repo of the project `key` at `commit`, read for its whole id."""
    try:
        name, root = folders.root(key)
    except RoundsError as exc:
        return _Repo(key, commit, failed=f"{key} names no project here: {exc.reason}")
    if not root.is_dir():
        return _Repo(name, commit, failed=f"the folder of {name}, {root}, can't be read")
    git = gitreads.Git(root)
    try:
        whole = git.commit_of(commit)
    except gitreads.GitError as exc:
        return _Repo(name, commit, failed=f"git failed in {root}: {exc}")
    if whole is None:
        return _Repo(name, commit, git=git,
                     failed=f"git in {root} has no commit {commit} (or more than one by "
                            "that prefix)")
    return _Repo(name, commit, git=git, whole=whole)


def _lines_at(repo: _Repo, path: str) -> tuple[str, int | None]:
    try:
        if not repo.git.is_file_at(repo.whole, path):
            return "missing", None
        text = repo.git.text_at(repo.whole, path)
    except gitreads.GitError as exc:
        return f"failed: {exc}", None
    except UnicodeDecodeError:
        return "not text", None
    if text is None:
        return "missing", None
    # A last line with no line feed after it is a line too; an empty file has none.
    return "file", text.count("\n") + (0 if text.endswith("\n") or not text else 1)


def _commits(block: DesignBlock) -> dict[str, str]:
    """The commit `exists_at` names for each repo, by project key as the block writes
    it; text names the one repo of the block's build stages."""
    if block.exists_at is None:
        return {}
    if isinstance(block.exists_at, str):
        repos = {stage.repo.casefold(): stage.repo for stage in block.stages
                 if stage.round is None and stage.repo}
        return {repo: block.exists_at for repo in repos.values()}
    return dict(block.exists_at)


def _looked_in(block: DesignBlock, row, commits: Mapping[str, str]) -> list[str]:
    """The repos a row's path is looked for in, by key: its own stages' first, then the
    other repos `exists_at` names."""
    own_repos = [stage.repo for stage in block.stages
                 if stage.id in row.stages and stage.round is None and stage.repo]
    by_key = {key.casefold(): key for key in commits}
    order = [by_key[one.casefold()] for one in own_repos if one.casefold() in by_key]
    return list(dict.fromkeys([*order, *commits]))


def tree_problems(block: DesignBlock, *, reader: _Reader | None = None) -> list[Problem]:
    """Each path of a row that is no file of the tree of its repo at `exists_at`, or is
    shorter than its line, looked for in the repos of the row's own stages first, then
    in the other repos `exists_at` names; and each repo `exists_at` names that can't be
    read. A command is not checked."""
    rows = [row for row in block.exists if any(split(one) for one in row.found)]
    commits = _commits(block)
    if not rows or not commits:
        return []
    reader = reader or _Reader()
    problems: list[Problem] = []
    for key, commit in commits.items():
        repo = reader.repo(key, commit)
        if repo.failed is not None:
            problems.append(Problem(
                block.exists_at_line,
                f"`{AT}` names {commit} for {key}, which can't be read: {repo.failed}",
                f"fetch {commit} into {repo.key}'s repo, name a project of the projects "
                f"list, or take {key} out of {AT}"))
    for row in rows:
        looked = _looked_in(block, row, commits)
        for entry in row.found:
            where = split(entry)
            if where is None:
                continue
            problem = _path_problem_at(reader, row, entry, where, looked, commits)
            if problem is not None:
                problems.append(problem)
    return problems


def _path_problem_at(reader: _Reader, row, entry: str, where: tuple[str, int],
                     looked: list[str], commits: Mapping[str, str]) -> Problem | None:
    path, number = where
    said = []
    for key in looked:
        repo = reader.repo(key, commits[key])
        if repo.failed is not None:
            said.append(f"{key} at {commits[key]} can't be read")
            continue
        kind, count = reader.lines(repo, path)
        if kind == "file" and count is not None and count >= number:
            return None
        said.append(f"{key} at {commits[key]}: " + (
            f"the file has {count} line{'' if count == 1 else 's'}" if kind == "file"
            else "no file there" if kind == "missing"
            else "the file is not text" if kind == "not text" else kind))
    if all(reader.repo(key, commits[key]).failed is not None for key in looked):
        # Each repo's own refusal names what kept it from being read.
        return None
    return Problem(
        row.line_of("found"),
        f"the row {row.id} names {entry}, and no repo it is looked in has that file with "
        f"that line: {'; '.join(said)}",
        f"give the path from the repo's top and a line within the file as it is at "
        f"{AT}, or the commit it was read at")


def problems(state: states.State, block: DesignBlock, *, settings, home: str
             ) -> list[Problem]:
    """What the freezing refuses of the rows of `block` for a round whose home project
    is `home`: the build stages no row names, where the project asks for rows, and the
    paths that are not in the tree at `exists_at`."""
    found = []
    if own.round_setting(settings, home, SETTING):
        found += missing_rows(state, block, home=home)
    return found + tree_problems(block)


# -- the checker's search ----------------------------------------------------------------

#: What the design's verification is told of the search, on a full pass and on a
#: re-check.
FULL_LINE = (f"Search the code once for each mechanism the design adds, its `[[{KEY}]]` "
             "rows and any it adds with no row; an existing feature the block missed is a "
             'major finding with `missed = "<path:line or command>"`, and the report then '
             f'says `{KEY} = "{SEARCHED}"`')
RECHECK_LINE = (f"Search the code once for the `[[{KEY}]]` rows and the stages the diff "
                "added or changed, and any mechanism they add with no row; an existing "
                'feature the block missed is a major finding with `missed = "<path:line '
                'or command>"`')


def search_line(state: states.State, asked: Asked | None) -> str | None:
    """The line the design's verification is told of the search, where the pass asked
    for reads a version that declares rows; None where no pass is asked for or the
    version has none."""
    from . import report_block, versions

    if asked is None or asked.pass_ is None or asked.instead or asked.version is None:
        return None
    version = versions.find(state, asked.version)
    if version is None or not has_rows(version.declared):
        return None
    return FULL_LINE if asked.pass_ == report_block.FULL else RECHECK_LINE


def report_unmet(state: states.State, block: ReportBlock, *, name: str) -> list[Unmet]:
    """What refuses a design report of a full pass over a version that declares rows
    and does not say `exists = "searched"`."""
    from . import report_block, versions

    if block.kind != report_block.DESIGN or block.pass_ != report_block.FULL:
        return []
    version = versions.find(state, block.design)
    if version is None or not has_rows(version.declared) or block.exists is not None:
        return []
    return [Unmet(
        f"v{version.n} of the design of {name} declares [[{KEY}]] rows, and the report "
        f"of a full pass over it does not say the code was searched",
        f'search the code once for each mechanism the design adds, give a major finding '
        f'with missed = "<path:line or command>" for each feature the block missed, and '
        f'add {KEY} = "{SEARCHED}" at the top of the report\'s block')]


__all__ = [
    # keep-sorted start
    "AT",
    "COMMIT",
    "EXTEND",
    "FORMS",
    "FULL_LINE",
    "KEY",
    "NEW",
    "REBUILD",
    "REBUILDS",
    "RECHECK_LINE",
    "REUSE",
    "ROW_ID",
    "SEARCHED",
    "SETTING",
    "USES",
    "at_problem",
    "between",
    "declared",
    "entry_problem",
    "found_problem",
    "has_rows",
    "missed_problem",
    "missing_rows",
    "problems",
    "rebuilds_problem",
    "report_unmet",
    "search_line",
    "split",
    "tree_problems",
    # keep-sorted end
]
