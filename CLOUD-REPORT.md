# Cloud report: the `@` mentions as a core module

effort: high

Start commit: `d05cf9a394e7a947038ee76564112c51f2439f61` (on `origin/ci/queue-d05cf9a394e7-758`).
Branch: `claude/cloud-acp-b30-attached-names`. Build commit: the one before this report's.

The start commit did none of this: no `moxi.mentions`, and `brief_text.py` held all of
it. The whole stage is built.

## What was built, file by file

- `packages/moxi/src/moxi/mentions.py` (new): `attached`, `plain`, `on_disk`, `FINDERS`,
  `PathKind`, `PathLookup`, and what they use (`_claude`, `_grok`, the patterns and
  character sets, `_FENCE`, `_code_ranges`, `_ways_for`, `_update_line_quotes`,
  `_local_clean`, `_is_unreadable_oserror` and its two sets of error codes). The code is
  moved as it was. The only changes are names: the lookup parameter `at` is `lookup` in
  `attached`, `plain`, `_claude`, `_grok` and `_local_clean`; the inner `cached_at` is
  `cached_lookup`; the function `on_disk` returns is `lookup`; and `on_disk`'s
  `tree: GitTree | None` is `second: PathLookup | None` (keyword-only), called as
  `second(expanded)` in both places `tree.kind(expanded)` was. The docstring says what the
  module does, which harnesses' readings it holds and the versions they were observed on,
  and that a harness not listed keeps its text unchanged. `__all__` is a keep-sorted list.
  Standard library only; no setting, no state, no write; nothing in the core imports it.
- `packages/moxi/tests/test_mentions.py` (new): the moved tests (table below) and the new
  tests of the second lookup.
- `packages/moxi/CHANGELOG.md`: one bullet first under `## Unreleased`.
- `packages/launcher/src/moxi_launcher/brief_text.py`: the moved code is gone; it imports
  `from moxi import mentions`. `prepare` asks `mentions.FINDERS` before it reads git and
  calls `mentions.plain(text, harness, mentions.on_disk(cwd, second=tree.kind or None))`.
  `GitTree.kind` returns `mentions.PathKind`. The unused imports (`errno`, `re`,
  `Callable`, `Iterator`) are out; `__all__` lists `GitTree`, `git_tree`,
  `opens_worktree`, `prepare`. The docstring now says what is left.
- `packages/launcher/tests/test_first_text.py`: keeps the tree tests, `--worktree`
  spellings, the three git tests, every first-turn source; gains the no-git test.
- `packages/launcher/tests/test_first_text_live.py`: the `touches` mark names
  `brief_text.py` and `packages/moxi/src/moxi/mentions.py`.
- `packages/launcher/CHANGELOG.md`: one bullet first under `## Unreleased`.
- `packages/moxi-dev/src/moxi_dev/contract.py` and `tests/test_contract_rules.py`:
  `"mentions"` between `"memgate"` and `"modules"`, one line each.
- `packages/moxi-dev/CHANGELOG.md`: "The contract check counts `mentions` among the core
  modules another module may import."

No other file changed. The three composers are untouched. Neither README changed: the
launcher's "The brief." section stays true, and the core's README lists no such modules.

## Where each old test went

Old file: `packages/launcher/tests/test_first_text.py` at the start commit.

| Old test | New place | What changed apart from names |
|---|---|---|
| `FILES`, `lookup`, `FENCE`, `CASES` | `moxi/tests/test_mentions.py` | nothing |
| `test_the_observed_table_is_preserved` | core, same name | calls `mentions.plain` / `mentions.attached` |
| `test_an_unlisted_reader_keeps_every_character` | core, same name | `mentions.plain` |
| `test_a_name_inside_a_url_follows_the_same_lookup` | core, same name | local lambda `at` named `url_lookup` |
| `test_the_disk_lookup_reads_present_home_and_future_tree_paths` | split: core `test_the_disk_lookup_reads_present_and_home_paths`; launcher `test_the_disk_lookup_reads_future_tree_paths_through_the_tree_kind` | core: present file, `~/` file under a given home, missing name, plus a dir, an absolute path and a missing `~/` name; launcher: `GitTree.kind` passed as `second=` (future file, tracked dir, missing name, plus `sub/child.txt` and a present file) |
| `test_each_spelling_requests_the_commit_tree` | launcher, unchanged | nothing |
| `INVALID_AND_OVERLONG_TEXTS`, `test_invalid_and_overlong_names_stay_unchanged_against_a_real_dir` | core, same names | through `mentions.plain(text, harness, mentions.on_disk(dir))` in place of `brief_text.prepare(text, harness, dir)` (the same path: no passed words, no tree) |
| `test_unreadable_and_dangling_paths_count_while_invalid_errors_do_not` | core, same name | lookup `at` named `disk` |
| `_git`, `_repo_with_origin`, the three `test_git_tree_*` tests | launcher, unchanged | nothing |
| `test_dropped_prefix_is_rechecked_until_nothing_matches` | core, same name | `at_claude`/`at_grok` named `claude_lookup`/`grok_lookup` |
| `test_random_combinations_leave_nothing_attached_and_are_idempotent` | core, same name | lookup named `random_lookup` (wrapped on two lines) |
| `test_each_distinct_name_is_looked_up_once` | core, same name | `counting_at` named `counting_lookup` |
| `test_two_thousand_names_finish_within_linear_bound` | core, same name | through `mentions.plain` with `mentions.on_disk(dir)` in place of `brief_text.prepare(text, harness, dir)`; same 2.0 s bound |
| `test_every_first_turn_source_is_prepared` | launcher, unchanged | nothing |

Counts: the old file collected 159 tests; the core file now has 160, the launcher file 11.

## Tests added and what each proves

In `packages/moxi/tests/test_mentions.py`, for the second lookup (each recorded what it is
asked with):

- `test_the_second_lookup_is_asked_with_the_home_in_place_of_the_tilde`: a `~/` path
  reaches it as the given home plus the rest (`home + path[1:]`), a relative path as
  written (not absolute), an absolute path as given.
- `test_the_second_lookup_answers_for_a_missing_name` (file, dir, None): its answer is the
  answer for a name the disk doesn't hold.
- `test_the_second_lookup_answers_below_a_file_on_disk`: a path under a file
  (`NotADirectoryError` on POSIX, `FileNotFoundError` on Windows) also gets its answer.
- `test_a_file_from_the_second_lookup_wins_over_a_dir_on_disk`: "file" over a folder.
- `test_a_dir_on_disk_stays_a_dir_unless_the_second_lookup_says_file` (dir, None, other):
  "dir" is kept.
- `test_the_second_lookup_is_not_asked_for_a_present_or_unknowable_name`: not asked for a
  present file, a name with a NUL (`ValueError` on every system), an invalid or overlong
  name, or an unreadable path.

In `packages/launcher/tests/test_first_text.py`:

- `test_prepare_leaves_none_and_an_unlisted_harness_alone_without_git`: with `--worktree`
  passed, `prepare(None, ...)` gives None for Claude Code and Grok, Codex's text comes back
  unchanged, and git (`_run_git`, replaced by a recorder) is never run; a last call for
  Claude Code shows the recorder is the one `prepare` reaches.

Nothing here depends on Linux: the symlink that can't be made is skipped as before, the
unreadable-folder case stays POSIX-and-not-root as before, and paths are built with
`Path`/`os.path`.

## The proof that nothing changed

Both proofs ran outside the repository (`/opt/proof`), as an ordinary user.

1. Function by function (`compare.py`): the start commit's `brief_text.py` written to its
   own file and imported beside the tree's `moxi.mentions` and `brief_text`. 137,680
   comparisons, 0 differences:
   - the table: 64 texts × 9 harnesses (the 8 of `catalog.HARNESSES` and one unknown
     name), `plain` and `attached`, fixed lookup: 576 + 576;
   - random texts: 24,000 texts (12,000 for Claude Code, 12,000 for Grok, 1 to 12 of the
     random test's pieces), each with the random test's lookup and the table's lookup,
     `plain` and `attached`: 48,000 + 48,000;
   - `on_disk`: old with `tree=` against new with `second=tree.kind`, with and without a
     tree, with the default and a given home, over 34 paths (files, folders, `folder/`, a
     tracked file where the disk has a folder, tree-only files and folders, a path under a
     file, `~`, `~/` files, folders and missing names, `~\`, a dangling link, an unreadable
     folder and a file inside it, absolute paths, NUL, overlong and invalid names, `.`,
     `..`): 136;
   - `prepare` in a plain folder, in a clone with an origin ahead of `HEAD` (as
     `_repo_with_origin` builds it, with one tracked file deleted on disk) and in its
     subfolder; every harness and an unknown one; no passed words and each worktree
     spelling and ref flag of the tests plus `--setting-sources`; with and without a
     `baseRef: head` settings object; over the table's texts, texts naming the repo's
     files, and None: 40,392.
2. Whole launches: a throwaway test copied into `packages/launcher/tests` composed 4,288
   launches (8 harnesses × headless, terminal, slot and `acp` with a stand-in host × with
   and without `--worktree` × 67 briefs: the table's 64 texts one by one, two texts
   naming files in a git clone with an origin, and all of them joined), printing argv,
   prompt, brief file and first turn (or the refusal) with the temporary folder replaced
   by a fixed word. Claude Code and Grok briefs were rewritten in every target (with the
   worktree, files only in origin were rewritten too). The output with the build commit
   checked out and with the start commit checked out (`git checkout --detach`) were
   byte-identical (`cmp`). The file was removed and `git status` was clean.

`git grep` finds none of the six moved names used through `brief_text`, and none of the
patterns, character sets or helpers in `packages/launcher`.

## Suites run

Setup as described (uv trusting system certificates, an ordinary user, `UV_PYTHON=3.12`,
umask 022). No tini was available; no zombie problem was seen.

| Suite | Result | Wall time |
|---|---|---|
| packages/moxi, whole | 6586 passed, 185 skipped | 109 s |
| packages/launcher, whole, in 4 runs | 923 + 2706 + 3349 + 3419 = 10,397 passed, 2 skipped, 1 warning (`test_relaunch.py::test_env` returns a dict, as at the start commit) | 22 + 92 + 94 + 68 s |
| packages/moxi-dev, whole | 2727 passed, 17 skipped | 70 s |
| `moxi-dev check --static` | exit 0, every step pass | 299 s |
| `moxi-dev check --only lint` | exit 1 on the known finding only: deptry `DEP001 '_wmi'` in `packages/moxi-dev/tests/test_kit.py:868`; every import contract kept | not timed |

The first static run refused three of my test names that said "folder" (MX3); they now
say "dir", and the second run passed. No browser test errored; the skips are the suites'
own (system bus, platform, live tiers).

Five runs of `tests/test_mentions.py` under `-n 2` (it holds the two-thousand-names time
bound): 160 passed each time, in 4.37 s, 4.11 s, 4.72 s, 0.96 s and 0.77 s. The
two-thousand-names test itself takes about 0.01 s.

## The scan

See the section added at the end of this report.

## Readings a to f

- a. `moxi.mentions` (`src/moxi/mentions.py`, `tests/test_mentions.py`). CONTRIBUTING's
  name sections say nothing against it; the six names keep their names. Minor; forecloses
  nothing.
- b. `at` is `lookup` in `attached` and `plain` and in the private helpers, and the
  function `on_disk` returns is `lookup` (CONTRIBUTING, "Names a reviewer checks": `at` is
  a time). The inner cache wrapper `cached_at` is `cached_lookup` for the same reason.
  Every caller passes it by position (`prepare`, the tests). Minor.
- c. `second: PathLookup | None = None`, keyword-only, in the place of `tree`. Minor.
- d. `FINDERS` stays public; `prepare` asks `mentions.FINDERS` before it reads git, which
  the new no-git test holds. Minor.
- e. No interface number, setting, variable or catalogue version added. Minor.
- f. No version or floor changed. The core at the start commit is 0.1.15 (tag
  `moxi-v0.1.15`), and the launcher asks for `moxi>=0.1.14,<0.2`, which does not have
  `moxi.mentions`. The module comes with the first core release after 0.1.15, and that
  release must hold the core and the launcher in the same run, so the launcher's floor
  rises to that core version (packages/publishing/README.md: in `dependencies` the floor is
  the other package's new version when it is in the run). The same holds for turns when
  it starts to use the module: its floor (`moxi>=0.1.15,<0.2`) must rise to that release,
  by releasing turns in the same run or a later one. A user of `moxi.mentions` asks for
  the first core release after 0.1.15. Major for the release; forecloses nothing.

## Other decisions and findings

- The core's `on_disk` docstring describes `second` in place of `tree`; nothing else in
  the moved docstrings changed.
- Moved code, no fault fixed. One note: an exception the second lookup raises inside
  `on_disk`'s `try` meets the same handlers as the disk's own errors (a
  `FileNotFoundError` from it would ask it again, then propagate). `GitTree.kind` catches
  its own errors, so no current caller is affected; the structure is the start commit's.
- The design's facts matched the code (line numbers within a line or two).
- No deploy step: no config, setting or store change.

## For the lead

- Owed on Windows and macOS (not run here): `packages/moxi/tests/test_mentions.py` (new),
  `packages/launcher/tests/test_first_text.py` (changed),
  `packages/launcher/tests/test_first_text_live.py` (its `touches` mark; a live test
  with a real Claude Code and Grok, not run here),
  `packages/moxi-dev/tests/test_contract_rules.py` (changed).
- The next core release must carry the launcher in the same run (reading f).

## The scan's result

`uv run --locked moxi publishing scan --ci --rev HEAD --from d05cf9a394e7a947038ee76564112c51f2439f61 .`
exited 0 with no output, over both commits and the tree, and again after this section was
added. My own read of `git diff d05cf9a39..HEAD` found no home path, machine name, user
name, token or key (the word "token" appears only as a variable in the moved code, and
`secret.txt` only as a test's file name).
