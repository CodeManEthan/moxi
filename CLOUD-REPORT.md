# B1 build: the three small fixes of notes

Base a9fd9aa19d87db055505f0c1fcf971290074dc2d, branch `claude/cloud-build-fxn1-b1`, built in a cloud
session. No slice was committed on the branch before this build. Every change is in
`packages/notes`; nothing in `packages/repo` changed.

## Slice 1: every fix of small-fixes.md

One line per fix:

- **notes-start-line-windows-budget: made.** The import can be made cheaper, and it is;
  the Windows share in the test is unchanged, and the Windows figure is owed.
- **notes-export-first-run-commits-ten-thousand-paths: made**, by the first of the two
  ways its text gives: the export commits until nothing is left, then pushes.
- **notes-export-row-size-limit: made**, with three more files than its text names
  (reasons below).

Commits, oldest first:

| commit | what |
|---|---|
| 3c130522 | fix 1: keep the notes API out of the start line's import |
| d387a02e | fix 2: commit a large export whole before it pushes |
| ecd87412 | fix 2, test names only: two test names said "folder", which the naming check refuses |
| 13d7aa68 | fix 3: let an export row cap the size of a file it takes |
| 637dc690 | fix 2, tests only: set the committer's bound by its dotted name, not by importing `moxi_repo.committer` |

The brief asks for one commit a fix. Fix 2 has three: I pushed d387a02e before reading the
naming check's result, which had failed on two test names, and the lint step's import
rule later refused the tests' import of `moxi_repo.committer`. A pushed commit is not
amended here, so each repair is a commit of its own. Neither touches shipped code.

### Fix 1: the start line's cost

What I found. `moxi_notes.listener` imported `moxi_notes.api` for one constant,
`NOTES_DIR_ENV`. That import loaded the export writer, the exports table, the judge, the
inbox and the tree reader, and with them `dataclasses`, `inspect`, `ast`, `hashlib`,
`tomllib`, `pathlib`, `ipaddress` and `urllib.parse`: 60 modules before the first line,
of which the listener's own work needs 9.

Measured on this Linux sandbox, the test's own script (import of the listener and one
start line, in a fresh process), 40 processes a run, three runs each:

| | cheapest | median | 95th percentile |
|---|---|---|---|
| base | 0.042 to 0.044 s | 0.050 to 0.064 s | 0.072 to 0.095 s |
| with the fix | 0.030 to 0.032 s | 0.038 to 0.043 s | 0.056 to 0.063 s |

The import alone went from about 0.048 s to about 0.003 s; the call (the resolver, with
projects' lookup, which loads `sqlite3` and `importlib.resources`) is what is left, about
0.025 to 0.030 s here, and it is not in the files this fix names.

What was built. `NOTES_DIR_ENV` is now defined in `moxi_notes/resolve.py`; `api.py` takes
it from there, so `api.NOTES_DIR_ENV` is the same object and the API is unchanged; the
listener imports it from the resolver. A new test,
`test_the_listeners_import_loads_the_resolver_and_the_settings_alone_of_notes`, pins what
the import loads of notes; it fails at the base (the import loads eleven notes modules).

Files beyond the two the fix names: `resolve.py` and `api.py`, because each environment
variable has one constant and it had to move out of the heavy module; `CHANGELOG.md`.

Not settled here: whether 0.150 s is enough on mini-2. The fix cuts about a third of the
cost on Linux. If the same share holds on Windows, 0.224 to 0.237 s becomes roughly 0.15
to 0.16 s, which is at the bound, not safely under it. That needs the run on mini-2 (owed
below) before anyone changes the share. I did not change it.

### Fix 2: a large first export

What was built, in `export.py` alone for shipped code. The export's commit step now calls
repo's committer without a push until a call commits nothing (at most `COMMIT_PASSES`,
100, commits), and only then makes the call that pushes. So the remote never holds a part
of the copy under a marker that counts the whole, and `--no-push` also commits the whole
in one run. A pass that still has paths left after 100 commits ends `failed`, unpushed,
with the words `paths were still left to commit after 100 commits, so nothing was pushed;
run moxi notes export <name> again`. A path the committer leaves out is named once,
however many commits saw it.

Cost: an export that commits now makes two more committer calls than before (one that
finds nothing left, one that pushes), and a clean export one more. Each is a `git status`
of the clone under the committer's lock.

Tests (in `test_export_run.py`, with the committer's bound set to 3 paths): the whole
copy is pushed in commits of 3, 3 and 2 paths; `--no-push` commits the same whole; with
the most commits set to 2 nothing is pushed and the next run finishes. All three fail at
the base.

Files beyond the one the fix names: `README.md` (the section "What the clone is"
describes the commit and push, and CONTRIBUTING has a change update what describes it),
`CHANGELOG.md`.

### Fix 3: a size limit for a row

What was built:

- A row key `max_file_mib` (a whole number of MiB; 0 sets no limit of the row's own;
  below zero, a bool, a float or text is refused at set).
- A module key `export.max_file_mib`, default 0, the limit for every row that doesn't
  say, as `export.include_binaries` is for binaries. The config check refuses a value
  below zero (`settings.export_max_file_mib`).
- A file over the limit is left out in step 2 with the rule `notes/over-limit`, so it has
  its line (`left out: <path> (notes/over-limit)`) and is in the marker's `left_out`
  count. `max_mib` still applies first, with its own rule `notes/too-large`.
- The prepare step drops a file made by hand in the clone that is over the limit, as it
  drops a binary the row doesn't take.
- A file the export held that is now over the limit is counted in the `history:` line,
  like every other file taken out.

Files beyond the three the fix names: `exports.py` (the row's keys live there, not in
`export.py`), `settings.toml` (the schema of the module key; the fix names `settings.py`,
which holds the rule the schema can't say), `CHANGELOG.md`, and the tests that pin the
settings (`test_settings.py`: the key count 19 to 20 and the units map).

Tests: `test_exports_table.py` (the key's shapes refused, the default, 0, the module
key's check), `test_export_writer.py` (left out with its rule and counted; the module
key; a row's 0 over the module key), `test_export_run.py` (the line, the history line,
the prepare step). All fail at the base, where `max_file_mib` is not a row key.

### Tests and checks

All on Linux, in this sandbox, at `-n 2`, one run at a time.

- Whole suite of notes at 13d7aa68: **1137 passed, 8 skipped**, 233 s.
- `test_export_run.py` again at 637dc690, because its three tests changed after the
  whole run: 24 passed.
- The new process test of fix 1 five times under `-n 2`: passed five times.
- `test_the_start_line_costs_under_its_budget_at_the_95th_percentile`, alone at `-n 0`:
  **red on its bound here, at the base as well.** Base: 0.069, 0.068, 0.070 s against
  0.050 s (three runs, all red). With the fix: one pass, then 0.069 and 0.064 s. This
  sandbox is slower than the bound; the fix lowers the median, and the 95th percentile of
  20 processes is one slow process here. It passed inside the whole-suite run. Not
  mended.
- `uv run --locked moxi-dev check --only names packages/notes`: pass, before each commit
  but d387a02e, where it had failed on the two test names (see above).
- `ruff check packages/notes`: pass.
- `uv run --locked moxi-dev check --static`: exit 0 at 13d7aa68 with the last test edit
  in the tree (tags, refs, names, ruff, release, pronouns, machine, times, reads, starts
  all pass).
- `uv run --locked moxi-dev check --only lint packages/notes`: failed once (the tests'
  import of `moxi_repo.committer`), then pass after 637dc690's edit.
- repo's suite was not run: no file of repo changed.

Changed test files, for the lead's runs on Windows and macOS:

- `packages/notes/tests/test_listener.py`
- `packages/notes/tests/test_export_run.py`
- `packages/notes/tests/test_export_writer.py`
- `packages/notes/tests/test_exports_table.py`
- `packages/notes/tests/test_settings.py`

Owed, since this session has no mini-2 and no mac-1:

- Windows (mini-2, alone, `-n 0`), the figure fix 1 is about, three times:
  `uv run --locked python -m pytest packages/notes/tests/test_listener.py::test_the_start_line_costs_under_its_budget_at_the_95th_percentile -n 0`
- Windows and macOS, the changed files:
  `uv run --locked python -m pytest packages/notes/tests/test_listener.py packages/notes/tests/test_export_run.py packages/notes/tests/test_export_writer.py packages/notes/tests/test_exports_table.py packages/notes/tests/test_settings.py -n 2`

### What the next slice must know

There is no next slice. A fix that follows should know that `export._run` now calls the
committer several times a pass, so a test that counts committer calls or stubs
`moxi_repo.api.commit` sees more than one.

## Decisions the design left open

1. **The limit's default is 0, no limit.** Weight: small. A default above 0 would take
   files out of every export on the day it lands, which the fix's text doesn't ask for.
   It forecloses nothing: the default can be raised later. It is a setting that is off
   by default, so it is a switch (below).
2. **The rule's name is `notes/over-limit`.** Weight: small, but it is printed and a
   reader may match on it. Changing it later changes a printed word.
3. **The marker has no new field.** The fix asks for the marker's count, and the marker's
   shape is interface 2; `include_binaries` is in the marker and the limit is not.
   Weight: small. Adding it later needs no `format` change if readers ignore unknown
   keys, which I did not check.
4. **`Export` (interface 2's row as a reader sees it) has no `max_file_mib` field.** The
   lead's note leaves out a new surface the text doesn't name. The row's value shows in
   `moxi config notes show`. Weight: small; forecloses nothing.
5. **Fix 2 commits in rounds by calling the committer until it commits nothing**, not by
   reading how many paths wait: the committer says that only in its line's words, and a
   count in `CommitResult` would be a change to repo's API. Weight: medium. It costs the
   extra calls named above. A `waiting` field in repo's result would let the export stop
   one call sooner; nothing here stands in its way.
6. **100 commits is the most a pass makes** (a million paths at repo's bound). Weight:
   small; a constant, `export.COMMIT_PASSES`.
7. **The prepare step also applies the limit** to a file made by hand in the clone. The
   text doesn't name it; without it a hand-made large file would be pushed by a row that
   has a limit. Weight: small.
8. **Fix 1 moved the constant instead of copying it.** Weight: small. `api.NOTES_DIR_ENV`
   and `listener.NOTES_DIR_ENV` are unchanged for callers.

Switch, to record (this session has no round store):
`moxi rounds switch moxi/fixes-notes-1 --key notes:export.max_file_mib --how "set max_file_mib = 1 in Moxi's export row (or export.max_file_mib for every row), then take the 16 one-by-one globs out of the row's exclude" --needs lead --stage B1`

Deploy step for the lead: none is needed for the build to run as built. To use fix 3 on
Moxi's row, set the key as the switch says; the next export then leaves out by size what
the row names one by one today. Check the `left out` lines against the 16 names before
taking the globs out.

Decisions made without a skill: the commit messages follow `git log` (a `package:` subject
in the imperative, a plain body); the names follow CONTRIBUTING (`max_file_mib` carries
its unit; `OVER_LIMIT`, `COMMIT_PASSES`, `EXPORT_MAX_FILE_MIB` are constants; the new
function `max_file_bytes` reads and changes nothing). No public surface moved, so the
module-shaping skill's absence decided nothing.

## The cloud session

The notes copy:

- Where: `/home/user/moxi-notes`, beside the moxi checkout. 713 MB on disk, 34,009 files
  outside `.git`. How long its clone took can't be told from here: it was there before my
  first command, and its `.git` holds only the time it ended (23:15:44 UTC).
- Read: `notes/designs/fixes-notes-1/brief-b1-build-1.md`, `base-b1-1.md`,
  `small-fixes.md`, `lead-notes.md`, `round-note.md`, `slices-b1.txt`, the first third of
  `queue-fxn1-b1-vb1.md` (the checker's brief; its commission is the same block), and
  `notes/designs/notes-cloud-export/lead-notes.md` (the section on the narrowed row and
  the lines before it).
- Sent to and not there: the two comms messages the fixes cite, 4611686018427463639 (fix
  1) and 4611686018427465365 (fix 3). They are in the comms store, not in the notes. I
  went on without them: each fix's text and the lead notes say enough. The design the
  repo's lines send a builder to ("the frozen design") does not exist for this round: a
  fix round has `small-fixes.md` instead, which was there.

What this session could not do that a builder on the lead's computer does:

- The rounds commands (claim, next, check, merge-target, finish, switch): none run; the
  switch is written above.
- The test machines: no Windows or macOS run; both owed above with their commands.
- The commit step: no `moxi repo rules`, so no Commit-Check trailer; messages end with
  `[skip ci]`.
- Skills: none here; CONTRIBUTING.md was read in their place.
- The fleet's token ceiling hook: not here; I watched the context myself.

Installed or worked around:

- uv's `native-tls`, the `checker` user, the CA bundle, tini: about 10 s together.
- uv rebuilt the workspace's packages on several runs (after the tree was handed back to
  `checker`, and between the test environment and the probe environment, whose HOME
  differs): about 60 to 80 s each, five or six times.
- `moxi-dev check --static` refuses `--base`, so it ran against the local `main`, which
  is old here; it reported `packages: none` and ran its whole-repository steps.
- The first lint and static run was wasted on that `--base`: about 2 minutes.

Times (UTC, 2026-12-28): first command 23:15:47; last push of code 23:39:20; this report
is pushed after it. Of those 24 minutes about 14 were test and check runs (the whole
suite 4, the static check 3.5, the naming check four times about 5, the rest short runs).

Token count, taken 23:39:28 UTC from the newest transcript under
`/root/.claude/projects`, each message id once: input_tokens 109,
cache_read_input_tokens 7,047,159, cache_creation_input_tokens 159,585, output_tokens
37,222, over 56 requests. The report's own writing comes after that reading.

## Hand-in

state: done
left: none
owed: the Windows figure of the start line's timed test on mini-2, and the five changed test files on Windows and macOS (commands under "Tests and checks"); the check of the tip, which the queue sends; the switch for export.max_file_mib, to be recorded in rounds

All three fixes are built and pushed on `claude/cloud-build-fxn1-b1`, in the commits the
table above names. The builder does not finish: the lead queues it. Nothing of this
session is still running.
