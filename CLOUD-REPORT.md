# Cloud report: the start count (turns)

effort: high

## First: points that differ from the text as written

1. **The module is `startcost.py`, not `start_cost.py`.** The function `start_cost` is exported
   from `moxi_turns`, and a submodule of the same name can't stand beside it: importing
   `moxi_turns.start_cost` binds the package attribute `start_cost` to the module, and the lazy
   table also reads a name equal to its submodule as that module (`turns.start_cost(...)` failed
   with "module object is not callable"). I kept every public name as given and named the file
   `startcost.py`, beside `startline.py`. The test file keeps the asked name
   (`tests/test_start_cost.py`).
2. Nothing in the start commit already did any of this; the whole stage is built.

Start commit: `1afbf46ad78a2779ab75ac8dcc86e404dcb077c9` (merge "memory-list", 2026-12-25), on
branch `claude/cloud-cost-b2-count`. Build commit: `e203fad8f5038a973bcf5e04a32924886f6cc201`.

## What was built, file by file (all in packages/turns)

- `src/moxi_turns/listeners.py`: `cut` is split into `_fit` (the text and the log line it would
  say; logs nothing) and `cut` (logs it). `share_pieces` works out the sharing once and logs
  nothing, returning one `SharePiece` per answering entry (kept and plain text as they go in,
  their lengths before, the cut lines; texts out of the `repr`). `share_out` calls it, logs the
  kept pieces' lines and then the plain pieces' lines (today's order) and joins. `_start` notes
  which rows raised (`_launch` and `_call` take an optional `raised` list), works out each
  entry's sizes (off entries too) and hands them to `start_sizes.record_later` once the answer
  is ready; its text is unchanged. `load` takes `quiet` (no broken-registration log, for the
  count). The module text and `StartEntry`'s text say where the count gets the lengths.
  `start_plan` is unchanged.
- `src/moxi_turns/startcost.py` (new): the group `moxi.turns.start_previews`, `PreviewRequest`,
  `StartPart`, `StartParts`, `StartCost`, `StartCostRow`, `start_parts`, `start_cost`,
  `rounded_tokens`, `claude_tool_search`.
- `src/moxi_turns/start_sizes.py` (new): the record of the last start's sizes
  (`start-sizes.json` in turns' state folder), written on a daemon thread with at most 1 s of
  lock wait; `read`, `record_later`, `wait_written`.
- `src/moxi_turns/startline.py`: `preview`, turns' own preview: `line()` with a UUID-length id
  (`PREVIEW_ID`) and the source `startup`.
- `pyproject.toml`: the entry `turns = "moxi_turns.startline:preview"` in the new group.
- `src/moxi_turns/module.py`: interface 16 with its comment; a `STORES` entry `start-sizes`.
- `src/moxi_turns/__init__.py`: the eight names in the lazy table and `__all__` (keep-sorted
  blocks), with their lines in the module text.
- `README.md`: a section "The start count": the group, an example, what the count says and
  doesn't, the record. `CHANGELOG.md`: one entry under Unreleased.

Source files the text didn't foresee: `startcost.py` in place of `start_cost.py` (above).
Test files it didn't foresee: `tests/start_targets.py` (stand-in start rows), `tests/conftest.py`
(an autouse fixture waits for each test's own size writes, so none lands in a later test's
fence), `tests/test_doctor.py` (it pins the interface set). `.refs-allow` needed nothing: the
refs check passes.

## Tests added or changed

`tests/test_start_cost.py` (new; red at the start commit, where the module doesn't exist):
- the count's pieces joined are `_start`'s text, and counting logs nothing (at DEBUG): plain
  texts, kept texts, kept and plain from one entry, one too long, several too long, kept texts
  that pass the total, an entry with nothing, an entry off, a limit below the ceiling; for each
  harness of `START_CEILINGS` (36 cases);
- a package with no preview and no record is unknown, and the total says at least;
- slow, raising, rubbish, shapeless, unknown-kind, not-loading and doubled previews: the other
  rows are right, the answer comes within the bound (a 0.3 s bound), `at_least` is set;
- the state, config and cache roots and turns' own folders are the same before and after
  `start_parts` and two `start_cost`s; nothing is logged; a program on the list wasn't run; no
  listener ran;
- `off` for one entry: its row stays with its `if_off`, the others share again, the cut one is
  whole and says `whole_by_off`, and each preview was asked once;
- `reached=False`: start-list rows count nothing, tools still count;
- a preview off the start list: no start-list row, its name in `unlisted`, its launch text counts
  (and `off` takes it away);
- row order (list order, then by name) and one row per package, kind and route;
- tools on codex, opencode, pi, and claude with tool search on and off; unknown on claude with
  `ENABLE_TOOL_SEARCH=auto` and on another tool;
- Claude Code's tool search: 20 environment and model cases; each of the four settings files
  (off, a conflict with the environment, the same value, a provider, an unreadable file); two
  files that disagree; a settings path that is a folder. The settings files are in the test's
  tmp (the managed one placed by patching `MANAGED`, or `%ProgramFiles%` on Windows);
- rounding (13 values), and the total rounded from the exact total;
- turns' own preview: the installed entry point, a row as long as the real start line, and
  `turns` in `unlisted` when it isn't on the list;
- a marked word in every stand-in text and in the env: absent from `as_dict()` and from the
  `repr`s of the cost, rows, parts, request, pieces and parts;
- the public names resolve to `startcost`'s, and a request of another type is refused.

`tests/test_start_sizes.py` (new): sizes written after a start (raised and late entries keep their
old record, a silent one is 0, an off one is recorded, entries off the list go); a fork records
nothing; the count uses a size for a package with no preview and for a program, with
`sized_at` and `sized_elsewhere`; two threads at once, and two processes at once, leave a whole
file with each entry's later record; a lock held by another process leaves the start's text and
its time (under 1 s) as they are and logs once per process; a state path that can't be made
leaves the text as it is; the file holds no word of any text; a record of another shape reads
as none and a start replaces it.

`tests/test_listeners.py` (two tests added, none changed): `share_pieces` logs nothing, its pieces
joined are `share_out`'s answer, and `share_out` logs exactly the pieces' lines, kept first (6
cases); `cut` logs what `_fit` works out.

`tests/test_contract.py` (one test added): the count's names are public and live in `startcost`,
and `import moxi_turns` in a fresh interpreter loads no submodule.

Claim changed: `tests/test_doctor.py` line 91 pins `INTERFACES`; it now holds 16. No test was
removed, loosened or skipped.

## Suites run (packages/turns, as an ordinary user, umask 022, UV_PYTHON=3.12)

Whole suite, 132 files in 17 chunks of 8 files, `-n 4`: **7246 passed, 39 skipped, 0 failed**,
about 424 s of wall time. The browser tests ran (the installed Chromium started; no
`PLAYWRIGHT_BROWSERS_PATH` was needed). Per chunk: 515, 568, 250 (+5 skipped), 316 (+13), 289
(+1), 369 (+3), 429 (+4), 271 (+3), 1004, 146, 368, 400 (+6), 614 (+1), 164, 925, 421, 197 (+3).

Five runs under `-n 2` of `tests/test_start_sizes.py tests/test_start_cost.py` (they wait on
threads, a lock and processes): 105 passed each time (3.42 s, 3.65 s, 4.29 s, 3.60 s, 3.59 s).

Checks from the repo root: `moxi-dev check --static`: exit 0 (tags, refs, names, ruff, release,
pronouns, machine, times, reads and starts pass). `moxi-dev check --only lint`: exit 1, from
moxi-dev alone, the known `_wmi` finding (`packages/moxi-dev/tests/test_kit.py:960`, DEP001);
`--only lint packages/turns`: pass. Failures of mine: none.

## The scan

`moxi publishing scan --ci --rev HEAD --from 1afbf46ad78a2779ab75ac8dcc86e404dcb077c9 .` from the repo root:
exit 0, no output (no hit). Run over both commits and the tree; run again after this report was
filled in, also exit 0. My own read of `git diff 1afbf46ad..HEAD` found no home path but the example
`/home/you`, and no machine name, user name, token or key.

## One `as_dict()`: three packages, one cut (codex, stand-in packages)

comms gives 900 characters; notes 200 lines of 60 characters, cut; memory 1400 characters of
kept text and an MCP tool list (the names now, 2400 characters of definitions later).

```json
{
 "harness": "codex",
 "rows": [
  {
   "name": "comms",
   "kind": "text",
   "route": "start-list",
   "is_known": true,
   "reason": null,
   "is_off": false,
   "chars": 900,
   "tokens": 230,
   "uncut_chars": 900,
   "is_cut": false,
   "whole_by_off": false,
   "later_chars": 0,
   "later_tokens": 0,
   "most_chars": null,
   "most_tokens": null,
   "note": "mail and peers",
   "if_off": "its mail",
   "sized_at": null,
   "sized_elsewhere": false
  },
  {
   "name": "notes",
   "kind": "text",
   "route": "start-list",
   "is_known": true,
   "reason": null,
   "is_off": false,
   "chars": 6686,
   "tokens": 1670,
   "uncut_chars": 12199,
   "is_cut": true,
   "whole_by_off": false,
   "later_chars": 0,
   "later_tokens": 0,
   "most_chars": null,
   "most_tokens": null,
   "note": "open notes",
   "if_off": "the open notes",
   "sized_at": null,
   "sized_elsewhere": false
  },
  {
   "name": "memory",
   "kind": "text",
   "route": "start-list",
   "is_known": true,
   "reason": null,
   "is_off": false,
   "chars": 1400,
   "tokens": 350,
   "uncut_chars": 1400,
   "is_cut": false,
   "whole_by_off": false,
   "later_chars": 0,
   "later_tokens": 0,
   "most_chars": null,
   "most_tokens": null,
   "note": "what it remembers",
   "if_off": "it won't get this text",
   "sized_at": null,
   "sized_elsewhere": false
  },
  {
   "name": "memory",
   "kind": "tools",
   "route": "start-list",
   "is_known": true,
   "reason": null,
   "is_off": false,
   "chars": 23,
   "tokens": 5,
   "uncut_chars": 23,
   "is_cut": false,
   "whole_by_off": false,
   "later_chars": 2400,
   "later_tokens": 600,
   "most_chars": null,
   "most_tokens": null,
   "note": "its MCP tools",
   "if_off": "it won't get this text",
   "sized_at": null,
   "sized_elsewhere": false
  }
 ],
 "total_chars": 9013,
 "total_tokens": 2250,
 "at_least": false,
 "room_chars": 9000,
 "used_chars": 8990,
 "later_chars": 2400,
 "later_tokens": 600,
 "unlisted": [],
 "reached": true
}
```

## Choices (each minor; none forecloses anything)

1. Field names, by CONTRIBUTING's name rules: on a row `is_known`, `reason`, `is_off`, `chars`,
   `tokens`, `uncut_chars`, `is_cut`, `whole_by_off`, `later_chars`, `later_tokens`,
   `most_chars`, `most_tokens`, `note`, `if_off`, `sized_at`, `sized_elsewhere`; on
   `StartCost` `total_chars`, `total_tokens`, `at_least`, `room_chars`, `used_chars`,
   `later_chars`, `later_tokens`, `unlisted`, `reached`. The row type is `StartCostRow`; the
   rounding function is `rounded_tokens(chars)`.
2. Rounding: a text that isn't empty shows at least 5 tokens, the grid's smallest step.
3. `reached=False` zeroes the start-list text rows only; `launch` text still counts, since it
   comes another way and doesn't depend on the start list. Tools and skills count either way.
4. Tools and skills take no room and are never shared, whatever their `route`; `kept` matters
   only on start-list text. A `later_text` on a part other than `tools` makes the answer
   malformed.
5. A row's characters include the separator between its own kept and plain text; `used_chars`
   holds the separators between entries, so the total is not the sum of the rows.
6. A module on the start list whose preview failed is unknown; it doesn't fall back to the last
   size. A preview that answers None, or no part with text, has no row.
7. An off entry whose text is unknown has a known row of 0 characters (it gets nothing for sure).
8. A failed preview of a module the start list doesn't ask has one unknown row with no kind and
   no route.
9. The size record is written to the state folder of the starting process's own environment
   (the endpoint inherits the session's), not `event.env`, since tests give events made-up
   homes. The count reads it from `request.env`.
10. Every entry that answered is recorded, file entries included (the count reads files itself).
    A row that answered something other than text counts as answered with 0; only a raise or a
    late answer keeps the old record.
11. Claude Code's tool search: an unreadable settings file answers unknown even when the
    environment says off; the off conditions come before the other unknown ones; a provider
    variable counts as set when it is not empty; values are compared case-sensitively for a
    conflict and case-insensitively for `true` and `false`; only the three providers named are
    read (the core also lists `CLAUDE_CODE_USE_MANTLE` and `CLAUDE_CODE_USE_ANTHROPIC_AWS`;
    adding them is one line); `default`, `sonnet`, `opus` and `opusplan` count as Claude models,
    `haiku` as unknown.
12. `start_parts` reads turns' config itself, without logging, and passes the list to
    `listeners.load(..., quiet=True)`; a config that doesn't read counts the default list.
13. `STORES` gains `start-sizes` (a file, kept, rebuildable, lazy), so purge and the store list
    know the file.
14. A preview's reason names the exception's type only, never its message, so no text can reach
    the answer.

## For the lead

- No deploy step: no config key, no setting, no store migration. The record file appears in
  turns' state folder at the first start after the change.
- After pulling, run `uv sync --locked --reinstall-package moxi-turns`, or the new entry point
  (`moxi.turns.start_previews`) isn't found.
- Other packages' tests that run turns' start in process (launcher, machines, remote, rounds,
  cloud) now start one small write into their own test's state folder per start. It lands
  within milliseconds, but those packages have no fixture that waits for it, as turns' own tests
  do (`start_sizes.wait_written`). I left the other packages unchanged as asked; if a fence
  report ever names `start-sizes.json` in one of them, that fixture is the fix.
- Not run here, as agreed: a count held against a real agent's start, and the changed test files
  on Windows and macOS.
