effort: high

# machines and remote answer turns' start count

Start commit: `27a19ac9c8319b834662a35cd20faeccfe4affe7` (merge "own-sessions-start", 2026-12-25).
Branch: `claude/cloud-cost-b6-machines-remote`. One build commit, then this report.

Nothing in the brief contradicted the code, and no point is left out. The start commit had
none of this: neither package had a preview or an entry in `moxi.turns.start_previews`.

## What was built, file by file

- `packages/machines/src/moxi_machines/start.py`
  - `_read(env)`: one read of the record that gives `(count, line)`. `count` is the number
    of machines in the whole record, or None when the record can't be read. `line` is the
    text `start_line` gave before, word for word, including the one line for an unreadable
    record.
  - `start_line(env)` now returns `_read(env)[1]`. Its words and its result are unchanged.
    `moxi_machines.api.start_line` and `list --start-line` still call it.
  - `_session_env(env)`: the one rule that an environment that is missing or empty means
    this process's (None). Both `answer` and `preview` use it.
  - `preview(request)`: calls `moxi.modules.load("turns", interface=TURNS_INTERFACE)` inside
    the function and gives None unless the result is `ok`. Otherwise it gives None where the
    line is None (empty record). Where there is a line, it gives
    `[StartPart(kind="text", text=line, note=..., if_off=IF_OFF)]`. The note is
    `your 1 machine`, `your N machines` or `your machines record can't be read`. `route`,
    `kept` and `most_chars` stay at their defaults.
  - New constants `TURNS_INTERFACE = 16`, `UNREADABLE_NOTE` and `IF_OFF`, all three added to
    `__all__`. The module text gained a paragraph on the preview.
- `packages/remote/src/moxi_remote/start.py`
  - `_session_env` (the same rule), `answer` now uses it, and `preview(request)` is built
    on the same pattern. Its note is `how to run a check on a test machine` and its
    `if_off` is `it won't know that moxi remote run does a check on a test machine`.
  - The preview gives None wherever `start_line` does: no test machine reached by ssh, an
    empty record, or one that can't be read.
  - New constants `TURNS_INTERFACE`, `NOTE` and `IF_OFF`, added to `__all__` (which is sorted).
    The module text gained a paragraph on the preview.
- `packages/machines/pyproject.toml` and `packages/remote/pyproject.toml`
  - Each gained a `[project.entry-points."moxi.turns.start_previews"]` entry,
    `machines = "moxi_machines.start:preview"` and `remote = "moxi_remote.start:preview"`.
  - The comment above each `turns` extra now says three things: the package also answers
    turns' start count through this group; it needs interface 16, which no released turns
    carries yet; and turns is reached only through `moxi.modules` and the two groups.
  - No floor, extra or version changed.
- `packages/machines/src/moxi_machines/module.py` and `packages/remote/src/moxi_remote/module.py`:
  the `turns` sentence of `OPTIONAL` now also says the line is "counted by turns' start count
  before a launch".
- `packages/machines/README.md` ("The start line") and `packages/remote/README.md`
  ("Start line"): one short paragraph each. It says turns' start count asks the package for
  this text before a launch, through the group, with a turns of interface 16, and that
  asking changes nothing.
- `packages/machines/CHANGELOG.md` and `packages/remote/CHANGELOG.md`: one bullet at the top
  of `## Unreleased`.
- `packages/machines/tests/test_start.py` and `packages/remote/tests/test_start.py`: new
  tests, listed below. No existing test was changed, loosened, skipped or removed. Only the
  module docstring and the import lines changed.

`uv sync --locked --all-packages --reinstall-package moxi-machines --reinstall-package moxi-remote`
was run after the pyproject change. `--all-packages` was added because this is a workspace
sync. All three entries are found in the group: machines, remote and turns.

No source file outside the brief's list was touched, and `.refs-allow` was not needed.

## One row of each package from `as_dict()`

These come from the test record (`RECORD` in each test file), with the package on the
start list, on `claude`, printed with `json.dumps`:

```
{"name": "machines", "kind": "text", "route": "start-list", "is_known": true, "reason": null, "is_off": false, "chars": 700, "tokens": 180, "uncut_chars": 700, "is_cut": false, "whole_by_off": false, "later_chars": 0, "later_tokens": 0, "most_chars": null, "most_tokens": null, "note": "your 4 machines", "if_off": "it won't know your machines, or where to run a check for another system", "sized_at": null, "sized_elsewhere": false}
{"name": "remote", "kind": "text", "route": "start-list", "is_known": true, "reason": null, "is_off": false, "chars": 411, "tokens": 100, "uncut_chars": 411, "is_cut": false, "whole_by_off": false, "later_chars": 0, "later_tokens": 0, "most_chars": null, "most_tokens": null, "note": "how to run a check on a test machine", "if_off": "it won't know that moxi remote run does a check on a test machine", "sized_at": null, "sized_elsewhere": false}
```

## Tests added (both in each package's `tests/test_start.py`)

Every record is written in the test's own fenced home.

machines:
- `test_the_preview_gives_the_line_answer_gives[tests-and-others|no-test|past-twelve|unreadable]`:
  - the preview's one part has the same text as `answer` for a start event with the same
    environment, and as `api.start_line()`;
  - kind `text`, route `start-list`, `kept` False, `most_chars` None, no `later_text`;
  - the note is `your 4 machines`, `your 2 machines`, `your 14 machines` or the unreadable
    note;
  - the `if_off` is the one above.
- `test_the_preview_counts_one_machine_and_every_machine_past_the_listed`: the note is
  `your 1 machine`. With 20 machines it is `your 20 machines` while the text lists twelve
  and says "and 8 more".
- `test_an_empty_record_has_no_preview`: both the preview and `answer` give None.
- `test_the_preview_reads_the_record_of_the_requests_env`:
  - an environment whose `MOXI_MACHINES_HOME` names another home gives that home's machines,
    equal to `answer` and to `api.start_line(other)`;
  - an empty environment gives this process's record, as `answer({})` does.
- `test_a_cwd_that_does_not_exist_gives_the_same_preview`.
- `test_the_preview_changes_nothing_logs_nothing_and_starts_nothing[record|unreadable|empty]`:
  - `subprocess.Popen`, `os.system`, `os.popen` and the `os.spawn*`/`posix_spawn*` calls are
    made to raise;
  - the names and bytes of every file and folder under the test's tmp and machines' home are
    the same before and after;
  - no log record is written at DEBUG.
- `test_a_home_without_moxi_stays_empty`: a fresh home with no Moxi folder, no
  `MOXI_*_HOME` and no XDG folders gives None, logs nothing, starts nothing, and the home
  stays empty.
- `test_without_turns_at_its_interface_the_preview_gives_none[nosuchmodule-16|turns-1000000]`:
  `modules.load` is made to answer a real absent `Found` or a real broken `Found` (a turns
  without the interface asked). The preview gives None, raises nothing, and asked for
  `("turns", 16)`.
- `test_importing_start_loads_only_its_own_modules_and_the_standard_library`: in a fresh
  interpreter (`-I`), importing `moxi_machines.start` loads nothing outside the standard
  library but `moxi_machines` and `moxi_machines.start`. That means no `moxi_turns` and no
  `moxi`. This matches the start commit, where the import loads `__future__`,
  `collections.abc`, `platform` and the package's own two.
- `test_the_installed_entry_is_in_turns_preview_group`: the installed entry's target is
  `moxi_machines.start:preview` and it loads to `start.preview`.
- `test_turns_counts_the_line_on_the_start_list_and_none_off_it`. The other packages'
  listener and preview entries are filtered out of `modules.extensions`, and turns' config
  is written in the test's home.
  - With `order = ["machines"]`, `start_parts` and `start_cost` give one known row whose
    `chars` is `len(answer)`, with the note and the `if_off`.
  - With `off=("machines",)` the row stays, with `chars` 0 and `uncut_chars` the full length.
  - With `order = []` there is no row, and `machines` is in `unlisted`.

remote:
- `test_the_preview_gives_the_line_answer_gives[tests|past-named]`: the same comparison,
  for the record with test machines and for 11 test machines, more than the eight the line
  names. It also checks the fields, the note and the `if_off`.
- `test_where_the_row_gives_no_line_the_preview_gives_none[empty|no-test-by-ssh|unreadable]`.
- `test_the_preview_reads_the_record_of_the_requests_env` (another home, and the empty
  environment).
- `test_a_cwd_that_does_not_exist_gives_the_same_preview`.
- `test_the_preview_changes_nothing_logs_nothing_and_starts_nothing[record|unreadable|empty]`:
  as in machines, over the test's tmp and both machines' and remote's homes.
- `test_a_home_without_moxi_stays_empty`.
- `test_without_turns_at_its_interface_the_preview_gives_none[nosuchmodule-16|turns-1000000]`.
- `test_importing_start_loads_only_its_own_modules_and_the_standard_library`: only
  `moxi_remote` and `moxi_remote.start` outside the standard library, so not even
  `moxi_machines`.
- `test_the_installed_entry_is_in_turns_preview_group`.
- `test_turns_counts_the_line_on_the_start_list_and_none_off_it`: with remote on the list,
  one known row of `len(answer)` characters, with the note and the `if_off`. With remote
  off, the row stays at 0.
- `test_turns_shipped_start_list_leaves_remote_out`: with turns' default list, which holds
  no `remote`, the preview still answers, there is no remote row, and `remote` is in
  `unlisted`.

Red at the start commit (tests kept, source and pyproject changes stashed): 16 of the 17
new machines tests and 16 of the 17 new remote tests fail. The one green in each is the
import test, which by design holds what the start commit already does.

## Suites run (as an ordinary user, umask 022, Python 3.12)

| run | result | wall |
|---|---|---|
| machines, whole suite, `-n 4` | 179 passed | 15.4 s |
| remote, whole suite, `-n 4` | 186 passed, 7 skipped | 1 min 16 s |
| turns `test_start_cost.py`, `test_start_sizes.py` and `test_start_text_off.py`, `-n 4` (unchanged, with the new entries installed) | 126 passed | 3.6 s |

Total for the two packages: 365 passed, 0 failed, 7 skipped. The skips are all in remote's
`test_far.py` and all Windows-only (the far PowerShell cases).

After the whole-suite runs, only the two test files changed: short parametrize ids, and a
literal `16` in place of `start.TURNS_INTERFACE` in one parametrize, so that the start
commit fails test by test instead of at collection. Both files were run again after that:
31 and 22 passed.

The tests that start a process or wait on turns' threads were run five times under `-n 2`:
the whole `tests/test_start.py` of each package, which includes the import tests (a
subprocess) and the start-count tests (turns' daemon threads). The runs were: machines 31
passed ×5 (0.92–1.22 s), remote 22 passed ×5 (1.40–1.59 s). The import tests alone, five
times under `-n 2`: 1 passed ×5 in each package.

## Checks

- `uv run --locked moxi-dev check --static`: exit 0. tags, refs, names, ruff, release,
  pronouns, machine, times, reads and starts pass. The first run found four MX3 names in my
  test names ("environment", "folder"); I renamed those tests.
- `uv run --locked moxi-dev check --only lint`: exit 1. The only failure is the known
  deptry `_wmi` finding in `packages/moxi-dev/tests/test_kit.py:960`. machines and remote
  are clean: their contracts are kept and no dependency issue is found.

## Scan

`moxi publishing scan --ci --rev HEAD --from 27a19ac9c8319b834662a35cd20faeccfe4affe7 .`:
run after both commits. Its exit code and output are in the final message; it can't be
written here without changing the commit it reads. I also read the diff myself for home
paths, machine names, user names, tokens and keys.

## Choices

- Where the record is read. The brief names it "the record", so the preview reads it with
  `settings.read`, the read the start row already uses, and nothing else. Minor; forecloses
  nothing.
- When the preview asks for turns. It asks `modules.load("turns", interface=16)` before it
  reads the record, so without that turns it reads nothing. Minor.
- The empty-environment rule (`_session_env`) is written once in each start.py. The two
  packages can't share it without adding to `moxi_machines.api`, which the brief rules out.
  Minor.
- `__all__` of machines' start.py is not sorted at the start commit. I added the new names
  in its own order, constants beside the constants and `preview` after `answer`. remote's
  is sorted, and stays sorted. Minor.
- The "another config home" test points `MOXI_MACHINES_HOME` elsewhere, which is the
  per-module home the fence sets. Minor.
- After the pyproject change I ran `uv sync` with `--all-packages`, because this is a
  workspace sync. Minor.

## For the lead

- Deploy: none. There is no config, settings or store migration. A checkout needs
  `uv sync --locked --reinstall-package moxi-machines --reinstall-package moxi-remote`, or
  a fresh install, before the new entries are found.
- Both previews answer only with a turns of interface 16. No released turns has it yet, so
  with a released turns the group is read by nobody and both packages behave as today.
- These were not run here: the changed test files on Windows and macOS, and a count held
  against a real agent's start.
- Sandbox notes: git needed `safe.directory`, because the checkout is owned by the test
  user. uv warns that `native-tls` is deprecated; it does no harm.
