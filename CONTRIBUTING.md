# Contributing to Moxi

### Comments

1. A comment or docstring says what the code does now. It never says what the code will
   do, should do, or used to do. A plan goes in an issue; history goes in the commit.
   Naming an older form the code still accepts is fine when the comment says what the
   code does with it.
2. When you change what code does, change every comment that describes it, in the same
   commit. Search the comments for the names, flags and files you renamed or removed.
3. A name or a source file (`.py`, `.ts`, `.mjs`) a comment cites in backticks must
   exist, and so must any `--flag` a comment names. `moxi-dev check` refuses one that
   doesn't. A name from outside this repository (a Windows API, a Codex function) goes
   on a line of `.refs-allow`.
4. A list that says it is complete ("every check", "in this order") is kept complete.
5. Text a reader sees names the operator neutrally: "the operator", or "you" where it
   speaks to the reader, never he, his, him or himself. `moxi-dev check`'s pronoun step
   refuses them in a package's string literals, docstrings, web comments, README, docs and
   bundled skills; a genuine use (a quotation) carries `noqa: MX5 -- <why>` on its line.
6. Text names no one's machine: no home folder but an example one (`/home/you`,
   `~/...`), no private name from your list (secrets' `private_names`), and no
   package-manager command except on a line written for its platform, marked
   `noqa: MX6 -- <why>`. `moxi-dev check`'s machine-text step refuses them in shipped
   code, docs and tests (a test's made-up home folder passes; a private name takes no
   mark, and what is public on purpose goes in secrets' `private_names.allowed`).
7. Text that shows a moment formats it through `moxi.times` in Python or `times` on a
   page. Stored machine stamps and intentional exceptions carry
   `noqa: MX7 -- <why>`. `moxi-dev check` reads every `.py` and `.ts` file under a
   package's `src` or `web/src`, apart from tests, `testing/` kits, vendored code,
   `.d.ts` files and the two formatters. While a package is being converted, each
   remaining source line has one identical `<path>: <stripped source line>` row in that
   package's `times-pending.txt`. The rows form a multiset: removing source removes its
   row, and stale rows fail. Edit a listed line only to switch it to the formatter and
   remove its row, or, when the edit shows no new time, to rewrite its row to the new
   text. A new line that shows a time calls the formatter. A scoped check compares each
   list with the merge base, and no list may grow.
8. A helper Python that shipped code starts carries `-P` (or `-I`) right after the
   interpreter, `[sys.executable, "-P", "-m", ...]`, so it runs the same from every
   folder; shipped code makes no process pool. `moxi-dev check`'s starts step reads every
   `.py` file under a package's `src/`, vendored code left out, and refuses a start
   without the option; `-m pytest` passes. A rightful exception carries
   `noqa: MX8 -- <why>` on the line of the `-m`, the `-c` or the import.

### Names anyone can see: config keys, flags, verbs, scripts, parameters, tools and output

1. A number that is a duration or a size carries its unit at the end of its name:
   `_ms`, `_s`, `_minutes`, `_hours`, `_days`, `_mib`, `_chars`, `_tokens`. A flag
   spells it the same way: `--wait-s`. A name that is only the unit (`--days`) is fine.
   A duration written as text with its unit inside it (`24h`, `15m`) needs no suffix.
   A config key's `doc` line names its unit.
2. One verb per act, across every module's CLI: `remove` takes a thing away, `revoke`
   takes back a grant, `enable` and `disable` turn a thing on and off, `list` shows every
   thing of a kind, `show` shows one, `status` says how a module's own parts are running,
   `doctor` looks for problems. Don't use `delete`, `rm`, `on`, `off`, `state` or `ls` as
   verbs.
3. A daemon's or timer's console script is `moxi-<module>-<key>`, `<key>` being its name
   in `DAEMONS` or `TIMERS`.
4. No config key is named `on`, `off`, `auto`, `active`, `enable`, `disable` or
   `disabled`. Say what the key turns on (`snapshot.session_end`), or, for the switch of
   a whole part, name it `enabled` (`ceiling.enabled`). A key named `enabled` is a bool. A
   key's last name keeps one type in every module.
5. A public parameter (one a module's API exports, or one of the core's public modules)
   follows rule 1 too: `timeout_s`, not `timeout`. A name for a point in time
   (`deadline`, `since`) holds a time, never an amount: a `deadline=30.0` that means
   seconds is `timeout_s=30.0`.
6. MCP tool names, inputs and results, `--json` fields and repo spec file keys follow
   rules 1 and 2 too: `wait_s`, `age_s`, a `remove` tool. A spec file key spells its unit
   as a flag does: `push-backoff-s`. No check reads these; a reviewer does.

### Names in code

1. A bool parameter of a function or method you write is keyword-only. A call never
   passes a bare `True` or `False` by position, to any callable, a dataclass included:
   write `start(name, replace=False)`, `Acted(module, name, "start", ok=False)`.
2. One word per concept:
   - the environment mapping is `env`, never `environ` or `environment` (`os.environ`
     itself is fine);
   - a caught exception is `exc`; a handler inside another names its own `<what>_exc`;
   - a directory is `<what>_dir` (`cards_dir`, `state_dir`), never `folder` or
     `directory`; bare `dir` is a builtin, so say which directory;
   - a database connection is `conn` or `<what>_conn`;
   - an open file in `with` is `fh` or `<what>_fh`;
   - a callback that prints a line (`print`, or a stand-in for it) is `say`;
   - a parameter that says who did an act is `by`, never `actor`. A stored field keeps
     its column's name: a message's `author`, a launch row's `actor`.
3. A constant that holds an environment variable's name ends in `_ENV`. Each variable
   has one such constant, in the package that owns it: the module its `MOXI_<MODULE>_`
   prefix names, `moxi-dev` for `MOXI_TEST_`, and the core for the rest. Other code
   imports it from the owner's API, or reads it there through `moxi.modules.load` when
   the owner is optional. A module's announcement (`module.py`) and tests write the
   name itself.
4. Follow PEP 8 naming, and don't shadow a builtin (`id`, `input`, `type`, `help`). A
   name an outside protocol fixes (`visit_FunctionDef`, `do_GET`, a Win32 struct) keeps
   it, with a `noqa` and its reason.

### Names a reviewer checks

1. A name means one thing across the repository. `at` is a time; a position is
   `position`. `now` is a time. `home` is the account's home folder; Moxi's is
   `moxi_home`. `env` is a mapping. `record` is a stored row. `session` is a session id
   when it is a `str`; name the object `session_obj` or by its type.
2. A name that sounds like a read never writes. `check`, `find`, `show`, `view`, `get_`,
   `is_` and an adjective (`stale`) change nothing. A function that changes something
   says what: `revoke_ended`, `mark_stale`.
3. An event callback is `on_<event>` (`on_refused`, `on_delivered`). A bare participle
   (`refused`) is a value or a flag, never a callback.
4. A bool reads as yes or no: a verb (`replace`, `force`), a state (`stale`, `ok`) or a
   question (`is_open`, `has_page`), never a bare noun (`page`, `notes`, `timer`,
   `flag`, `value`).

### Install questions

Use `moxi.choices.ask_own` when a yes would change, replace, move or run something
that was the person's before Moxi, such as a file, a harness setting or a program.
That includes a folder that is already a git repo. If nobody answers, leave it alone.
Declare Moxi's own switches in `QUESTIONS` so the install settles and lists them.
To supply your own line for a switch in the install list, return a `CHOICES` entry
with that switch's key.

### Marking an exception

A line a check refuses on purpose carries `# noqa: <code> -- <why>`. In a
`settings.toml` the mark goes on the key's `[table]` line. The codes are ruff's (`N`,
`A`, `FBT`, and `F821` for an undefined name, marked only where the name is defined in a
way ruff can't see) and the naming check's own: `MX1` units, `MX2` environment constants, `MX3`
one word per concept, `MX4` verbs and switch keys; the pronoun step's `MX5`; the
machine-text step's `MX6`; the shown-time step's `MX7`; and the starts step's `MX8`. A
Markdown or TypeScript line writes `MX5`, `MX6` or `MX7` in its own comment syntax. The
check refuses a bare `# noqa`,
and a mark for one of these codes without its `-- <why>`. A console script's name is
held by contract check 7, which takes no mark.

### Lists that changes add to

Some lists that changes add to are marked: they keep one entry per line, in sorted order,
between two comment lines, `keep-sorted start` and `keep-sorted end` (`#` in Python,
`//` in TypeScript). Only a list whose order carries no meaning is marked (an `__all__`,
a set of names, a package's imports from itself); one whose order is output, run or
named in a comment never is. Inside a block:

1. An entry starts on a line at the block's indentation that does not start with `)`,
   `]` or `}`. A more-indented line, or one at the block's indentation that starts with
   a closing bracket, continues the entry above it.
2. A comment line at the block's indentation goes with the entry after it. A blank line,
   or a line less indented than the block, is refused.
3. An entry's key is its lines with comments left out, each line stripped of its
   indentation, joined. Keys go in strictly increasing order by code point, so no key
   appears twice.
4. An entry holds one item: no comma outside brackets and quotes but one at its end.
   Where any entry ends with a comma, every entry does, the last one included.
5. A Python import block holds one imported name per statement (`from . import catalog`
   sorts before `from .catalog import Refused`). In TypeScript, the block is an import's
   brace list, and the import statements keep their order.

To add to a marked list, write your entry as new lines at its sorted place and change no
line already there. Two changes to a marked list then meet only when their entries sort
into the same gap. Add to an unmarked list as it is written.

A package with marked lists carries `tests/test_keep_sorted.py`, which asserts
`moxi_dev.keep_sorted.check` of the package finds nothing. The check also refuses a
heading in that package's README that starts with a number, outside code blocks, and
names any package that has a marked list and no such test.

### Versions and the CHANGELOG

A change to a package says what it changes in that package's `CHANGELOG.md`, and leaves
version numbers to the release.

1. Add your entry as a new bullet at the top of the `## Unreleased` section, right after
   the heading's blank line. A bullet may wrap. Change no line you didn't add.
2. Never add a version heading, or a second `## Unreleased`.
3. Never change a package's `version`, or the floor (`>=`) of its requirement on another
   package in this repository, in its dependencies or an extra.
4. The release sets both, and dates the section's lines under the new version
   (`moxi publishing bump`).

`moxi-dev check` refuses a version heading no release dated, a changed version and a
raised floor, and names the fix.
