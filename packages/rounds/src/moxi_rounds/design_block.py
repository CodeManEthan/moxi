"""The data block of a design: the questions, stages, trace rows and commitments it
declares.

`read(file)` gives the block as a `DesignBlock`, each entry with the line of the file
it came from, or raises `BadBlock` with every problem, each with its line and its fix.
`empty()` is the block's empty text.

```toml
checklist = ["public-surface"]   # the checklist items the work touches; [] for none
done_when = "a search for an archived note finds it on the page"   # the round's line
finished_line = "Search finds archived notes on the notes page."   # optional: told once it lands
exists_at = "9234723c6"    # the commit the rows were read at; per repo key where a design spans repos

[[question]]
id = "Q4"
text = "Should search read archived notes too?"
blocks = ["B2"]            # left out: every stage; "none": no stage
options = { a = "yes, all notes", b = "no, rebuild the index for every note" }
rebuilds = { b = ["E1"] }  # optional: options that build again what a row found
tags = ["search"]          # optional: index words its answer or pick takes

[[stage]]
id = "B1"
repo = "proj-a"
branch = "search-index"
after = []
files = 6                  # optional: the files it adds or changes, as the design counts them
packages = ["search"]      # optional: the packages it changes, as the design names them
render_pages = ["search"]  # optional: pages its build's shots always take in
systems = ["macos"]        # optional: the systems the fix targets, macos and windows
done_when = "the index of a fresh install answers a search"   # what can be run or seen
touches = ["harness"]      # optional: fleet, harness or outside, what else it touches
done_run = ["moxi", "search", "{round}"]   # optional: the command that answers the line

  [[stage.slice]]
  id = "1a"
  what = "the index and its reader"
  minutes = 40

[[stage]]
id = "B2"
round = "proj-a/search-page"    # a round of its own in place of a build

[[trace]]
id = "S12"
as = "carried"

[[trace]]
id = "proj-a/notes-index:C3"    # a ruling of another round of the project
as = "carried"
stages = ["B1"]                 # left out: every stage

[[search]]
words = "archived notes"   # optional: words the ruling search ran with
tags = ["search"]          # optional; a search gives words, tags or both
passed = ["S4"]            # optional: hits read that don't apply here

[[commitment]]
id = "R1"
text = "A search never reads a note that was deleted."

[[expect]]
metric = "red-rate"        # landed, check-to-land, red-rate, runner-wait or run-length
way = "down"               # up or down

[[exists]]
id = "E1"
mechanism = "an index of the notes"
found = ["src/search/index.py:40"]   # repo paths with a line, a command, or [] for none
use = "extend"             # reuse | extend | new
why = "it reads archived notes too"  # for new, why not what exists; for extend, what is added
stages = ["B1"]
```

Each mechanism the design adds has an `[[exists]]` row: the existing code or command
that does the same or nearly the same, and whether it is reused, extended or built new;
`exists_at` is the commit the rows' paths were read at. A question's `rebuilds` names
the options that build again what a row found. `exists` says what each holds and what
the freezing checks of them.

The top-level `checklist` lists the marks of the checklist items that apply, a bare id
for an item of the home project and `<key>:<id>` for another project's; whether each
names an item is checked when the design is frozen, against the config.

An `[[expect]]` row names a build-throughput figure the work expects to move, and which
way (`moxi rounds throughput --round`). Nothing requires one.

A build stage may declare its size: `files`, how many files it adds or changes, and
`packages`, the packages it changes. Both are the design's own count, by its own rule of
what a file and a package are; rounds measures neither, and `fold` and `commission`
warn of a stage over the project's `stage_files` or `stage_packages`.

A build stage may name `render_pages`: one or more pages, each `<module>` or
`<module>:<route>`, that the shots of its build always take in. An empty list, a name of
another form and a page named twice are refused.

A build stage may name `systems`: the systems other than Linux its fix targets, `macos`,
`windows` or both, the machines record's words for them. Its commission block then names
each system's test machine and the lead's push of the tip's proof ref,
`ci-full/<B12>-<branch>` (`system_check`). An empty list, another word and a system
named twice are refused.

A build stage says when it is done: `done_when`, one line of what can be run or seen
once the stage does what it is for. `done_when = "tests"` is the plain form, "the tests
pass". A stage that touches the running fleet, a real harness or an outside program
names them in `touches` (`fleet`, `harness`, `outside`; each once); one that names
`touches` or `systems` names a real check there, and the freezing refuses the tests
form for it (`done_when.tests_problems`). `done_run` is the command that answers the
line, an argv with a command step's placeholders, run at the build's tip by the step
`done-when`. A round of two or more build stages has one line of its own, the block's
top `done_when`, which its retrospective answers. Which of these the freezing asks for
of an open round is `done_when.missing`'s to say.

A question may also carry `[question.prepared]`, an answer prepared for it, with one
`[[question.prepared.option]]` for each of its options.

**What is checked here** is what the block shows on its own: every key and its value,
that an id is used once among the entries of its kind (a slice's among its stage's
slices, an expected effect's metric among the expected effects), that a stage is a build (`repo` and `branch`) or a round and not both, that a
stage does not wait for itself, that a question's options are two to four, and that a
prepared answer recommends one of the options it speaks of and speaks of each once. A trace row and a commitment
may share an id: the row is where the design says what became of that commitment. Of
the `[[exists]]` rows (`exists.between`): an entry of `found` that is neither a path with
its line nor a command, or is given twice; an id used twice; a `new` row over something
found with no `why`; a row of a stage the block does not declare; `exists_at` that is not
a commit or a table of commits, missing where a row names a path, or text where the build
stages are in more repos than one; a `rebuilds` of an option the question does not give
in the block, of a row the block does not declare, or on an option whose text does not
say rebuild.

A trace row may cite a ruling of another round of the same project as
`<project>/<slug>:C<n>`, the id the ruling search gives it. A `[[search]]` is one ruling
search the design ran (`moxi rounds search`): its `words`, its `tags`, or both, and in
`passed` the hits the drafter read and judged not to apply, each `S<n>` or
`<project>/<slug>:C<n>`. The freezing runs each search again and checks its hits
(`tracing`).

**What is not** is all that needs the round's record: whether a question's id was used
before, whether a stage it names is one the round has, whether a key was retired,
whether a prepared answer speaks of every option of its question and of no other,
whether a round another round's ruling is cited from exists, whether every build stage
still to finish has an `[[exists]]` row, and whether each path is in the tree at
`exists_at`.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, replace
from pathlib import Path

from . import datablock, exists, folders, needs, options, pointers, questions, tagging
from . import settings as own
from .datablock import Entry, Found, Table, count, ident, idents, line, word
from .errors import BadBlock, Problem

#: What a refusal calls the block.
WHAT = "a design's data block"

#: What `blocks` holds in a block for a question that holds up no stage. A question
#: that holds up every stage leaves the key out.
NONE = questions.NONE
ALL = questions.ALL

#: What became of a ruling or a commitment in the design, a trace row's `as`.
CARRIED = "carried"
AMENDED = "amended"
CUT = "cut"
TRACED = (CARRIED, AMENDED, CUT)

#: The build-throughput figures an expected effect may name, and the ways it may move.
METRICS = ("landed", "check-to-land", "red-rate", "runner-wait", "run-length")
WAYS = ("up", "down")

#: What outside its package a build stage may touch, beside the systems it targets: the
#: running fleet, a real harness, an outside program.
TOUCHES = ("fleet", "harness", "outside")

#: How sure a prepared answer is of what it recommends.
SURE = ("low", "medium", "high")

#: The id of a commitment the design makes.
COMMITMENT_ID = re.compile(r"R[1-9][0-9]*")

#: A ruling of another round of a project: `<project>/<slug>:C<n>`, the round's name
#: and the ruling's id in its log.
_OTHER = r"[^\s/:]+/[a-z0-9-]+:C[1-9][0-9]*"
OTHER_RULING = re.compile(r"(?P<name>[^\s/:]+/[a-z0-9-]+):(?P<id>C[1-9][0-9]*)")

#: What a trace row may cite: a standing ruling, a round's ruling, a ruling of another
#: round of the project, or a commitment.
TRACE_ID = re.compile(rf"[SCR][1-9][0-9]*|{_OTHER}")

#: What a search's `passed` may list: a hit of the search, a standing ruling or a ruling
#: of another round.
HIT_ID = re.compile(rf"S[1-9][0-9]*|{_OTHER}")

#: The id of a slice: letters, digits, `.`, `_` and `-`.
SLICE_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*")

#: A project's key or a branch's name, as far as a block is checked for it: one token.
_TOKEN = re.compile(r"\S+")


@dataclass(frozen=True, kw_only=True)
class PreparedOption(Entry):
    """What a prepared answer says of one option. `text` is the option's line, given
    where the question has no options yet, else None."""

    key: str
    text: str | None
    costs: str
    forecloses: str


@dataclass(frozen=True, kw_only=True)
class Prepared(Entry):
    """An answer prepared for a question: the key it recommends, who prepared it and
    with which model, how sure it is and why, the fact that would flip it, the
    pointers to what was read, and what it says of each option."""

    recommend: str
    by: str
    model: str
    sure: str
    why: str
    flips: str
    read: tuple[str, ...]
    options: tuple[PreparedOption, ...]


@dataclass(frozen=True, kw_only=True)
class Question(Entry):
    """A question the design declares. `blocks` is `ALL` when the block leaves it out,
    `NONE`, or stage ids. `options` is each `(key, line)` in the block's order, or None
    when the block carries no options for it."""

    id: str
    text: str
    blocks: str | tuple[str, ...]
    options: tuple[tuple[str, str], ...] | None
    prepared: Prepared | None
    #: Its tags, in the block's order; empty when the block gives none.
    tags: tuple[str, ...] = ()
    #: Each option that builds again what rows found, with the rows' ids, in the
    #: block's order; empty when the block gives none.
    rebuilds: tuple[tuple[str, tuple[str, ...]], ...] = ()


@dataclass(frozen=True, kw_only=True)
class Slice(Entry):
    """One worker's piece of a stage: what it is and how many minutes it is given."""

    id: str
    what: str
    minutes: int


@dataclass(frozen=True, kw_only=True)
class Stage(Entry):
    """A stage the design plans: a build in `repo` on `branch`, or the round `round`
    in place of one; the other is None. `after` names the stages finished first."""

    id: str
    repo: str | None
    branch: str | None
    round: str | None
    after: tuple[str, ...]
    why: str
    slices: tuple[Slice, ...]
    #: The files it adds or changes, as the design counts them; None when not declared.
    files: int | None = None
    #: The packages it changes, as the design names them; None when not declared.
    packages: tuple[str, ...] | None = None
    #: The pages its build's shots always take in; empty when it names none.
    render_pages: tuple[str, ...] = ()
    #: The systems its fix targets, of `settings.SYSTEMS`; empty when it names none.
    systems: tuple[str, ...] = ()
    #: The builds of other rounds finished before it starts, `<project>/<slug>:B<n>`.
    needs: tuple[str, ...] = ()
    #: What can be run or seen once it does what it is for; None when not declared.
    done_when: str | None = None
    #: What outside the package it touches, each of `TOUCHES`; empty for none.
    touches: tuple[str, ...] = ()
    #: The command that answers its done-when line; None when it names none.
    done_run: tuple[str, ...] | None = None


@dataclass(frozen=True, kw_only=True)
class Trace(Entry):
    """A row that says what became of a ruling or a commitment: `how` is the row's
    `as`, one of `TRACED`; `stages` the stages it is for, none given meaning every
    one."""

    id: str
    how: str
    where: str
    record: str
    question: str | None
    stages: tuple[str, ...]


@dataclass(frozen=True, kw_only=True)
class Search(Entry):
    """A ruling search the design ran: its `words` (None when it gives none), its
    `tags`, and the hits read and `passed` over, in the block's order."""

    words: str | None
    tags: tuple[str, ...]
    passed: tuple[str, ...]


@dataclass(frozen=True, kw_only=True)
class Commitment(Entry):
    """Something the design commits to, in one line."""

    id: str
    text: str
    where: str


@dataclass(frozen=True, kw_only=True)
class Expect(Entry):
    """A build-throughput figure the work expects to move, and which way."""

    metric: str
    way: str


@dataclass(frozen=True, kw_only=True)
class Exists(Entry):
    """A row that names, for a mechanism the design adds, the code or command that does
    the same or nearly the same (`found`, each a path with its line or a command), and
    whether it is reused, extended or built `new` (`use`), and `why` (None when the row
    gives none), for the stages that add it."""

    id: str
    mechanism: str
    found: tuple[str, ...]
    use: str
    why: str | None
    stages: tuple[str, ...]


@dataclass(frozen=True)
class DesignBlock:
    """A design's data block as read: the `file`, the `line` its block opens on, the
    SHA-256 of the file as read, and what it declares, each in the block's order."""

    file: Path
    line: int
    sha256: str
    questions: tuple[Question, ...]
    stages: tuple[Stage, ...]
    traces: tuple[Trace, ...]
    commitments: tuple[Commitment, ...]
    #: The checklist marks, None when the block carries no `checklist` key.
    checklist: tuple[str, ...] | None = None
    #: The line the `checklist` key is on, the block's own when it has none.
    checklist_line: int = 0
    #: The expected effects on build throughput, in the block's order.
    expects: tuple[Expect, ...] = ()
    #: The ruling searches, in the block's order.
    searches: tuple[Search, ...] = ()
    #: The round's done-when line, None when the block carries none.
    done_when: str | None = None
    #: The line the round's `done_when` key is on, the block's own when it has none.
    done_when_line: int = 0
    #: What exists already for what the design adds, in the block's order.
    exists: tuple[Exists, ...] = ()
    #: The commit the rows were read at, as text, or each repo's as `(key, commit)`
    #: pairs; None when the block gives none.
    exists_at: str | tuple[tuple[str, str], ...] | None = None
    #: The line the `exists_at` key is on, the block's own when it has none.
    exists_at_line: int = 0
    #: The round's finished line, the sentence the operator is told once its work
    #: lands and is installed, or `quiet`; None when the block carries none.
    finished_line: str | None = None


# The schema.

def _blocks(value: object) -> str | None:
    if value == NONE and isinstance(value, str):
        return None
    if isinstance(value, str):
        return (f"is {datablock.shown(value)}; as text it is only \"{NONE}\", and a "
                "question that holds up every stage leaves the key out")
    if value == []:
        return ("is an empty list, which could mean every stage or none: leave the key "
                f"out for every stage, or say \"{NONE}\" for none")
    return datablock.wrong_ids(value, questions.STAGE, "B<n>")


def _options(value: object) -> str | None:
    if not isinstance(value, dict):
        return f"is {datablock.shown(value)}, not a table of choices"
    for key, text in value.items():
        if not options.KEY.fullmatch(key):
            return (f"has the key {datablock.shown(key)}, and a key is short: lower-case "
                    "letters, digits and -, sixteen at most")
        if not datablock.is_line(text):
            return f"gives {key} {datablock.shown(text)}, and an option is one line of text"
    if not options.FEWEST <= len(value) <= options.MOST:
        return (f"holds {len(value)}, and a question that has options has "
                f"{options.FEWEST} to {options.MOST}")
    return None


def _tags(value: object) -> str | None:
    if not isinstance(value, list):
        return f"is {datablock.shown(value)}, not a list of tags"
    found = tagging.problems(value)
    if found:
        return (f"can't be carried: {'; '.join(found)}; a tag is lower-case letters, "
                f"digits and -, starting with a letter or digit, at most "
                f"{tagging.TAG_MAX_CHARS} characters, and a question carries up to "
                f"{tagging.MAX_TAGS}, each once")
    return None


def _search_tags(value: object) -> str | None:
    if not isinstance(value, list):
        return f"is {datablock.shown(value)}, not a list of tags"
    found = [wrong for one in value for wrong in tagging.problems([one])]
    found += [f"{one!r} is given twice"
              for one in dict.fromkeys(value) if value.count(one) > 1]
    if found:
        return (f"can't be searched for: {'; '.join(found)}; a tag is lower-case "
                "letters, digits and -, starting with a letter or digit, at most "
                f"{tagging.TAG_MAX_CHARS} characters")
    return None


def _read(value: object) -> str | None:
    if not isinstance(value, list) or not value:
        return f"is {datablock.shown(value)}, not a list of at least one pointer"
    for one in value:
        if pointers.shape(one) is None:
            return f"holds {datablock.shown(one)}, which is not a pointer"
    return None


def _round(value: object) -> str | None:
    project, slash, slug = value.partition("/") if isinstance(value, str) else ("", "", "")
    if _TOKEN.fullmatch(project) and slash and folders.is_slug(slug):
        return None
    return f"is {datablock.shown(value)}, which is not a round's name"


def _token(name: str, says: str) -> datablock.Key:
    def check(value: object) -> str | None:
        if isinstance(value, str) and _TOKEN.fullmatch(value):
            return None
        return f"is {datablock.shown(value)}, not one word"

    return datablock.Key(name, check, '"one word"', says, required=False)


_STAGE_IDS = "the stages finished before this one starts; none when left out"
_NEEDS = ("the builds of other rounds finished before this one starts; none when left "
          "out")


def _packages(value: object) -> str | None:
    if not isinstance(value, list):
        return f"is {datablock.shown(value)}, not a list"
    for one in value:
        if not isinstance(one, str) or not _TOKEN.fullmatch(one):
            return f"holds {datablock.shown(one)}, which is not a package's name"
    twice = [one for one in dict.fromkeys(value) if value.count(one) > 1]
    return f"names {twice[0]} twice" if twice else None


def _render_pages(value: object) -> str | None:
    if not isinstance(value, list):
        return f"is {datablock.shown(value)}, not a list"
    if not value:
        return "is empty; a stage that names no page leaves the key out"
    for one in value:
        problem = own.page_problem(one)
        if problem is not None:
            return f"holds a page that {problem}"
    twice = [one for one in dict.fromkeys(value) if value.count(one) > 1]
    return f"names {twice[0]} twice" if twice else None


def _touches(value: object) -> str | None:
    if not isinstance(value, list):
        return f"is {datablock.shown(value)}, not a list"
    if not value:
        return "is empty; a stage that touches nothing outside leaves the key out"
    for one in value:
        if one not in TOUCHES or not isinstance(one, str):
            return f"holds {datablock.shown(one)}, which is not {' or '.join(TOUCHES)}"
    twice = [one for one in dict.fromkeys(value) if value.count(one) > 1]
    return f"names {twice[0]} twice" if twice else None


def _done_run(value: object) -> str | None:
    if not isinstance(value, list):
        return f"is {datablock.shown(value)}, not a list of words"
    if not value:
        return "is empty; a stage whose line no command answers leaves the key out"
    for one in value:
        if not isinstance(one, str) or not one.strip():
            return f"holds {datablock.shown(one)}, which is not a word of a command"
    return None


def _systems(value: object) -> str | None:
    if not isinstance(value, list):
        return f"is {datablock.shown(value)}, not a list"
    if not value:
        return "is empty; a stage that targets no system leaves the key out"
    for one in value:
        problem = own.system_problem(one)
        if problem is not None:
            return f"holds a system that {problem}"
    twice = [one for one in dict.fromkeys(value) if value.count(one) > 1]
    return f"names {twice[0]} twice" if twice else None


PREPARED_OPTION = Table("option", "one for each option of the question", (
    ident("key", options.KEY, "a short key, as a", "the option's key"),
    line("text", "the option's line, only where the question has no options yet",
         required=False),
    line("costs", "what choosing it costs"),
    line("forecloses", "what it rules out later, or: nothing"),
))

PREPARED = Table("prepared", "optional: an answer prepared for the question", (
    ident("recommend", options.KEY, "a short key, as a",
          "the option recommended, by key"),
    line("by", "who prepared the answer"),
    line("model", "the model that prepared it"),
    word("sure", SURE, "how sure the recommendation is"),
    line("why", "why it is that sure"),
    line("flips", "the one fact that, if different, flips the recommendation"),
    datablock.Key("read", _read, 'a list of pointers, as ["file:design.md#index"]',
                  "what was read: at least one pointer", blank="[]"),
), (PREPARED_OPTION,), many=False)

QUESTION = Table("question", "one for each question put to the operator", (
    ident("id", questions.ROUND_ID, "Q<n>", "Q<n>, an id no question of the round had"),
    line("text", "one sentence that asks it"),
    datablock.Key("blocks", _blocks, f'a list of stage ids, as ["B1"], or "{NONE}"',
                  f'the stages it holds up, or "{NONE}"; every stage when left out',
                  blank="[]", required=False),
    datablock.Key("options", _options,
                  'two to four choices, as { a = "one line", b = "another" }',
                  "two to four choices, a line each under a short key",
                  blank="{}", required=False),
    datablock.Key(exists.REBUILDS, exists.rebuilds_problem,
                  '{ b = ["E1"] }, an option with the ids of the rows whose found code it '
                  "builds again",
                  'the options that build again what an [[exists]] row found, as { b = '
                  '["E1"] }; each says rebuild in its text', blank="{}", required=False),
    datablock.Key("tags", _tags, 'a list of tags, as ["search", "page-acts"]',
                  "index words its answer or pick takes; none when left out",
                  blank="[]", required=False),
), (PREPARED,))

SLICE = Table("slice", "one for each worker's piece of the stage", (
    ident("id", SLICE_ID, "a short id, as 1a", "a short id, as 1a"),
    line("what", "the one mechanism or file group it builds"),
    count("minutes", "how long it is given, in minutes"),
))

STAGE = Table("stage", "one for each planned build, or round in place of a build", (
    ident("id", questions.STAGE, "B<n>", "B<n>"),
    _token("repo", "the project whose repo it is built in, by key"),
    _token("branch", "the branch it is built on"),
    datablock.Key("round", _round, '"<project>/<slug>"',
                  "the round that stands in place of a build", required=False),
    idents("after", questions.STAGE, "B<n>", _STAGE_IDS),
    idents("needs", needs.NEED, "<project>/<slug>:B<n>", _NEEDS),
    line("why", "for a second stage in one repo: why it lands on its own",
         required=False),
    count("files", "the files it adds or changes, as the design counts them",
          required=False),
    datablock.Key("packages", _packages, 'a list of names, as ["search"]',
                  "the packages it changes, as the design names them", blank="[]",
                  required=False),
    datablock.Key("render_pages", _render_pages,
                  f'a list of pages, each {own.PAGE_FORM}, as ["search"]',
                  "the pages its build's shots always take in", blank="[]",
                  required=False),
    datablock.Key("systems", _systems,
                  f'a list of systems, each {" or ".join(own.SYSTEMS)}, as ["macos"]',
                  "the systems its fix targets", blank="[]", required=False),
    line("done_when", 'what can be run or seen once it does what it is for; "tests" '
                      "for the tests pass, on a stage that touches nothing outside",
         required=False),
    datablock.Key("touches", _touches,
                  f'a list, each {" or ".join(TOUCHES)}, as ["harness"]',
                  "what outside the package it touches; macos and windows come from "
                  "systems", blank="[]", required=False),
    datablock.Key("done_run", _done_run, 'a list of words, as ["moxi", "rounds", "show", '
                  '"{round}"]', "the command that answers its done-when line, run at "
                  "the build's tip", blank="[]", required=False),
), (SLICE,))

TRACE = Table("trace", "one for each ruling or commitment the design follows", (
    ident("id", TRACE_ID, "S<n>, C<n>, <project>/<slug>:C<n> or R<n>",
          "a standing ruling S<n>, a round's ruling C<n>, another round's "
          "<project>/<slug>:C<n>, or a commitment R<n>"),
    word("as", TRACED, "what the design does with it"),
    line("where", "the section of the design that does it", required=False),
    line("record", "amended and cut: the pointer to where the operator said so",
         required=False),
    ident("question", questions.ROUND_ID, "Q<n>",
          "amended and cut, in place of record: the open question that asks the "
          "operator",
          required=False),
    idents("stages", questions.STAGE, "B<n>",
           "the stages the row is for; every stage when left out"),
))

SEARCH = Table("search", "one for each ruling search the design ran", (
    line("words", "the words searched for", required=False),
    datablock.Key("tags", _search_tags, 'a list of tags, as ["search"]',
                  "the tags searched for, any of them", blank="[]", required=False),
    idents("passed", HIT_ID, "S<n> or <project>/<slug>:C<n>",
           "the hits read that don't apply here; none when left out"),
))

COMMITMENT = Table("commitment", "one for each thing the design commits to", (
    ident("id", COMMITMENT_ID, "R<n>", "R<n>"),
    line("text", "what the design commits to, in one line"),
    line("where", "the section of the design that keeps it", required=False),
))

EXISTS = Table(exists.KEY, "one for each mechanism the design adds: the code or command "
               "that does the same or nearly the same", (
    ident("id", exists.ROW_ID, "E<n>", "E<n>, once in the block"),
    line("mechanism", "what the design adds, in one line"),
    datablock.Key("found", exists.found_problem, f"[{exists.FORMS}], or [] for none",
                  "repo paths with a line, commands, or [] for none", blank="[]"),
    word("use", exists.USES, "what the design does with what was found"),
    line("why", "for new over something found, why not it; for extend, what is added; "
                "a new row over something no question's option names argues it here",
         required=False),
    idents("stages", questions.STAGE, "B<n>", "the stages that add it", required=True,
           fewest=1),
))

EXPECT = Table("expect", "optional: one for each build-throughput figure the work expects "
               "to move", (
    word("metric", METRICS, "the figure it expects to move"),
    word("way", WAYS, "which way it expects it to move"),
))

#: The schema of the block's top.
def _marks(value: object) -> str | None:
    if not isinstance(value, list) or not all(
            isinstance(one, str) and _TOKEN.fullmatch(one) for one in value):
        return f"is {datablock.shown(value)}, not a list of marks"
    return None


CHECKLIST = datablock.Key(
    "checklist", _marks, '["<item id>", "<key>:<item id>"], or [] for none',
    "the checklist items this work touches; [] for none", blank="[]", required=False)

#: The round's own done-when line, at the block's top.
DONE_WHEN = line("done_when", "the round's done-when line, which its retrospective "
                              "answers; asked for with two or more build stages",
                 required=False)

#: The commit the `[[exists]]` rows were read at, at the block's top.
EXISTS_AT = datablock.Key(
    exists.AT, exists.at_problem, '"<commit>", or { <project key> = "<commit>" } for '
    "each repo", "the commit the rows were read at; per repo key where a design spans "
    "repos; needed where a row names a path", required=False)

def _finished_line(value: object) -> str | None:
    from . import finished

    if not isinstance(value, str):
        return f"is {datablock.shown(value)}, not text"
    # Left empty, as the empty block gives it, the block carries none.
    return finished.problem(value) if value.strip() else None


#: The round's finished line, at the block's top.
FINISHED_LINE = datablock.Key(
    "finished_line", _finished_line, '"one line of text"',
    "optional: the sentence the operator is told once the round's work lands and is "
    'installed, at most 320 characters, or "quiet"', required=False)

SCHEMA = Table("", keys=(CHECKLIST, DONE_WHEN, EXISTS_AT, FINISHED_LINE),
               tables=(QUESTION, STAGE, TRACE, SEARCH, COMMITMENT, EXPECT, EXISTS))

#: A stage's keys in each of its two forms: a build, and a round in place of one.
_BUILD = ("id", "repo", "branch", "after", "needs", "why", "files", "packages",
          "render_pages", "systems", "done_when", "touches", "done_run", "slice")
_CHILD = ("id", "round", "after")


def empty() -> str:
    """The empty block of a design: every table once, a stage in each of its two
    forms, each key with an empty value and its comment."""
    return datablock.empty(Table("", keys=(CHECKLIST, DONE_WHEN, EXISTS_AT, FINISHED_LINE),
                                 tables=(
        QUESTION, _form_of(_BUILD, "one for each planned build"),
        _form_of(_CHILD, "one for each round planned in place of a build"),
        TRACE, SEARCH, COMMITMENT, EXISTS)))


def _form_of(names: tuple[str, ...], says: str) -> Table:
    """A stage in one of its two forms, for the empty block: there, the keys that
    make the form are not ones it can go without."""
    form = STAGE.keeping(*names)
    return replace(form, says=says, keys=tuple(
        replace(key, required=True) if key.name in ("repo", "branch", "round") else key
        for key in form.keys))


# Reading.

def read(file: Path | str) -> DesignBlock:
    """The data block of the design `file`.

    Raises `BadBlock` when the file has no one data block that is TOML, and when the
    block does not fit: the problems of its keys and values first, and once those are
    right the ones between its entries.
    """
    found = datablock.find(file, WHAT)
    problems = datablock.check(found, SCHEMA) or _between(found)
    if problems:
        raise BadBlock(found.file, WHAT, problems)
    data = found.data
    return DesignBlock(
        file=found.file, line=found.line, sha256=found.sha256,
        questions=tuple(_question(found, number, one)
                        for number, one in enumerate(data.get("question", ()))),
        stages=tuple(_stage(found, number, one)
                     for number, one in enumerate(data.get("stage", ()))),
        traces=tuple(_trace(found, number, one)
                     for number, one in enumerate(data.get("trace", ()))),
        commitments=tuple(
            Commitment(id=one["id"], text=one["text"], where=one.get("where", ""),
                       **_placed(found, ("commitment", number), one))
            for number, one in enumerate(data.get("commitment", ()))),
        checklist=None if "checklist" not in data else tuple(data["checklist"]),
        checklist_line=found.line_of("checklist"),
        done_when=data.get("done_when"), done_when_line=found.line_of("done_when"),
        exists=tuple(_exists(found, number, one)
                     for number, one in enumerate(data.get(exists.KEY, ()))),
        exists_at=_exists_at(data.get(exists.AT)),
        exists_at_line=found.line_of(exists.AT),
        finished_line=(data.get("finished_line") or "").strip() or None,
        expects=tuple(Expect(metric=one["metric"], way=one["way"],
                             **_placed(found, ("expect", number), one))
                      for number, one in enumerate(data.get("expect", ()))),
        searches=tuple(
            Search(words=one.get("words") if (one.get("words") or "").strip() else None,
                   tags=tuple(one.get("tags") or ()), passed=tuple(one.get("passed") or ()),
                   **_placed(found, ("search", number), one))
            for number, one in enumerate(data.get("search", ()))))


def _between(found: Found) -> list[Problem]:
    """The problems between the entries of a block whose keys and values are right."""
    data = found.data
    problems: list[Problem] = []
    marks = data.get("checklist") or ()
    for mark in dict.fromkeys(one for one in marks if marks.count(one) > 1):
        problems.append(Problem(found.line_of("checklist"), f"`checklist` marks {mark} "
                                "twice", f"mark {mark} once"))
    for name in ("question", "stage", "trace", "commitment"):
        problems += _twice(found, (name,), data.get(name, ()), "id", f"`[[{name}]]`")
    problems += _twice(found, ("expect",), data.get("expect", ()), "metric", "`[[expect]]`")
    for number, search in enumerate(data.get("search", ())):
        if not (search.get("words") or "").strip() and not search.get("tags"):
            problems.append(Problem(
                found.line_of("search", number),
                "this `[[search]]` gives no words and no tags, so it searches for "
                "nothing", 'give words = "..." or tags = ["..."], or both'))
    for number, question in enumerate(data.get("question", ())):
        prepared = question.get("prepared")
        if prepared is not None:
            problems += prepared_between(found, ("question", number, "prepared"),
                                         prepared, "[[question.prepared.option]]")
    for number, stage in enumerate(data.get("stage", ())):
        at = ("stage", number)
        problems += _form(found, at, stage)
        problems += _twice(found, at + ("slice",), stage.get("slice", ()), "id",
                           "`[[stage.slice]]` of the stage")
        if stage["id"] in stage.get("after", ()):
            problems.append(Problem(
                found.line_of(*at, "after"),
                f"`after` names {stage['id']}, the stage it is in: a stage can't wait "
                "for itself", f"take {stage['id']} out of its own after"))
    return problems + exists.between(found)


def prepared_between(found: Found, at: tuple, prepared: dict,
                     header: str) -> list[Problem]:
    """The problems between the entries of a prepared answer whose keys and values are
    right, the answer being the table at `at` and its options written `header`: an
    option's key used twice, and a `recommend` that is none of the keys."""
    offered = prepared.get("option", [])
    problems = _twice(found, at + ("option",), offered, "key", f"`{header}`")
    keys = [one["key"] for one in offered]
    if prepared["recommend"] not in keys:
        lists = f"lists ({', '.join(keys)})" if keys else "lists: it lists none"
        problems.append(Problem(
            found.line_of(*at, "recommend"),
            f"`recommend` is {datablock.shown(prepared['recommend'])}, which is "
            f"none of the options the answer {lists}",
            f"add one {header} for each option of the question, and recommend the key "
            "of one"))
    return problems


def _form(found: Found, at: tuple, stage: dict) -> list[Problem]:
    """The problems of a stage that is neither a build nor a round in place of one,
    or is written as both."""
    line_of = found.line_of
    if "round" in stage:
        extra = [name for name in ("repo", "branch", "why", "files", "packages",
                                   "render_pages", "systems", "done_when", "touches",
                                   "done_run", "slice")
                 if name in stage]
        if not extra:
            return []
        return [Problem(
            line_of(*at, extra[0]),
            f"the stage {stage['id']} names a round and has `{'`, `'.join(extra)}` "
            "too: a round in place of a build has no repo, branch, size, pages, "
            "systems, done-when line or slices of its own",
            f"keep id, round and after for a round in place of a build, or take "
            "`round` out for a build")]
    missing = [name for name in ("repo", "branch") if name not in stage]
    if not missing:
        return []
    return [Problem(
        line_of(*at),
        f"the stage {stage['id']} has no `{'` and no `'.join(missing)}`: a stage is a "
        "build, with a repo and a branch, or a round in place of one",
        'add repo = "<a project\'s key>" and branch = "<a branch>", or round = '
        '"<project>/<slug>"')]


def _twice(found: Found, at: tuple, entries, key: str, kind: str) -> list[Problem]:
    """A problem for each entry whose `key` an earlier entry of the list has."""
    first: dict[str, int] = {}
    problems = []
    for number, one in enumerate(entries):
        value = one[key]
        if value in first:
            problems.append(Problem(
                found.line_of(*at, number, key),
                f"the {key} {value} is used twice: a {kind} on line "
                f"{found.line_of(*at, first[value])} has it too",
                f"give each {kind} a {key} of its own"))
        else:
            first[value] = number
    return problems


def _placed(found: Found, at: tuple, entry: dict) -> dict:
    return {"line": found.line_of(*at), "lines": found.lines(at, entry)}


def _question(found: Found, number: int, one: dict) -> Question:
    at = ("question", number)
    blocks = one.get("blocks", ALL)
    offered = one.get("options")
    return Question(
        id=one["id"], text=one["text"],
        blocks=blocks if isinstance(blocks, str) else tuple(blocks),
        options=None if offered is None else tuple(offered.items()),
        prepared=prepared_of(found, at + ("prepared",), one.get("prepared")),
        tags=tuple(one.get("tags") or ()),
        rebuilds=tuple((key, tuple(ids))
                       for key, ids in one.get(exists.REBUILDS, {}).items()),
        **_placed(found, at, one))


def prepared_of(found: Found, at: tuple, one: dict | None) -> Prepared | None:
    """The prepared answer of the table `one` at `at`, a block that fits its schema,
    or None when there is no table."""
    if one is None:
        return None
    return Prepared(
        recommend=one["recommend"], by=one["by"], model=one["model"], sure=one["sure"],
        why=one["why"], flips=one["flips"], read=tuple(one["read"]),
        options=tuple(
            PreparedOption(key=option["key"], text=option.get("text") or None,
                           costs=option["costs"], forecloses=option["forecloses"],
                           **_placed(found, at + ("option", number), option))
            for number, option in enumerate(one.get("option", ()))),
        **_placed(found, at, one))


def _stage(found: Found, number: int, one: dict) -> Stage:
    at = ("stage", number)
    return Stage(
        id=one["id"], repo=one.get("repo"), branch=one.get("branch"),
        round=one.get("round"), after=tuple(one.get("after", ())),
        needs=tuple(one.get("needs", ())),
        why=one.get("why", ""), files=one.get("files"),
        packages=None if "packages" not in one else tuple(one["packages"]),
        render_pages=tuple(one.get("render_pages", ())),
        systems=tuple(one.get("systems", ())),
        done_when=one.get("done_when"), touches=tuple(one.get("touches", ())),
        done_run=tuple(one["done_run"]) if "done_run" in one else None,
        slices=tuple(Slice(id=part["id"], what=part["what"], minutes=part["minutes"],
                           **_placed(found, at + ("slice", index), part))
                     for index, part in enumerate(one.get("slice", ()))),
        **_placed(found, at, one))


def _exists(found: Found, number: int, one: dict) -> Exists:
    return Exists(id=one["id"], mechanism=one["mechanism"], found=tuple(one["found"]),
                  use=one["use"], why=one.get("why"), stages=tuple(one["stages"]),
                  **_placed(found, (exists.KEY, number), one))


def _exists_at(value) -> str | tuple[tuple[str, str], ...] | None:
    return tuple(value.items()) if isinstance(value, dict) else value


def _trace(found: Found, number: int, one: dict) -> Trace:
    return Trace(
        id=one["id"], how=one["as"], where=one.get("where", ""),
        record=one.get("record", ""), question=one.get("question"),
        stages=tuple(one.get("stages", ())), **_placed(found, ("trace", number), one))


__all__ = [
    # keep-sorted start
    "ALL",
    "AMENDED",
    "CARRIED",
    "CHECKLIST",
    "COMMITMENT",
    "COMMITMENT_ID",
    "CUT",
    "Commitment",
    "DONE_WHEN",
    "DesignBlock",
    "EXISTS",
    "EXISTS_AT",
    "EXPECT",
    "Exists",
    "Expect",
    "HIT_ID",
    "METRICS",
    "NONE",
    "OTHER_RULING",
    "PREPARED",
    "PREPARED_OPTION",
    "Prepared",
    "PreparedOption",
    "QUESTION",
    "Question",
    "SCHEMA",
    "SEARCH",
    "SLICE_ID",
    "STAGE",
    "SURE",
    "Search",
    "Slice",
    "Stage",
    "TOUCHES",
    "TRACE",
    "TRACED",
    "TRACE_ID",
    "Trace",
    "WAYS",
    "WHAT",
    "empty",
    "prepared_between",
    "prepared_of",
    "read",
    # keep-sorted end
]
