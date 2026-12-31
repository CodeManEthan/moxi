# Build report: longest browser jobs first, stage B1

The report the brief asks for as b1-build.md in the round folder, written here as the
cloud prompt directs. Branch `claude/cloud-build-lbj-b1`, base
84833db5b80aefafe7ee90ec7de4b481bbd3523e. One slice (all of scope.md), in two commits,
one for each part of the scope, as the lead's note asks.

## Slice B1, part 1: the browser rows longest first

Commit 953c984ab `ci: list the longest Linux browser jobs first`.

What changed:

- `tools/ci/pick.py`: a new constant `BROWSER_FIRST`, beside `SCOPED_FIRST`: the
  (package, engine) pairs of the Linux browser jobs, longest first, from the measured
  table in scope.md. `browser_rows` makes the rows as before, then stable-sorts them by
  their pair's place in `BROWSER_FIRST`; a pair not named sorts after all the named
  ones, in the order it was made (the table's order). With `BROWSER_FIRST = ()` the rows
  are in today's order. The constant's comment says the lengths were measured on the
  hosted runners, that the parts of a pair stay together, and that GitHub does not
  promise to start a matrix's jobs in its order. The `browser_rows` docstring gives the
  new order.
- `packages/moxi-dev/tests/test_ci_pick.py`: the expected order changed in
  `test_cache_alone_runs_its_group_every_os_part_and_browser_rows`,
  `test_rounds_alone_runs_its_seven_legs_four_on_windows`,
  `test_a_split_package_s_parts_are_named_and_numbered_from_1_to_n_per_engine` and
  `test_a_package_in_one_part_keeps_its_job_name_and_traces_name_and_sets_no_part`.
  New tests:
  - `test_the_browser_rows_come_longest_first_with_each_package_and_engine_s_parts_together`:
    the same rows as the table's order, each once; the pairs come in `BROWSER_FIRST`'s
    order, then the rest; each pair's parts run 1 to n; launcher's parts come first,
    then ui's Chromium job; connector comes last.
  - `test_the_longest_first_list_names_browser_packages_and_engines_once_each`
  - `test_an_empty_longest_first_list_gives_the_table_s_own_order`: with the constant
    empty, the order is today's.
  - `test_a_package_and_engine_the_list_does_not_name_comes_after_in_the_table_s_order`
- `packages/moxi-dev/tests/test_ci_every_part.py`: the expected order changed in
  `test_a_package_in_one_part_alone_is_counted_and_other_jobs_are_passed_over`, and in
  `test_a_skipped_part_fails`, whose last row is now launcher's Chromium part.
- `packages/moxi-dev/tests/test_workflows.py`:
  `test_a_split_package_s_parts_run_from_1_to_n_and_a_whole_one_keeps_its_name`
  compares the (package, engine) pairs as a set, not in `BROWSER`'s order.

ci.yml or queue.yml: unchanged. Both browser jobs take `include:
${{ fromJSON(needs.pick.outputs.browser) }}` from the same pick, so the target's own
run (ci.yml) gets the new order as well as the queue's run. Job names, and so the
lander's same-name comparison, don't change. check.yml's copy of `SCOPED_FIRST` is for
its scoped matrix. check.yml has no Linux browser matrix (each package's check drives
its own browser), so nothing there needs the browser order.

Tests and checks before the commit:
- the three touched files at -n 2: 239 passed (one run before that had 1 failed, 238
  passed: a cache-order expectation I had missed, then fixed);
- the whole moxi-dev suite at -n 2: 3384 passed, 18 skipped in 276 s;
- ruff on the touched files: passed. `moxi-dev check --only names`: exit 0.

What the next part must know: the launcher pairs head `BROWSER_FIRST`, and one test
pins the first rows with launcher's part count.

## Slice B1, part 2: launcher's browser tests in four parts

Commit 3322b1906 `ci: run launcher's browser tests in four parts`.

What changed:

- `tools/ci/pick.py`: `BROWSER_PARTS[("launcher", None)]` is now 4 (was 3). The
  constant's comment says why: launcher's three parts ran up to 27 of a job's 30 minutes
  on the hosted runners. The 30-minute bound in ci.yml and queue.yml stays.
- `pyproject.toml`: the release gate's `full-jobs` now names
  `browser (launcher, <engine>, k of 4)` for k 1 to 4 in place of the six `of 3` names.
  The scope didn't name this file, but it pins the count:
  `test_the_release_gate_names_every_job_of_a_whole_run_but_pick_and_linux` holds it
  equal to the pick's whole run. The repo did the same when sessions' Firefox tests were
  split (54921e9a0).
- `test_ci_pick.py`: `test_a_split_package_s_parts_are_named_and_numbered_from_1_to_n_per_engine`
  and `test_the_parts_table_names_browser_packages_and_engines_with_two_parts_or_more`
  now name 4 parts. The prefix check in the longest-first test now names launcher's
  eight parts. New:
  `test_launcher_s_four_parts_change_only_its_own_jobs_and_drop_no_test`. Against the
  table with launcher at 3 parts, every browser job but launcher's keeps its name and
  its place. Launcher's jobs are exactly `k of 4` for each engine, two jobs more in all.
  Each engine's parts are `1/4` to `4/4`, once each. The kit's own test,
  `test_kit.py::test_the_parts_of_a_collection_hold_each_test_once_in_collected_order`,
  shows that the n parts of one collection hold each test once.
- `test_ci_every_part.py`: the launcher job names its tests use now say `of 4`.
- `tools/ci/every_part.py`: unchanged. It counts the rows the pick gives and holds no
  count of its own. No comment in ci.yml or queue.yml names a part count (checked with
  `git grep -n "of 3"` and `git grep -n "BROWSER_PARTS"`), so neither file changed.

Tests and checks before the commit:
- the three touched files at -n 2: 240 passed;
- the whole moxi-dev suite at -n 2: 3385 passed, 18 skipped in 257 s;
- ruff on the touched files: passed. `moxi-dev check --only names`: exit 0.
- `moxi-dev check --static`: exit 0. Every step passed: refs, names, ruff, release,
  pronouns, machine, times, reads, starts. `moxi-dev check --only lint`: exit 0. Import
  rules and deptry passed for every package.

No browser tests were run: the package touched is moxi-dev, whose tests need no browser.
No test added waits on time, a process or a socket, so the five-repeat rule doesn't
apply.

## Decisions the scope left open

1. **The parts of one package and engine stay together** (weight: low; forecloses
   nothing). `MOXI_TEST_PART` keeps every nth test, so a pair's parts are near equal in
   length. In the table, launcher Firefox's three parts measured 19.4 to 21.2 min, and
   sessions Firefox's two parts 14.1 and 13.6. So `BROWSER_FIRST` is keyed by (package,
   engine), and a pair sits where its longest part ranks. Splitting a pair's parts
   apart would buy nothing measurable.
2. **sessions Firefox ranks by its two-part figures (14.1/13.6), not the one-job 21.4**
   (low). The 21.4 is from before its split, and today's table runs it in two parts.
3. **`BROWSER_FIRST` names all 28 pairs** (low). This includes the short ones, so the
   whole order is the measured one. A package added to `BROWSER` later goes last until
   it is measured.
4. **Part 2 leaves the order as measured with three parts** (low; worth a look). With
   four parts each launcher job should take about three quarters of its measured time,
   about 15 min. That prediction would rank launcher below ui Chromium (18.4), usage
   Firefox (17.1) and sessions Chromium (16.6). I kept launcher first for two reasons:
   the scope asks for a measured order, and if the order changed in part 2, each commit
   could no longer go out alone. Re-measure once four-part runs exist, and move the
   launcher pairs in `BROWSER_FIRST` if they then rank lower: a one-line move each.
5. **The two commits overlap in tests** (low). Commit 2 edits lines that commit 1
   changed: the launcher prefix in the longest-first test, and the launcher names in
   `test_ci_every_part.py`. Reverting either commit alone works, but needs those few
   test lines fixed by hand. The code changes themselves are independent:
   `BROWSER_FIRST` and the sort in one, one number and `full-jobs` in the other.
6. **pyproject.toml's `full-jobs` was changed** (medium: it is outside the scope's file
   list). Without it the release-gate test fails, and a release tag would wait for jobs
   named `of 3` that no longer run. A change to the root pyproject.toml may make the
   check's own pick wider than moxi-dev. That is the queue's to read, not a fault.

No switch was added. There is no deploy step.

## The cloud session

- **The notes copy:** /home/user/moxi-notes, beside the moxi checkout. Size 813M,
  38,961 files (tracked files and files on disk agree). How long its clone took is not
  known: it was cloned before the session started. Files read, all in
  notes/designs/longest-browser-jobs-first: cloud-prompt-b1.md, brief-b1-build-1.md,
  base-b1-1.md, note-b1.md, scope.md, lead-notes.md, slices-b1.txt, round-note.md. Not
  read: queue-lbj-b1-vb1.md (the checker's brief, not mine). No file I was sent to was
  missing. The brief says to read the earlier stages' build reports: there are none,
  since B1 is the first stage and no b1-build.md exists. There is no design.md, as the
  cloud prompt says.
- **What this session could not do:**
  - the rounds commands (claim, next, check, merge-target, finish, switch): there is no
    round store here;
  - Windows and macOS runs: there is no mini-2 or mac-1. None is needed for this change
    (moxi-dev's CI-table tests are platform-neutral), and the queue's run covers them;
  - the commit skill's `moxi repo rules` step and its Commit-Check trailer: commits were
    made in the repo's style with `[skip ci]` as the last line;
  - the commit and module-shaping skills: I read CONTRIBUTING.md instead. I added no
    CHANGELOG entry, because tools/ci and the root pyproject.toml are in no package
    (the repo's earlier ci: commits add none either). The one new public name is
    `BROWSER_FIRST`, in a repo-only tool, named like `SCOPED_FIRST`;
  - Firefox and WebKit runs, the render set and looking at a render: none applies to
    moxi-dev.
- **What I had to install or work around:**
  - /etc/uv/uv.toml native-tls, the user `checker`, copies of uv and the CA bundle, and
    tini: about 1 min;
  - the queue ref `ci/queue-84833db5b80a-1178` was gone, so I fetched the commit by its
    SHA: under 1 min;
  - `chmod o+x /home/user`, so checker could reach the checkout;
  - my first baseline run of the whole moxi-dev suite started before my first edit, and
    the edit then landed under it. I stopped it at about 33% (by its own process group)
    and did not count it. No touched test was red at any point except the one I fixed,
    so no base comparison was needed;
  - `moxi-dev check --only names --package` is refused, so I ran it on paths instead.
- **Times (UTC):** first command 07:16:47; last code push 07:43:31; the report's push
  comes right after this file. Test and check runs took about 18 min of the roughly
  28 min of wall time: two whole-suite runs (4.6 and 4.3 min), the static and lint
  checks (about 4 min), three short file runs, and the stopped baseline (about 6 min).
- **Token count** (this session's transcript, summed once per message id, taken at
  07:43:37 UTC): input_tokens 97; cache_read_input_tokens 5,058,415;
  cache_creation_input_tokens 102,788; output_tokens 24,560; requests 51.

## Hand-in

state: done
left: none
owed: the queue's check of the tip (`moxi rounds check moxi/longest-browser-jobs-first B1 --wait`), run by the lead or the queue
owed: Windows and macOS runs of moxi-dev's suite, which the check's other and every-os jobs do; not run here (no mini-2 or mac-1)
owed: after landing, watch-keeper reads launcher's part lengths over the first two batches (done when no part runs above about 22 min); if the batches as a whole slow down, `("launcher", None): 4` goes back to 3

Both parts of the scope are built and pushed: the browser rows longest first in
953c984ab, and launcher in four parts in 3322b1906. Each commit's moxi-dev suite was
green. The builder is listed as the one to finish, but here the build hands in, and the
lead queues the finish. One thing to look at after the first four-part batches:
decision 4, whether launcher's pairs should move down in `BROWSER_FIRST`.
