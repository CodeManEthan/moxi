effort: high

# Build report

Start commit: 87d4d69cde5770602a1775846aa4f6ce2ec0c346 (branch claude/cloud-lf-publishing).
Build commit: one commit, the three changes below. This report is a second commit.

## Release notes that fit GitHub (packages/publishing)

Files: `src/moxi_publishing/release.py` (constants `NOTES_LIMIT_CHARS`, `NOTES_ROOM_CHARS`;
`_notes_size`, `_open_fences`, `_cut_markdown`, `_cut_note`, `_fitted_notes`; `ci_notes`;
module docstring), `src/moxi_publishing/cli.py` (the `ci notes` help), `README.md` (the
`ci notes` bullet), `CHANGELOG.md`, `tests/test_tag.py`, `tests/test_ci_siblings.py`.

Cause, as read: `ci_notes` returned the whole section plus the excused jobs and the tree
siblings with no bound. Confirmed by the tests below failing on the old code with the
whole section printed.

What it does now: when the printed notes would measure over
`NOTES_LIMIT_CHARS - NOTES_ROOM_CHARS` (125,000 - 5,000), the section is cut after the
last whole entry that fits and closed by a line saying the notes are cut, linking the
package's CHANGELOG at the tag. Notes that fit are returned unchanged.

Decisions left open:
- Measure (minor): neither the code nor anything readable here settles whether GitHub
  counts characters, UTF-16 units or bytes (GitHub's documents were not reachable from
  this sandbox). The count is UTF-8 bytes, which is never below the other two, and each
  line end counts as two in case GitHub keeps CRLF. The room is a named constant, 5,000.
- Entry (minor): a top-level bullet (`-`, `*`, `+`, `1.`/`1)`) outside a code fence runs
  until the next top-level bullet or heading outside a fence; a top-level paragraph or
  fence after a bullet goes with that bullet. Cut points are the starts of top-level
  bullets and headings and the section's end; blank lines and subheadings left at the end
  of the kept part are dropped. Fences are tracked by their marker (``` or ~~~, any
  indentation, a closer of the same character at least as long), so a `#` or `-` line
  inside a fence is neither a heading nor an entry.
- One entry too long (minor): when no whole entry fits, the cut goes on into the first
  entry that doesn't, to the last line end that fits; if that end is inside a code fence,
  the fence's own marker is added to close it. If no line of it fits, its first line is
  cut between whole characters and ends with `…`. A line that opens a fence is never cut
  inside.
- Parts after the section over the limit by themselves (minor): the section is left out
  wholly and the parts after it (the excused jobs, the tree siblings) are cut by the same
  rule (at a whole bullet, empty headings dropped), with the same closing line after them.
  The closing line then names only the CHANGELOG; each excused job is still in the tag's
  own message.
- Link (minor): the repo is `--github` when given, else `moxi-publishing.github` from the
  repo's git config (`_github`, no network read). It is used only when it reads
  OWNER/REPO; otherwise the closing line names the file and the tag without a link. URL:
  `https://github.com/OWNER/REPO/blob/<tag, fully quoted>/<path, quoted, / kept>`.

Tests added (test_tag.py unless noted):
- `test_ci_notes_prints_a_section_just_under_the_limit_whole`: at the real constants, a
  section measuring exactly the budget prints whole. (Passes on the old code, as it should.)
- `test_ci_notes_cuts_a_section_just_over_the_limit`: one byte more is cut after the last
  whole entry, with the linked closing line.
- `test_ci_notes_cuts_between_whole_entries`: nested bullet with continuation goes with
  its entry; an entry with a fenced block goes whole or not at all; fenced `#` and `-`
  lines are no cut points; an emptied subheading is dropped.
- `test_ci_notes_cuts_one_long_entry_at_a_lines_end`: an entry of 201 lines is cut at a
  line end; one inside a `~~~~` fence gets the fence closed.
- `test_ci_notes_cuts_one_long_line_inside_it`: a one-line entry is cut inside the line.
- `test_ci_notes_counts_the_largest_measure_outside_ascii`: text with `é` and an emoji
  whose characters and UTF-16 units fit but bytes don't is cut; a one-line run of
  astral characters is cut between whole characters.
- `test_ci_notes_keeps_the_excused_jobs_whole_after_a_cut`, and
  `test_ci_notes_cuts_excused_jobs_too_long_by_themselves`.
- `test_ci_notes_links_the_changelog_on_the_repo_it_learns_without_the_network`: link
  from the config, from `--github`, and no link with neither; no GitHub read.
- `test_the_cut_notes_link_quotes_the_tag_and_the_path`.
- test_ci_siblings.py, `test_ci_notes_keeps_the_siblings_built_from_the_tree_whole_after_a_cut`.

Seen failing: with the source change taken out, 11 of the new tests fail (most on the
missing constants). With only the two constants and a stub `_cut_note` added to the old
code, 10 fail on the notes themselves (the whole section printed, no closing line) and the
just-under test passes. All pass with the change.

## The release test's two resolutions side by side (packages/publishing, workflow)

Files: `src/moxi_publishing/templates/release.yml`, `.github/workflows/release.yml` (same
bytes), `tests/test_workflows.py`, `README.md` (the jobs of `release.yml`), `CHANGELOG.md`.

Cause, as read: the `siblings` job ran `ci siblings "$TAG" --artifact dist` with no
`--resolution`, which runs both resolutions in turn in one job under one 60-minute limit.

Change: `siblings` has `strategy: fail-fast: false, matrix: resolution: [highest,
lowest-direct]`; its step passes `--resolution "$RESOLUTION"` from the matrix through the
step's env. Each matrix job keeps `timeout-minutes: 60`. `verify` still `needs: siblings`,
which waits for every job of the matrix. The opening comment, a comment above the job, and
the step's name say what runs. `ci siblings` without `--resolution` is unchanged.

Readers checked: tests/test_workflows.py (its job splitter and the order and permission
tests take the matrix as is), test_the_committed_files_equal_the_templates (already holds
both files byte for byte; no new test needed for that), the doctor's template row,
`workflows write`, github.py (names only `release.yml`, no job names), tools/ci/pick.py
(only ci.yml and queue.yml), moxi-dev check's file-to-package map. Nothing stores a hash or
version of the template, and nothing reads the release run's job names, so the matrix
reading stands.

An existing project with the older file keeps working as it is (both runs still happen,
in one job). It learns of the new text from `moxi publishing doctor`, whose row says
`.github/workflows/release.yml differs from publishing's template` and names
`moxi publishing workflows write <path>, then commit it`; the CHANGELOG line says so too.

Test added: `test_the_siblings_test_runs_each_resolution_in_a_job_of_its_own` (matrix with
fail-fast off over `RESOLUTIONS`, one run step at the matrix's resolution, the 60-minute
limit, `verify` needing `siblings`, no other matrix job). It failed on the old template
(no `strategy:`), passes on the new.

Checks: both files parse as YAML (PyYAML, outside the repo); actionlint 1.7.12 (from the
actionlint-py wheel, outside the repo, shellcheck and pyflakes not present) exits 0 on
both, as it did on the old file. **The first real release run of the new workflow is
owed.**

## A test that needed a fast machine (packages/notes, test only)

File: `tests/test_snapshot.py`, `test_a_second_settler_exits_while_one_holds_the_lock`.

Cause, proved: with `spec.MINUTE` at 1 and the interval at 60, the throttle window was 60
real seconds. Adding to the old test a committer `_now` that stands 61 seconds later
(`time.time() + 61`) made it fail with `assert 0 == 1` on the counter: the pass committed
at once. The cause stands as described.

Fix: as in the test before it, the committer's `_now` and both `snapshot.Real` objects'
`now` (and `settle.run`'s `now`) read a clock the test holds, set 30 seconds after the
first commit's time from `git log`; `MINUTE` keeps its value, so the interval is 60
minutes. The first pass is now asserted to commit.

Five runs under `-n 2` (with its neighbour
`test_an_ended_sessions_edit_is_committed_when_the_interval_ends`): 2 passed each time,
0.94 s, 0.88 s, 0.94 s, 1.31 s, 0.98 s.

## Left out

None.

## Suites run (as an ordinary user, umask 022, Python 3.12)

- packages/publishing, whole suite, `-n 4`: 1333 passed, 1 skipped (test_push.py:711, a
  signed tag here is signed with an ssh key), 0 failed; 42 s wall (57 s on a rerun).
- packages/notes, whole suite, `-n 4`: 1000 passed, 8 skipped, 1 failed; 34 s wall. The
  failure is `tests/test_listener.py::test_the_start_line_costs_under_its_budget_at_the_95th_percentile`
  (95th percentile 0.075 s against a 0.05 s budget). It fails the same way at the start
  commit with this change taken out: a timing bound on this sandbox's speed, in a file
  this change doesn't touch. Skips: no de_AT.UTF-8 git messages (1), Windows-only (1 + 3),
  macOS-only (1), no ssh-keygen (2).
- `uv run --locked moxi-dev check --static` on the build commit: exit 0 (tags, refs,
  names, ruff, renames, release, pronouns, machine, times, reads all pass).
- `uv run --locked moxi-dev check --only lint`: exit 1, only the known deptry finding
  `DEP001 '_wmi'` in packages/moxi-dev/tests/test_kit.py:868; publishing and notes clean.

## Owed by the lead on Windows and macOS

- packages/publishing/tests/test_tag.py
- packages/publishing/tests/test_ci_siblings.py
- packages/publishing/tests/test_workflows.py
- packages/notes/tests/test_snapshot.py

None of the new tests depends on Linux: CHANGELOGs are written as bytes or read through
`splitlines`, sizes are counted in the code's own measure, and no path, mode or link is
compared.

## Deploy steps

None in config or stores. Projects that use the release template get the new
`release.yml` by `moxi publishing workflows write`; this repository's copy is in the
commit. The first release run on GitHub is the first real run of the matrix job.

## Before the local checks

- The build commit carries `[skip ci]` and no session line; this report's commit is to be
  dropped.
- The scan's result is below.

## The scan

`uv run --locked moxi publishing scan --ci --rev HEAD --from
87d4d69cde5770602a1775846aa4f6ce2ec0c346 .`, run after both commits: exit 0, no lines
printed (uv printed only its own warnings on deprecated TLS settings of this sandbox). A
read of the whole diff found no home path, machine name, user name, token or key.
