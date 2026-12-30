# B1 build: scoped check parts (moxi-dev)

Branch `claude/cloud-build-lcc-b1`, from base `b8650e4a5a021d4241892e0263335eafbc06b83a`.
All runs below are on this cloud sandbox: Linux, 4 cores, Python 3.12, as the user
`checker`, under `tini` and `timeout`, at most `-n 2`, one pytest run at a time.

## S1: `moxi-dev check --part K/2 --receipt PATH`

Commit `300d21b3b` (moxi-dev: run one of two parts of a check, with a receipt).

What it built, in `check.py` and `durations.py`:

- `--part K/2` and `--receipt PATH`. `part_of` takes `1/2` or `2/2` only. `main`
  refuses `--part` without `--receipt`, `--receipt` without `--part`, any other form
  of K/N, and either one with `--static`, `--only` or `--pick`. Each refusal is a usage
  error (exit 2) with its reason, before anything runs. `check()` refuses a part
  without a receipt, or the reverse, with `ValueError`.
- The plan stays as it is: same pick, same dependent files (`readers`), same whole-tree
  steps, stamps, web and lint. `_Steps.selection_env` adds `MOXI_TEST_PART=K/2`, so
  every suite and every dependent-file session gets it.
- No prior-pass reuse: `_standing` (the `MOXI_ROUNDS_PASSED` list) is not read under a
  part. No whole-suite timing or pass writes: `timings` keeps no durations record and
  reads no delta when a part is set.
- `Receipt`: JSON with `format` 1, `tip`, `base` (the commit `--base` or `main` names),
  `part`, `packages`, `steps` (lock, the whole-tree steps, stamps, web, sync and lint,
  in the summary's own words), `complete` and `sessions`. It is written:
  - once the packages are picked, with `sessions` null;
  - with every session of the full plan, before the first session runs;
  - after each session ends;
  - once more in the check's `finally`, however the check ends.
  Each write goes to a part file beside the receipt and is then renamed over it
  (`os.replace`). A failed write removes the part file and is a `CheckError` (exit 2).
- Each session entry holds `package`, `role` (`suite` or `readers`), sorted `files`
  with `/` separators, `selector` (changed, findings, leave_out, marks, part, tiers,
  timed) and `browser` (`run`, `left out` or null). When the session ends, the entry
  gets `collected`, `digest`, `selected`, `ran`, `omitted` and `agree` from the kit's
  durations file (`durations.load_part`), plus `empty`, `exit` and `cut`.
- `complete` is true only when every session ended with exit 0, 1 or 5, has a digest,
  its workers agree, and `ran == selected`.
- Exit 5: the case at `check.py` (formerly `:1594`) also passes as `none` when
  `empty_half` holds. That means a collection of one test or more, this part's own
  `K/2`, an agreed digest, none selected, and the K/2 stride giving none. Exit 5
  without that proof is unchanged.
- The summary line adds `part K/2 | ` after the packages, only under `--part`.

Tests (`tests/test_check.py`, new):
- `test_a_part_takes_k_of_2_with_a_receipt_and_refuses_every_other_form` (10 cases)
- `test_part_of_reads_both_parts_and_nothing_else`
- `test_main_hands_the_part_and_an_absolute_receipt_to_the_check`
- `test_each_part_runs_the_same_plan_and_gives_every_session_its_part` (**dependent reader**: the touched suite and two reader sessions, the same plan in both parts, the halves summing to the collection, comms' empty half)
- `test_an_odd_count_s_halves_are_the_whole_collection_and_share_no_test` (**odd count**: 7 tests → 4 + 3, disjoint, union the whole)
- `test_the_receipt_lists_every_session_before_the_first_runs`
- `test_a_run_cut_at_its_bound_leaves_a_receipt_that_reads_incomplete` (**cut**)
- `test_an_interrupted_session_or_one_that_ran_less_than_it_selected_is_incomplete` (2 cases)
- `test_a_check_stopped_before_its_sessions_leaves_no_session_list`
- `test_a_session_that_says_nothing_of_its_collection_leaves_the_receipt_incomplete`
- `test_exit_5_passes_only_with_a_receipt_that_proves_an_empty_half` (**empty half**, 4 cases)
- `test_exit_5_without_a_part_stays_a_failure`
- `test_an_empty_half_is_proven_only_by_its_own_part_s_agreed_collection` (7 cases)
- `test_a_part_reads_no_line_pass_and_keeps_no_durations_record`
- `test_a_browser_omission_is_in_the_receipt_of_each_part` (**browser omission**)
- `test_a_failed_receipt_write_leaves_the_last_receipt_whole`
- `test_a_part_with_no_receipt_or_a_receipt_with_no_part_is_refused`

The tests that already stood pass unchanged, which shows a check without `--part` still
works as before.

Runs (Linux sandbox):
- `pytest packages/moxi-dev -n 2` at the base, before any change: 3297 passed, 18
  skipped, 1 error. The error was
  `empty_page/test_empty_page.py::test_each_named_page_on_an_empty_shell`: Playwright's
  Chromium was not linked yet, a sandbox matter. Once it was linked, it passed in every
  later run.
- S1 tree, the whole package: 3330 passed, 19 skipped, 1 failed. The failure was the
  new odd-count test: the first part's untracked `.moxi-dev/` widened the second
  part's pick. Fixed in the test with the `ignoring` fixture.
- Then `tests/test_check.py` alone: 430 passed.
- `moxi-dev check --only names packages/moxi-dev`: exit 0. `ruff check packages/moxi-dev`: pass.

What the next slice must know: the check reads the kit's `part` entry from the
suite's durations file, through `durations.load_part`. The kit has to write `part`,
`collected`, `digest`, `selected`, `ran`, `omitted` and `agree`. It has to write the
entry at the cut (so a run cut later still has its collection) and again at the end.

## S2: the kit's side of the receipt

Commit `e590a3bef` (moxi-dev: say what a part's run collected before the cut).

What it built, in `testing.py`:
- `collection_digest(ids)`: the SHA-256 of `json.dumps(ids, ensure_ascii=False,
  separators=(",", ":"))` in UTF-8. It is in `__all__`.
- `_Part` takes what is left after every other selection, in pytest's collected
  order, before the cut. From that it records `part`, `collected`, `digest`, `selected`
  and `omitted` in the config stash, and in `workeroutput` under xdist. It writes the
  entry into the durations file at once (`ran` null, part file then rename), so a run
  ended at its bound has already said what it collected.
- `omitted`: for each tier that `MOXI_TEST_LEAVE_OUT` names, the number of collected
  tests carrying it. It is counted in the kit's first collection hook, the same in each
  part.
- `_Durations` counts `ran` as the set of node ids whose teardown reported: a rerun
  counts once, and an ordinary skip counts. Under xdist it gathers every worker's
  entry at `pytest_testnodedown`. `part_found()` writes `agree` false when two
  workers' entries differ, and writes the whole entry at `pytest_sessionfinish`. A
  part left with no test ends with exit 5 and still writes its entry, which is the
  proof the check reads.
- The module doc (Selection, Durations), README ("A check in two parts", plus
  `--part` among the modes that ignore `MOXI_ROUNDS_PASSED`) and CHANGELOG.
- Lint fix in a touched file: the WMI test's `import _wmi` became
  `pytest.importorskip("_wmi")`. deptry flagged it as DEP001 on Linux, because `_wmi`
  exists only in Windows' own Python. It is **red at the base as well**: I checked
  `moxi-dev check --only lint packages/moxi-dev` on a base worktree and got DEP001 at
  `tests/test_kit.py:960`.
- The `Parted` docstring in `test_check.py` named a nonexistent `exit_5`, which the refs
  step caught. Reworded.

Tests (`tests/test_kit.py`, new):
- `test_each_part_of_an_odd_count_names_the_whole_collection_and_its_own_half` (**odd count** and **xdist**: no workers and `-n 2`; 9 tests → 5 + 4, disjoint, union the whole, the same entry under xdist)
- `test_the_digest_is_of_the_ordered_ids_as_compact_utf8_json`
- `test_a_collection_that_changed_between_the_parts_reads_another_digest` (**changed collection**: a test added, and the same count in another order)
- `test_an_empty_half_ends_with_exit_5_and_says_what_it_collected` (**empty half**, without and with `-n 2`)
- `test_a_skip_counts_as_ran_and_a_rerun_counts_once`
- `test_a_part_names_the_tests_of_a_tier_left_out_the_same_in_each_part` (**browser omission**)
- `test_a_run_cut_in_the_middle_has_already_said_what_it_collected` (**cut**: the entry is on disk before the first test runs)
- `test_workers_whose_collections_differ_do_not_agree` (**xdist** disagreement)
- `test_a_run_with_no_part_writes_no_part_entry`

Runs (Linux sandbox):
- The new kit tests (`-k`): 28 passed.
- Whole package: 3343 passed, 19 skipped, 1 failed. The failure was the new cut test:
  the fence refused the inner test's write outside its tmp. I rewrote it to read from
  a conftest `pytest_runtestloop` wrapper, outside the fence.
- `tests/test_kit.py`: 97 passed, 1 skipped.
- The new tests in `test_kit.py` and `test_check.py` (`-k "part or digest or
  empty_half or rerun or workers_whose or receipt or exit_5"`), five times under
  `-n 2`: 68 passed each time.
- Browser tests (`-m browser`, Chromium): 2 passed.
- Whole package at the final tree, before the `_wmi` and docstring fixes: 3344
  passed, 19 skipped. After them, `test_kit.py` and `test_check.py`: 527 passed, 1
  skipped.
- `moxi-dev check --static`: exit 0. `moxi-dev check --only lint packages/moxi-dev`:
  pass. `--only names`: exit 0. `ruff check packages/moxi-dev`: pass.

Live pair on the sandbox, at tip `e590a3bef`, with `--base b8650e4a5a02…`, the moxi
code redirected into the scratch home and `MOXI_TEST_MEMORY_MAX_MIB=none` (no systemd
user manager here):
- `moxi-dev check --base <base> --part 1/2 --receipt …/receipt-1.json`: exit 0, 235.4 s,
  pytest 1675 passed and 8 skipped. Receipt: complete, collected 3365, selected 1683,
  ran 1683.
- `--part 2/2`: exit 0, 258.4 s, pytest 1672 passed and 10 skipped. Receipt: complete,
  collected 3365, selected 1682, ran 1682.
- The two receipts agree on tip, base, packages and digest
  (`73916b4b…`), and 1683 + 1682 = 3365.
- The ordinary check beside them: `moxi-dev check --base <base>`: exit 0, 292.8 s, pytest 3347 passed and 18 skipped (3365 in all, the pair's `collected`); moxi-dev pass 108.7 s against the parts' 49.7 s and 75.9 s.

## Decisions the design left open

- **`--part` with other modes.** It refuses `--static`, `--only` and `--pick`, which run
  no tests. It still combines with `--full`, `--package`, `--with-dependents`,
  `--finding` and `--test-file`, as `MOXI_TEST_PART` composes with them. Weight: low.
  It forecloses nothing; refusing more would be a restriction the design didn't ask
  for.
- **`--base` is not required with `--part`.** It defaults to `main` as everywhere else,
  and the receipt records the resolved commit. Weight: low. B2's task prompt passes
  `--base`.
- **The digest's JSON form** is compact (`","` and `":"` separators, `ensure_ascii=False`).
  The design says only "the UTF-8 JSON array". Weight: low. It forecloses nothing, as
  long as both parts come from the same kit, which they do: same tree and lock.
- **`complete` means coverage, not green.** It is true only for a session that ran to
  its end (exit 0, 1 or 5) with an agreed collection and `ran == selected`. A failed
  test stays visible in `exit` and `steps`. Weight: medium. B2's intake reads `complete`
  together with `exit` and `steps`.
- **What proves an empty half.** One test or more collected, none selected, and a
  stride that gives the part none. A collection of zero proves nothing and keeps
  today's rule for exit 5. Weight: low.
- **`ran`** is the number of node ids whose teardown reported. Weight: low.
- **The browser omission** has two parts: the check's `browser: "left out"` and the
  kit's `omitted` count of collected tests in each left-out tier. Weight: low.
- **The lint fix** (`_wmi` via `importorskip`) is outside the design. The brief's line
  "fix every lint failure in the files you touch" required it. Weight: low.

## The cloud session

- **The notes copy** was at `/home/user/moxi-notes` (beside `/home/user/moxi`): 754M,
  36,358 files. Its folder was stamped 06:02:05 UTC, just before my first command at
  06:02:10, so the clone was in place before the session started; I can't tell how long
  it took.
- **Files I read:**
  - `notes/designs/long-cloud-check-in-two/`: `cloud-prompt-b1.md`,
    `brief-b1-build-1.md`, `base-b1-1.md`, `note-b1.md`, `slices-b1.txt`,
    `lead-notes.md` and `design.md` (whole).
  - From `notes/designs/`, a directory listing only.
- **Files named that were not there:**
  - `../../small-fixes.md` (`notes/small-fixes.md`), named in `design.md` "Time and
    delivery" for the 3,000 s bound. Not needed.
  - The brief's round-folder report `b1-build.md` and the earlier stages' build
    reports: none exist. B1 is the first stage, and this report stands in for
    `b1-build.md`.
  - The `module-shaping` and `commit` skills are not in this sandbox. I followed
    CONTRIBUTING-style naming and the repo's commit style instead.
  - `design-records.md` and `verify-v1.md` are in the copy, but I did not read them:
    the brief does not send me to them.
- **What this session could not do that a builder on the lead's computer does:**
  - It ran no `moxi rounds` command (`claim`, `next`, `check`, `merge-target`,
    `finish`, `switch`). There is no round store here, and no switch was added.
  - It has no mini-2, mac-1 or `moxi remote run`, so no Windows or macOS runs.
  - It did not run `moxi repo rules` and wrote no Commit-Check trailer. Commits end
    `[skip ci]` and are made under the sandbox's git identity.
  - No skills were available (`module-shaping`, `commit`).
  - It made no Firefox or WebKit runs and no render set.
- **What I installed or worked around:**
  - `/etc/uv/uv.toml` with `native-tls`, a `checker` user, `uv` and the CA bundle
    copied, and the checkout chowned to `checker`: about 1 min.
  - `tini` from apt, in the background: about 1 min.
  - The base commit was not on `ci/queue-b8650e4a5a02-1131` (that ref is gone).
    Fetched by its id: seconds.
  - The preinstalled Chromium 1243 symlinked under the revision names 1248 that
    Playwright asks for: about 1 min.
  - The base-lint check needed a temporary base worktree, with
    `GIT_CONFIG_*` setting `safe.directory` for `checker`: about 2 min. I removed the
    worktree afterwards.
- **Times (UTC):** first command 06:02:10, last push the push of this report's commit, made at about 06:57. Test and check runs took
  about 40 minutes of the 55 of the wall time. Most of it was the whole-package runs (about 3.3 min
  each, four of them), the static checks (about 3 min each, two of them) and the live
  pair plus the ordinary check (about 13 min).
- **Tokens:** taken at 06:57:58 UTC from this session's transcript (the newest `.jsonl` under `/root/.claude/projects`), each assistant message counted once by its id: input_tokens 197, cache_read_input_tokens 17748786, cache_creation_input_tokens 210409, output_tokens 74280, requests 103. The report's own commit and push come after this count.

## Hand-in

state: done
owed: Windows run of the changed test files on mini-2: `uv run --locked python -m pytest packages/moxi-dev/tests/test_check.py packages/moxi-dev/tests/test_kit.py -n 2` (from the repository root; timed bound as the lead's machine uses)
owed: macOS run of the same on mac-1: `uv run --locked python -m pytest packages/moxi-dev/tests/test_check.py packages/moxi-dev/tests/test_kit.py -n 2`
owed: a real pair on a small package on mini-2 and on mac-1, with the ordinary check beside it: `uv run --locked moxi-dev check --base <base> --part 1/2 --receipt <work>/receipt-1.json`, `uv run --locked moxi-dev check --base <base> --part 2/2 --receipt <work>/receipt-2.json` and `uv run --locked moxi-dev check --base <base>`, each in its moxi-work folder
owed: Firefox and WebKit runs of moxi-dev's browser tests, not possible here: `uv run --locked python -m pytest packages/moxi-dev -m browser` under each browser the lead's machine runs
owed: the scoped cloud check of the tip: `moxi rounds check moxi/long-cloud-check-in-two B1 --wait`
left: none

Both slices are built, in `300d21b3b` (S1) and `e590a3bef` (S2), with nothing
uncommitted. Nothing in `packages/rounds` changed, no setting was added, and no cloud
session was sent: that is B2. The new pages render nothing, so no render test is owed.
The changed test files are `packages/moxi-dev/tests/test_check.py` and
`packages/moxi-dev/tests/test_kit.py`. No deploy step.
